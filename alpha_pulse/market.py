from __future__ import annotations

import os
import time as time_module
from dataclasses import asdict
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import numpy as np

from .config import Config
from .models import Bars, Quote

ET = ZoneInfo("America/New_York")
HOLIDAYS = {date(2026, 11, 26), date(2026, 12, 25), date(2027, 1, 1)}
EARLY_CLOSE = {date(2026, 11, 27): time(13, 0), date(2026, 12, 24): time(13, 0)}


def session_of(now: datetime) -> str:
    return now.astimezone(ET).date().isoformat()


def is_market_open(now: datetime) -> bool:
    et = now.astimezone(ET)
    if et.weekday() >= 5 or et.date() in HOLIDAYS:
        return False
    return time(9, 30) <= et.time() < EARLY_CLOSE.get(et.date(), time(16, 0))


def in_window(now: datetime, start: str, end: str) -> bool:
    et = now.astimezone(ET)
    h1, m1 = map(int, start.split(":"))
    h2, m2 = map(int, end.split(":"))
    close = EARLY_CLOSE.get(et.date(), time(16, 0))
    latest = min(time(h2, m2), (datetime.combine(et.date(), close) - timedelta(minutes=30)).time())
    return is_market_open(now) and time(h1, m1) <= et.time() <= latest


def session_phase(now: datetime) -> str:
    """PRE, RTH, POST or CLOSED, matching the three daily windows in the briefing."""
    et = now.astimezone(ET)
    if et.weekday() >= 5 or et.date() in HOLIDAYS:
        return "CLOSED"
    close = EARLY_CLOSE.get(et.date(), time(16, 0))
    post_end = time(17, 0) if et.date() in EARLY_CLOSE else time(20, 0)
    if time(4, 0) <= et.time() < time(9, 30):
        return "PRE"
    if time(9, 30) <= et.time() < close:
        return "RTH"
    return "POST" if close <= et.time() < post_end else "CLOSED"


def _guard(cfg: Config, now: datetime) -> dict | None:
    day = now.astimezone(ET).date().isoformat()
    return next((g for g in cfg.risk["competition"]["holiday_guards"] if g["date"] == day), None)


def _past(now: datetime, hhmm: str) -> bool:
    h, m = map(int, hhmm.split(":"))
    return now.astimezone(ET).time() >= time(h, m)


def entries_blocked_by_calendar(cfg: Config, now: datetime) -> bool:
    g = _guard(cfg, now)
    return bool(g and _past(now, g["no_entries_after_et"]))


def flatten_due(cfg: Config, now: datetime) -> str | None:
    g = _guard(cfg, now)
    return g["why"] if g and _past(now, g["flatten_at_et"]) else None


class LiveClockMixin:
    def now(self) -> datetime:
        return datetime.now(timezone.utc)


class GatewayMarket(LiveClockMixin):
    """Quotes and daily bars from Moomoo through a paper-safe gateway."""

    def __init__(self, gateway, store=None, delay: float | None = None, sleep=time_module.sleep):
        self.gw, self.store = gateway, store
        self.delay = float(os.getenv("AP_KLINE_DELAY", "0.35")) if delay is None else delay
        self.sleep = sleep
        self._bars: dict[str, tuple[str, Bars]] = {}
        self.errors: dict[str, str] = {}

    def quote(self, symbol: str) -> Quote | None:
        return self.quotes([symbol]).get(symbol)

    def quotes(self, symbols: list[str]) -> dict[str, Quote]:
        out = {}
        rows = []
        for i in range(0, len(symbols), 50):
            rows += self.gw.snapshot([f"US.{s}" for s in symbols[i:i + 50]])
        for row in rows:
            sym = str(row.get("code") or row.get("symbol", "")).replace("US.", "")
            last = float(row.get("last_price") or 0)
            if sym and last > 0:
                out[sym] = Quote(sym, last, self.now(), row.get("bid_price"), row.get("ask_price"), row.get("total_market_val") or row.get("market_cap"))
        return out

    def _fetch(self, symbol: str, n: int) -> list[dict]:
        for attempt in range(3):
            try:
                self.sleep(self.delay)
                return self.gw.kline(f"US.{symbol}", n)
            except Exception as exc:
                self.errors[symbol] = str(exc)[:300]
                self.sleep(2 * (attempt + 1))
        return []

    def bars(self, symbol: str, n: int = 130) -> Bars | None:
        today = session_of(self.now())
        cached = self._bars.get(symbol)
        if cached and cached[0] == today:
            return cached[1]
        key = f"bars:{today}:{symbol}"
        saved = self.store.get(key) if self.store else None
        if saved:
            bars = Bars(**saved)
            self._bars[symbol] = (today, bars)
            return bars
        keep = []
        for r in self._fetch(symbol, n + 1):
            stamp = r.get("time_key", r.get("time", 0))
            if isinstance(stamp, (int, float)):
                day = datetime.fromtimestamp(stamp / (1000 if stamp > 1e11 else 1), ET).date().isoformat()
            else:
                day = str(stamp)[:10]
            if day < today or not is_market_open(self.now()):
                keep.append((day, r))
        keep.sort(key=lambda x: x[0])
        if not keep:
            return None
        self.errors.pop(symbol, None)
        bars = Bars([d for d, _ in keep], *[[float(r[k]) for _, r in keep] for k in ("open_price", "high_price", "low_price", "close_price", "volume")])
        self._bars[symbol] = (today, bars)
        if self.store:
            self.store.set(key, asdict(bars))
        return bars


