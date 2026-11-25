# Alpha Pulse — judging-aligned deck outline

**12 slides. Rubric supplied by the user.** Each slide has one primary judging category; supporting themes are not double-counted. The optional 10-minute speaking plan below allocates time exactly in proportion to the weights.

| Judging category | Weight | Slides | Suggested time |
|---|---:|---|---:|
| Risk-adjusted return | 25% | 5–7 | 150 seconds: 50 per slide |
| Strategy and risk | 30% | 1–4 | 180 seconds: 45 per slide |
| Qoder usage | 30% | 8–10 | 180 seconds: 60 per slide |
| Reusability | 15% | 11–12 | 90 seconds: 45 per slide |
| **Total** | **100%** | **12 slides** | **600 seconds** |

**Evidence rules:** Source links below are verified local files. No screenshots were found; every “capture needed” is a proposed asset, not an existing image. The −3.44 momentum Sharpe and 19 November PANW committee account remain user-reported without local runtime records. Do not invent performance numbers, the PANW re-entry condition, session receipts or deployment status. Keep simulated results clearly labeled and exclude credentials and private account identifiers from captures.

## Slide 1 — Alpha Pulse: an auditable paper CIO

**Judging focus:** Strategy and risk — 30% category. **Time:** 45 seconds.

- Research confidence must not be mistaken for execution authority.
- Core flow: evidence → committee decision → deterministic sizing and risk checks → paper execution adapter.
- This is a paper-research process demonstration, not a claim of proven alpha or safe unattended trading.

