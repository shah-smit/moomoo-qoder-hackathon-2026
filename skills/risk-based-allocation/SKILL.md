---
name: risk-based-allocation
description: Explain deterministic position sizing and review risks that rule-based checks may miss.
---
# Risk-Based Allocation

Sizing is code (`alpha_pulse/risk.py`). Quantity is the smallest of the risk, position, ecosystem, cash and liquidity limits.

`shares = NAV x 0.75% x drawdown multiplier x conviction x class multiplier / (entry - stop)`

## Procedure
1. Read risk state and the latest `risk_verdict` entries.
2. Look for what rules cannot see: several holdings reporting together, macro events, gap risk.
3. Record `submit_review` with `role=risk`.

## Failure conditions
- Never propose a share count or ask for a limit to be relaxed during live trading.

## Example
`{"symbol":"MU","concerns":["Reports with two other holdings this week"],"severity":"medium"}`
