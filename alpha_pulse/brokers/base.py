from __future__ import annotations

from typing import Protocol

from ..models import Account, BrokerOrder, Position


class PaperGuardError(RuntimeError):
    """Raised when anything other than an allow-listed paper operation is attempted."""


class Broker(Protocol):
    def account(self) -> Account: ...
    def positions(self) -> list[Position]: ...
    def orders(self) -> list[BrokerOrder]: ...
    def place(self, symbol: str, side: str, qty: int, limit_price: float | None, client_ref: str) -> str: ...
    def cancel(self, order_id: str) -> None: ...


# Numeric codes observed from Moomoo paper orders on 18 Nov 2026: 2 open, 4 filled, 5 cancelled.
# Code 1 appears on an unfilled order in Moomoo's published example.
_STATUS = {
    "1": "OPEN", "2": "OPEN", "4": "FILLED", "5": "CANCELLED",
    "WAITING_SUBMIT": "OPEN", "SUBMITTING": "OPEN", "SUBMITTED": "OPEN", "FILLED_PART": "PARTIAL",
    "FILLED_ALL": "FILLED", "CANCELLED_PART": "CANCELLED", "CANCELLED_ALL": "CANCELLED", "FAILED": "FAILED",
    "DISABLED": "FAILED", "DELETED": "FAILED",
}


def normalise_status(raw, qty: int, filled: int) -> str:
    """Trust quantities first. An unknown code stays UNKNOWN and blocks re-submission."""
    if qty > 0 and filled >= qty:
        return "FILLED"
    if str(raw) == "4":                 # A "filled" code without the quantity is not trusted.
        return "PARTIAL" if filled > 0 else "UNKNOWN"
    mapped = _STATUS.get(str(raw).upper().replace("ORDERSTATUS_", ""))
    if mapped:
        return mapped
    return "PARTIAL" if filled > 0 else "UNKNOWN"
