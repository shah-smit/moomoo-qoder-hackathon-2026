"""Moomoo valuation and unusual-activity summaries for committee packets.

Agent context only: nothing here feeds the score, sizing or risk checks. Outputs are compact so a
packet stays small, and every value keeps its caveat so agents do not over-read a distorted P/E."""
from __future__ import annotations

import re
import time
from datetime import datetime, timedelta, timezone

ET = timezone(timedelta(hours=-5))


def _find(obj, key):
    """Return the first dict that contains key, searching the response envelope."""
    if isinstance(obj, dict):
        if key in obj:
            return obj
        for v in obj.values():
            if (hit := _find(v, key)) is not None:
                return hit
    return None


def summarize_valuation(resp) -> dict | None:
    root = _find(resp, "trend")
    if not root:
        return None
    trend, plate, market = root.get("trend") or {}, root.get("plate_distribution") or {}, root.get("market_distribution") or {}
    def r(x):
        return round(float(x), 1) if isinstance(x, (int, float)) else None
    return {
        "metric": "P/E (trailing)" if root.get("valuation_type", 1) == 1 else f"valuation_type {root.get('valuation_type')}",
        "current": r(trend.get("current_value")), "forward": r(trend.get("forward_value")),
        "own_history_avg": r(trend.get("average_value")), "own_history_percentile": r(trend.get("valuation_percentile")),
        "sector": plate.get("plate_name"), "sector_avg": r(plate.get("plate_average_value")),
        "sector_rank": f"{plate.get('plate_ranking')} of {plate.get('plate_stock_item_count')}" if plate.get("plate_ranking") else None,
        "market_rank": f"{market.get('ranking')} of {market.get('total')}" if market.get("ranking") else None,
        "note": "Ranks ascend by P/E and loss-makers (negative P/E) rank first. Trailing GAAP P/E distorts for thin-profit firms; weigh forward P/E and the stock's own history.",
    }


def summarize_unusual(resp, keep: int = 2) -> list[dict]:
    root = _find(resp, "content")
    text = (root or {}).get("content") or ""
    out = []
    for ts, body in re.findall(r"\[timestamp:\s*(\d+)\]\s*([^\[]+)", text):
        out.append({"date": datetime.fromtimestamp(int(ts), ET).date().isoformat(), "text": body.strip()[:200]})
    out.sort(key=lambda x: x["date"], reverse=True)
    return out[:keep]


def refresh(store, gw, max_names: int = 6, pause: float = 0.6, now: datetime | None = None) -> dict:
    """Fetch context for the stocks nearest a committee decision. Valuation once a day, unusual notes once an hour."""
    if gw is None or not hasattr(gw, "valuation"):
        return {"skipped": "no Moomoo CLI"}
    now = now or datetime.now(timezone.utc)
    cands = [c for c in store.get("candidates", []) or [] if c.get("classification") != "etf" and c.get("label") in ("AWAITING_CIO", "WAIT", "YES")]
    names = [c["symbol"] for c in sorted(cands, key=lambda c: -c.get("score", 0))[:max_names]]
    ctx, done, errors = store.get("research_context", {}) or {}, 0, {}
    today = now.astimezone(ET).date().isoformat()
    for sym in names:
        entry = ctx.get(sym, {})
        try:
            if entry.get("valuation_day") != today:
                time.sleep(pause)
                entry["valuation"] = summarize_valuation(gw.valuation(f"US.{sym}")); entry["valuation_day"] = today; done += 1
            last = entry.get("unusual_at")
            if not last or now - datetime.fromisoformat(last) >= timedelta(hours=1):
                notes = {}
                for kind in ("capital-flows", "technical-signals"):
                    time.sleep(pause)
                    notes[kind] = summarize_unusual(gw.unusual(f"US.{sym}", kind))
                entry["unusual"] = notes; entry["unusual_at"] = now.isoformat(); done += 1
        except Exception as exc:          # Research context is optional; a failure never touches trading.
            errors[sym] = f"{type(exc).__name__}: {str(exc)[:120]}"
        ctx[sym] = entry
    store.set("research_context", ctx)
    return {"names": names, "fetched": done, "errors": errors}