**Support:** [qoder/provision.py:31–44](file:///Users/smitshah/Documents/hackathon/alpha-pulse/qoder/provision.py#L31), [alpha_pulse/server.py:23–96](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/server.py#L23), [alpha_pulse/engine.py:295–309](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/engine.py#L295), [AUDIT.md:5–11](file:///Users/smitshah/Documents/hackathon/alpha-pulse/AUDIT.md#L5). Suggested visual: a simple architecture diagram derived from these files, not a claimed runtime screenshot.

**Speaker message:** “We separate the freedom to research from the authority to execute.”

## Slide 2 — Ecosystems first; cash remains a valid position

**Judging focus:** Strategy and risk — 30% category. **Time:** 45 seconds.

- Hypothesis: a company catalyst can be under-reacted to within a strengthening investment ecosystem.
- Core score weights: ecosystem 30%, catalyst 35%, confirmation 20%, not-priced-in heuristic 15%; this is not a probability of profit.
- Penalize correlated exposure and ecosystem concentration; hold cash when marginal score is below 55.

**Support:** [config/strategy.yaml:1–33](file:///Users/smitshah/Documents/hackathon/alpha-pulse/config/strategy.yaml#L1), [alpha_pulse/signals.py:148–164](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/signals.py#L148), [alpha_pulse/engine.py:265–283](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/engine.py#L265). Suggested visual: score components beside the portfolio-adjusted cash hurdle.

**Speaker message:** “A compelling stock must still be better than doing nothing for this portfolio.”

## Slide 3 — Risk budgets constrain conviction

**Judging focus:** Strategy and risk — 30% category. **Time:** 45 seconds.

- Configured limits: 0.75% trade risk, 3% portfolio heat, 15% position weight and at least 10% cash.
- Drawdown ladder: reduce sizing at 2.5%, block entries at 4%, latch HALT at 5%; these triggers do not guarantee a maximum loss.
- CIO adjustments stay within −25 to +10 and cannot override core hard failures; technical sleeves and event trades have explicit research-policy exceptions.

**Support:** [config/risk_limits.yaml:11–28](file:///Users/smitshah/Documents/hackathon/alpha-pulse/config/risk_limits.yaml#L11), [config/risk_limits.yaml:65–70](file:///Users/smitshah/Documents/hackathon/alpha-pulse/config/risk_limits.yaml#L65), [alpha_pulse/services.py:97–113](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/services.py#L97), [alpha_pulse/engine.py:225–241](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/engine.py#L225), [AUDIT.md:176–184](file:///Users/smitshah/Documents/hackathon/alpha-pulse/AUDIT.md#L176). Suggested visual: the risk ladder with a visible “trigger ≠ guaranteed fill” note.

**Speaker message:** “Conviction can change a recommendation, but it cannot remove the risk veto.”

## Slide 4 — Safety audit: red tests, a partial fix, an explicit no-go

**Judging focus:** Strategy and risk — 30% category. **Time:** 45 seconds.

- The audit identified 25 findings, including ambiguous cancellations, duplicate sells, missed protection and ledger-integrity gaps.
- Partial F07 fix: stop checking now precedes the bars requirement; upstream failures can still prevent protective execution.
- F02, F03, F10, F13, F25 and F18 remain failing regressions; documentation and red tests are not remediation or unattended-safety approval.

**Support:** [AUDIT.md:42–74](file:///Users/smitshah/Documents/hackathon/alpha-pulse/AUDIT.md#L42), [AUDIT.md:296–303](file:///Users/smitshah/Documents/hackathon/alpha-pulse/AUDIT.md#L296), [alpha_pulse/engine.py:177–194](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/engine.py#L177), [tests/test_audit_regressions.py:128–259](file:///Users/smitshah/Documents/hackathon/alpha-pulse/tests/test_audit_regressions.py#L128), [JUDGE_QA.md:73–79](file:///Users/smitshah/Documents/hackathon/alpha-pulse/JUDGE_QA.md#L73). Capture needed: the six-failure terminal summary, clearly labeled fake-broker/in-memory tests; do not present the earlier green baseline as the current full-suite result.

**Speaker message:** “We show the failing boundaries rather than hide them behind a green baseline.”

## Slide 5 — Judge returns against alternatives, not a standalone P&L

**Judging focus:** Risk-adjusted return — 25% category. **Time:** 50 seconds.

- Present verified paper return, Sharpe, drawdown, sessions and closed-trade count over a stated measurement window.
- Compare the main book with SPY, equal-weight stocks and the rules-only shadow book; disclose their differing sizing and execution assumptions.
- No verified local performance export is available for this outline: leave numerical results out rather than substitute synthetic rehearsal data or claim agent-generated alpha.

**Support:** [alpha_pulse/analytics.py:14–67](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/analytics.py#L14), [alpha_pulse/engine.py:392–425](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/engine.py#L392), [alpha_pulse/server.py:182–195](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/server.py#L182). Capture needed: a reconciled paper-performance dashboard or exported comparison table showing date range, data mode and sample size. Until available, present the measurement design—not an empty chart or invented figures.

**Speaker message:** “We measure against alternatives and disclose the sample; the architecture alone does not prove returns.”

## Slide 6 — A losing momentum sleeve must stay gated

**Judging focus:** Risk-adjusted return — 25% category. **Time:** 50 seconds.

- User-reported momentum test Sharpe is −3.44, which fails the configured minimum of +0.50; the underlying report is still needed.
- `enabled: true` is not permission to trade: the engine also requires a stored passing gate, and a missing gate blocks entries.
- Other gate conditions include at least 15 test trades, positive train Sharpe, profit factor ≥1.10 and test drawdown ≤6%; a pass still does not prove an edge.

**Support:** [config/strategy.yaml:68–90](file:///Users/smitshah/Documents/hackathon/alpha-pulse/config/strategy.yaml#L68), [alpha_pulse/strategies.py:146–162](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/strategies.py#L146), [alpha_pulse/engine.py:318–324](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/engine.py#L318). Capture needed: the actual backtest report with train/test metrics and split date, plus the stored gate status. Code verifies rejection logic, not the claimed live state.

**Speaker message:** “The rule rejects −3.44 instead of explaining it away; the runtime report must substantiate that number.”

## Slide 7 — PANW: a positive thesis can still receive WAIT

**Judging focus:** Risk-adjusted return — 25% category. **Time:** 50 seconds. **Secondary theme:** Qoder decision quality, not additional rubric allocation.

- User-reported 19 November committee: bull supported PANW; bear opposed gap-chasing.
- CIO chose WAIT with a stated re-entry condition; the exact wording is unavailable locally and must not be replaced with an invented price trigger.
- The reported total was approximately two credits; this illustrates decision restraint, not verified savings, avoided losses or investment outperformance.

**Support:** [JUDGE_QA.md:53–55](file:///Users/smitshah/Documents/hackathon/alpha-pulse/JUDGE_QA.md#L53) records the user-reported account and its limitations; [alpha_pulse/services.py:81–113](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/services.py#L81) stores reviews/decisions, while [alpha_pulse/engine.py:225–241](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/engine.py#L225) applies the core WAIT veto. Capture needed: actual dated bull/bear reviews, CIO WAIT with its exact condition, and corresponding session-usage receipts. Without them, label the entire case “user-reported; not independently verified.”

**Speaker message:** “This reported case demonstrates restraint, not proof that waiting made money.”

## Slide 8 — Qoder provides structured disagreement, not an order button

**Judging focus:** Qoder usage — 30% category. **Time:** 60 seconds.

- The roster defines specialist roles, model selections and reusable research-skill assignments for bull, bear and CIO work.
- Provisioning grants role-specific MCP capabilities for evidence, reviews and decisions; the Alpha Pulse tool surface contains no order-placement tool.
- The budgeted committee runs bear first, then bull and CIO; opposition with confidence ≥0.80 stops the sequence early rather than forcing consensus.

**Support:** [agents/roster.yaml:49–70](file:///Users/smitshah/Documents/hackathon/alpha-pulse/agents/roster.yaml#L49), [agents/roster.yaml:118–135](file:///Users/smitshah/Documents/hackathon/alpha-pulse/agents/roster.yaml#L118), [qoder/provision.py:31–52](file:///Users/smitshah/Documents/hackathon/alpha-pulse/qoder/provision.py#L31), [qoder/provision.py:177–191](file:///Users/smitshah/Documents/hackathon/alpha-pulse/qoder/provision.py#L177). Suggested visual: role → allowed tools → recorded output. Capture needed only if demonstrating actual cloud configuration; do not imply roster code proves deployed permissions.

**Speaker message:** “Qoder contributes structured disagreement while deterministic code retains execution authority.”

## Slide 9 — Autopilot schedules research; it does not certify trading safety

**Judging focus:** Qoder usage — 30% category. **Time:** 60 seconds.

- US-session plan: triage starts at 09:45 ET, repeats hourly through 14:45, and makes the committee due ten minutes after each triage starts.
- Market-hour checks and exception isolation support repeated rounds; fake-clock checks cover six pairs, a failed step and Sunday inactivity.
- Synchronous jobs can delay starts and in-memory schedule markers can repeat work after restart; scheduling tests do not prove a running deployment or safe unattended execution.

**Support:** [qoder/provision.py:195–229](file:///Users/smitshah/Documents/hackathon/alpha-pulse/qoder/provision.py#L195), [tests/test_system.py:657–676](file:///Users/smitshah/Documents/hackathon/alpha-pulse/tests/test_system.py#L657), [JUDGE_QA.md:65–67](file:///Users/smitshah/Documents/hackathon/alpha-pulse/JUDGE_QA.md#L65). Suggested visual: the intended intraday timeline. Capture needed: timestamped scheduler logs; distinguish fake-clock evidence from any subsequently verified operational run.

**Speaker message:** “We verified research orchestration, not certified an unattended trading service.”

## Slide 10 — Credits are an engineering constraint

**Judging focus:** Qoder usage — 30% category. **Time:** 60 seconds.

- Manual committee defaults: six credits/run and twelve/day, with bear/bull/CIO session caps of 1.5/1.5/2.5; manual triage defaults to 1.5.
- Autopilot uses different limits: five credits per triage, forty per committee run and a shared recorded daily ceiling of 150.
- Meter session usage, poll every four seconds and request cancellation at the cap or timeout; compact packets and early rejection save work, but lag and concurrency mean these are not hard billing guarantees.

**Support:** [qoder/provision.py:71–95](file:///Users/smitshah/Documents/hackathon/alpha-pulse/qoder/provision.py#L71), [qoder/provision.py:124–145](file:///Users/smitshah/Documents/hackathon/alpha-pulse/qoder/provision.py#L124), [qoder/provision.py:149–197](file:///Users/smitshah/Documents/hackathon/alpha-pulse/qoder/provision.py#L149), [tests/test_system.py:518–548](file:///Users/smitshah/Documents/hackathon/alpha-pulse/tests/test_system.py#L518). Suggested visual: manual versus autopilot budget table. Capture needed: actual usage receipts for any claimed spend, including the PANW example.

**Speaker message:** “We budget work and meter usage, while being explicit that polling caps are not provider-enforced guarantees.”

## Slide 11 — Reuse the boundaries, not a one-off prompt

**Judging focus:** Reusability — 15% category. **Time:** 45 seconds.

- Strategy, risk limits, universe and sources are separate configuration inputs, combined into a reproducible configuration hash.
- A broker protocol separates execution adapters from engine logic and supports fake implementations for regression testing.
- Agent roles, tool permissions and skill assignments are provisioned from the roster rather than embedded in a single conversation.

**Support:** [alpha_pulse/config.py:50–66](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/config.py#L50), [alpha_pulse/brokers/base.py:12–17](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/brokers/base.py#L12), [tests/test_audit_regressions.py:46–102](file:///Users/smitshah/Documents/hackathon/alpha-pulse/tests/test_audit_regressions.py#L46), [qoder/provision.py:35–52](file:///Users/smitshah/Documents/hackathon/alpha-pulse/qoder/provision.py#L35). Suggested visual: configuration, research contracts, engine and adapter as separate modules; do not imply an untested replacement adapter is plug-and-play safe.

**Speaker message:** “The reusable asset is the separation of strategy, risk, execution and agent contracts.”

## Slide 12 — Reproducible hand-off, with honest limits

**Judging focus:** Reusability — 15% category. **Time:** 45 seconds.

- The exporter can package orders/fills, trades, NAV, evidence, rejected outcomes and the decision ledger with a hashed manifest; those artifacts still need to be produced from verified results.
- Keep synthetic rehearsal separate from paper records, and include the audit, source-linked Q&A and known-failing regression cases in the hand-off.
- Disclose the documented outside-Qoder starter provenance and actual Qoder contributions; unresolved execution and ledger defects remain release blockers, not hidden future work.

**Support:** [alpha_pulse/analytics.py:86–105](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/analytics.py#L86), [alpha_pulse/cli.py:55–59](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/cli.py#L55), [README.md:57–59](file:///Users/smitshah/Documents/hackathon/alpha-pulse/README.md#L57), [AUDIT.md:296–303](file:///Users/smitshah/Documents/hackathon/alpha-pulse/AUDIT.md#L296). Capture needed: an actual sanitized export manifest and bundle listing once available; hashes establish file consistency, not tamper-proof provenance or validated profitability.

**Speaker message:** “Reuse the architecture and reproduce the evidence; a research hand-off is not production approval.”
