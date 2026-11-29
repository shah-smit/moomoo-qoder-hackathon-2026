# Alpha Pulse: Autonomous CIO, paper-trading edition
 
Qoder agents research and debate. A deterministic kernel sizes, vetoes and executes. Every decision is written to a hash-chained ledger before its outcome is known.
 
**Simulated funds only. Not investment advice.** Paper results do not predict live returns.
 
Judges: start with [SUBMISSION.md](SUBMISSION.md). It maps each required item (strategy, risk limits, decision log, fills, results, demo) to its file, and summarises what worked and what failed.
 
## What you need
 
- Docker Desktop (or Docker Engine with Compose v2)
- To see the system run: nothing else. The rehearsal below uses synthetic data.
- For paper trading: a Moomoo account with OpenAPI access and a paper (sim) account
- For the agents: a Qoder account with Cloud Agents, a personal access token, and an ngrok account with a static domain (agents in the cloud reach the local MCP server through it)
- Optional: a Slack app (bot token), `SEC_USER_AGENT` for SEC filings, a FRED API key
Copy `.env.example` to `.env`. Every setting is described there. Never commit `.env` or `.env.tunnel`.
 
## 1. Quick start: the rehearsal (no accounts needed)
 
```bash
cp .env.example .env              # Set AP_MCP_TOKEN and AP_ADMIN_TOKEN (any long random strings)
mkdir -p inbox export && chmod a+w inbox export
docker compose build
export AP_DB=/data/rehearsal.db   # A separate database, so a rehearsal never mixes with paper results
docker compose run --rm tools demo
docker compose up -d api          # Dashboard: http://127.0.0.1:8080
unset AP_DB                       # Then `docker compose up -d api` returns to the paper database
```
 
Tests: `docker compose run --rm --entrypoint python tools -m pytest -q -p no:cacheprovider` (87 pass).
 
Without Docker: `pip install -r requirements.txt`, `pytest`, `python -m alpha_pulse.cli --db data/demo.db demo`, then `AP_DB=data/demo.db python -m uvicorn --factory alpha_pulse.server:create_app --port 8080`.
 
## 2. Connect the paper account
 
```bash
docker compose run --rm moomoo auth login --no-browser
docker compose run --rm moomoo sim account list --format json   # Put the paper account ID in AP_SIM_ACCOUNT_ID
docker compose run --rm tools preflight                         # Reads only, places nothing
docker compose run --rm tools kill "drill"                      # Then confirm HALT on the dashboard
docker compose run --rm tools reset-kill "drill complete"
docker compose --profile live up -d engine                      # The paper engine, one cycle every 2 minutes
```
 
The broker adapter refuses any account that is not the configured paper account, and sends limit orders only.
**Emergency stop:** `docker compose run --rm tools kill "manual stop"`. Only a human at the machine can reset it.
 
Alternative broker path: to use the Moomoo MCP server instead of the CLI, set `AP_BROKER=mcp`, `MOOMOO_MCP_URL` and `MOOMOO_MCP_TOKEN`, then run `docker compose run --rm tools discover`. Map different tool names through `AP_MCP_TOOL_MAP`. The competition run used the CLI.
 
## 3. Run the Qoder agents
 
Agents have no order tool. They read evidence and submit reviews and decisions through a tools-only MCP server; the engine and risk kernel decide every order.
 
