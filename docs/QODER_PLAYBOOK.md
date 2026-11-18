# Qoder playbook

## 1. Open and extend the project in Qoder
Use this first prompt:

> Read README.md, docs/STRATEGY_AND_RISK.md, agents/roster.yaml and the tests. Do not weaken any test or limit. Propose a plan to (1) add FRED macro ingestion, (2) add Moomoo news and capital-flow evidence through the official moomoo skills, each tagged with source and timestamp, and (3) add tests with recorded fixtures.

## 2. Expose the local MCP server
Run the stack, create a Tunnel and start a Connector in Cloud Agents, then bind the agents or sessions to it as the Qoder documentation describes. Target `http://api:8080/mcp/` or `http://127.0.0.1:8080/mcp/`, depending on where the connector runs. Store `Bearer <AP_MCP_TOKEN>` in a Vault. Never publish port 8080.

## 3. Upload skills and create agents
Import each folder in `skills/`. Save `{"skill-folder":"skill_id"}` to `qoder/skill_ids.json`.

```bash
export QODER_PAT=... ALPHA_PULSE_MCP_URL=...
python qoder/provision.py models
export QODER_MODEL_RESEARCH=<lower-cost model> QODER_MODEL_DECISION=<strong model>
python qoder/provision.py plan
python qoder/provision.py apply
```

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
