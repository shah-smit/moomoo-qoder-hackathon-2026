from __future__ import annotations

import csv
import hashlib
import json
import math
from pathlib import Path

import numpy as np

from .ledger import Store


def daily_series(store: Store, book: str) -> list[tuple[str, float]]:
    days: dict[str, float] = {}
    for r in store.rows("SELECT ts,nav FROM nav WHERE book=? ORDER BY ts", (book,)):
        days[r["ts"][:10]] = r["nav"]
    return sorted(days.items())


def stats(navs: list[float]) -> dict:
    if len(navs) < 2:
        return {"days": max(0, len(navs) - 1), "total_return": 0.0, "max_drawdown": 0.0, "sharpe": None, "sortino": None, "volatility": None}
    a = np.array(navs, float)
    r = a[1:] / a[:-1] - 1
    dd = float((1 - a / np.maximum.accumulate(a)).max())
    sd = float(r.std(ddof=1)) if len(r) > 1 else 0.0
    down = r[r < 0]
    dsd = float(np.sqrt((down ** 2).sum() / len(r))) if len(down) else 0.0
    return {"days": len(r), "total_return": round(float(a[-1] / a[0] - 1), 5), "max_drawdown": round(dd, 5),
            "sharpe": round(float(r.mean() / sd * math.sqrt(252)), 2) if sd > 0 else None,
            "sortino": round(float(r.mean() / dsd * math.sqrt(252)), 2) if dsd > 0 else None,
            "volatility": round(sd * math.sqrt(252), 4) if sd else None}


def performance(store: Store) -> dict:
    books = {}
    for b in store.rows("SELECT DISTINCT book FROM nav"):
        name = b["book"]
        books[name] = stats([n for _, n in daily_series(store, name)])
        every = np.array([r["nav"] for r in store.rows("SELECT nav FROM nav WHERE book=? ORDER BY ts", (name,))], float)
        if len(every):   # Daily closes hide intraday troughs, so drawdown uses every recorded point.
            books[name]["max_drawdown"] = round(float((1 - every / np.maximum.accumulate(every)).max()), 5)
    t = store.rows("SELECT * FROM trades ORDER BY id")
    wins = [x for x in t if x["pnl"] > 0]
    losses = [x for x in t if x["pnl"] <= 0]
    gross_loss = -sum(x["pnl"] for x in losses)
    by_eco: dict[str, float] = {}
    by_sleeve: dict[str, dict] = {}
    bodies = {r["id"]: r["body"] for r in store.rows("SELECT id,body FROM theses")}
    for x in t:
        body = json.loads(bodies.get(x["thesis_id"]) or "{}")
        name = body.get("sleeve") or ("event_trade" if body.get("kind") == "event_trade" else "core")
        slot = by_sleeve.setdefault(name, {"n": 0, "pnl": 0.0}); slot["n"] += 1; slot["pnl"] = round(slot["pnl"] + x["pnl"], 2)
    by_reason: dict[str, dict] = {}
    for x in t:
        by_eco[x["ecosystem"]] = round(by_eco.get(x["ecosystem"], 0) + x["pnl"], 2)
        slot = by_reason.setdefault(x["reason"], {"n": 0, "pnl": 0.0})
        slot["n"] += 1; slot["pnl"] = round(slot["pnl"] + x["pnl"], 2)
    trade_stats = {"closed": len(t), "win_rate": round(len(wins) / len(t), 3) if t else None, "avg_r": round(float(np.mean([x["r"] for x in t])), 2) if t else None,
                   "profit_factor": round(sum(x["pnl"] for x in wins) / gross_loss, 2) if gross_loss > 0 else None, "net_pnl": round(sum(x["pnl"] for x in t), 2),
                   "by_ecosystem": by_eco, "by_exit": by_reason, "by_sleeve": by_sleeve}
    sh = store.rows("SELECT kind, COUNT(*) n, AVG(ret_1) r1, AVG(ret_3) r3, AVG(ret_5) r5 FROM shadow GROUP BY kind")
    shadow = [{"kind": s["kind"], "n": s["n"], **{k: round(s[k], 4) if s[k] is not None else None for k in ("r1", "r3", "r5")}} for s in sh]
    days = books.get("alpha_pulse", {}).get("days", 0)
    return {"books": books, "trades": trade_stats, "shadow": shadow,
            "sample_warning": f"{days} sessions and {len(t)} closed trades cannot establish an edge. Treat these numbers as a process check."}


def classify_trade(t: dict, entry_parts: dict, spy_ret: float | None) -> str:
    if t["pnl"] > 0:
        return "none"
    if spy_ret is not None and spy_ret <= -0.015:
        return "market_shock"
    if entry_parts.get("atr_move", 0) >= 1.5:
        return "valuation"
    if t["reason"] == "time":
        return "timing"
    if t["reason"] == "thesis":
        return "research"
    if entry_parts.get("confirmation", 100) < 55:
        return "signal"
    return "timing" if t["r"] > -0.8 else "risk_management" if t["r"] < -1.5 else "signal"


def export_bundle(store: Store, out: str | Path) -> dict:
    out = Path(out); out.mkdir(parents=True, exist_ok=True)
    def table(name, sql):
        rows = store.rows(sql)
        with (out / name).open("w", newline="", encoding="utf-8") as f:
            if rows:
                w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    table("trades.csv", "SELECT * FROM trades ORDER BY id")
    table("orders_and_fills.csv", "SELECT * FROM orders ORDER BY created_at")
    table("nav.csv", "SELECT * FROM nav ORDER BY ts, book")
    table("rejected_trade_outcomes.csv", "SELECT * FROM shadow ORDER BY id")
    table("evidence.csv", "SELECT id,source,tier,title,url,tickers,published_at,captured_at,polarity,materiality,suspect FROM evidence ORDER BY captured_at")
    with (out / "decision_ledger.jsonl").open("w", encoding="utf-8") as f:
        for r in store.rows("SELECT * FROM ledger ORDER BY seq"):
            f.write(json.dumps(r, sort_keys=True) + "\n")
    (out / "performance.json").write_text(json.dumps(performance(store), indent=2), encoding="utf-8")
    manifest = {"data_mode": store.get("data_mode", "unknown"), "config_hash": store.get("config_hash"), "ledger": store.verify(),
                "files": {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(out.iterdir()) if p.name != "manifest.json"}}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest
