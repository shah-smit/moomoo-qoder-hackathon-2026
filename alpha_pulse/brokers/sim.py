from __future__ import annotations

from ..models import Account, BrokerOrder, Position


class LocalSimBroker:
    """Offline broker for demos and tests, with slippage and a per-order fee."""

    def __init__(self, market, capital: float = 100_000, slippage_bps: float = 5, fee: float = 1.99):
        self.market, self.cash = market, capital
        self.slippage, self.fee = slippage_bps / 1e4, fee
        self.pos: dict[str, Position] = {}
        self.book: dict[str, BrokerOrder] = {}
        self.n = 0
        self.fail_next_place = False

    def _px(self, symbol: str) -> float:
        return self.market.quote(symbol).last

    def account(self) -> Account:
        value = sum(p.qty * self._px(s) for s, p in self.pos.items())
        return Account("LOCAL-SIM", self.cash, self.cash + value, self.cash, True)

    def positions(self) -> list[Position]:
        return [Position(s, p.qty, p.avg_cost, p.qty * self._px(s)) for s, p in self.pos.items()]

    def orders(self) -> list[BrokerOrder]:
        return list(self.book.values())

    def place(self, symbol, side, qty, limit_price, client_ref) -> str:
        if self.fail_next_place:
            self.fail_next_place = False
            raise ConnectionError("simulated broker outage")
        self.n += 1
        oid = f"SIM{self.n:06d}"
        self.book[oid] = BrokerOrder(oid, symbol, side, qty, 0, 0.0, "OPEN", limit_price, client_ref)
        self.match()
        return oid

    def cancel(self, order_id: str) -> None:
        o = self.book.get(order_id)
        if o and o.status in ("OPEN", "PARTIAL"):
            o.status = "CANCELLED"

    def match(self) -> None:
        for o in self.book.values():
            if o.status != "OPEN":
                continue
            last = self._px(o.symbol)
            px = last * (1 + self.slippage if o.side == "BUY" else 1 - self.slippage)
            if o.limit_price and ((o.side == "BUY" and px > o.limit_price) or (o.side == "SELL" and px < o.limit_price)):
                continue
            o.filled_qty, o.avg_fill_price, o.status = o.qty, round(px, 4), "FILLED"
            if o.side == "BUY":
                held = self.pos.get(o.symbol)
                total = o.qty + (held.qty if held else 0)
                cost = (held.qty * held.avg_cost if held else 0) + o.qty * px
                self.pos[o.symbol] = Position(o.symbol, total, cost / total)
                self.cash -= o.qty * px + self.fee
            else:
                held = self.pos[o.symbol]
                held.qty -= o.qty
                self.cash += o.qty * px - self.fee
                if held.qty <= 0:
                    del self.pos[o.symbol]