class SyntheticMarket:
    """Seeded factor-model market for demos and tests. Never used for results."""

    TICKS = [(10, 0), (11, 45), (13, 45), (15, 25)]

    def __init__(self, cfg: Config, seed: int = 7, history: int = 90, days: int = 12, shock_day: int | None = 8):
        self.rng = np.random.default_rng(seed)
        self.symbols = list(dict.fromkeys(cfg.benchmarks + cfg.tradable))
        self.history, self.days = history, days
        total = history + days
        end = date(2026, 11, 17)
        dates: list[date] = []
        cursor = end
        while len(dates) < total:
            if cursor.weekday() < 5 and cursor not in HOLIDAYS:
                dates.append(cursor)
            cursor -= timedelta(days=1)
        self.dates = sorted(dates)
        mkt = self.rng.normal(0.0004, 0.008, total)
        eco = {e: self.rng.normal(0.0002, 0.007, total) for e in cfg.universe["ecosystems"]}
        self.drift_eco = {e: 0.0 for e in eco}
        winners = list(eco)[1::3]
        for e in winners:
            eco[e][history - 12:] += 0.0025
        if shock_day is not None and shock_day < days:
            mkt[history + shock_day] -= 0.035
            for e in ("ai_infra_power", "foundation_ai", "nuclear_energy", "enterprise_ai"):
                eco[e][history + shock_day] -= 0.03
        self.path: dict[str, np.ndarray] = {}
        self.ohlcv: dict[str, np.ndarray] = {}
        members = cfg.members
        for sym in self.symbols:
            info = members.get(sym)
            beta = 1.0 if not info else {"compounder": 1.0, "emerging": 1.35, "speculative": 1.8, "etf": 0.7}[info["classification"]]
            idio = self.rng.normal(0, 0.009 * beta, total)
            ret = beta * mkt + (eco[info["ecosystem"]] * beta if info else 0) + idio
            close = float(self.rng.uniform(40, 400)) * np.exp(np.cumsum(ret))
            prev = np.r_[close[0], close[:-1]]
            opens = prev * (1 + (close / prev - 1) * self.rng.uniform(0.1, 0.5, total))
            span = np.abs(self.rng.normal(0, 0.006, total)) + 0.003
            high = np.maximum(opens, close) * (1 + span)
            low = np.minimum(opens, close) * (1 - span)
            vol = self.rng.lognormal(16, 0.25, total) * (1 + 3 * np.abs(ret) / 0.02)
            self.ohlcv[sym] = np.c_[opens, high, low, close, vol]
        self.day, self.tick = 0, 0
        self.freeze_quotes_for: set[str] = set()

    @property
    def idx(self) -> int:
        return self.history + self.day

    def advance(self) -> bool:
        self.tick += 1
        if self.tick >= len(self.TICKS):
            self.tick, self.day = 0, self.day + 1
        return self.day < self.days

    def now(self) -> datetime:
        h, m = self.TICKS[self.tick]
        return datetime.combine(self.dates[self.idx], time(h, m), ET).astimezone(timezone.utc)

    def _last(self, sym: str, idx: int | None = None, tick: int | None = None) -> float:
        idx = self.idx if idx is None else idx
        tick = self.tick if tick is None else tick
        o, h, l, c, _ = self.ohlcv[sym][idx]
        return float([o + (l - o) * 0.6, l + (h - l) * 0.35, l + (h - l) * 0.7, c][tick])

    def quote(self, symbol: str) -> Quote | None:
        if symbol not in self.ohlcv:
            return None
        ts = self.now() - timedelta(hours=3) if symbol in self.freeze_quotes_for else self.now()
        return Quote(symbol, round(self._last(symbol), 2), ts, market_cap=5e10)

    def quotes(self, symbols: list[str]) -> dict[str, Quote]:
        return {s: q for s in symbols if (q := self.quote(s))}

    def bars(self, symbol: str, n: int = 130) -> Bars | None:
        if symbol not in self.ohlcv:
            return None
        start = max(0, self.idx - n)
        a = self.ohlcv[symbol][start:self.idx]
        return Bars([d.isoformat() for d in self.dates[start:self.idx]], *[list(map(float, a[:, i])) for i in range(5)])
