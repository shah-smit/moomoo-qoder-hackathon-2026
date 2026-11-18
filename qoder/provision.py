#!/usr/bin/env python3
"""Create the Alpha Pulse agents in Qoder Cloud Agents from agents/roster.yaml.

  export QODER_PAT=...  ALPHA_PULSE_MCP_URL=https://.../mcp/
  python qoder/provision.py models
  python qoder/provision.py plan
  python qoder/provision.py apply

Set QODER_MODEL_RESEARCH and QODER_MODEL_DECISION from the `models` output.
Skill ids are optional: qoder/skill_ids.json maps skill folder name to skill id.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import httpx
import yaml

ROOT = Path(__file__).resolve().parent.parent
BASE = os.getenv("QODER_API", "https://api.qoder.com/api/v1/cloud")
ALL_TOOLS = ["get_mandate", "get_market_view", "list_candidates", "get_portfolio", "search_evidence", "submit_evidence", "submit_review",
             "submit_cio_decision", "get_decision_log", "get_performance", "submit_post_mortem", "propose_parameter_change", "record_credit_usage"]


def agent_body(name: str, spec: dict, shared: str, mcp_url: str, skills: dict[str, str]) -> dict:
    model_env = "QODER_MODEL_DECISION" if spec["tier"] == "decision" else "QODER_MODEL_RESEARCH"
    builtin = ["Read", "Write"] + (["WebSearch", "WebFetch"] if spec.get("web") else [])
    configs = [{"name": t, "enabled": t in spec["tools"], "permission_policy": {"type": "always_allow" if t in spec["tools"] else "always_deny"}} for t in ALL_TOOLS]
    return {
        "name": f"alpha-pulse-{name}", "description": f"Alpha Pulse {name}", "model": os.getenv(model_env, "ultimate"), "system": f"{shared}\n{spec['system']}",
        "tools": [{"type": "agent_toolset_20260401", "enabled_tools": builtin}, {"type": "mcp_toolset", "mcp_server_name": "alpha-pulse", "configs": configs}],
        "mcp_servers": [{"name": "alpha-pulse", "type": "url", "url": mcp_url}],
        "skills": [{"type": "custom", "skill_id": skills[s]} for s in spec.get("skills", []) if s in skills],
        "metadata": {"project": "alpha-pulse", "tier": spec["tier"]},
    }


def build(mcp_url: str) -> list[tuple[str, dict, dict]]:
    r = yaml.safe_load((ROOT / "agents/roster.yaml").read_text(encoding="utf-8"))
    path = ROOT / "qoder/skill_ids.json"
    skills = json.loads(path.read_text()) if path.exists() else {}
    return [(n, s, agent_body(n, s, r["shared_rules"], mcp_url, skills)) for n, s in r["agents"].items()]


def main(argv: list[str], client: httpx.Client | None = None) -> int:
    cmd = argv[0] if argv else "plan"
    url = os.getenv("ALPHA_PULSE_MCP_URL", "https://YOUR-CONNECTOR-URL/mcp/")
    plan = build(url)
    if len(argv) > 2 and argv[1] == "--only":      # Start small: apply --only bull-analyst,bear-analyst,cio
        keep = set(argv[2].split(","))
        plan = [p for p in plan if p[0] in keep]
    if cmd == "plan":
        print(json.dumps([b for _, _, b in plan], indent=2)); return 0
    http = client or httpx.Client(timeout=30, headers={"Authorization": f"Bearer {os.environ['QODER_PAT']}"})
    if cmd == "models":
        print(json.dumps(http.get(f"{BASE}/models").raise_for_status().json(), indent=2)); return 0
    if cmd != "apply":
        raise SystemExit(__doc__)
    ids: dict[str, str] = {}
    for name, spec, body in plan:
        if spec.get("coordinator"):
            continue
        res = http.post(f"{BASE}/agents", json=body); res.raise_for_status()
        ids[name] = res.json()["id"]; print("created", name, ids[name])
    saved = ROOT / "qoder/agent_ids.json"
    if saved.exists():
        ids = {**json.loads(saved.read_text()), **ids}
    for name, spec, body in plan:
        if spec.get("coordinator"):
            roster: list = [{"type": "agent", "id": i, "name": n} for n, i in ids.items() if n != name]
            if spec.get("advisor"):
                roster.append({"type": "advisor", "model": os.getenv("QODER_MODEL_DECISION", "ultimate")})
            res = http.post(f"{BASE}/agents", json={**body, "multiagent": {"type": "coordinator", "agents": roster}}); res.raise_for_status()
            ids[name] = res.json()["id"]; print("created", name, ids[name])
    (ROOT / "qoder/agent_ids.json").write_text(json.dumps(ids, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
