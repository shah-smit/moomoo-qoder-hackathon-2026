"""Read-only Slack notifier: posts trading events and a twice-daily brief from the ledger.

It never writes to trading state and has no way to place, cancel or kill anything. A Slack outage
or a bad token only stops the messages; the engine does not know this process exists."""
from __future__ import annotations

import json
import os
import time
from datetime import datetime, timedelta, timezone

import httpx

from .ledger import Store

ET = timezone(timedelta(hours=-5))
SGT = timezone(timedelta(hours=8))
WATCH = ("fill", "trade_closed", "cio_decision", "risk_verdict", "kill_switch", "risk_state", "order_missing")


def _p(row) -> dict:
    try:
        return json.loads(row["payload"])
    except Exception:
        return {}


def format_event(store: Store, row: dict, seen: set) -> str | None:
    """One Slack line per meaningful event. Returns None for routine noise."""
    k, p, sym = row["kind"], _p(row), row.get("ref") or ""
    tag = f"`{row['hash'][:8]}`"
    if k == "fill":
        return f":white_check_mark: *{p.get('side')} {p.get('qty')} {sym}* at {p.get('price')} ({p.get('purpose')}) {tag}"
    if k == "trade_closed":
        pnl = p.get("pnl", 0) or 0
        return f"{':large_green_circle:' if pnl > 0 else ':red_circle:'} *Closed {p.get('symbol', sym)}*: {pnl:+,.2f} USD ({p.get('r', 0):+.2f}R), exit reason: {p.get('reason')} {tag}"
    if k == "cio_decision":
        text = (p.get("rationale") or "")[:400]
        return f":bust_in_silhouette: *CIO {p.get('label')} on {sym}* (adjustment {p.get('applied_adjustment')}): {text} {tag}"
    if k == "risk_verdict" and not p.get("approved"):
        # Only vetoes that overrule an agent YES are news; rule-based vetoes happen every cycle.
        yes = store.one("SELECT 1 FROM cio_decisions WHERE symbol=? AND label='YES' AND session=?", (sym, store.get("session")))
        key = (sym, tuple(p.get("failures", [])), store.get("session"))
        if not yes or key in seen:
            return None
        seen.add(key)
        return f":no_entry: *Risk kernel vetoed {sym}* after a CIO YES. Failed checks: {', '.join(p.get('failures', []))} {tag}"
    if k == "kill_switch":
        return f":rotating_light: *KILL SWITCH*: {p.get('reason')}. Working orders cancelled, positions flattened, entries latched off. {tag}"
    if k == "risk_state":
        return f":warning: Risk state {p.get('from')} → *{p.get('to')}* (drawdown {100 * (p.get('drawdown') or 0):.2f}%). {'; '.join(p.get('reasons', []))[:200]} {tag}"
    if k == "order_missing":
        return f":grey_question: Order {p.get('client_ref')} is missing at the broker. New entries are blocked until it is reconciled; check the Moomoo app. {tag}"
    return None


def brief(store: Store, now: datetime | None = None) -> str:
    now = now or datetime.now(timezone.utc)
    def change(book):
        rows = store.rows("SELECT nav FROM nav WHERE book=? ORDER BY ts", (book,))
        return (rows[-1]["nav"], rows[-1]["nav"] / rows[0]["nav"] - 1) if len(rows) > 1 else (None, None)
    nav, ours = change("alpha_pulse")
    _, spy = change("benchmark_spy")
    book = store.get("portfolio", {}) or {}
    risk = store.get("risk_state_obj", {}) or {}
    session = store.get("session") or ""
    lines = [f"*Alpha Pulse brief*, {now.astimezone(SGT):%a %d %b %H:%M} SGT"]
    if nav:
        lines.append(f"NAV {nav:,.0f} USD ({100 * ours:+.2f}%) vs SPY {100 * spy:+.2f}%" if spy is not None else f"NAV {nav:,.0f} USD ({100 * ours:+.2f}%)")
    lines.append(f"Risk {risk.get('level', '?')}, cash {100 * (book.get('cash_pct') or 0):.0f}%, open risk {100 * (book.get('heat_pct') or 0):.2f}%")
    pos = book.get("positions", [])
    lines.append("Positions: " + (", ".join(f"{p['symbol']} {100 * p['weight']:.1f}%" for p in pos) if pos else "none (all cash)"))
    for d in store.rows("SELECT symbol,label,rationale FROM cio_decisions WHERE session=?", (session,)):
        lines.append(f"• CIO {d['label']} {d['symbol']}: {(d['rationale'] or '')[:160]}")
    trades = store.rows("SELECT symbol,pnl,reason FROM trades WHERE closed_at LIKE ?", (now.astimezone(timezone.utc).date().isoformat() + "%",))
    if trades:
        lines.append("Closed today: " + ", ".join(f"{t['symbol']} {t['pnl']:+.0f} ({t['reason']})" for t in trades))
    spent = store.one("SELECT COALESCE(SUM(credits),0) c FROM credits WHERE ts LIKE ?", (now.astimezone(timezone.utc).date().isoformat() + "%",))["c"]
    v = store.verify()
    lines.append(f"Qoder credits today {spent:.2f} · ledger {'verified' if v['ok'] else 'BROKEN'} ({v['entries']} entries, head `{v.get('head', '')[:12]}`)")
    return "\n".join(lines)


