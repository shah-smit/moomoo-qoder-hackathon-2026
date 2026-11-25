from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any


@dataclass
class Quote:
    symbol: str
    last: float
    ts: datetime
    bid: float | None = None
    ask: float | None = None
    market_cap: float | None = None


@dataclass
class Bars:
    dates: list[str]
    open: list[float]
    high: list[float]
    low: list[float]
    close: list[float]
    volume: list[float]


@dataclass
class Account:
    account_id: str
    cash: float
    nav: float
    buying_power: float
    is_paper: bool = True


@dataclass
class Position:
    symbol: str
    qty: int
    avg_cost: float
    market_value: float = 0.0


@dataclass
class BrokerOrder:
    order_id: str
    symbol: str
    side: str
    qty: int
    filled_qty: int
    avg_fill_price: float
    status: str  # OPEN | PARTIAL | FILLED | CANCELLED | FAILED | UNKNOWN
    limit_price: float | None = None
    client_ref: str = ""


@dataclass
class Candidate:
    symbol: str
    ecosystem: str
    classification: str
    label: str
    score: float
    rules_score: float
    parts: dict[str, float]
    reasons: list[str]
    price: float
    atr: float
    stop: float
    evidence_ids: list[str]
    invalidation: str
    agent_adjustment: float = 0.0
    marginal_score: float = 0.0
    decision_ref: str = ""


@dataclass
class OrderIntent:
    symbol: str
    side: str
    qty: int
    limit_price: float
    purpose: str  # entry | stop | trail | time | thesis | harvest | swap | kill
    stop: float | None = None
    thesis_id: str = ""
    client_ref: str = ""
    instrument: str = "stock"


@dataclass
class Check:
    name: str
    passed: bool
    detail: str
    value: Any = None
    limit: Any = None


@dataclass
class Verdict:
    approved: bool
    checks: list[Check] = field(default_factory=list)

    @property
    def failures(self) -> list[str]:
        return [c.name for c in self.checks if not c.passed]

    def to_dict(self) -> dict:
        return {"approved": self.approved, "failures": self.failures, "checks": [asdict(c) for c in self.checks]}


@dataclass
class HeldPosition:
    symbol: str
    qty: int
    entry: float
    stop: float
    ecosystem: str
    classification: str
    last: float
    thesis_id: str = ""
    initial_stop: float = 0.0
    sessions_held: int = 0

    @property
    def value(self) -> float:
        return self.qty * self.last

    @property
    def open_risk(self) -> float:
        return max(0.0, (self.last - self.stop) * self.qty)

    @property
    def r_multiple(self) -> float:
        base = self.entry - (self.initial_stop or self.stop)
        return (self.last - self.entry) / base if base > 0 else 0.0


@dataclass
class PortfolioState:
    nav: float
    cash: float
    positions: dict[str, HeldPosition]
    open_buy_value: float = 0.0
    open_order_symbols: set[str] = field(default_factory=set)
    new_entries_today: int = 0
    orders_today: int = 0
    seen_client_refs: set[str] = field(default_factory=set)
    pending: dict[str, HeldPosition] = field(default_factory=dict)   # Working or just-sent entries.

    @property
    def risk_book(self) -> dict[str, HeldPosition]:
        """Everything that counts toward limits: filled positions plus entries in flight."""
        return {**self.pending, **self.positions}


@dataclass
class RiskState:
    level: str = "NORMAL"  # NORMAL | REDUCE | NO_NEW | HALT
    size_multiplier: float = 1.0
    drawdown: float = 0.0
    daily_pnl_pct: float = 0.0
    peak_nav: float = 0.0
    day_start_nav: float = 0.0
    reasons: list[str] = field(default_factory=list)
    safe_mode: bool = False
    latched: bool = False

    @property
    def entries_allowed(self) -> bool:
        return self.level in ("NORMAL", "REDUCE") and not self.safe_mode and not self.latched
