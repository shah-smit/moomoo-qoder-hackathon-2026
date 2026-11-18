# Strategy and risk

## Thesis
When an ecosystem gains relative strength, a company catalyst confirmed by independent sources may be under-reacted to for several sessions. We enter only when price and volume confirm and the move is not already largely priced in. This is a hypothesis under test, not a proven edge.

## Score
`30% ecosystem + 35% catalyst + 20% confirmation + 15% not priced in`

A YES needs score 60 or more, ecosystem 50 or more, catalyst 40 or more, price above its 20-day average and a move under 3 ATR since first evidence. The CIO can adjust the score from -25 to +10. A trade must also beat a cash hurdle after correlation and concentration penalties.

## The strategy is invalidated when
- Ecosystem relative strength falls below the exit threshold.
- A primary source contradicts the catalyst.
- Price reaches the structural stop.
- The trade makes no progress within four sessions.
- After 10 closed trades, the rules book trails SPY by more than 3%.

## Limits (`config/risk_limits.yaml`)
| Control | Limit |
|---|---:|
| Positions | 8 |
| Single position | 15% NAV |
| Trade risk | 0.75% NAV |
| Total open risk | 3% NAV |
| Ecosystem | 35% NAV |
| Shared-driver cluster | 50% NAV |
| Cash floor | 10% NAV |
| ADV participation | 1% |
| New entries | 3 per day |
| Earnings blackout | 2 days |
| Instruments | Long US shares only |

## Drawdown response
| Trigger | Response |
|---|---|
| 2.5% from peak | New sizing halves |
| 4% from peak | No new entries |
| 1.5% daily loss | No new entries that day |
| 5% from peak | Cancel orders, flatten, latch until a human reset |
| Stale quotes, unknown position or unresolved order | Safe mode, no new entries |

Stops are software stops and gaps can pass through them, so realised loss can exceed the planned level.

## Agent boundary
Agents can submit evidence, reviews, decisions, post-mortems and proposals. They cannot place orders, set quantity, alter limits or reset the kill switch. External text is treated as untrusted data.

## Kickoff rules applied
These come from the kickoff slides. Confirm them against the official paper-trading rules page.

- Eligible instruments: share price at least US$1 and market cap at least US$500M.
- At least 3 distinct tickers, 40% single-asset cap, 200 orders a day.
- Return is judged by Sharpe ratio, so the system includes a rule-based ETF sleeve across growth, cyclical and defensive groups. Set `etf_sleeve.enabled: false` in `config/strategy.yaml` to remove it.
- New entries stop at 14:30 ET on 25 Nov and 11:30 ET on 27 Nov. Positions flatten at 15:40 ET and 12:40 ET respectively.
- Entries and exits run in regular hours. Extended-hours stop breaches are logged and handled at the next regular open.
