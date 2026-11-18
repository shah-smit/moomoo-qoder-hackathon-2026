# Alpha Pulse: Autonomous CIO, paper-trading edition

Qoder agents research and debate. A deterministic kernel sizes, vetoes and executes. Every decision is written to a hash-chained ledger before its outcome is known.

**Simulated funds only. Not investment advice.** Paper results do not predict live returns.

## Quick start

```bash
cp .env.example .env              # Set AP_MCP_TOKEN and AP_ADMIN_TOKEN
mkdir -p inbox export && chmod a+w inbox export
docker compose build
docker compose up -d api          # http://127.0.0.1:8080
```

To see a rehearsal on the dashboard, keep it in its own database so it can never mix with paper results:

```bash
export AP_DB=/data/rehearsal.db
docker compose run --rm tools demo
docker compose up -d api
unset AP_DB                       # Then `docker compose up -d api` returns to the paper database
```

Without Docker: `pip install -r requirements.txt`, `pytest`, `python -m alpha_pulse.cli --db data/demo.db demo`, then `AP_DB=data/demo.db python -m uvicorn --factory alpha_pulse.server:create_app --port 8080`.

## Connect the paper account

```bash
docker compose run --rm moomoo auth login --no-browser
docker compose run --rm moomoo sim account list --format json   # Put the contest account in AP_SIM_ACCOUNT_ID
docker compose run --rm tools preflight                         # Reads only, places nothing
docker compose run --rm tools kill "drill"                       # Then confirm HALT on the dashboard
docker compose run --rm tools reset-kill "drill complete"
docker compose --profile live up -d engine
```

For the competition MCP, set `AP_BROKER=mcp`, `MOOMOO_MCP_URL` and `MOOMOO_MCP_TOKEN`, then run `docker compose run --rm tools discover`. If tool names or argument names differ, map names through `AP_MCP_TOOL_MAP` and adjust `McpGateway`.

## Commands

| Command | Purpose |
|---|---|
| `demo` | Synthetic rehearsal, with labelled non-results |
| `preflight` | Read-only connection check |
| `once` / `run` | One cycle / continuous paper engine |
| `ingest` | Fetch evidence |
| `verify` | Check the ledger chain |
| `brief` | Write the CIO brief |
| `export --out /export` | Build the evidence bundle with file hashes |
| `kill "reason"` / `reset-kill "reason"` | Latch the halt / human reset |

## Layout

`alpha_pulse/` engine, risk kernel, adapters, MCP server and dashboard · `config/` limits, strategy, universe, sources · `agents/roster.yaml` nine agents and schedules · `skills/` ten reusable skills · `qoder/provision.py` agent setup · `docs/` strategy, risk and Qoder playbook · `tests/` safety and integration tests.

## Provenance

This starter was drafted with AI assistance outside Qoder. Confirm the contest terms, then develop, extend and run the agents and skills in Qoder, and generate the required deck there. Describe this history accurately in your submission.
