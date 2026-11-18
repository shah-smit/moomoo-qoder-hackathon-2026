---
name: catalyst-to-stock-mapping
description: Trace a verified catalyst to first-order and second-order listed beneficiaries inside the tradable universe.
---
# Catalyst-to-Stock Mapping

**Inputs:** one evidence item, the universe in `config/universe.yaml`.
**Output:** beneficiaries, each with mechanism, order (1 or 2) and what would disprove the link.

## Procedure
1. State the economic chain in one sentence.
2. Find who receives revenue or margin from it, then who supplies them.
3. Keep only tradable names. Overseas read-through names such as MLCC makers remain signals.
4. Prefer links with disclosed exposure over inferred links.

## Failure conditions
- The link needs more than two inferential steps.
- Exposure is immaterial to the company's revenue.

## Example
`{"driver":"Data-centre power demand","symbol":"VRT","order":1,"mechanism":"Sells power and cooling systems","disproved_by":"Orders flat despite rising capex"}`
