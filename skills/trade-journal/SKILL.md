---
name: trade-journal
description: Read and explain the hash-chained decision ledger across a trade's full lifecycle.
---
# Trade Journal

**Inputs:** `get_decision_log(symbol)`.
**Output:** the story of one trade, from evidence to outcome.

## Lifecycle
`agent_review` → `cio_decision` → `candidate_decision` → `risk_verdict` → `order_intent` → `fill` → `trade_closed` → `post_mortem`

## Procedure
1. Pull entries for the symbol.
2. Report what was known at decision time, using timestamps.
3. Do not use later information to explain an earlier decision.
4. Verify integrity with `alpha-pulse verify`.

## Failure conditions
- Missing stages are reported as gaps, never filled in.
