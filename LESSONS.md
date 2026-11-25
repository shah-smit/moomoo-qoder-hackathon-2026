# Ten lessons from Alpha Pulse

These lessons describe the inspected local implementation, including its limitations—not verified trading performance or a certification of execution safety. Recommendations below are not applied fixes.

## 1. A backtest pass is a filter, not proof of an edge

The simulator queues close-generated signals for the next open and applies trading costs. Its evaluation splits one continuous run into training and test periods, so positions can cross the boundary; it also explicitly warns that today's chosen universe over-represents winners. Repeatedly tuning against that test period would invite overfitting. Require genuinely untouched validation, and keep a sleeve blocked when its recorded gate is missing or fails.

**Files:** [alpha_pulse/strategies.py:87–134](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/strategies.py#L87), [alpha_pulse/strategies.py:146–162](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/strategies.py#L146), [alpha_pulse/engine.py:318–324](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/engine.py#L318).

## 2. Risk authority belongs in code, not persuasive prompts

The agent-facing MCP surface exposes research and decision submissions, not order placement. Deterministic code sizes core entries and checks the resulting order before submission; a core CIO YES cannot erase hard signal failures. This is stronger than merely telling an agent to be careful. Still, inspect every execution path: technical sleeves use different sizing and explicitly exempt evidence checks, despite sharing the risk kernel.

**Files:** [alpha_pulse/server.py:23–96](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/server.py#L23), [alpha_pulse/engine.py:225–240](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/engine.py#L225), [alpha_pulse/engine.py:295–312](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/engine.py#L295), [alpha_pulse/engine.py:335–343](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/engine.py#L335).

## 3. Sizing and validation must use the same executable price

Core sizing divides the risk budget by candidate price minus stop. The engine then adds a slippage buffer to the entry limit, while the validator correctly calculates risk from that higher limit. A quantity that fits the sizing calculation can therefore fail the final check. Size using the intended execution price and retain the independent validator; do not weaken the veto to make the trade fit.

**Files:** [alpha_pulse/risk.py:76–98](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/risk.py#L76), [alpha_pulse/risk.py:132–139](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/risk.py#L132), [alpha_pulse/engine.py:295–299](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/engine.py#L295).

## 4. An uncertain order remains potential exposure

A placement exception correctly becomes UNKNOWN, but reconciliation can declare a missing order LOST after a timeout, or mark an entry CANCELLED even when cancellation raises. Those terminal labels remove the order from subsequent monitoring and exposure accounting. A timeout, omission or cancellation request is not proof that an order cannot fill. Preserve reservations and reconcile authoritative status before allowing a replacement.

**Files:** [alpha_pulse/engine.py:54–64](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/engine.py#L54), [alpha_pulse/engine.py:67–110](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/engine.py#L67).

## 5. A software stop is only as reliable as its data and execution path

Stop checks now precede bar-dependent exit logic, a useful narrow improvement. However, the cycle fetches quotes and bars before managing exits, and a missing holding quote makes portfolio construction substitute average cost for the latest price. Feed failures can therefore prevent or distort stop detection. Keep protective exits independent of research workloads, test stale and missing data, and never describe a stop level as a guaranteed fill price.

**Files:** [alpha_pulse/engine.py:44–53](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/engine.py#L44), [alpha_pulse/engine.py:188–194](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/engine.py#L188), [alpha_pulse/engine.py:440–453](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/engine.py#L440), [alpha_pulse/engine.py:505–522](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/engine.py#L505).

## 6. Different tickers are not necessarily different bets

The kernel checks ecosystem exposure, shared-driver clusters and correlation—not just individual position size. Allocation also penalizes overlap, re-ranks candidates after orders and can choose HOLD_CASH when the marginal score is insufficient. Diversification should reflect common economic drivers, not ticker count. Historical correlation remains an estimate, not protection against a new shock that affects previously unrelated holdings together.

**Files:** [alpha_pulse/risk.py:140–146](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/risk.py#L140), [alpha_pulse/engine.py:265–282](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/engine.py#L265).

## 7. Structured evidence and debate do not automatically establish truth

Triage cannot change source metadata, bull and bear reviews must cite existing evidence IDs, and CIO approval requires both reviews plus a rebuttal and invalidation. These are useful controls, but an existing ID does not prove that its claim is accurate or relevant. Agent-submitted primary-source classification uses URL prefixes, and the CIO checks text length rather than argument quality. Provenance and substantive verification still matter.

**Files:** [alpha_pulse/services.py:60–79](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/services.py#L60), [alpha_pulse/services.py:81–113](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/services.py#L81).

## 8. Tamper evidence is not tamper prevention—or an execution gate

The ledger hashes each event with its predecessor and has append-only triggers. Verification can detect broken links, but there is no external authenticated checkpoint to detect restoring an older, internally valid database. The lock is per Store instance, while append reads the head and inserts separately under autocommit. The engine cycle also does not require successful verification before trading. Integrity needs transactional writes, independent anchoring and explicit failure behavior.

**Files:** [alpha_pulse/ledger.py:18–24](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/ledger.py#L18), [alpha_pulse/ledger.py:59–103](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/ledger.py#L59), [alpha_pulse/engine.py:440–542](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/engine.py#L440).

## 9. Dry-run safety must cover every side effect

The submission method returns before placing orders in dry-run mode, and the kill path suppresses cancellations. Normal order synchronization, however, can still cancel timed-out entries without checking dry-run. A reassuring mode name is not an isolation boundary. Exercise whole cycles with fake brokers and assert that neither placement nor cancellation occurs; a green test of only the submission method would miss this defect.

**Files:** [alpha_pulse/engine.py:67–71](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/engine.py#L67), [alpha_pulse/engine.py:103–110](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/engine.py#L103), [alpha_pulse/engine.py:163–171](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/engine.py#L163).

## 10. Unattended research needs durable scheduling and realistic spending controls

Autopilot schedules triage and committee work during the US session and catches step failures so later rounds can continue. Its schedule markers live only in memory, synchronous calls can delay work, and restarting can repeat a round. Session spending is polled and cancellation is requested after reaching a cap, so budgets are best-effort rather than guaranteed ceilings. Durable job identity and reconciled usage matter as much as the schedule itself.

**Files:** [qoder/provision.py:71–95](file:///Users/smitshah/Documents/hackathon/alpha-pulse/qoder/provision.py#L71), [qoder/provision.py:185–192](file:///Users/smitshah/Documents/hackathon/alpha-pulse/qoder/provision.py#L185), [qoder/provision.py:211–245](file:///Users/smitshah/Documents/hackathon/alpha-pulse/qoder/provision.py#L211).
