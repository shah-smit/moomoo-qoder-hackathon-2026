---
name: ecosystem-intelligence
description: Rank investment ecosystems and explain whether strength comes from fundamentals or only price.
---
# Ecosystem Intelligence

**Inputs:** `get_market_view` scores, stored evidence.
**Output:** strongest and weakening ecosystems, with the reason for each change.

## Procedure
1. Read score, relative strength against SPY and breadth.
2. Compare with evidence: did demand, pricing, policy or capacity actually change?
3. Label each move `fundamental`, `flow` or `unclear`.
4. Note shared drivers. AI infrastructure, power, nuclear and enterprise AI often depend on one capex cycle.

## Failure conditions
- Price strength with no evidence is reported as `flow`, not as a thesis.
- Narrow leadership (low breadth) must be stated.

## Example
`{"ecosystem":"nuclear_energy","direction":"up","driver":"fundamental","note":"New power contracts, breadth 80%"}`
