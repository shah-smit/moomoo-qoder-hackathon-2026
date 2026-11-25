# Qoder playbook

## 1. Open and extend the project in Qoder
Use this first prompt:

> Read README.md, docs/STRATEGY_AND_RISK.md, agents/roster.yaml and the tests. Do not weaken any test or limit. Propose a plan to (1) add FRED macro ingestion, (2) add Moomoo news and capital-flow evidence through the official moomoo skills, each tagged with source and timestamp, and (3) add tests with recorded fixtures.

## 2. Expose only the agent tools
Cloud Agents call MCP servers from Qoder's cloud, so they cannot reach `127.0.0.1`. The `mcp` service serves agent tools only, and the `tunnel` service gives it a stable HTTPS address. The dashboard and admin routes are never tunnelled.

Put `NGROK_AUTHTOKEN=...` in `.env.tunnel`. In `.env`, set:

```dotenv
NGROK_DOMAIN=your-name.ngrok-free.app
ALPHA_PULSE_MCP_URL=https://your-name.ngrok-free.app/mcp/
QODER_STATE=/data/qoder_ids.json
```

```bash
docker compose --profile tunnel up -d --no-deps mcp tunnel
```

## 3. Create the vault and first agents
Read your Qoder token without echoing it, then run the commands in the tools container:

```bash
read -rs QODER_PAT; export QODER_PAT
Q="docker compose run --rm -e QODER_PAT --entrypoint python tools qoder/provision.py"
$Q vault
$Q apply --only bull-analyst,bear-analyst
$Q apply --only cio
```

Create a Cloud Environment in Qoder, then put its ID in `.env` as `QODER_ENV_ID`. Test with a read-only prompt before allowing submissions.

## 4. Schedule
Create the three Deployments listed under `schedules` in `agents/roster.yaml`. Confirm the cron timezone in the console. Send `outcome_rubric` as the Outcome for the committee run.

## 5. Meter credits
After each session, read `usage.total_credits` from the Session API and call `record_credit_usage`, or automate this with a webhook. Stop and review if a committee run exceeds its budget.

## 6. Generate the required deck in Qoder
After `export`, prompt Qoder:

> Create a presentation from data/export, docs and the dashboard. Slides: why ordinary trading bots are hard to trust; philosophy; architecture; Qoder orchestration and skills; strategy; risk controls and kill-switch evidence; prompt-injection drill; Moomoo paper execution; results against SPY, equal-weight and rules-only books; rejected-trade scorecard; two failures and what they taught us; reusable kit. Use only figures in the export. State the sample size. Mark paper results as simulated.

## 7. Submission checklist
- [ ] `verify` passes and `manifest.json` shows `data_mode: moomoo_paper`
- [ ] Decision ledger, orders and fills, trades, NAV and rejected-trade outcomes exported
- [ ] Limits and strategy documented
- [ ] Demo shows a win, a failure, a veto and the kill switch
- [ ] Clean-machine run of the Docker quick start
- [ ] No `.env`, tokens or personal holdings in the package

## Kickoff additions
- Check Qoder > Extension > Installed > Connectors shows `moomoo OpenAPI` and `Qoder Cloud Agents` as Ready.
- Give cloud agents read-only Moomoo scopes (`quote:read`, `trade:read`). Moomoo warns that its MCP trading operations can involve real funds, so `trade:write` stays out of agent connections.
- Start small: `python qoder/provision.py apply --only bull-analyst,bear-analyst`, then `apply --only cio`, which rosters the agents created so far. Add other specialists one at a time.
- Ask Qoder to publish a read-only dashboard from `data/export`, so judges can see results without your local machine.

## Credit-controlled committee
Use `provision.py committee --dry-run` first. It spends nothing and shows whether any stock needs a decision. The live command sends a compact evidence packet to the bear, then the bull and the CIO, and stops early on a strong bear objection or at the credit limits. Run it only between 13:00 SGT and the US session cutoff, because decisions are dated by US session.
