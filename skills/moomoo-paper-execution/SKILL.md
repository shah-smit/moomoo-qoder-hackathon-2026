---
name: moomoo-paper-execution
description: Connect deterministic trading code to Moomoo paper accounts with structural guards against real-account access.
---
# Moomoo Paper Execution

This skill is for developers. Agents never execute orders.

## Procedure
1. `moomoo auth login --no-browser`, or configure the competition MCP.
2. `moomoo sim account list --format json`, then set `AP_SIM_ACCOUNT_ID`.
3. `alpha-pulse preflight`. It reads balances, positions, orders and a quote, and places nothing.
4. For MCP, run `alpha-pulse discover` and map tool names through `AP_MCP_TOOL_MAP` if they differ.
5. Start the engine only after preflight and tests pass.

## Rules
- Always pass the account and `--market US`. The CLI default market is HK.
- Only `moomoo sim`, `snapshot` and `kline` can be built by the gateway.
- Each order carries a client reference in its remark for crash recovery.
- An unknown order state is never resubmitted.

## Failure conditions
- Account not in the simulated list: stop.
- Unknown broker position: safe mode, no new entries.
