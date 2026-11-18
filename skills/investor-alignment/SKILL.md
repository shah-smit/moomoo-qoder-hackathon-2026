---
name: investor-alignment
description: Test a thesis against insider activity, filings and institutional positioning without copying investors.
---
# Investor Alignment

**Inputs:** a symbol and its thesis.
**Output:** `support`, `challenge` or `none`, with the data's as-of date.

## Procedure
1. Check Form 4 insider activity and 13D/13G filings. Separate open-market trades from planned sales and grants.
2. Use 13F data with care: it is quarterly and delayed, and it omits shorts.
3. Compare the investors' likely entry with today's price.
4. Record `submit_review` with `role=investor_alignment`.

## Failure conditions
- Never output a buy signal from positioning alone.
- Missing as-of date: return `none`.

## Example
`{"symbol":"VST","signal":"challenge","as_of":"2026-09-30","note":"Largest holders trimmed last quarter"}`
