"""Rule-based trading sleeves, shared by the backtest and the live engine.

Parameters are fixed in config. The backtest does not search for best values,
because six remaining sessions cannot justify tuning to recent history.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .analytics import stats
from .config import Config
from .models import Bars


@dataclass
class Series:
    dates: list[str]
    o: np.ndarray
    h: np.ndarray
    l: np.ndarray
    c: np.ndarray

    @classmethod
    def of(cls, b: Bars) -> "Series":
        return cls(b.dates, *[np.array(x, float) for x in (b.open, b.high, b.low, b.close)])


def sma(c: np.ndarray, i: int, n: int) -> float:
    return float(c[i - n + 1:i + 1].mean())


def atr_at(s: Series, i: int, n: int = 14) -> float:
    h, l, prev = s.h[i - n + 1:i + 1], s.l[i - n + 1:i + 1], s.c[i - n:i]
    return float(np.maximum(h - l, np.maximum(abs(h - prev), abs(l - prev))).mean())


def rsi_at(c: np.ndarray, i: int, n: int) -> float:
    d = np.diff(c[i - n:i + 1])
    gain, loss = d[d > 0].sum(), -d[d < 0].sum()
    return 100.0 if loss == 0 else float(100 - 100 / (1 + gain / loss))


def entry_score(sleeve: str, s: Series, i: int, spy: Series, j: int) -> float | None:
    if i < 60 or j < 60:
        return None
    c, close = s.c, s.c[i]
    if sleeve == "momentum":
        strength = close / c[i - 20] - spy.c[j] / spy.c[j - 20]
        if close > sma(c, i, 20) > sma(c, i, 50) and strength > 0 and 50 <= rsi_at(c, i, 14) <= 75 and spy.c[j] > sma(spy.c, j, 50):
            return float(strength)
    if sleeve == "mean_reversion":
        quick = rsi_at(c, i, 3)
        if close > sma(c, i, 50) and close < sma(c, i, 5) and quick < 15 and spy.c[j] > 0.97 * sma(spy.c, j, 50):
            return float(100 - quick)
    return None


def stop_for(cfg: Config, sleeve: str, price: float, atr: float) -> float:
    return round(price - cfg.strategy["sleeves"][sleeve]["stop_atr"] * atr, 2)


def should_exit(cfg: Config, sleeve: str, s: Series, i: int, price: float, held: int) -> str | None:
    spec = cfg.strategy["sleeves"][sleeve]
    if held >= spec["max_sessions"]:
        return "time"
    if sleeve == "momentum" and price < sma(s.c, i, 20):
        return "thesis"
    if sleeve == "mean_reversion" and price > sma(s.c, i, 5):
        return "target"
    return None


def live_candidates(cfg: Config, sleeve: str, bars: dict[str, Bars]) -> list[tuple[float, str, float]]:
    spy = Series.of(bars["SPY"])
    out = []
    for sym in cfg.tradable:
        if sym in bars and len(bars[sym].close) > 61:
            s = Series.of(bars[sym])
            score = entry_score(sleeve, s, len(s.c) - 1, spy, len(spy.c) - 1)
            if score is not None:
                out.append((score, sym, atr_at(s, len(s.c) - 1)))
    return sorted(out, reverse=True)


def simulate(cfg: Config, sleeve: str, data: dict[str, Series], cost_bps: float = 10) -> dict:
    spec, spy, cost = cfg.strategy["sleeves"][sleeve], data["SPY"], cost_bps / 1e4
    index = {sym: {d: i for i, d in enumerate(s.dates)} for sym, s in data.items()}
    cash, pos, pending_in, pending_out, navs, trades = 100000.0, {}, [], set(), [], []
    def close_out(sym, px, day, why):
        nonlocal cash
        p = pos.pop(sym); fill = px * (1 - cost); cash += p["qty"] * fill
        trades.append({"symbol": sym, "date": day, "pnl": p["qty"] * (fill - p["entry"]), "r": (fill - p["entry"]) / p["risk"], "why": why})
    for j in range(60, len(spy.dates)):
        day = spy.dates[j]
        for sym in list(pending_out):
            i = index[sym].get(day)
            if sym in pos and i is not None:
                close_out(sym, data[sym].o[i], day, "signal")
        pending_out = set()
        nav_open = cash + sum(p["qty"] * data[y].o[index[y][day]] for y, p in pos.items() if day in index[y])
        for _, sym, atr in pending_in:
            i = index[sym].get(day)
            if i is None or sym in pos or len(pos) >= spec["max_positions"]:
                continue
            px = data[sym].o[i] * (1 + cost); stop = stop_for(cfg, sleeve, px, atr)
            if stop <= 0 or stop >= px:
                continue
            qty = min(nav_open * spec["risk_pct"] / (px - stop), nav_open * spec["max_position_pct"] / px, max(cash - 0.1 * nav_open, 0) / px)
            if qty > 0:
                cash -= qty * px
                pos[sym] = {"qty": qty, "entry": px, "stop": stop, "risk": px - stop, "bars": 0}
        pending_in = []
        for sym, p in list(pos.items()):
            i = index[sym].get(day)
            if i is None:
                continue
            s = data[sym]
            if s.l[i] <= p["stop"]:
                close_out(sym, min(s.o[i], p["stop"]), day, "stop")
                continue
            p["bars"] += 1
            if should_exit(cfg, sleeve, s, i, s.c[i], p["bars"]):
                pending_out.add(sym)
        navs.append((day, cash + sum(p["qty"] * data[y].c[index[y][day]] for y, p in pos.items() if day in index[y])))
        ranked = []
        for sym, s in data.items():
            i = index[sym].get(day)
            if sym != "SPY" and sym not in pos and i is not None:
                score = entry_score(sleeve, s, i, spy, j)
                if score is not None:
                    ranked.append((score, sym, atr_at(s, i)))
        pending_in = sorted(ranked, reverse=True)[:spec["max_new_per_day"]]
    return {"navs": navs, "trades": trades}


def _summary(navs: list, trades: list) -> dict:
    out = stats([n for _, n in navs])
    wins = sum(t["pnl"] for t in trades if t["pnl"] > 0); losses = -sum(t["pnl"] for t in trades if t["pnl"] <= 0)
    out.update(trades=len(trades), win_rate=round(sum(t["pnl"] > 0 for t in trades) / len(trades), 3) if trades else None,
               avg_r=round(float(np.mean([t["r"] for t in trades])), 2) if trades else None, profit_factor=round(wins / losses, 2) if losses else None)
    return out


def evaluate_sleeves(cfg: Config, bars: dict[str, Bars]) -> dict:
    data = {s: Series.of(b) for s, b in bars.items() if len(b.close) > 80}
    if "SPY" not in data:
        return {"error": "SPY history missing"}
    g, report = cfg.strategy["sleeve_gate"], {}
    for sleeve, spec in cfg.strategy["sleeves"].items():
        result = simulate(cfg, sleeve, data)
        navs, cut = result["navs"], int(len(result["navs"]) * 0.6)
        split = navs[cut][0] if navs else ""
        early = _summary(navs[:cut + 1], [t for t in result["trades"] if t["date"] <= split])
        late = _summary(navs[cut:], [t for t in result["trades"] if t["date"] > split])
        passed = bool(spec["enabled"] and late["trades"] >= g["min_test_trades"] and (late["sharpe"] or 0) >= g["min_test_sharpe"] and (early["sharpe"] or 0) > 0
                      and (late["profit_factor"] or 0) >= g["min_profit_factor"] and late["max_drawdown"] <= g["max_test_drawdown"])
        report[sleeve] = {"passed": passed, "train": early, "test": late, "split_date": split}
    spy = [(d, float(c)) for d, c in zip(data["SPY"].dates[60:], data["SPY"].c[60:])]
    report["spy_same_period"] = stats([c for _, c in spy])
    report["warning"] = "History uses today's chosen universe, so winners are over-represented. A pass is a filter, not proof of edge."
    return report
