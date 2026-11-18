---
name: cio-performance-review
description: Attribute trading results, classify mistakes and test whether rejected trades were correctly rejected.
---
# CIO Performance Review

**Inputs:** `get_performance`, closed trades, shadow outcomes.
**Output:** what worked, what failed, wrong rejections, and proposals for human review.

## Procedure
1. Compare Alpha Pulse with SPY, equal-weight and rules-only books.
2. Classify each loss: research, valuation, timing, signal, risk_management, execution or market_shock.
3. Check rejected trades at 1, 3 and 5 sessions, net of SPY.
4. Record `submit_post_mortem`. Put ideas into `propose_parameter_change`.

## Failure conditions
- Do not claim edge from a small sample.
- Do not recommend a change from one trade.
