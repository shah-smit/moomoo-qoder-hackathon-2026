"""Rule engine: ecosystem strength, catalyst, confirmation, priced-in test."""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime

import numpy as np

from .config import Config
from .ledger import Store
from .models import Bars, Candidate
from .risk import stop_price


def atr(b: Bars, n: int) -> float:
    h, l, c = map(np.array, (b.high, b.low, b.close))
    tr = np.maximum(h[1:] - l[1:], np.maximum(abs(h[1:] - c[:-1]), abs(l[1:] - c[:-1])))
    return float(tr[-n:].mean())


def ret(b: Bars, n: int, last: float | None = None) -> float:
    end = last if last is not None else b.close[-1]
    return end / b.close[-n - 1] - 1 if len(b.close) > n else 0.0


def adv_usd(b: Bars, n: int = 20) -> float:
    return float(np.mean(np.array(b.close[-n:]) * np.array(b.volume[-n:])))


def correlation_to_book(bars: dict[str, Bars], symbol: str, held: list[str], window: int) -> float:
    if not held or symbol not in bars:
        return 0.0
    def rets(s):
        c = np.array(bars[s].close[-window - 1:])
        return np.diff(np.log(c))
    me, vals = rets(symbol), []
    for h in held:
        if h in bars and h != symbol:
            other = rets(h)
            n = min(len(me), len(other))
            if n > 10:
                vals.append(float(np.corrcoef(me[-n:], other[-n:])[0, 1]))
    return float(np.mean(vals)) if vals else 0.0


def rsi(b: Bars, n: int = 14) -> float:
    d = np.diff(np.array(b.close[-n - 1:]))
    gain, loss = d[d > 0].sum(), -d[d < 0].sum()
    return 100.0 if loss == 0 else float(100 - 100 / (1 + gain / loss))


def _ema(values: np.ndarray, span: int) -> np.ndarray:
    out, k = [float(values[0])], 2 / (span + 1)
    for v in values[1:]:
        out.append(float(v) * k + out[-1] * (1 - k))
    return np.array(out)


def technicals(b: Bars, last: float) -> dict:
    """Own replacement for vendor technical alerts. Information for agents, not a score input."""
    c = np.r_[np.array(b.close, float), last]
    hist = _ema(c, 12) - _ema(c, 26)
    hist = hist - _ema(hist, 9)
    w = c[-20:]
    width = 2 * w.std() or 1
    return {"rsi": round(rsi(b), 1), "macd_hist": round(float(hist[-1]), 3), "macd_cross": "up" if hist[-2] <= 0 < hist[-1] else "down" if hist[-2] >= 0 > hist[-1] else "none",
            "bollinger_z": round(float((last - w.mean()) / (width / 2)), 2), "above_50d": bool(last > c[-50:].mean())}


def clamp(x: float, lo: float = 0, hi: float = 100) -> float:
    return float(max(lo, min(hi, x)))


@dataclass
class EvidenceView:
    score: float
    sources: int
    tier1: int
    age_hours: float | None
    ids: list[str]
    suspect: int
    first_price: float | None
    net_polarity: float


def evidence_for(cfg: Config, store: Store, symbol: str, now: datetime) -> EvidenceView:
    c = cfg.strategy["catalyst"]
    max_age = cfg.risk["evidence"]["max_evidence_age_hours"]
    rows = store.rows("SELECT * FROM evidence WHERE tickers LIKE ? AND captured_at<=?", (f'%"{symbol}"%', now.isoformat()))
    total, sources, tier1, ages, ids, suspect, first = 0.0, set(), set(), [], [], 0, None
    net = 0.0
    for r in sorted(rows, key=lambda x: x["captured_at"]):
        published = datetime.fromisoformat(r["published_at"])
        age = (now - published).total_seconds() / 3600
        if age < 0 or age > max_age:
            continue
        if r["suspect"]:
            suspect += 1
            continue
        weight = c["tier_weight"][r["tier"]] * 0.5 ** (age / c["half_life_hours"])
        total += weight * r["polarity"] * r["materiality"]
        if r["tier"] <= 2:      # Social chatter cannot turn a thesis negative or positive.
            net += r["polarity"]
        if r["polarity"] > 0:
            sources.add(r["source"])
            if r["tier"] == 1:
                tier1.add(r["source"])
            ages.append(age)
            ids.append(r["id"])
            if first is None:
                first = json.loads(r["price_at_capture"] or "{}").get(symbol)
    return EvidenceView(clamp(total * 45), len(sources), len(tier1), round(min(ages), 1) if ages else None, ids[-8:], suspect, first, net)


