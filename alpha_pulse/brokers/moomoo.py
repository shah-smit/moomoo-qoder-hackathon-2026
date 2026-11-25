"""Moomoo paper connectivity through the official CLI or the competition MCP.

Safety is structural: both gateways expose only named paper and quote operations.
The CLI argv builder can only produce `moomoo sim ...` plus quote reads, and the
MCP gateway refuses any tool outside an allow-list. Real-account commands such as
`moomoo order` cannot be expressed through this module.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
from typing import Any

import httpx

from ..models import Account, BrokerOrder, Position
from .base import PaperGuardError, normalise_status

SYMBOL = re.compile(r"^US\.[A-Z0-9.\-]{1,10}$")
ACCOUNT = re.compile(r"^[A-Za-z0-9_\-]{1,40}$")
SIDES = {"BUY": 1, "SELL": 2}


def _key(name: str) -> str:
    return name.replace("_", "").lower()


def _pick(row: dict, *keys: str):
    """Read a field whether Moomoo returns it as snake_case or camelCase."""
    norm = {_key(k): v for k, v in row.items()}
    for k in keys:
        v = norm.get(_key(k))
        if v not in (None, ""):
            return v
    return None


def _num(row: dict, *keys: str, default: float = 0.0) -> float:
    v = _pick(row, *keys)
    return float(v) if v is not None else default


def _rows(data, wrap: str) -> list[dict]:
    """Mirror the CLI's list handling: wrapped, generic wrapper, or bare list."""
    if isinstance(data, list):
        return [r for r in data if isinstance(r, dict)]
    if not isinstance(data, dict):
        return []
    for k in (wrap, "list", "items", "data"):
        if isinstance(data.get(k), (list, dict)):
            found = _rows(data[k], wrap)
            if found:
                return found
    for v in data.values():
        if isinstance(v, list) and v and isinstance(v[0], dict):
            return _rows(v, wrap)
    return []


def _object(data, wrap: str) -> dict:
    if isinstance(data, dict):
        for k in (wrap, "data"):
            if isinstance(data.get(k), dict):
                return _object(data[k], wrap)
        return data
    return {}


def _order_id(data) -> str:
    oid = str(_pick(_object(data, "order"), "order_id", "orderId") or "").strip()
    if not oid or oid == "0":
        raise RuntimeError(f"Moomoo did not return a valid order id: {str(data)[:200]}")
    return oid


def _check_symbol(symbol: str) -> str:
    if not SYMBOL.match(symbol):
        raise PaperGuardError(f"Bad symbol: {symbol!r}")
    return symbol


UNUSUAL = ("capital-flows", "technical-signals")


