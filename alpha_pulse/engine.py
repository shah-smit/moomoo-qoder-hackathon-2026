"""One deterministic trading cycle. LLM agents never run inside this loop."""
from __future__ import annotations

import json
from dataclasses import asdict
from datetime import datetime

from .analytics import classify_trade
from .config import Config
from .ledger import Store
from .market import ET, entries_blocked_by_calendar, flatten_due, in_window, is_market_open, session_of, session_phase
from .models import Candidate, HeldPosition, OrderIntent, PortfolioState, RiskState
from .risk import EntryContext, evaluate_entry, evaluate_exit, reconcile, size_entry, update_risk_state
from .strategies import Series, live_candidates, should_exit, stop_for
from .signals import adv_usd, atr, correlation_to_book, ecosystem_scores, evaluate_symbol, evidence_for, ret

TERMINAL = {"FILLED", "CANCELLED", "FAILED", "LOST"}


class Engine:
    def __init__(self, cfg: Config, store: Store, market, broker, agent_mode: str = "rules", data_mode: str = "synthetic", dry_run: bool = False):
        if agent_mode not in ("rules", "agents"):
            raise ValueError("agent_mode must be rules or agents")
        self.cfg, self.store, self.market, self.broker = cfg, store, market, broker
        self.agent_mode, self.data_mode, self.dry_run = agent_mode, data_mode, dry_run
        self.bars, self.quotes, self.broker_errors, self.eco = {}, {}, 0, {}
        self.logged_verdicts: set = set()
        self.would_trade: list[str] = []
        store.set("data_mode", data_mode); store.set("agent_mode", agent_mode)
        if store.get("config_hash") != cfg.config_hash:
            store.append("config_freeze", {"config_hash": cfg.config_hash, "strategy": cfg.strategy["name"], "agent_mode": agent_mode, "data_mode": data_mode}, ts=market.now().isoformat())
            store.set("config_hash", cfg.config_hash)

    def log(self, kind: str, payload: dict, ref: str = "") -> str:
        return self.store.append(kind, payload, ref, self.now.isoformat())

    # ---- state -------------------------------------------------------------
    def _risk(self) -> RiskState:
        return RiskState(**self.store.get("risk_state_obj", {}))

    def _refs(self) -> set[str]:
        return {r["client_ref"] for r in self.store.rows("SELECT client_ref FROM orders")}

    def _portfolio(self, account, positions) -> PortfolioState:
        meta = {r["symbol"]: r for r in self.store.rows("SELECT * FROM positions")}
        held = {}
        for p in positions:
            info = self.cfg.members.get(p.symbol, {"ecosystem": "unmapped", "classification": "speculative"})
            m = meta.get(p.symbol)
            q = self.quotes.get(p.symbol)
            last = q.last if q else p.avg_cost
            held[p.symbol] = HeldPosition(p.symbol, p.qty, m["entry"] if m else p.avg_cost, m["stop"] if m else 0.0, info["ecosystem"], info["classification"], last,
                                          m["thesis_id"] if m else "", m["initial_stop"] if m else 0.0, m["sessions_held"] if m else 0)
        open_orders = self.store.rows("SELECT * FROM orders WHERE status NOT IN ('FILLED','CANCELLED','FAILED','LOST')")
        tag = f"AP{self.session.replace('-', '')}-"
        pending = {}
        for o in open_orders:
            if o["side"] == "BUY" and o["symbol"] not in held and o["limit_price"] and o["stop"]:
                info = self.cfg.members.get(o["symbol"], {"ecosystem": "unmapped", "classification": "speculative"})
                pending[o["symbol"]] = HeldPosition(o["symbol"], o["qty"], o["limit_price"], o["stop"], info["ecosystem"], info["classification"], o["limit_price"], o["thesis_id"], o["stop"])
        return PortfolioState(account.nav, account.cash, held,
                              sum(o["qty"] * (o["limit_price"] or 0) for o in open_orders if o["side"] == "BUY"), {o["symbol"] for o in open_orders},
                              self.store.one("SELECT COUNT(*) n FROM orders WHERE client_ref LIKE ? AND purpose='entry'", (tag + "%",))["n"],
                              self.store.one("SELECT COUNT(*) n FROM orders WHERE client_ref LIKE ?", (tag + "%",))["n"], self._refs(), pending)

    # ---- orders ------------------------------------------------------------
    def _submit(self, i: OrderIntent, reason: dict) -> bool:
        ts = self.now.isoformat()
        if self.dry_run:
            self.would_trade.append(f"{i.side} {i.qty} {i.symbol} ({i.purpose})")
            return False
        limit = i.limit_price or None
        self.store.x("INSERT INTO orders(client_ref,symbol,side,qty,limit_price,purpose,thesis_id,stop,status,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                     (i.client_ref, i.symbol, i.side, i.qty, limit, i.purpose, i.thesis_id, i.stop, "PENDING", ts, ts))
        self.log("order_intent", {**asdict(i), **reason}, i.symbol)
        try:
            oid = self.broker.place(i.symbol, i.side, i.qty, limit, i.client_ref)
        except Exception as exc:
            # The order may or may not have reached the broker. Never resend it blindly.
            self.broker_errors += 1
            self.store.x("UPDATE orders SET status='UNKNOWN',updated_at=? WHERE client_ref=?", (ts, i.client_ref))
            self.log("broker_error", {"client_ref": i.client_ref, "error": type(exc).__name__, "action": "held for reconciliation"}, i.symbol)
            return False
        self.store.x("UPDATE orders SET broker_id=?,status='OPEN',updated_at=? WHERE client_ref=?", (oid, ts, i.client_ref))
        return True

    def _sync_orders(self) -> None:
        broker = self.broker.orders()
        by_id, by_ref = {o.order_id: o for o in broker}, {o.client_ref: o for o in broker if o.client_ref}
        timeout = self.cfg.risk["orders"]["order_timeout_seconds"]
        for r in self.store.rows("SELECT * FROM orders WHERE status NOT IN ('FILLED','CANCELLED','FAILED','LOST')"):
            o = by_id.get(r["broker_id"] or "") or by_ref.get(r["client_ref"])
            age = (self.now - datetime.fromisoformat(r["created_at"])).total_seconds()
            if o is None:
                if age > timeout and r["status"] != "UNKNOWN":   # Audit F03: missing is unresolved, not gone.
                    self.store.x("UPDATE orders SET status='UNKNOWN',updated_at=? WHERE client_ref=?", (self.now.isoformat(), r["client_ref"]))
                    self.log("order_missing", {"client_ref": r["client_ref"], "action": "held as UNKNOWN; new entries blocked until reconciled"}, r["symbol"])
                continue
            delta = o.filled_qty - r["filled_qty"]
            if delta > 0:
                self._apply_fill(r, o, delta)
            status = o.status
            if status in ("OPEN", "PARTIAL", "UNKNOWN") and age > timeout and r["purpose"] == "entry" and not self.dry_run:   # Audit F10
                status = self._request_cancel(r, o.order_id, status, "timeout cancel")
            self.store.x("UPDATE orders SET broker_id=?,status=?,filled_qty=?,avg_fill=?,updated_at=? WHERE client_ref=?",
                         (o.order_id, status, o.filled_qty, o.avg_fill_price, self.now.isoformat(), r["client_ref"]))

    def _request_cancel(self, r: dict, broker_id: str, status: str, during: str) -> str:
        """Audit F02: only the broker can confirm a cancellation. Until it does, the order stays live and reserved."""
        try:
            self.broker.cancel(broker_id)
            return "CANCEL_PENDING"
        except Exception as exc:
            self.log("broker_error", {"client_ref": r["client_ref"], "error": type(exc).__name__, "during": during}, r["symbol"])
            return status

    def _apply_fill(self, r: dict, o, delta: int) -> None:
        ts, px, sym = self.now.isoformat(), o.avg_fill_price, r["symbol"]
        self.log("fill", {"client_ref": r["client_ref"], "broker_order": o.order_id, "side": r["side"], "qty": delta, "price": px, "purpose": r["purpose"],
                          "slippage_bps": round((px / r["limit_price"] - 1) * 1e4, 1) if r["limit_price"] else None}, sym)
        if r["side"] == "BUY":
            self.store.x("INSERT INTO positions(symbol,entry,stop,initial_stop,thesis_id,opened_at,last_session) VALUES(?,?,?,?,?,?,?) "
                         "ON CONFLICT(symbol) DO UPDATE SET entry=excluded.entry", (sym, px, r["stop"], r["stop"], r["thesis_id"], ts, self.session))
            return
        m = self.store.one("SELECT * FROM positions WHERE symbol=?", (sym,))
        if not m:
            return
        base = m["entry"] - m["initial_stop"]
        trade = {"symbol": sym, "ecosystem": self.cfg.members.get(sym, {}).get("ecosystem", "unmapped"), "qty": delta, "entry": m["entry"], "exit": px,
                 "pnl": round((px - m["entry"]) * delta, 2), "r": round((px - m["entry"]) / base, 2) if base > 0 else 0.0, "reason": r["purpose"],
                 "thesis_id": m["thesis_id"], "opened_at": m["opened_at"], "closed_at": ts}
        thesis = self.store.one("SELECT body FROM theses WHERE id=?", (m["thesis_id"],))
        parts = json.loads(thesis["body"]).get("parts", {}) if thesis else {}
        spy = self.bars.get("SPY"); q = self.quotes.get("SPY")
        spy_ret = q.last / spy.close[-1] - 1 if spy and q else None
        trade["error_class"] = classify_trade(trade, parts, spy_ret)
        cols = ("symbol", "ecosystem", "qty", "entry", "exit", "pnl", "r", "reason", "thesis_id", "opened_at", "closed_at", "error_class")
        self.store.x(f"INSERT INTO trades({','.join(cols)}) VALUES({','.join('?' * len(cols))})", [trade[c] for c in cols])
        self.log("trade_closed", trade, sym)

    def _clean_positions(self, live: dict[str, int]) -> None:
        for r in self.store.rows("SELECT symbol FROM positions"):
            if r["symbol"] not in live:
                self.store.x("DELETE FROM positions WHERE symbol=?", (r["symbol"],))

    def _ref(self, sym: str, purpose: str) -> str:
        base = f"AP{self.session.replace('-', '')}-{sym}-{purpose[:3].upper()}"
        if purpose == "entry":
            return base
        # An exit that never reached the market must be retryable. Live or filled refs are never reused.
        prior = self.store.rows("SELECT status FROM orders WHERE client_ref=? OR client_ref LIKE ?", (base, base + "-%"))
        if prior and all(p["status"] in ("LOST", "FAILED", "CANCELLED") for p in prior):
            return f"{base}-{len(prior) + 1}"
        return base

    def _exit(self, st: PortfolioState, sym: str, qty: int, purpose: str, why: str) -> bool:
        if sym in st.open_order_symbols:
            return False
        i = OrderIntent(sym, "SELL", qty, 0.0, purpose, client_ref=self._ref(sym, purpose))
        v = evaluate_exit(self.cfg, i, st)
        self.log("risk_verdict", {"client_ref": i.client_ref, "type": "exit", "reason": why, **v.to_dict()}, sym)
        if v.approved and self._submit(i, {"reason": why}):
            st.open_order_symbols.add(sym); st.seen_client_refs.add(i.client_ref); st.orders_today += 1
            return True
        return False

    # ---- kill switch -------------------------------------------------------
    def _kill(self, st: PortfolioState, why: str) -> None:
        self.log("kill_switch", {"reason": why, "drawdown_policy": "cancel working orders, flatten, latch", "dry_run": self.dry_run})
        self._cancel_buys("kill")
        if is_market_open(self.now):
            for sym, h in st.positions.items():
                self._exit(st, sym, h.qty, "kill", why)

    def _cancel_buys(self, during: str) -> None:
        """Cancel every working buy, partial ones included. Called on the halt and again on every latched cycle."""
        if self.dry_run:
            return
        for r in self.store.rows("SELECT * FROM orders WHERE side='BUY' AND status IN ('OPEN','PENDING','PARTIAL','UNKNOWN','CANCEL_PENDING') AND broker_id IS NOT NULL"):
            status = self._request_cancel(r, r["broker_id"], r["status"], during)
            self.store.x("UPDATE orders SET status=?,updated_at=? WHERE client_ref=?", (status, self.now.isoformat(), r["client_ref"]))

    # ---- exits and entries --------------------------------------------------
    def _manage_exits(self, st: PortfolioState, scores: dict[str, Candidate]) -> None:
        ex = self.cfg.strategy["exits"]
        for sym, h in list(st.positions.items()):
            b, q = self.bars.get(sym), self.quotes.get(sym)
            event = self.cfg.event_trades.get(sym)
            if event and q and h.stop:
                if h.last <= h.stop:
                    self._exit(st, sym, h.qty, "stop", f"last {h.last} at or below event stop {h.stop}")
                elif h.sessions_held >= event["max_sessions"]:
                    self._exit(st, sym, h.qty, "time", f"event trade reached {event['max_sessions']} sessions")
                continue
            if not h.stop:
                continue
            if h.last <= h.stop:      # Audit F07: a stop needs only the live price, never bars or evidence.
                self._exit(st, sym, h.qty, "stop", f"last {h.last} at or below stop {h.stop}")
                continue
            if not b or not q:
                continue
            sleeve = self._sleeve_of(h.thesis_id)
            if sleeve:
                series = Series.of(b)
                if h.last <= h.stop:
                    self._exit(st, sym, h.qty, "stop", f"{sleeve}: last {h.last} at or below stop {h.stop}")
                elif why := should_exit(self.cfg, sleeve, series, len(series.c) - 1, h.last, h.sessions_held):
                    self._exit(st, sym, h.qty, "time" if why == "time" else "thesis", f"{sleeve}: {why} exit")
                continue
            a = atr(b, self.cfg.strategy["indicators"]["atr_period"])
            if h.r_multiple >= ex["trail_after_r"]:
                trail = round(h.last - ex["trail_atr"] * a, 2)
                if trail > h.stop:
                    h.stop = trail
                    self.store.x("UPDATE positions SET stop=? WHERE symbol=?", (trail, sym))
                    self.log("stop_raised", {"symbol": sym, "stop": trail, "r": round(h.r_multiple, 2)}, sym)
            eco_score = self.eco.get(h.ecosystem, {}).get("score", 100)
            ev = evidence_for(self.cfg, self.store, sym, self.now)
            if h.last <= h.stop:
                self._exit(st, sym, h.qty, "stop", f"last {h.last} at or below stop {h.stop}")
            elif eco_score < ex["ecosystem_exit_score"]:
                self._exit(st, sym, h.qty, "thesis", f"ecosystem score {eco_score} below {ex['ecosystem_exit_score']}")
            elif ev.net_polarity < 0:
                self._exit(st, sym, h.qty, "thesis", "net evidence turned negative")
            elif h.sessions_held >= ex["time_stop_sessions"] and h.r_multiple < ex["time_stop_min_r"]:
                self._exit(st, sym, h.qty, "time", f"{h.sessions_held} sessions at {h.r_multiple:.2f}R")
            elif h.r_multiple >= ex["harvest_after_r"] and not self.store.one("SELECT 1 x FROM positions WHERE symbol=? AND harvested=1", (sym,)):
                qty = int(h.qty * ex["harvest_fraction"])
                if qty and self._exit(st, sym, qty, "harvest", f"HARVEST at {h.r_multiple:.2f}R"):
                    self.store.x("UPDATE positions SET harvested=1 WHERE symbol=?", (sym,))

    def _apply_agents(self, c: Candidate) -> Candidate:
        d = self.store.one("SELECT * FROM cio_decisions WHERE symbol=? AND session=?", (c.symbol, self.session))
        if not d:
            if c.label == "YES" and c.classification != "etf":   # The ETF baseline runs on rules unless the CIO objects.
                c.label, c.reasons = "AWAITING_CIO", ["no CIO decision this session"]
            return c
        th = self.cfg.strategy["thresholds"]
        c.agent_adjustment, c.score = d["adjustment"], round(c.rules_score + d["adjustment"], 1)
        hard = [r for r in c.reasons if not r.startswith("score ")]
        if d["label"] != "YES":
            c.label, c.reasons = "WAIT", [f"CIO: {d['label']}"] + hard
        elif hard:
            c.label = "WAIT"
        else:
            c.label = "YES" if c.score >= th["yes_score"] else "WAIT"
            c.reasons = [] if c.label == "YES" else [f"score {c.score:.0f} below {th['yes_score']} after CIO adjustment"]
        c.invalidation = d["invalidation"] or c.invalidation
        c.decision_ref = f"{c.symbol}:{self.session}"
        return c

    def _context(self, c: Candidate, st: PortfolioState, q) -> EntryContext:
        ev = evidence_for(self.cfg, self.store, c.symbol, self.now)
        win = self.cfg.strategy["entry_window_et"]
        cal = self.store.get("earnings_calendar", {})
        dte = None
        if c.symbol in cal:
            dte = (datetime.fromisoformat(cal[c.symbol]).date() - self.now.date()).days
        elif self.data_mode == "synthetic":
            dte = 30
        return EntryContext(self.now, q.ts if q else None, q.last if q else 0, c.atr, adv_usd(self.bars[c.symbol]), is_market_open(self.now),
                            in_window(self.now, win["start"], win["end"]) and not entries_blocked_by_calendar(self.cfg, self.now), correlation_to_book(self.bars, c.symbol, list(st.risk_book), self.cfg.strategy["indicators"]["correlation_window"]),
                            dte if c.classification != "etf" else 30, ev.sources, ev.tier1, ev.age_hours, bool(c.invalidation), c.ecosystem, c.classification, ev.suspect,
                            q.market_cap if q else None, c.classification == "etf")

    def _shadow(self, c: Candidate, kind: str, reason: str) -> None:
        if not self.store.one("SELECT 1 x FROM shadow WHERE symbol=? AND kind=? AND session=?", (c.symbol, kind, self.session)):
            spy = self.quotes.get("SPY")
            self.store.x("INSERT INTO shadow(symbol,kind,reason,ref_price,created_at,session,bench_ref) VALUES(?,?,?,?,?,?,?)",
                         (c.symbol, kind, reason[:200], c.price, self.now.isoformat(), self.session, spy.last if spy else None))

    def _allocate(self, cands: list[Candidate], st: PortfolioState, risk: RiskState) -> None:
        th = self.cfg.strategy["thresholds"]; window = self.cfg.strategy["indicators"]["correlation_window"]
        cool = self._cooldown()
        pool = [c for c in cands if c.label == "YES" and c.symbol not in st.positions and c.symbol not in cool]
        while pool:
            # Re-rank after every order, so each new position changes what the next one is worth.
            for x in pool:
                corr = correlation_to_book(self.bars, x.symbol, list(st.risk_book), window)
                eco_val = sum(h.value for h in st.risk_book.values() if h.ecosystem == x.ecosystem) / st.nav
                x.marginal_score = round(x.score - th["correlation_penalty"] * max(corr, 0) - 30 * eco_val, 1)
            c = max(pool, key=lambda x: x.marginal_score)
            pool.remove(c)
            decision = {"symbol": c.symbol, "label": c.label, "score": c.score, "rules_score": c.rules_score, "agent_adjustment": c.agent_adjustment,
                        "marginal_score": c.marginal_score, "parts": c.parts, "evidence_ids": c.evidence_ids, "invalidation": c.invalidation}
            if c.marginal_score < th["cash_hurdle"]:
                if (self.session, c.symbol, "cash") not in self.logged_verdicts:
                    self.logged_verdicts.add((self.session, c.symbol, "cash"))
                    self.log("allocation", {**decision, "action": "HOLD_CASH", "why": f"marginal {c.marginal_score} below cash hurdle {th['cash_hurdle']}"}, c.symbol)
                self._shadow(c, "cash_hurdle", "below cash hurdle")
                continue
            ref = self._ref(c.symbol, "entry")
            if ref in st.seen_client_refs:
                continue
            q = self.quotes.get(c.symbol)
            ctx = self._context(c, st, q)
            if len(st.positions) >= self.cfg.risk["position"]["max_positions"]:
                worst = min(st.positions.values(), key=lambda h: self.store.get("held_scores", {}).get(h.symbol, 50))
                ws = self.store.get("held_scores", {}).get(worst.symbol, 50)
                if c.marginal_score - ws >= th["swap_margin"]:
                    self._exit(st, worst.symbol, worst.qty, "swap", f"{c.symbol} scores {c.marginal_score} vs {worst.symbol} {ws}")
                continue
            qty, sizing = size_entry(self.cfg, c, st, risk, ctx)
            limit = round(c.price * (1 + self.cfg.risk["orders"]["entry_slippage_buffer_bps"] / 1e4), 2)
            thesis_id = f"T-{ref}"
            intent = OrderIntent(c.symbol, "BUY", qty, limit, "entry", c.stop, thesis_id, ref, "etf" if c.classification == "etf" else "stock")
            verdict = evaluate_entry(self.cfg, intent, st, risk, ctx)
            fingerprint = (self.session, c.symbol, tuple(verdict.failures))
            if fingerprint not in self.logged_verdicts:   # Keep the audit trail readable across polling cycles.
                self.logged_verdicts.add(fingerprint)
                self.log("candidate_decision", {**decision, "sizing": sizing, "proposed_qty": qty, "limit": limit, "stop": c.stop}, c.symbol)
                self.log("risk_verdict", {"client_ref": ref, "type": "entry", **verdict.to_dict()}, c.symbol)
            if not verdict.approved:
                self._shadow(c, "risk_veto", ",".join(verdict.failures[:4]))
                continue
            self.store.x("INSERT OR REPLACE INTO theses VALUES(?,?,?,?,?)", (thesis_id, c.symbol, self.now.isoformat(), self.agent_mode, json.dumps({**decision, "stop": c.stop, "sizing": sizing})))
            if self._submit(intent, {"thesis_id": thesis_id}) or self.dry_run:
                st.open_order_symbols.add(c.symbol); st.seen_client_refs.add(ref); st.new_entries_today += 1; st.orders_today += 1
                st.open_buy_value += qty * limit
                st.pending[c.symbol] = HeldPosition(c.symbol, qty, limit, c.stop, c.ecosystem, c.classification, limit, thesis_id, c.stop)

    def _sleeve_of(self, thesis_id: str) -> str | None:
        row = self.store.one("SELECT body FROM theses WHERE id=?", (thesis_id,)) if thesis_id else None
        return json.loads(row["body"]).get("sleeve") if row else None

    def _sleeve_entries(self, st: PortfolioState, risk: RiskState) -> None:
        gate = self.store.get("strategy_gate", {})
        if "SPY" not in self.bars:
            return
        for sleeve, spec in self.cfg.strategy["sleeves"].items():
            if not spec["enabled"] or not gate.get(sleeve, {}).get("passed"):
                continue
            held = sum(1 for h in st.risk_book.values() if self._sleeve_of(h.thesis_id) == sleeve)
            tag = f"T-AP{self.session.replace('-', '')}-%"
            added = sum(1 for r in self.store.rows("SELECT body FROM theses WHERE id LIKE ?", (tag,)) if json.loads(r["body"]).get("sleeve") == sleeve)
            held = max(0, held - added)    # Today's entries are counted once, against both limits.
            for score, sym, a in live_candidates(self.cfg, sleeve, self.bars):
                q, ref = self.quotes.get(sym), self._ref(sym, "entry")
                if held + added >= spec["max_positions"] or added >= spec["max_new_per_day"]:
                    break
                if not q or sym in st.risk_book or sym in self._cooldown() or ref in st.seen_client_refs or q.last > self.bars[sym].close[-1] + a:
                    continue            # A move of more than one ATR since the signal is not chased.
                info, stop = self.cfg.members[sym], stop_for(self.cfg, sleeve, q.last, a)
                limit = round(q.last * (1 + self.cfg.risk["orders"]["entry_slippage_buffer_bps"] / 1e4), 2)
                if stop <= 0 or stop >= limit:
                    continue
                qty = int(min(st.nav * spec["risk_pct"] * risk.size_multiplier / (limit - stop), st.nav * spec["max_position_pct"] / limit))
                c = Candidate(sym, info["ecosystem"], info["classification"], "YES", round(score, 3), round(score, 3), {}, [], q.last, round(a, 3), stop, [], f"{sleeve}: stop {stop} or exit rule")
                ctx = self._context(c, st, q); ctx.evidence_exempt = True
                intent = OrderIntent(sym, "BUY", qty, limit, "entry", stop, f"T-{ref}", ref, "etf" if info["classification"] == "etf" else "stock")
                verdict = evaluate_entry(self.cfg, intent, st, risk, ctx)
                mark = (self.session, sym, sleeve, tuple(verdict.failures))
                if mark not in self.logged_verdicts:
                    self.logged_verdicts.add(mark)
                    self.log("risk_verdict", {"client_ref": ref, "type": "sleeve_entry", "sleeve": sleeve, **verdict.to_dict()}, sym)
                if not verdict.approved:
                    continue
                self.store.x("INSERT OR REPLACE INTO theses VALUES(?,?,?,?,?)", (intent.thesis_id, sym, self.now.isoformat(), "rules", json.dumps({"symbol": sym, "sleeve": sleeve, "score": score, "parts": {}, "stop": stop})))
                if self._submit(intent, {"thesis_id": intent.thesis_id, "sleeve": sleeve}) or self.dry_run:
                    st.open_order_symbols.add(sym); st.seen_client_refs.add(ref); st.new_entries_today += 1; st.orders_today += 1; st.open_buy_value += qty * limit
                    st.pending[sym] = HeldPosition(sym, qty, limit, stop, info["ecosystem"], info["classification"], limit, intent.thesis_id, stop); added += 1

    def _cooldown(self, sessions: int = 2) -> set[str]:
        """Symbols closed by a time stop in this or the previous session. A time stop that is bought straight back is not a time stop."""
        recent = (self.store.get("sessions", []) or [self.session])[-sessions:]
        out = set()
        for r in self.store.rows("SELECT symbol, closed_at FROM trades WHERE reason='time'"):
            if datetime.fromisoformat(r["closed_at"]).astimezone(ET).date().isoformat() >= min(recent):
                out.add(r["symbol"])
        return out

    def _event_entries(self, st: PortfolioState, risk: RiskState) -> None:
        """Small fixed-rule trades in new listings. Size and stop come from config, never from an agent."""
        win = self.cfg.strategy["entry_window_et"]
        for sym, e in self.cfg.event_trades.items():
            q = self.quotes.get(sym)
            ref = self._ref(sym, "entry")
            if not q or not (e["first_session"] <= self.session <= e["last_entry_session"]) or sym in st.risk_book or sym in self._cooldown() or ref in st.seen_client_refs:
                continue
            key = f"event_first_quote:{sym}:{self.session}"
            first = self.store.get(key)
            if not first:
                self.store.set(key, self.now.isoformat())
                self.log("event_watch", {"symbol": sym, "first_quote": q.last}, sym)
                continue
            if (self.now - datetime.fromisoformat(first)).total_seconds() < e["wait_minutes_after_first_quote"] * 60:
                continue
            limit = round(q.last * (1 + self.cfg.risk["orders"]["entry_slippage_buffer_bps"] / 1e4), 2)
            stop = round(q.last * (1 - e["stop_pct"]), 2)
            qty = int(st.nav * e["max_position_pct"] * risk.size_multiplier / limit)
            ctx = EntryContext(self.now, q.ts, q.last, 0.0, e["assumed_daily_value_usd"], is_market_open(self.now),
                               in_window(self.now, win["start"], win["end"]) and not entries_blocked_by_calendar(self.cfg, self.now), 0.0, 30, 0, 0, None, True,
                               e["ecosystem"], e["classification"], 0, e["market_cap_usd"], True)
            intent = OrderIntent(sym, "BUY", qty, limit, "entry", stop, f"T-{ref}", ref)
            verdict = evaluate_entry(self.cfg, intent, st, risk, ctx)
            mark = (self.session, sym, tuple(verdict.failures))
            if mark not in self.logged_verdicts:
                self.logged_verdicts.add(mark)
                self.log("risk_verdict", {"client_ref": ref, "type": "event_entry", **verdict.to_dict()}, sym)
            if not verdict.approved:
                continue
            body = {"symbol": sym, "kind": "event_trade", "parts": {}, "stop": stop, "invalidation": f"Close position at {stop} or after {e['max_sessions']} sessions."}
            self.store.x("INSERT OR REPLACE INTO theses VALUES(?,?,?,?,?)", (intent.thesis_id, sym, self.now.isoformat(), "rules", json.dumps(body)))
            if self._submit(intent, {"thesis_id": intent.thesis_id, "kind": "event_trade"}) or self.dry_run:
                st.open_order_symbols.add(sym); st.seen_client_refs.add(ref); st.new_entries_today += 1; st.orders_today += 1; st.open_buy_value += qty * limit
                st.pending[sym] = HeldPosition(sym, qty, limit, stop, e["ecosystem"], e["classification"], limit, intent.thesis_id, stop)

    # ---- shadow books --------------------------------------------------------
    def _books(self, nav: float) -> None:
        ts, s = self.now.isoformat(), self.store
        s.x("INSERT OR REPLACE INTO nav VALUES(?,?,?)", (ts, "alpha_pulse", nav))
        start = self.cfg.risk["account"]["starting_capital"]
        px = {k: q.last for k, q in self.quotes.items()}
        for book, syms in (("benchmark_spy", ["SPY"]), ("equal_weight_universe", [s for s in self.cfg.tradable if self.cfg.members[s]["classification"] != "etf"])):
            if not s.one("SELECT 1 x FROM shadow_cash WHERE book=?", (book,)):
                avail = [x for x in syms if x in px]
                if not avail:
                    continue
                s.x("INSERT INTO shadow_cash VALUES(?,0)", (book,))
                for x in avail:
                    s.x("INSERT OR REPLACE INTO shadow_books VALUES(?,?,?,?)", (book, x, start / len(avail) / px[x], px[x]))
            hold = s.rows("SELECT * FROM shadow_books WHERE book=?", (book,))
            s.x("INSERT OR REPLACE INTO nav VALUES(?,?,?)", (ts, book, sum(h["qty"] * px.get(h["symbol"], h["entry"]) for h in hold)))
        # Rules-only book: same signal, flat 10% sizing, no CIO and no portfolio logic.
        if not s.one("SELECT 1 x FROM shadow_cash WHERE book='rules_only'"):
            s.x("INSERT INTO shadow_cash VALUES('rules_only',?)", (start,))
        cash = s.one("SELECT cash FROM shadow_cash WHERE book='rules_only'")["cash"]
        for h in s.rows("SELECT * FROM shadow_books WHERE book='rules_only'"):
            b, last = self.bars.get(h["symbol"]), px.get(h["symbol"])
            if b and last and last <= h["entry"] - self.cfg.strategy["exits"]["stop_atr"] * atr(b, 14):
                cash += h["qty"] * last
                s.x("DELETE FROM shadow_books WHERE book='rules_only' AND symbol=?", (h["symbol"],))
        hold = s.rows("SELECT * FROM shadow_books WHERE book='rules_only'")
        value = cash + sum(h["qty"] * px.get(h["symbol"], h["entry"]) for h in hold)
        for c in self.store.get("rule_yes", []):
            if len(hold) < 8 and c["symbol"] in px and cash >= value * 0.1 and all(h["symbol"] != c["symbol"] for h in hold):
                qty = value * 0.1 / px[c["symbol"]]
                cash -= value * 0.1
                s.x("INSERT OR REPLACE INTO shadow_books VALUES('rules_only',?,?,?)", (c["symbol"], qty, px[c["symbol"]]))
                hold.append({"symbol": c["symbol"], "qty": qty, "entry": px[c["symbol"]]})
        s.x("UPDATE shadow_cash SET cash=? WHERE book='rules_only'", (cash,))
        s.x("INSERT OR REPLACE INTO nav VALUES(?,?,?)", (ts, "rules_only", value))

    def _new_session(self) -> None:
        sessions = self.store.get("sessions", []) + [self.session]
        self.store.set("sessions", sessions)
        self.store.x("UPDATE positions SET sessions_held=sessions_held+1")
        idx = {d: n for n, d in enumerate(sessions)}
        spy = self.quotes.get("SPY")
        for r in self.store.rows("SELECT * FROM shadow WHERE ret_5 IS NULL"):
            q = self.quotes.get(r["symbol"]); age = len(sessions) - 1 - idx.get(r["session"], len(sessions))
            if q and r["ref_price"] and age in (1, 3, 5):
                x = q.last / r["ref_price"] - 1 - (spy.last / r["bench_ref"] - 1 if spy and r["bench_ref"] else 0)
                self.store.x(f"UPDATE shadow SET ret_{age}=? WHERE id=?", (round(x, 5), r["id"]))

    # ---- main ----------------------------------------------------------------
    def cycle(self) -> dict:
        self.now = self.market.now(); self.session = session_of(self.now)
        new_day = self.store.get("session") != self.session
        self.store.set("session", self.session)
        syms = list(dict.fromkeys(self.cfg.benchmarks + self.cfg.tradable))
        self.quotes = self.market.quotes(syms)
        for sym in self.cfg.event_trades:      # Queried alone: an unlisted symbol must not break the main quote batch.
            try:
                q = self.market.quote(sym)
                if q:
                    self.quotes[sym] = q
            except Exception as exc:
                self.store.set(f"event_quote_error:{sym}", str(exc)[:200])
        self.bars = {s: b for s in syms if (b := self.market.bars(s))}
        if new_day:
            self._new_session()
        errors = []
        try:
            self._sync_orders()
            account, positions = self.broker.account(), self.broker.positions()
            self.broker_errors = 0
        except Exception as exc:
            self.broker_errors += 1
            self.log("broker_error", {"error": type(exc).__name__, "during": "sync", "count": self.broker_errors})
            rs = self._risk(); rs.safe_mode = rs.safe_mode or self.broker_errors >= self.cfg.risk["reconciliation"]["max_broker_errors_before_safe_mode"]
            self.store.set("risk_state_obj", asdict(rs))
            return {"status": "broker_error"}
        live = {p.symbol: p.qty for p in positions}
        self._clean_positions(live)
        st = self._portfolio(account, positions)
        tracked = {r["symbol"] for r in self.store.rows("SELECT symbol FROM positions")}
        issues = [f"{s}: held at broker without a thesis record" for s in live if s not in tracked]
        issues += [f"{r['client_ref']}: unresolved order" for r in self.store.rows("SELECT client_ref FROM orders WHERE status='UNKNOWN'")]
        integrity = self.store.verify()
        if not integrity["ok"]:      # Audit F18: a broken ledger blocks new risk; exits and stops still run.
            issues.append(f"ledger integrity check failed at entry {integrity.get('broken_at')}")
        prior = self._risk()
        risk = update_risk_state(self.cfg, prior, account.nav, new_day)
        stale = [s for s in self.cfg.benchmarks if s not in self.bars or s not in self.quotes or (self.now - self.quotes[s].ts).total_seconds() > self.cfg.risk["data"]["max_quote_age_seconds"]]
        manual = self.store.get("manual_kill")
        risk.safe_mode = bool(issues or stale)
        if issues or stale:
            risk.reasons += [f"safe mode: {x}" for x in issues[:3]] + ([f"stale benchmark quotes: {stale}"] if stale else [])
        if manual is not None and not risk.latched:      # Audit F25: the request itself is the signal, not its text.
            risk.latched, risk.level, risk.size_multiplier = True, "HALT", 0.0
            risk.reasons.append(f"manual kill: {manual or 'no reason given'}")
        if (risk.level, risk.safe_mode) != (prior.level, prior.safe_mode):
            self.log("risk_state", {"from": prior.level, "to": risk.level, "safe_mode": risk.safe_mode, "drawdown": round(risk.drawdown, 5), "daily_pnl": round(risk.daily_pnl_pct, 5), "reasons": risk.reasons})
        if risk.latched and not prior.latched:
            self._kill(st, "; ".join(risk.reasons))
        elif risk.latched and is_market_open(self.now):
            self._cancel_buys("latched retry")
            for sym, h in st.positions.items():
                self._exit(st, sym, h.qty, "kill", "latched halt: position still open")
        self.store.set("risk_state_obj", asdict(risk))
        phase = session_phase(self.now)
        if phase != self.store.get("session_phase"):
            self.store.set("session_phase", phase)
            self.log("session_phase", {"phase": phase})
        holiday = flatten_due(self.cfg, self.now)
        if holiday and is_market_open(self.now):
            for sym, h in st.positions.items():
                self._exit(st, sym, h.qty, "flatten", f"Scheduled flatten: {holiday}")
        if phase in ("PRE", "POST"):      # Thin sessions: record stop breaches, act at the regular open.
            for sym, h in st.positions.items():
                if h.stop and h.last <= h.stop and not self.store.get(f"ext_breach:{self.session}:{sym}"):
                    self.store.set(f"ext_breach:{self.session}:{sym}", True)
                    self.log("extended_hours_stop_breach", {"symbol": sym, "last": h.last, "stop": h.stop, "action": "exit at regular open"}, sym)

        self.eco = ecosystem_scores(self.cfg, self.store, self.bars, self.now)
        cands = []
        spy = self.bars.get("SPY")
        for sym, info in self.cfg.members.items():
            b, q = self.bars.get(sym), self.quotes.get(sym)
            if b and q and spy and len(b.close) > 30:
                cands.append(evaluate_symbol(self.cfg, self.store, sym, b, q.last, self.eco.get(info["ecosystem"], {}), self.now, spy))
        self.store.set("held_scores", {c.symbol: c.score for c in cands if c.symbol in st.positions})
        self.store.set("rule_yes", [{"symbol": c.symbol} for c in cands if c.label == "YES"])
        if self.agent_mode == "agents":
            cands = [self._apply_agents(c) for c in cands]
        cands.sort(key=lambda c: -c.score)
        if is_market_open(self.now):
            self._manage_exits(st, {c.symbol: c for c in cands})
            if risk.entries_allowed:
                self._allocate(cands, st, risk)
                self._sleeve_entries(st, risk)
                self._event_entries(st, risk)
            else:
                for c in cands:
                    if c.label == "YES":
                        self._shadow(c, "risk_state_block", risk.level)
        for c in cands:
            if c.label in ("WAIT", "AWAITING_CIO") and c.parts["catalyst"] > 0:
                self._shadow(c, "wait", "; ".join(c.reasons)[:180])
        self._sync_after()
        account = self.broker.account(); positions = self.broker.positions()
        st = self._portfolio(account, positions)
        self._books(account.nav)
        self._publish(account, st, risk, cands)
        result = {"status": "ok", "nav": round(account.nav, 2), "risk": risk.level, "safe_mode": risk.safe_mode, "positions": len(st.positions),
                  "bars_loaded": f"{len(self.bars)}/{len(syms)}", "yes_candidates": [c.symbol for c in cands if c.label == "YES"][:10]}
        errors = getattr(self.market, "errors", {})
        if errors:
            result["data_errors"] = dict(list(errors.items())[:3])
        if self.dry_run:
            result.update(dry_run=True, would_trade=self.would_trade)
        return result

    def _sync_after(self) -> None:
        try:
            self._sync_orders()
            self._clean_positions({p.symbol: p.qty for p in self.broker.positions()})
        except Exception as exc:
            self.log("broker_error", {"error": type(exc).__name__, "during": "post-cycle sync"})

    def _publish(self, a, st: PortfolioState, r: RiskState, cands: list[Candidate]) -> None:
        s = self.store
        s.set("ecosystems", self.eco); s.set("candidates", [asdict(c) for c in cands[:40]])
        s.set("risk_state", {**asdict(r), "entries_allowed": r.entries_allowed})
        by_eco, by_cluster = {}, {}
        for h in st.positions.values():
            by_eco[h.ecosystem] = by_eco.get(h.ecosystem, 0) + h.value / a.nav
            c = self.cfg.cluster_of(h.ecosystem); by_cluster[c] = by_cluster.get(c, 0) + h.value / a.nav
        traded = [r["symbol"] for r in s.rows("SELECT DISTINCT symbol FROM orders WHERE filled_qty>0")]
        s.set("competition", {"phase": session_phase(self.now), "tickers_traded": len(traded), "min_tickers": self.cfg.risk["competition"]["min_distinct_tickers"],
                              "tickers_held": len(st.positions), "orders_today": st.orders_today, "broker_order_limit": self.cfg.risk["competition"]["broker_max_orders_per_day"]})
        s.set("portfolio", {"as_of": self.now.isoformat(), "account_id": a.account_id, "nav": round(a.nav, 2), "cash": round(a.cash, 2), "cash_pct": round(a.cash / a.nav, 4),
                            "heat_pct": round(sum(h.open_risk for h in st.positions.values()) / a.nav, 5), "by_ecosystem": {k: round(v, 4) for k, v in by_eco.items()},
                            "by_cluster": {k: round(v, 4) for k, v in by_cluster.items()},
                            "positions": [{"symbol": h.symbol, "qty": h.qty, "entry": round(h.entry, 2), "last": h.last, "stop": h.stop, "ecosystem": h.ecosystem, "classification": h.classification,
                                           "weight": round(h.value / a.nav, 4), "r": round(h.r_multiple, 2), "pnl": round((h.last - h.entry) * h.qty, 2), "sessions_held": h.sessions_held} for h in st.positions.values()]})
