---
name: valuation-and-expectations
description: Estimate what the market already expects and whether a catalyst is priced in.
---
# Valuation and Expectations

**Inputs:** candidate parts (`atr_move`, `catalyst`, `confirmation`), filings, consensus if available.
**Output:** the expectation, the gap and a confidence level.

## Procedure
1. Read `atr_move`: how far price moved since the first evidence, in units of average true range.
2. Compare results and guidance with prior guidance and consensus.
3. Note valuation against the company's own history and peers.
4. Bull: argue why reality can beat expectations. Bear: argue why it cannot.

## Failure conditions
- Consensus unavailable: say so and lower confidence.
- Do not state a fair value you cannot derive from cited inputs.

## Example
`{"symbol":"ANET","expectation_gap":"Guide raised 3 points above prior range","atr_move":1.1,"confidence":0.6}`
