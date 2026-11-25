"""Two-page CIO brief, generated only from recorded state."""
from __future__ import annotations

from pathlib import Path

from .analytics import performance
from .ledger import Store


def pct(x, digits=2) -> str:
    return "n/a" if x is None else f"{x * 100:+.{digits}f}%"


def cio_brief(store: Store) -> str:
    p, r = store.get("portfolio", {}), store.get("risk_state", {})
    eco = sorted(store.get("ecosystems", {}).values(), key=lambda e: -e["score"])
    cands = store.get("candidates", [])
    perf = performance(store)
    books = perf["books"]
    me = books.get("alpha_pulse", {})
    session = store.get("session", "")
    mode = store.get("data_mode", "unknown")
    lead = eco[0]["label"] if eco else "No ecosystem"
    yes = [c for c in cands if c["label"] == "YES"]
    held = {x["symbol"] for x in p.get("positions", [])}
    fresh = [c for c in yes if c["symbol"] not in held]
    headline = f"{lead} leads, and the book {'has room to act' if r.get('entries_allowed') else 'is on defence'}"
    out = [f"# ALPHA PULSE CIO BRIEFING: {session}", "", f"*Data mode: **{mode}**. Paper trading only. Not investment advice.*", "",
           f"## {headline}", "",
           f"NAV stands at **${p.get('nav', 0):,.0f}**, {pct(me.get('total_return'))} since the first recorded session, with maximum drawdown of {pct(me.get('max_drawdown'))}. "
           f"Cash is {pct(p.get('cash_pct'), 1)} of NAV and open risk is {pct(p.get('heat_pct'))}. Risk state: **{r.get('level', 'n/a')}**.", "",
           "### Ecosystem radar", "", "| Ecosystem | Score | 20-day vs SPY | 5-day vs SPY | Breadth |", "|---|---:|---:|---:|---:|"]
    out += [f"| {e['label']} | {e['score']:.0f} | {pct(e['rs_long'], 1)} | {pct(e['rs_short'], 1)} | {e['breadth'] * 100:.0f}% |" for e in eco[:6]]
    out += ["", "### Portfolio", "", "| Symbol | Ecosystem | Weight | R | Stop | Sessions |", "|---|---|---:|---:|---:|---:|"]
    out += [f"| {x['symbol']} | {x['ecosystem']} | {x['weight'] * 100:.1f}% | {x['r']:+.2f} | {x['stop']:.2f} | {x['sessions_held']} |" for x in p.get("positions", [])] or ["| None | | | | | |"]
    out += ["", "## Capital allocation", "", "### New opportunities", ""]
    out += [f"- **{c['symbol']}** ({c['ecosystem']}), score {c['score']}. Invalidation: {c['invalidation']}" for c in fresh[:5]] or ["- Nothing cleared the bar. Holding cash is the decision."]
    out += ["", "### Waiting list", ""]
    out += [f"- **{c['symbol']}**, score {c['score']}: {'; '.join(c['reasons'][:2])}" for c in cands if c["label"] in ("WAIT", "AWAITING_CIO")][:5] or ["- Empty."]
    out += ["", "### Versus the alternatives", "", "| Book | Return | Max drawdown | Sharpe (annualised, small sample) |", "|---|---:|---:|---:|"]
    out += [f"| {k} | {pct(v['total_return'])} | {pct(v['max_drawdown'])} | {v['sharpe'] if v['sharpe'] is not None else 'n/a'} |" for k, v in books.items()]
    worst = store.rows("SELECT * FROM trades WHERE pnl<0 ORDER BY pnl LIMIT 3")
    out += ["", "### What went wrong", ""]
    out += [f"- **{t['symbol']}** lost ${-t['pnl']:,.0f} ({t['r']:+.2f}R) on a {t['reason']} exit. Classified as **{t['error_class']}**." for t in worst] or ["- No losing trades closed yet."]
    out += ["", f"> {perf['sample_warning']}", ""]
    return "\n".join(out)


def write_brief(store: Store, directory: str | Path) -> Path:
    d = Path(directory); d.mkdir(parents=True, exist_ok=True)
    path = d / f"cio_brief_{store.get('session', 'latest')}.md"
    path.write_text(cio_brief(store), encoding="utf-8")
    return path