class CliGateway:
    """Runs the moomoo CLI with a closed set of argv shapes."""

    def __init__(self, account_id: str, binary: str | None = None, runner=None, timeout: int = 20):
        if not ACCOUNT.match(account_id or ""):
            raise PaperGuardError("Set AP_SIM_ACCOUNT_ID to the competition paper account.")
        self.account_id, self.binary = account_id, binary or os.getenv("MOOMOO_BIN", "moomoo")
        self.timeout, self.runner = timeout, runner or self._run

    def _run(self, argv: list[str]) -> str:
        done = subprocess.run(argv, capture_output=True, text=True, timeout=self.timeout)
        if done.returncode:
            lines = [l.strip() for l in done.stderr.splitlines() if l.startswith("Error")] or [done.stderr.strip()[-300:]]
            raise RuntimeError(f"moomoo CLI failed for {' '.join(argv[1:3])}: {lines[0][:300]}")
        return done.stdout

    def _exec(self, args: list[str]) -> Any:
        allowed = (args[0] == "sim" or args[0] in ("snapshot", "kline") or args[:3] == ["capital", args[1] if len(args) > 1 else "", "--view"]
                   or args[:1] == ["valuation"] and args[2:4] == ["--view", "detail"]          # read-only research context
                   or args[:1] == ["unusual"] and len(args) == 5 and args[1] in UNUSUAL and args[3:] == ["--language-id", "2"])
        if not allowed or any(a in ("--account-real", "--real") for a in args):
            raise PaperGuardError(f"Blocked CLI command: {args[:3]}")
        return json.loads(self.runner([self.binary, *args, "--format", "json"]) or "{}")

    def _sim(self, *args: str) -> Any:
        return self._exec(["sim", *args])

    def _scoped(self) -> list[str]:
        return ["--account", self.account_id, "--market", "US"]

    def list_accounts(self) -> list[dict]:
        return _rows(self._sim("account", "list"), "accounts")

    def funds(self) -> dict:
        return _object(self._sim("account", "funds", "--account", self.account_id), "cash_info")

    def positions(self) -> list[dict]:
        return _rows(self._sim("position", *self._scoped()), "positions")

    def orders(self) -> list[dict]:
        return _rows(self._sim("order", "list", *self._scoped()), "orders")

    def history(self) -> list[dict]:
        return _rows(self._sim("order", "history", *self._scoped(), "--page-size", "100"), "orders")

    def place(self, symbol: str, side: str, qty: int, price: float | None, text: str) -> str:
        verb = {"BUY": "buy", "SELL": "sell"}[side]
        args = ["order", verb, _check_symbol(symbol), str(int(qty)), *self._scoped(), "--session", "RTH", "--text", text[:60]]
        args += ["--type", "limit", "--price", f"{price:.2f}"] if price else ["--type", "market"]
        return _order_id(self._sim(*args))

    def cancel(self, order_id: str) -> None:
        self._sim("order", "cancel", re.sub(r"[^0-9A-Za-z_\-]", "", order_id), *self._scoped())

    def snapshot(self, symbols: list[str]) -> list[dict]:
        return _rows(self._exec(["snapshot", *[_check_symbol(s) for s in symbols]]), "snapshots")

    def kline(self, symbol: str, n: int) -> list[dict]:
        return _rows(self._exec(["kline", _check_symbol(symbol), "--ktype", "2", "--num", str(min(n, 370))]), "kline_list")

    def valuation(self, symbol: str) -> dict:
        return self._exec(["valuation", _check_symbol(symbol), "--view", "detail"])

    def unusual(self, symbol: str, kind: str) -> dict:
        if kind not in UNUSUAL:
            raise PaperGuardError(f"unknown unusual view {kind}")
        return self._exec(["unusual", kind, _check_symbol(symbol), "--language-id", "2"])   # 2 = English

    def capital_history(self, symbol: str, count: int = 30) -> list[dict]:
        return _rows(self._exec(["capital", _check_symbol(symbol), "--view", "history", "--period-type", "DAY", "--count", str(min(count, 100))]), "flow_list")


class McpGateway:
    """Streamable-HTTP MCP client. Tool names come from `alpha-pulse discover`."""

    DEFAULT_TOOLS = {
        "accounts": "sim_trade_account_list", "funds": "sim_trade_cash_info", "positions": "sim_trade_position_list",
        "orders": "sim_trade_order_list", "history": "sim_trade_history_order_list", "place": "sim_trade_input_order",
        "cancel": "sim_trade_cancel_order", "snapshot": "quote_market_snapshot", "kline": "quote_cur_kline",
    }

    def __init__(self, url: str, token: str, account_id: str, tools: dict | None = None, client: httpx.Client | None = None):
        if not ACCOUNT.match(account_id or ""):
            raise PaperGuardError("Set AP_SIM_ACCOUNT_ID to the competition paper account.")
        self.account_id, self.url = account_id, url
        self.tools = {**self.DEFAULT_TOOLS, **(tools or {})}
        for op, name in self.tools.items():
            if not (name.startswith("sim_trade_") or name.startswith("quote_")):
                raise PaperGuardError(f"Tool {name} for {op} is not a paper or quote tool")
        self.allowed = set(self.tools.values())
        self.http = client or httpx.Client(timeout=30)
        self.headers = {"Authorization": f"Bearer {token}", "Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
        self.session_id, self.n = None, 0

    def _rpc(self, method: str, params: dict | None = None, notify: bool = False) -> dict:
        body: dict = {"jsonrpc": "2.0", "method": method, "params": params or {}}
        if not notify:
            self.n += 1
            body["id"] = self.n
        headers = dict(self.headers)
        if self.session_id:
            headers["Mcp-Session-Id"] = self.session_id
        r = self.http.post(self.url, json=body, headers=headers)
        r.raise_for_status()
        self.session_id = r.headers.get("mcp-session-id", self.session_id)
        if notify or not r.content:
            return {}
        text = r.text
        if "text/event-stream" in r.headers.get("content-type", ""):
            text = [l[5:].strip() for l in text.splitlines() if l.startswith("data:")][-1]
        msg = json.loads(text)
        if "error" in msg:
            raise RuntimeError(f"MCP error: {msg['error']}")
        return msg["result"]

    def connect(self) -> None:
        if self.session_id is None:
            self._rpc("initialize", {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "alpha-pulse", "version": "0.1"}})
            self._rpc("notifications/initialized", notify=True)

    def list_tools(self) -> list[dict]:
        self.connect()
        return self._rpc("tools/list").get("tools", [])

    def _call(self, op: str, args: dict) -> Any:
        tool = self.tools[op]
        if tool not in self.allowed:
            raise PaperGuardError(f"Blocked MCP tool {tool}")
        self.connect()
        res = self._rpc("tools/call", {"name": tool, "arguments": args})
        if res.get("isError"):
            raise RuntimeError(f"{tool} failed: {str(res.get('content'))[:300]}")
        if "structuredContent" in res:
            return res["structuredContent"]
        text = "".join(c.get("text", "") for c in res.get("content", []))
        return json.loads(text) if text else {}

    def _scoped(self) -> dict:
        return {"acc_id": self.account_id, "market": 100}

    def list_accounts(self) -> list[dict]:
        return _rows(self._call("accounts", {}), "accounts")

    def funds(self) -> dict:
        return _object(self._call("funds", {"acc_id": self.account_id}), "cash_info")

    def positions(self) -> list[dict]:
        return _rows(self._call("positions", self._scoped()), "positions")

    def orders(self) -> list[dict]:
        return _rows(self._call("orders", self._scoped()), "orders")

    def history(self) -> list[dict]:
        return _rows(self._call("history", {**self._scoped(), "page_size": 100}), "orders")

    def place(self, symbol: str, side: str, qty: int, price: float | None, text: str) -> str:
        args = {**self._scoped(), "symbol": _check_symbol(symbol), "qty": str(int(qty)), "order_side": SIDES[side],
                "order_type": 1 if price else 3, "order_trade_time_type": 1, "text": text[:60]}
        if price:
            args["price"] = f"{price:.2f}"
        return _order_id(self._call("place", args))

    def cancel(self, order_id: str) -> None:
        self._call("cancel", {**self._scoped(), "order_id": order_id})

    def snapshot(self, symbols: list[str]) -> list[dict]:
        return _rows(self._call("snapshot", {"symbols": [_check_symbol(s) for s in symbols]}), "snapshots")

    def kline(self, symbol: str, n: int) -> list[dict]:
        return _rows(self._call("kline", {"symbol": _check_symbol(symbol), "ktype": 2, "num": min(n, 370)}), "kline_list")


