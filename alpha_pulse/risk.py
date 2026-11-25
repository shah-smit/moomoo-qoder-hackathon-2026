"""Deterministic risk kernel. No LLM output reaches an order without passing here.

Every check runs on every order so the audit log shows the full picture, not
only the first failure. Risk-reducing exits stay available in every state.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime

from .config import Config
from .models import Candidate, Check, HeldPosition, OrderIntent, PortfolioState, RiskState, Verdict


@dataclass
class EntryContext:
    now: datetime
    quote_ts: datetime | None
    last_price: float
    atr: float
    adv_usd: float
    market_open: bool
    in_entry_window: bool
    avg_correlation: float
    days_to_earnings: int | None
    evidence_sources: int
    tier1_sources: int
    evidence_age_hours: float | None
    has_invalidation: bool
    ecosystem: str | None
    classification: str | None
    suspect_evidence: int = 0
    market_cap: float | None = None
    evidence_exempt: bool = False   # Only the rule-based ETF sleeve.
    extra: dict = field(default_factory=dict)


def update_risk_state(cfg: Config, prior: RiskState, nav: float, new_day: bool) -> RiskState:
    d = cfg.risk["drawdown"]
    peak = max(prior.peak_nav or nav, nav)
    day_start = nav if new_day or not prior.day_start_nav else prior.day_start_nav
    drawdown = max(0.0, 1 - nav / peak)
    daily = nav / day_start - 1
    level, mult, reasons = "NORMAL", 1.0, []
    if drawdown >= d["reduce_at"]:
        level, mult = "REDUCE", d["reduce_multiplier"]
        reasons.append(f"drawdown {drawdown:.2%} >= {d['reduce_at']:.2%}")
    if drawdown >= d["no_new_at"]:
        level, mult = "NO_NEW", 0.0
        reasons.append(f"drawdown {drawdown:.2%} >= {d['no_new_at']:.2%}")
    if daily <= -d["daily_loss_limit"] and level != "HALT":
        level, mult = "NO_NEW", 0.0
        reasons.append(f"daily loss {daily:.2%} breached {d['daily_loss_limit']:.2%}")
    latched = prior.latched
    if drawdown >= d["halt_at"]:
        latched = True
        reasons.append(f"drawdown {drawdown:.2%} >= {d['halt_at']:.2%}")
    if latched:
        level, mult = "HALT", 0.0
    return RiskState(level, mult, drawdown, daily, peak, day_start, reasons, prior.safe_mode, latched)


def stop_price(cfg: Config, price: float, atr: float) -> float:
    return round(price - cfg.strategy["exits"]["stop_atr"] * atr, 2)


def exposure(state: PortfolioState, key: str) -> dict[str, float]:
    out: dict[str, float] = {}
    for p in state.risk_book.values():
        name = getattr(p, key)
        out[name] = out.get(name, 0.0) + p.value
    return out


def size_entry(cfg: Config, cand: Candidate, state: PortfolioState, risk: RiskState, ctx: EntryContext) -> tuple[int, dict]:
    """Quantity is computed here. Agents have no input to it except the score."""
    p, nav = cfg.risk["position"], state.nav
    price = round(cand.price * (1 + cfg.risk["orders"]["entry_slippage_buffer_bps"] / 1e4), 2)   # Audit F13: the limit we will send.
    per_share = max(price - cand.stop, 0.01)
    conviction = min(1.0, max(0.5, (cand.score - 50) / 30))
    class_mult = cfg.risk["classification_size_multiplier"].get(cand.classification, 0.4)
    event_mult = cfg.risk["events"]["unknown_earnings_size_multiplier"] if ctx.days_to_earnings is None else 1.0
    risk_budget = nav * p["max_trade_risk_pct"] * risk.size_multiplier * conviction * class_mult * event_mult
    open_heat = sum(h.open_risk for h in state.risk_book.values())
    risk_budget = min(risk_budget, max(0.0, nav * p["max_portfolio_heat_pct"] - open_heat))
    eco_value = exposure(state, "ecosystem").get(cand.ecosystem, 0.0)
    cash_room = state.cash - state.open_buy_value - nav * p["min_cash_pct"]
    caps = {
        "risk": risk_budget / per_share,
        "position": nav * p["max_position_pct"] / price,
        "ecosystem": (nav * p["max_ecosystem_pct"] - eco_value) / price,
        "cash": cash_room / price,
        "liquidity": ctx.adv_usd * p["max_adv_participation"] / price,
    }
    binding = min(caps, key=caps.get)
    return max(0, math.floor(caps[binding])), {"binding": binding, "caps": {k: round(v, 1) for k, v in caps.items()},
                                                "conviction": round(conviction, 2), "risk_budget": round(risk_budget, 2)}


def evaluate_entry(cfg: Config, i: OrderIntent, s: PortfolioState, r: RiskState, c: EntryContext) -> Verdict:
    L, checks = cfg.risk, []
    p, o, ev, data = L["position"], L["orders"], L["evidence"], L["data"]
    def add(name: str, ok: bool, detail: str, value=None, limit=None):
        checks.append(Check(name, bool(ok), detail, value, limit))

    nav = max(s.nav, 1e-9)
    px = i.limit_price
    notional = i.qty * px
    add("paper_only", L["account"]["paper_only"] is True, "Paper mode is mandatory")
    add("entries_enabled", r.entries_allowed, f"Risk level {r.level}" + (", safe mode" if r.safe_mode else ""), r.level)
    add("side_long_only", i.side == "BUY", "Entries must be long", i.side)
    add("instrument", i.instrument in o["allowed_instruments"], "Ordinary shares only", i.instrument)
    add("in_universe", i.symbol in cfg.members, "Symbol must be in the universe", i.symbol)
    add("positive_qty", i.qty > 0, "Sized quantity must be positive", i.qty)
    add("market_open", c.market_open, "Market must be open")
    add("entry_window", c.in_entry_window, "Inside the entry window")
    age = (c.now - c.quote_ts).total_seconds() if c.quote_ts else math.inf
    add("fresh_quote", age <= data["max_quote_age_seconds"], "Quote freshness", round(age, 1) if age != math.inf else None, data["max_quote_age_seconds"])
    add("no_duplicate_ref", i.client_ref not in s.seen_client_refs, "Idempotency key unused", i.client_ref)
    add("no_open_order", i.symbol not in s.open_order_symbols, "No working order in this symbol")
    add("not_already_held", i.symbol not in s.positions, "No pyramiding during the competition")
    dev = abs(px / c.last_price - 1) * 1e4 if c.last_price > 0 else math.inf
    add("limit_near_market", dev <= o["max_limit_deviation_bps"], "Limit vs last, bps", round(dev, 1), o["max_limit_deviation_bps"])
    add("min_price", c.last_price >= p["min_price"], "Minimum price", c.last_price, p["min_price"])
    add("min_liquidity", c.adv_usd >= p["min_adv_usd"], "20-day dollar volume", round(c.adv_usd), p["min_adv_usd"])
    add("adv_participation", notional <= c.adv_usd * p["max_adv_participation"] + 1e-6, "Order vs ADV", round(notional / max(c.adv_usd, 1), 5), p["max_adv_participation"])
    add("max_positions", len(s.risk_book) < p["max_positions"], "Open and pending positions", len(s.risk_book), p["max_positions"])
    add("daily_entry_cap", s.new_entries_today < o["max_new_entries_per_day"], "New entries today", s.new_entries_today, o["max_new_entries_per_day"])
    add("daily_order_cap", s.orders_today < o["max_orders_per_day"], "Orders today", s.orders_today, o["max_orders_per_day"])
    add("position_cap", notional / nav <= p["max_position_pct"] + 1e-9, "Position / NAV", round(notional / nav, 4), p["max_position_pct"])
    has_stop = i.stop is not None and 0 < i.stop < px
    add("has_stop", has_stop, "Stop below entry", i.stop)
    trade_risk = (px - i.stop) * i.qty / nav if has_stop else math.inf
    add("trade_risk", trade_risk <= p["max_trade_risk_pct"] + 1e-9, "Trade risk / NAV", round(trade_risk, 5) if has_stop else None, p["max_trade_risk_pct"])
    heat = sum(h.open_risk for h in s.risk_book.values()) / nav + (trade_risk if has_stop else 0)
    add("portfolio_heat", heat <= p["max_portfolio_heat_pct"] + 1e-9, "Open risk / NAV", round(heat, 5) if has_stop else None, p["max_portfolio_heat_pct"])
    cash_after = (s.cash - s.open_buy_value - notional) / nav
    add("cash_reserve", cash_after >= p["min_cash_pct"] - 1e-9, "Cash after order", round(cash_after, 4), p["min_cash_pct"])
    eco_pct = (exposure(s, "ecosystem").get(c.ecosystem or "", 0) + notional) / nav
    add("ecosystem_cap", eco_pct <= p["max_ecosystem_pct"] + 1e-9, f"Exposure to {c.ecosystem}", round(eco_pct, 4), p["max_ecosystem_pct"])
    cluster = cfg.cluster_of(c.ecosystem or "")
    cluster_value = sum(h.value for h in s.risk_book.values() if cfg.cluster_of(h.ecosystem) == cluster)
    cluster_pct = (cluster_value + notional) / nav
    add("cluster_cap", cluster_pct <= p["max_cluster_pct"] + 1e-9, f"Shared-driver exposure: {cluster}", round(cluster_pct, 4), p["max_cluster_pct"])
    add("correlation", c.avg_correlation <= p["max_avg_correlation"], "Average correlation to book", round(c.avg_correlation, 3), p["max_avg_correlation"])
    blackout = L["events"]["earnings_blackout_days"]
    add("earnings_blackout", c.days_to_earnings is None or c.days_to_earnings < 0 or c.days_to_earnings > blackout, "Days to earnings", c.days_to_earnings, blackout)
    comp = L["competition"]
    add("rule_min_price", c.last_price >= comp["min_share_price"], "Competition minimum share price", c.last_price, comp["min_share_price"])
    cap_ok = c.classification == "etf" or (c.market_cap >= comp["min_market_cap_usd"] if c.market_cap is not None else c.classification != "speculative")
    add("rule_market_cap", cap_ok, "Competition minimum market cap. Unknown cap blocks speculative names", c.market_cap, comp["min_market_cap_usd"])
    add("rule_single_asset_cap", notional / nav <= comp["max_single_asset_pct"], "Competition single-asset cap", round(notional / nav, 4), comp["max_single_asset_pct"])
    add("independent_evidence", c.evidence_exempt or c.evidence_sources >= ev["min_independent_sources"], "Independent sources", c.evidence_sources, ev["min_independent_sources"])
    add("primary_evidence", c.evidence_exempt or c.tier1_sources >= ev["min_tier1_sources"], "Tier-1 sources", c.tier1_sources, ev["min_tier1_sources"])
    add("evidence_fresh", c.evidence_exempt or (c.evidence_age_hours is not None and c.evidence_age_hours <= ev["max_evidence_age_hours"]), "Newest evidence age, hours", c.evidence_age_hours, ev["max_evidence_age_hours"])
    add("no_suspect_evidence", c.suspect_evidence == 0, "Thesis cites no injection-flagged evidence", c.suspect_evidence, 0)
    add("has_invalidation", c.has_invalidation, "Thesis states what would prove it wrong")
    return Verdict(all(k.passed for k in checks), checks)


def evaluate_exit(cfg: Config, i: OrderIntent, s: PortfolioState) -> Verdict:
    held = s.positions.get(i.symbol)
    checks = [
        Check("paper_only", cfg.risk["account"]["paper_only"] is True, "Paper mode is mandatory"),
        Check("side_sell", i.side == "SELL", "Exit must sell", i.side),
        Check("position_exists", held is not None, "Position must exist", i.symbol),
        Check("no_oversell", held is not None and 0 < i.qty <= held.qty, "Cannot sell more than held", i.qty, held.qty if held else 0),
        Check("no_duplicate_ref", i.client_ref not in s.seen_client_refs, "Idempotency key unused", i.client_ref),
    ]
    return Verdict(all(c.passed for c in checks), checks)


def reconcile(cfg: Config, ledger_positions: dict[str, int], broker_positions: dict[str, int], expected_nav: float | None, broker_nav: float) -> list[str]:
    issues = []
    for sym in sorted(set(ledger_positions) | set(broker_positions)):
        if ledger_positions.get(sym, 0) != broker_positions.get(sym, 0):
            issues.append(f"{sym}: ledger {ledger_positions.get(sym, 0)} vs broker {broker_positions.get(sym, 0)}")
    limit = cfg.risk["reconciliation"]["max_nav_mismatch_pct"]
    if expected_nav and abs(broker_nav / expected_nav - 1) > limit:
        issues.append(f"NAV {broker_nav:.2f} vs expected {expected_nav:.2f}")
    return issues