```bash
# 1. Expose only the tools-only MCP server (port 8090; the dashboard is never tunnelled)
#    .env.tunnel: NGROK_AUTHTOKEN=...   .env: NGROK_DOMAIN=your-domain.ngrok-free.dev
#    Optional: AP_MCP_ALLOW_CIDR=8.216.144.48/28 (Qoder's egress range) to allow only Qoder
docker compose --profile tunnel up -d mcp tunnel
 
# 2. Point provisioning at it and at your Qoder environment (.env)
#    ALPHA_PULSE_MCP_URL=https://your-domain.ngrok-free.dev/mcp/   QODER_ENV_ID=env_...
read -rs QODER_PAT; export QODER_PAT          # Paste the token; it is never written to a file
alias q='docker compose run --rm -e QODER_PAT --entrypoint python tools qoder/provision.py'
 
q plan                     # Show the 10 agents, models and tools; changes nothing
q vault                    # Store the MCP token in a Qoder vault
q apply                    # Create or update the agents from agents/roster.yaml
q triage --dry-run && q triage
q committee --dry-run      # Which stocks would be reviewed, at what credit cap
q committee
 
# 3. Unattended: triage hourly through the US session, committee 10 minutes later, with credit caps
docker compose --profile live up -d autopilot
```
 
Agent system prompts are in [agents/prompts/](agents/prompts/), with skills in `skills/*/SKILL.md`. Change models with `QODER_MODEL_<AGENT_NAME>` in `.env` (e.g. `QODER_MODEL_BULL_ANALYST=qmodel_latest`), then `q apply --only bull-analyst`.
 
## 4. Slack (optional)
 
- **Notifier** (read-only: fills, CIO decisions, vetoes of an agent YES, risk changes, briefs at 21:45 and 05:30 SGT): set `SLACK_BOT_TOKEN` and `SLACK_CHANNEL` in `.env`, then `docker compose --profile slack up -d notifier`.
- **Ask questions in Slack:** `integrations/slack-forward` connects a Slack bot (Socket Mode) to a Qoder Forward template. See its `.env.example`.
## 5. Evidence bundle
 
```bash
mkdir -p export/final
docker compose run --rm -v "$PWD/export/final:/out" tools export --out /out
docker compose run --rm tools verify
```
 
It contains orders and fills, trades, NAV, evidence, rejected-trade outcomes, the full decision ledger and `manifest.json` (file hashes, ledger head, config hash). `bash scripts/make_submission.sh` builds a clean zip and refuses to finish if it finds a token.
 
## Commands
 
| Command | Purpose |
|---|---|
| `demo` | Synthetic rehearsal, with labelled non-results |
| `preflight` | Read-only connection check |
| `once` / `run` | One cycle / continuous paper engine (never run `once` while `run` is active) |
| `once --dry-run` | Show what would trade, without placing or cancelling anything |
| `ingest` | Fetch evidence |
| `backtest` | Train/test check of the technical strategies against their gate |
| `verify` | Check the ledger chain |
| `brief` | Write the CIO brief |
| `export --out /export` | Build the evidence bundle with file hashes |
| `kill "reason"` / `reset-kill "reason"` | Latch the halt / human reset |
 
## Layout
 
`alpha_pulse/` engine, risk kernel, broker adapters, MCP server, notifier and dashboard · `config/` limits, strategy, universe, sources · `agents/` `roster.yaml` (10 agents) and `prompts/` · `skills/` ten reusable skills · `qoder/provision.py` agent setup, triage, committee and autopilot · `integrations/slack-forward/` Slack bot for questions · `scripts/` submission builder · `docs/` strategy and risk, Qoder playbook, [review docs](docs/review/) (audit, judge Q&A, lessons) and [presentation sources](docs/presentation/) · [final deck](presentation/Alpha-Pulse-Qoder.pdf) · `tests/` safety, audit regression and integration tests.
 
## Provenance
 
The engine, risk kernel, ledger, broker adapters and dashboard were drafted with AI assistance (Claude) outside Qoder, then extended during the competition. Inside Qoder: the ten Cloud Agents and their skills ran the research, triage and committee decisions on the paper account; the hourly autopilot ran them unattended (38 sessions, 15.2 credits); Qoder's Sonus model performed the independent safety audit (`docs/review/AUDIT.md`) and wrote the judge Q&A, lessons, demo script, agent reference and evals; Qoder Forward Mode connected the Slack bot; and the final presentation deck was generated in Qoder from the project's records.
 