def ecosystem_scores(cfg: Config, store: Store, bars: dict[str, Bars], now: datetime) -> dict[str, dict]:
    ind = cfg.strategy["indicators"]
    spy = bars.get("SPY")
    if spy is None:
        return {}
    raw = {}
    for eco, spec in cfg.universe["ecosystems"].items():
        rs_l, rs_s, above, evid = [], [], [], 0.0
        for s in spec["members"]:
            b = bars.get(s)
            if not b or len(b.close) <= ind["rs_long"]:
                continue
            rs_l.append(ret(b, ind["rs_long"]) - ret(spy, ind["rs_long"]))
            rs_s.append(ret(b, ind["rs_short"]) - ret(spy, ind["rs_short"]))
            above.append(b.close[-1] > np.mean(b.close[-ind["sma_period"]:]))
            evid += evidence_for(cfg, store, s, now).score
        if rs_l:
            raw[eco] = {"rs_long": float(np.mean(rs_l)), "rs_short": float(np.mean(rs_s)), "breadth": float(np.mean(above)), "evidence": evid / len(rs_l)}
    if not raw:
        return {}
    def z(key):
        v = np.array([x[key] for x in raw.values()])
        s = v.std() or 1
        return dict(zip(raw, (v - v.mean()) / s))
    zl, zs = z("rs_long"), z("rs_short")
    out = {}
    for e, x in raw.items():
        score = clamp(50 + 12 * zl[e] + 8 * zs[e] + 20 * (x["breadth"] - 0.5) + 0.15 * x["evidence"])
        out[e] = {**{k: round(v, 4) for k, v in x.items()}, "score": round(score, 1), "label": cfg.universe["ecosystems"][e]["label"]}
    return out


def evaluate_symbol(cfg: Config, store: Store, symbol: str, bars: Bars, last: float, eco: dict, now: datetime, spy: Bars) -> Candidate:
    st, ind, th = cfg.strategy, cfg.strategy["indicators"], cfg.strategy["thresholds"]
    info = cfg.members[symbol]
    a = atr(bars, ind["atr_period"])
    ev = evidence_for(cfg, store, symbol, now)
    close = np.array(bars.close)
    sma = close[-ind["sma_period"]:].mean()
    sma_prev = close[-ind["sma_period"] - 5:-5].mean()
    vol = np.array(bars.volume)
    vol_ratio = vol[-ind["volume_short"]:].mean() / max(vol[-ind["volume_long"]:].mean(), 1)
    rs = ret(bars, 10, last) - ret(spy, 10)
    conf = clamp(25 * (last > sma) + 20 * (sma > sma_prev) + clamp((vol_ratio - 0.8) * 62.5, 0, 25) + clamp(50 * (rs + 0.1) * 3, 0, 30))
    atr_move = (last - ev.first_price) / a if ev.first_price and a > 0 else 0.0
    not_priced = clamp(100 - max(atr_move, 0) / th["priced_in_atr"] * 100)
    eco_score = eco.get("score", 0.0)
    w = st["weights"]
    score = w["ecosystem"] * eco_score + w["catalyst"] * ev.score + w["confirmation"] * conf + w["not_priced_in"] * not_priced
    if info["classification"] == "etf":
        e = st["etf_sleeve"]
        strength = rsi(bars)
        score = 0.5 * eco_score + 0.5 * conf
        why = []
        if eco_score < e["min_ecosystem_score"]:
            why.append(f"ecosystem {eco_score:.0f} below {e['min_ecosystem_score']}")
        if conf < e["min_confirmation"]:
            why.append(f"confirmation {conf:.0f} below {e['min_confirmation']}")
        if strength < e["min_rsi"]:
            why.append(f"RSI {strength:.0f} below {e['min_rsi']}")
        if last <= sma:
            why.append("price below 20-day average")
        label = "PASS" if not e["enabled"] else "YES" if not why and score >= e["yes_score"] else "WAIT"
        if label == "WAIT" and not why:
            why.append(f"score {score:.0f} below {e['yes_score']}")
        stop = stop_price(cfg, last, a)
        parts = {"ecosystem": round(eco_score, 1), "catalyst": 0.0, "confirmation": round(conf, 1), "not_priced_in": 100.0, "atr_move": 0.0,
                 "volume_ratio": round(float(vol_ratio), 2), "rs_10d": round(rs, 4), **technicals(bars, last)}
        inval = f"Close below {stop:.2f}, or {eco.get('label', info['ecosystem'])} score under {st['exits']['ecosystem_exit_score']}."
        return Candidate(symbol, info["ecosystem"], "etf", label, round(score, 1), round(score, 1), parts, why, last, round(a, 3), stop, [], inval)
    reasons = []
    if eco_score < th["min_ecosystem_score"]:
        reasons.append(f"ecosystem {eco_score:.0f} below {th['min_ecosystem_score']}")
    if ev.score < th["min_catalyst_score"]:
        reasons.append(f"catalyst {ev.score:.0f} below {th['min_catalyst_score']}")
    if last <= sma:
        reasons.append("price below 20-day average")
    if atr_move >= th["priced_in_atr"]:
        reasons.append(f"already moved {atr_move:.1f} ATR since first evidence")
    if ev.net_polarity < 0:
        reasons.append("net evidence is negative")
    label = "YES" if not reasons and score >= th["yes_score"] else "WAIT" if score >= th["wait_score"] else "PASS"
    if label != "YES" and not reasons:
        reasons.append(f"score {score:.0f} below {th['yes_score']}")
    stop = stop_price(cfg, last, a)
    inval = f"Close below {stop:.2f}, or {eco.get('label', info['ecosystem'])} score under {st['exits']['ecosystem_exit_score']}, or the catalyst is contradicted by a primary source."
    parts = {**technicals(bars, last), "ecosystem": round(eco_score, 1), "catalyst": round(ev.score, 1), "confirmation": round(conf, 1), "not_priced_in": round(not_priced, 1),
             "atr_move": round(atr_move, 2), "volume_ratio": round(float(vol_ratio), 2), "rs_10d": round(rs, 4)}
    return Candidate(symbol, info["ecosystem"], info["classification"], label, round(score, 1), round(score, 1), parts, reasons, last, round(a, 3), stop, ev.ids, inval)