class MoomooPaperBroker:
    def __init__(self, gateway):
        self.gw = gateway
        ids = sorted({str(i) for a in gateway.list_accounts() if (i := _pick(a, "account_id", "acc_id")) is not None})
        if gateway.account_id not in ids:
            raise PaperGuardError(f"{gateway.account_id} is not a simulated account ID. Moomoo returned: {ids or 'none'}")

    def account(self) -> Account:
        f = self.gw.funds()
        nav = _num(f, "totalAsset", "total_assets", "total_asset")
        if nav <= 0:
            raise RuntimeError(f"Could not read paper account value. Fields returned: {sorted(f)}")
        cash = _num(f, "balance", "cash")
        return Account(self.gw.account_id, cash, nav, _num(f, "maxPowerLong", "max_power_long", default=cash), True)

    def positions(self) -> list[Position]:
        out = []
        for p in self.gw.positions():
            qty = int(_num(p, "qty", "quantity"))
            if qty:
                sym = str(_pick(p, "symbol", "code")).replace("US.", "")
                out.append(Position(sym, qty, _num(p, "costPrice", "avgCost", "dilutedCost"), _num(p, "mv", "marketVal", "marketValue")))
        return out

    def orders(self) -> list[BrokerOrder]:
        seen: dict[str, BrokerOrder] = {}
        for o in self.gw.history() + self.gw.orders():
            oid = _pick(o, "order_id")
            if oid is None:
                continue
            qty, filled = int(_num(o, "qty", "quantity")), int(_num(o, "cumQty", "filledQty", "dealtQty"))
            side = _pick(o, "side", "order_side", "trd_side")
            seen[str(oid)] = BrokerOrder(str(oid), str(_pick(o, "symbol", "code")).replace("US.", ""), "BUY" if str(side).upper() in ("1", "BUY") else "SELL",
                                         qty, filled, _num(o, "avgFillPrice", "dealtAvgPrice", "avgPrice"),
                                         normalise_status(_pick(o, "status", "order_status"), qty, filled), _num(o, "price") or None, str(_pick(o, "text", "remark") or ""))
        return list(seen.values())

    def place(self, symbol, side, qty, limit_price, client_ref) -> str:
        return self.gw.place(f"US.{symbol}", side, qty, limit_price, client_ref)

    def cancel(self, order_id: str) -> None:
        self.gw.cancel(order_id)
