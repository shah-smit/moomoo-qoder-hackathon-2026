from __future__ import annotations

import argparse
import json
import os
import threading
import time
from dataclasses import asdict

from .analytics import export_bundle
from .config import load_config
from .ledger import Store
from .market import GatewayMarket, is_market_open
from .report import write_brief


def gateway():
    account = os.getenv("AP_SIM_ACCOUNT_ID", "")
    from .brokers.moomoo import CliGateway, McpGateway
    if os.getenv("AP_BROKER", "cli") == "mcp":
        tools = json.loads(os.getenv("AP_MCP_TOOL_MAP", "{}"))
        return McpGateway(os.environ["MOOMOO_MCP_URL"], os.environ["MOOMOO_MCP_TOKEN"], account, tools)
    return CliGateway(account)


def live_engine(cfg, store, dry_run=False):
    from .brokers.moomoo import MoomooPaperBroker
    from .engine import Engine
    gw = gateway()
    return Engine(cfg, store, GatewayMarket(gw, store), MoomooPaperBroker(gw), os.getenv("AP_AGENT_MODE", "agents"), "moomoo_paper", dry_run)


def main(argv=None) -> int:
    p = argparse.ArgumentParser("alpha-pulse")
    p.add_argument("--db", default=os.getenv("AP_DB", "data/alpha_pulse.db"))
    sub = p.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("demo", help="Offline rehearsal on synthetic data")
    d.add_argument("--seed", type=int, default=7); d.add_argument("--days", type=int, default=12)
    sub.add_parser("preflight", help="Read-only check of the paper connection")
    sub.add_parser("discover", help="List tools exposed by the competition MCP")
    o = sub.add_parser("once", help="One live paper cycle"); o.add_argument("--dry-run", action="store_true", help="Evaluate everything, send no orders")
    r = sub.add_parser("run", help="Continuous live paper loop")
    r.add_argument("--interval", type=int, default=120); r.add_argument("--ingest-every", type=int, default=900)
    sub.add_parser("backtest", help="Test technical sleeves on Moomoo daily history and set the live gate")
    sub.add_parser("ingest", help="Fetch evidence once")
    sub.add_parser("verify", help="Verify the decision ledger")
    sub.add_parser("brief", help="Write the CIO brief")
    e = sub.add_parser("export", help="Build the submission evidence bundle"); e.add_argument("--out", default="data/export")
    k = sub.add_parser("kill", help="Latch the kill switch"); k.add_argument("reason")
    u = sub.add_parser("reset-kill", help="Human reset after review"); u.add_argument("reason")
    a = p.parse_args(argv)
    cfg = load_config()
    reports = os.getenv("AP_REPORTS", "data/reports")

    if a.cmd == "demo":
        from .demo import run_demo
        if os.path.exists(a.db):
            raise SystemExit(f"{a.db} already exists. Demo data must not mix with paper results; choose another --db.")
        print(json.dumps(run_demo(cfg, a.db, reports, a.seed, a.days), indent=2)); return 0

    store = Store(a.db)
    if a.cmd == "verify":
        res = store.verify(); print(json.dumps(res, indent=2)); return 0 if res["ok"] else 1
    if a.cmd == "brief":
        print(write_brief(store, reports)); return 0
    if a.cmd == "export":
        print(json.dumps(export_bundle(store, a.out), indent=2)); return 0
    if a.cmd == "kill":
        if not a.reason.strip():
            print("Give a reason, e.g. kill \"manual stop\"."); return 2
        store.set("manual_kill", a.reason); store.append("manual_kill_request", {"reason": a.reason}); print("Kill requested."); return 0
    if a.cmd == "reset-kill":
        rs = store.get("risk_state_obj", {}); rs.update(latched=False, level="NORMAL", size_multiplier=1.0, peak_nav=0.0)
        store.set("risk_state_obj", rs); store.set("manual_kill", None); store.append("kill_reset", {"reason": a.reason, "by": "human"}); print("Reset recorded."); return 0
    if a.cmd == "discover":
        from .brokers.moomoo import McpGateway
        gw = McpGateway(os.environ["MOOMOO_MCP_URL"], os.environ["MOOMOO_MCP_TOKEN"], os.getenv("AP_SIM_ACCOUNT_ID", "pending"))
        for t in gw.list_tools():
            print(json.dumps({"name": t["name"], "required": t.get("inputSchema", {}).get("required", []), "properties": list(t.get("inputSchema", {}).get("properties", {}))}))
        return 0
    if a.cmd == "ingest":
        from .ingest import Ingestor
        print(json.dumps(Ingestor(cfg, store, GatewayMarket(gateway()) if os.getenv("AP_SIM_ACCOUNT_ID") else None).run(), indent=2)); return 0
    if a.cmd == "backtest":
        from .strategies import evaluate_sleeves
        market = GatewayMarket(gateway())
        bars = {s: b for s in dict.fromkeys(cfg.benchmarks + cfg.tradable) if (b := market.bars(s, 369))}
        report = evaluate_sleeves(cfg, bars)
        store.set("strategy_gate", report); store.append("strategy_gate", {k: v.get("passed") for k, v in report.items() if isinstance(v, dict) and "passed" in v})
        print(json.dumps({**report, "symbols_loaded": len(bars), "data_errors": dict(list(market.errors.items())[:3])}, indent=2)); return 0
    if a.cmd == "preflight":
        from .brokers.moomoo import MoomooPaperBroker
        gw = gateway(); br = MoomooPaperBroker(gw)
        print(json.dumps({"account": asdict(br.account()), "positions": len(br.positions()), "open_or_recent_orders": len(br.orders()),
                          "spy_quote": GatewayMarket(gw).quotes(["SPY"]).get("SPY") is not None, "orders_placed_by_preflight": 0}, indent=2, default=str)); return 0
    engine = live_engine(cfg, store, getattr(a, "dry_run", False))
    if a.cmd == "once":
        print(json.dumps(engine.cycle(), indent=2)); return 0
    from .ingest import Ingestor
    ingestor, last_ingest, briefed = Ingestor(cfg, store, engine.market), 0.0, None
    worker = None
    def safe_ingest():
        try:
            ingestor.run()
        except Exception as exc:
            store.append("ingest_error", {"error": type(exc).__name__})
    while True:
        try:
            # News runs beside the trading loop, so a slow source can never delay a stop.
            if time.time() - last_ingest >= a.ingest_every and not (worker and worker.is_alive()):
                worker = threading.Thread(target=safe_ingest, daemon=True); worker.start(); last_ingest = time.time()
            print(json.dumps(engine.cycle()), flush=True)
            if not is_market_open(engine.market.now()) and briefed != store.get("session"):
                write_brief(store, reports); briefed = store.get("session")
        except Exception as exc:
            print(json.dumps({"status": "cycle_error", "error": repr(exc)[:300]}), flush=True)
            store.append("cycle_error", {"error": type(exc).__name__})
        time.sleep(a.interval if is_market_open(engine.market.now()) else max(a.interval, 600))


if __name__ == "__main__":
    raise SystemExit(main())