class Slack:
    def __init__(self, token: str, channel: str, client: httpx.Client | None = None):
        self.token, self.channel, self.http = token, channel, client or httpx.Client(timeout=15)

    def post(self, text: str) -> bool:
        r = self.http.post("https://slack.com/api/chat.postMessage", headers={"Authorization": f"Bearer {self.token}"},
                           json={"channel": self.channel, "text": text, "unfurl_links": False})
        body = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
        if not body.get("ok"):
            print(json.dumps({"slack_error": body.get("error", r.status_code)}), flush=True)
        return bool(body.get("ok"))


def due_briefs(now: datetime, times_sgt: list[str], sent: set) -> list[str]:
    out = []
    local = now.astimezone(SGT)
    for t in times_sgt:
        h, m = map(int, t.split(":"))
        slot = local.replace(hour=h, minute=m, second=0, microsecond=0)
        key = slot.isoformat()
        if slot <= local < slot + timedelta(minutes=10) and key not in sent:
            sent.add(key); out.append(key)
    return out


def run(store: Store, slack: Slack, times_sgt: list[str], every: int = 30, clock=None, sleep=time.sleep, loops: int | None = None) -> None:
    clock = clock or (lambda: datetime.now(timezone.utc))
    last = store.get("notify_seq")
    if last is None:      # Start from now; never replay history into the channel.
        last = (store.one("SELECT MAX(seq) s FROM ledger") or {}).get("s") or 0
        store.set("notify_seq", last)
    seen, sent, n = set(), set(), 0
    slack.post(":satellite: Alpha Pulse notifier online. Read-only: it reports, it cannot trade.")
    while loops is None or n < loops:
        n += 1
        try:
            marks = ",".join("?" * len(WATCH))
            newest = (store.one("SELECT MAX(seq) s FROM ledger") or {}).get("s") or last
            for row in store.rows(f"SELECT * FROM ledger WHERE seq>? AND seq<=? AND kind IN ({marks}) ORDER BY seq", (last, newest, *WATCH)):
                if (text := format_event(store, row, seen)):
                    slack.post(text)
            last = newest
            store.set("notify_seq", last)
            for _ in due_briefs(clock(), times_sgt, sent):
                slack.post(brief(store, clock()))
        except Exception as exc:      # A Slack or database hiccup must not kill the notifier.
            print(json.dumps({"notifier_error": f"{type(exc).__name__}: {str(exc)[:200]}"}), flush=True)
        sleep(every)


def main() -> int:
    token, channel = os.getenv("SLACK_BOT_TOKEN", ""), os.getenv("SLACK_CHANNEL", "")
    if not token.startswith("xoxb-") or not channel:
        print("Set SLACK_BOT_TOKEN (xoxb-...) and SLACK_CHANNEL (channel ID, e.g. C0123...) in .env"); return 2
    times = [t.strip() for t in os.getenv("AP_BRIEF_TIMES_SGT", "21:45,05:30").split(",") if t.strip()]
    run(Store(os.getenv("AP_DB", "/data/alpha_pulse.db")), Slack(token, channel), times)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
