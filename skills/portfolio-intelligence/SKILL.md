---
name: portfolio-intelligence
description: Assess a new idea against current holdings, shared risk drivers and the option of holding cash.
---
# Portfolio Intelligence

**Inputs:** `get_portfolio`, `list_candidates`.
**Output:** whether the idea beats cash and the weakest holding, and what it overlaps with.

## Procedure
1. Read weights by ecosystem and cluster, cash and open risk.
2. Ask what single event would hurt this holding and the existing book together.
3. Compare with the weakest current position.
4. Record `submit_review` with `role=portfolio`.

## Failure conditions
- Competition mode uses only the paper account. Personal holdings stay out of this system.

## Example
`{"symbol":"PWR","better_than_cash":true,"better_than_weakest_holding":false,"overlap":"Adds to ai_capex at 42%"}`
