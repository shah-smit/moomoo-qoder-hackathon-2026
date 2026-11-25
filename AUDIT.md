# Trading safety audit

Date: 2026-11-19. Scope: current working tree, including pre-existing uncommitted changes. Primary review: `alpha_pulse/risk.py`, `alpha_pulse/engine.py`, `alpha_pulse/brokers/moomoo.py`, and `alpha_pulse/ledger.py`; related callers and tests were inspected where necessary.

## Verdict

**Do not treat this engine as execution-safe yet, even for unattended paper trading.** Its central risk checks are substantial, but order-lifecycle accounting can discard unresolved exposure, send duplicate sells, and stop observing fills. Stops depend on a polling loop that can be blocked by unrelated data failures. The ledger detects some edits, but neither prevents rollback nor gates trading on integrity.

**No actual real-account access was demonstrated.** The normal CLI builders use `sim`, and the MCP gateway rejects ordinary real-trading tool names. Paper assertions nevertheless have validation weaknesses described below; these are not evidence that the current normal route executes real trades.

This is a report-only audit. No implementation, configuration, or test files were changed. Proposed fixes below are recommendations, not applied or validated patches. All reproductions used synthetic data, fake brokers/transports, and in-memory databases; no account was accessed and no broker order was placed or cancelled.

## Test execution

The requested command was attempted before the audit: `python -m pytest -q` failed because `python` was not on PATH. `python3 -m pytest -q` also failed because that interpreter lacked pytest. An isolated uv dependency environment was then used, without creating a project virtual environment or changing requirements.

Before writing this report:

```sh
PYTHONDONTWRITEBYTECODE=1 PYTEST_ADDOPTS='-p no:cacheprovider' \
  uv run --no-project --with-requirements requirements.txt python -m pytest -q
```

Result: **70 passed, 1 failed, 1 warning**. The failure was `test_rss_and_inbox`: HTTPX rejected an inherited proxy-exclusion pattern with `InvalidURL: Invalid port: ':1]'` while constructing a client. No network request was needed to trigger it.

With valid proxy exclusions supplied only to the test process:

```sh
NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1 \
  PYTHONDONTWRITEBYTECODE=1 PYTEST_ADDOPTS='-p no:cacheprovider' \
  uv run --no-project --with-requirements requirements.txt python -m pytest -q
```

Before-report result: **71 passed, 1 warning in 92.39 seconds**. The warning is a Starlette/HTTPX deprecation warning. The environment override is not an application fix and does not hide a failing safety regression test.

After-report result with the same process-local proxy exclusions: **71 passed, 1 warning in 92.63 seconds**. A second after-report run with the inherited environment again produced **70 passed, 1 failed, 1 warning in 92.59 seconds**, with the same HTTPX proxy-pattern failure. Thus both before/after comparisons are unchanged. No proposed source fix was applied, so there is no claim that these tests validate the recommendations.

Final worktree review found only this report newly added by the audit; the pre-existing tracked diff and staged diff retained their original SHA-256 fingerprints.

Additional checks were executed as inline Python fault-injection scripts, not saved as new test files. Results below distinguish reproduced behavior from static analysis and external-contract assumptions.

## Findings

Severity: **Critical** means an ordinary execution failure can cause duplicate orders or release uncertain exposure; **High** means a material risk/stop/integrity control can fail; **Medium** means a narrower correctness defect or a qualified trust-boundary weakness.

### F01 — Critical: an ambiguous submission does not reserve exposure in the current cycle

**Locations:** [alpha_pulse/engine.py:67-85](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/engine.py#L67), `engine.py:151-160`, `engine.py:304-307`, `engine.py:346-348`, `engine.py:382-384`.

**Failure scenario:** The broker accepts an order but its response times out. `_submit` records `UNKNOWN` and returns `False`; callers update cash, pending exposure, references, symbol locks and daily counts only on success. Further orders in the same cycle therefore use the pre-submission portfolio. A halt sell followed by a stop sell can both sell the full holding because the first ambiguous sell did not lock the symbol.

**Reproduced:** With four entries already counted, four more accepted-then-timeout buys were sent, totaling $40,040 in one ecosystem, while in-memory reserved value remained $0 and the daily count remained four. The ecosystem cap is 35% of $100,000. Two separate 100-share sells were also sent against 100 shares after the first response was lost.

**Minimal fix:** Reserve quantities, cash, symbol and daily counters atomically before sending, including for `PENDING` and `UNKNOWN`; release only after authoritative rejection/cancellation/fill reconciliation. Return an explicit ambiguous outcome and stop further entry allocation in that cycle. Exit reservations must survive ambiguity without blocking investigation/reconciliation.

### F02 — Critical: a cancel request is treated as a confirmed terminal cancellation

**Locations:** [alpha_pulse/engine.py:99-110](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/engine.py#L99), `engine.py:165-171`; [alpha_pulse/brokers/moomoo.py:133-134](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/brokers/moomoo.py#L133), `brokers/moomoo.py:236-237`.

**Failure scenario:** An entry ages past 300 seconds. `cancel` raises, but `_sync_orders` still writes `CANCELLED`. Even a successful cancel response may only acknowledge the request, not exclude a racing fill. Terminal rows are never synchronized again. `_kill` likewise releases the symbol immediately after requesting cancellation, potentially placing another sell while an earlier sell remains executable.

**Reproduced:** A failed cancellation produced local `CANCELLED`; a subsequent broker fill of all 100 shares was ignored and local `filled_qty` stayed zero. Fake transport-success responses containing `success:false` were also accepted by both gateway cancellation paths.

**Minimal fix:** Use a nonterminal `CANCEL_PENDING` state. Validate the API response, retain reservations, and reconcile cumulative fills until the broker confirms a terminal state. After cancelling exits, refresh actual positions and outstanding sell quantities before replacing them. Exceptions must never manufacture a terminal status.

### F03 — Critical: missing from a list becomes LOST, allowing an uncertain order to be replaced

**Locations:** [alpha_pulse/engine.py:87-98](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/engine.py#L87), `engine.py:141-149`, `engine.py:467`; [alpha_pulse/brokers/moomoo.py:124-125](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/brokers/moomoo.py#L124), `brokers/moomoo.py:226-227`, `brokers/moomoo.py:270-280`.

**Failure scenario:** A live order is absent from an eventually consistent, incomplete or malformed list for five minutes. It becomes `LOST`, leaves risk reservations, and is no longer queried. Only `UNKNOWN` contributes an unresolved-order safe-mode issue. Exit references explicitly permit another submission after `LOST`. History requests fetch one 100-row page and discard pagination, so a restart can miss an older filled/cancelled order too.

**Reproduced:** An omitted 100-share stop sell became `LOST`, and another 100-share sell was accepted under a new reference. This is not proof that the first sell was cancelled. Pagination handling is absent by inspection.

**Minimal fix:** Absence is unresolved, not terminal. Keep the order reserved and block new risk; query by broker ID/client reference and exhaust relevant history pagination. Permit a replacement only after authoritative proof that the prior order cannot execute. Do not rely on broker remarks being broker-enforced idempotency keys.

### F04 — High: partial buys lose their unfilled exposure and over-reserve cash

**Locations:** [alpha_pulse/engine.py:44-64](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/engine.py#L44); [alpha_pulse/models.py:152-155](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/models.py#L152); [alpha_pulse/risk.py:85-94](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/risk.py#L85), `risk.py:136-145`.

**Failure scenario:** One share of a 150-share buy fills. Because the symbol is now held, `_portfolio` omits the working buy from `pending`. Concentration and heat see only one share, not the remaining 149 executable shares. Meanwhile `open_buy_value` reserves all 150 shares even though cash already reflects the filled share. A pending and held position cannot simply share a dictionary key either: `risk_book` overwrites the former with the latter.

**Reproduced:** A 1/150 fill counted one share in the risk book but reserved $15,000 rather than the remaining $14,900 at a $100 limit.

**Minimal fix:** Aggregate held exposure plus each buy's remaining `qty - filled_qty` per symbol for concentration/heat; reserve cash only for unfilled quantity. Count positions by distinct symbol, not by order. Add partial-fill tests for cash, heat and ecosystem/cluster caps.

### F05 — High: reconciliation ignores external orders and quantity mismatches, and can delete stops

**Locations:** [alpha_pulse/engine.py:87-92](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/engine.py#L87), `engine.py:136-139`, `engine.py:462-467`, `engine.py:539-544`; [alpha_pulse/risk.py:174-182](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/risk.py#L174).

**Failure scenario:** A manually placed working order appears at the broker but not locally; synchronization iterates only local orders, so the external order consumes no reservation or symbol lock. A manual increase in an already tracked holding also does not produce a mismatch: the check compares symbol presence, not quantities. The actual `reconcile` function is unused. Worse, one empty position response—or a fill reported before the position endpoint catches up—causes `_clean_positions` to delete stop/thesis metadata. When the holding reappears, its stop becomes zero and normal exit management skips it.

**Reproduced:** An external working 100-share buy yielded no open-order symbols or reserved cash. After an empty position snapshot, a reappearing holding had `stop == 0`.

**Minimal fix:** Reconcile broker orders in both directions, compare positions with an expected quantity book derived from fills, and freeze new risk on unexplained orders/quantity differences. Do not delete protection metadata until confirmed flat using reconciled order/fill/position state. Recover metadata from entry history when needed; quantity or stop uncertainty must be explicit, not silently defaulted.

### F06 — High: the kill switch omits partial orders and does not retry failed cancellations

**Locations:** [alpha_pulse/engine.py:151-174](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/engine.py#L151), `engine.py:480-485`.

**Failure scenario:** A buy is `PARTIAL` when HALT activates. `_kill` cancels only `OPEN`, `PENDING`, and `UNKNOWN` orders with IDs. The partial buy remains working; `_exit` then refuses liquidation because that symbol has an open order. If an initial cancellation fails, subsequent latched cycles call only `_exit`, not `_kill`, so they do not retry cancellation. A stuck partial sell is especially persistent because the ordinary timeout cancellation applies only to entries.

**Reproduced:** A 25/100 partial buy produced neither a cancellation nor a liquidation during `_kill`.

**Minimal fix:** Persist the halt before performing external work. On every halted cycle, reconcile/cancel every potentially live risk-increasing order, including `PARTIAL` and cancel-pending orders; resolve missing IDs by reference. Retry cancellation safely and flatten confirmed residual exposure after accounting for outstanding sells. Do not equate a cancellation request with completion (F02).

### F07 — High: missing historical data or an unrelated data failure disables stops and kill processing

**Locations:** [alpha_pulse/engine.py:177-208](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/engine.py#L177), `engine.py:435-448`, `engine.py:453-461`, `engine.py:500-513`, `engine.py:525-526`; [alpha_pulse/market.py:103-111](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/market.py#L103); [alpha_pulse/cli.py:105-116](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/cli.py#L105).

**Failure scenario:** A held stock has a valid current quote below its stored stop but historical bars fail: `_manage_exits` returns before testing the stop. Separately, batch quotes, all-universe historical loading, and candidate calculations occur before normal stops; a failure or many slow retries delays or aborts protection. A quote exception occurs even before a manual kill is latched. An order-history failure also returns before stops. Broker reads at line 526 escape the earlier error handler.

**Reproduced:** Quote $90, stop $94, no bars produced zero exit orders. A quote timeout aborted a cycle before persisting a pending manual kill. Continuous CLI mode catches the error and sleeps; `once` exits with the exception. Neither is a protective exit.

**Minimal fix:** Separate a bounded protection pass from research/all-universe data collection. Persist manual halt intent first; evaluate simple stored stops using fresh held-symbol quotes without requiring bars, indicators or evidence. Contain optional data failures and keep reconciliation uncertainty explicit. Where broker capabilities permit, use reconciled broker-native protective orders; a polling-only design cannot protect during process/network outages.

### F08 — High: freshness checks use invented or frozen time, and bar age is not enforced

**Locations:** [alpha_pulse/market.py:91-100](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/market.py#L91); [alpha_pulse/engine.py:436-448](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/engine.py#L436), `engine.py:249-252`, `engine.py:470`; [alpha_pulse/risk.py:118-119](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/risk.py#L118); [config/risk_limits.yaml:57-59](file:///Users/smitshah/Documents/hackathon/alpha-pulse/config/risk_limits.yaml#L57).

**Failure scenario:** An old broker snapshot is timestamped with local receipt time, so it passes the 120-second rule. `self.now` is captured before potentially lengthy bar retrieval and remains the clock for entry-window and quote-age decisions. A cycle begun before the cutoff can submit well afterward using a negative or artificially small quote age. Future timestamps also pass because only an upper age bound is checked. `max_bar_age_days` is configured but never enforced.

**Reproduced:** A fake snapshot carrying yesterday's timestamp became `Quote.ts == now`. A quote timestamp one day in the future passed the full entry verdict. Source timestamp field availability/format must be verified against the actual broker contract.

**Minimal fix:** Parse an authoritative source timestamp and track receipt time separately; if freshness cannot be established, fail closed for entries. Refresh the clock and quote immediately before submission, permit only bounded clock skew, and recheck the market/entry window. Enforce the configured last-completed-bar age. Do not solve stale data by relabeling it with current time.

### F09 — High: two engine processes can each pass risk checks against the same capacity

**Locations:** [alpha_pulse/engine.py:260-307](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/engine.py#L260), `engine.py:435-464`; [alpha_pulse/cli.py:94-110](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/cli.py#L94); [alpha_pulse/ledger.py:63-70](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/ledger.py#L63).

**Failure scenario:** An operator runs `once` while `run` is active, or a deployment overlaps two engines. Both read four entries today and each submits a different fifth symbol, resulting in six entries. Portfolio heat and cash have the same check-then-act race. A unique `client_ref` protects only identical references, not aggregate risk or different-purpose sells. Its collision raises an uncaught insert error rather than resolving the competing submission.

**Reproduced:** Two engine instances with snapshots showing four prior entries each accepted a different additional entry, producing six total in a deterministic interleaving without a reference collision. Static call-path review found no account-scoped process lock or transactional risk reservation. The SQLite lock is per `Store`, not an engine ownership lock.

**Minimal fix:** Enforce one execution owner per account with a process lock/lease for the supported deployment topology, and make risk-check-plus-reservation atomic. Retain durable reference uniqueness, but handle collisions as reconciliation events rather than sending again or crashing the cycle. Separate databases must not allow two owners for the same account.

### F10 — High: dry-run can cancel existing broker orders

**Locations:** [alpha_pulse/engine.py:69-71](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/engine.py#L69), `engine.py:103-108`, `engine.py:453`, `engine.py:539-542`; [tests/test_system.py:381-387](file:///Users/smitshah/Documents/hackathon/alpha-pulse/tests/test_system.py#L381).

**Failure scenario:** `once --dry-run` opens a populated live-paper database containing an old working entry. `_submit` is guarded, but `_sync_orders` is not: it sends the timeout cancellation. Dry-run also persists other normal-cycle state. The existing test begins with an empty broker/order book, so it cannot detect this.

**Reproduced:** An engine with `dry_run=True` cancelled broker order `B1` during `_sync_orders`.

**Minimal fix:** Use a read-only execution adapter in dry-run that prohibits both place and cancel, and avoid applying hypothetical state changes to the execution database. Add a populated-book dry-run test covering old, partial and unknown orders.

### F11 — High: a filled exit reference prevents another necessary exit of the same kind that day

**Locations:** [alpha_pulse/engine.py:141-155](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/engine.py#L141); [alpha_pulse/risk.py:169](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/risk.py#L169).

**Failure scenario:** A position entered yesterday stops out today. The engine may re-enter today because today's entry reference is unused. If that new position also hits its stop, `_ref` returns the already-filled daily `STO` reference; risk rejects it as a duplicate. A new late-arriving lot after an earlier kill liquidation has the same issue. Existing logic only advances the suffix when all earlier attempts were lost/failed/cancelled.

**Reproduced:** With a filled daily stop reference and a remaining holding, `_exit` refused to submit the stop.

**Minimal fix:** Make exit identity specific to the position lifecycle and persisted exit intent, not just symbol/date/purpose. Allocate a new sequence for a genuinely new residual/new position only after reconciling all earlier exits; unresolved attempts must retain their identity. Optionally enforce an explicit same-session re-entry prohibition if that is the intended strategy.

### F12 — Medium: extended-hours stop breaches are promised for the open but never consumed

**Locations:** [alpha_pulse/engine.py:494-498](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/engine.py#L494), `engine.py:177-218`.

**Failure scenario:** At 08:00 ET a stock trades below its stop. The ledger records `action: exit at regular open` and sets an `ext_breach` key. By 09:30 the price recovers above the stop, so normal exit logic leaves it held. There is no consumer of those keys, including keys from the previous post-market session.

**Evidence:** All `ext_breach` references only deduplicate/write the notification; no open-time execution path reads the pending breach.

**Minimal fix:** If a breach commits the strategy to exiting, persist a pending exit keyed to the position lifecycle and consume it at the next eligible regular session, clearing it only on confirmed closure. If recovery is intended to cancel the obligation, change the policy and ledger wording explicitly rather than claiming an exit will occur.

### F13 — Medium: sizing uses a different price from the order, causing avoidable risk vetoes

**Locations:** [alpha_pulse/risk.py:76-98](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/risk.py#L76), `risk.py:131-135`; [alpha_pulse/engine.py:290-294](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/engine.py#L290).

**Failure scenario:** With $100,000 NAV, price $100 and stop $94, `size_entry` returns 125 shares for a $750 risk budget. The actual limit is then raised to $100.10, increasing risk to $762.50. The risk kernel correctly rejects it, but the allocator never resizes; a valid 122-share trade is missed. Position/cash caps can similarly become invalid after buffering and rounding. When a discounted sizing budget binds, the buffered order can exceed that smaller target while remaining below the global risk ceiling.

**Reproduced:** The configured example produced quantity 125 followed by a `trade_risk` veto.

**Minimal fix:** Compute the final rounded limit first and use that exact price consistently for stop distance, notional caps, cash reservation, sizing and the verdict. Size down to the effective budget before submitting; retain the final independent verdict.

### F14 — High: alternate entry paths bypass documented evidence and sizing controls

**Locations:** [alpha_pulse/risk.py:35](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/risk.py#L35), `risk.py:82-84`, `risk.py:135`, `risk.py:154-156`; [alpha_pulse/engine.py:334-338](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/engine.py#L334), `engine.py:368-373`.

**Failure scenario:** The risk context documents evidence exemption as ETF-only, but technical sleeves set it for ordinary stocks, and event entries set it unconditionally. The final risk verdict trusts the boolean instead of deriving an allowed exception from instrument/strategy policy. Technical sleeve sizing also omits the classification and unknown-earnings multipliers used by `size_entry`; an unknown-earnings stock can receive the full sleeve allocation while still passing the global 0.75% trade-risk cap. Event context substitutes assumed liquidity, capitalization and a fixed 30 days to earnings for observed values.

**Reproduced:** A normal LLY stock intent with zero independent/primary sources and no evidence age passed when `evidence_exempt=True`. The sleeve/event assignments and alternate size calculations are explicit code paths, not a hypothetical external call to a private method.

**Minimal fix:** Make permitted strategy-specific exceptions explicit in the risk policy and derive them inside the kernel from a validated strategy identity. Apply shared classification/unknown-event discounts to every sizing route unless the mandate explicitly approves a different rule. Validate observed event constraints rather than labeling assumptions as measured checks. Existing technical/event behavior appears intentional; the defect is that the purported universal risk contract does not express or enforce those exceptions.

### F15 — Medium: incremental fills use the cumulative average price, corrupting realized P&L

**Locations:** [alpha_pulse/engine.py:99-101](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/engine.py#L99), `engine.py:112-125`, `engine.py:133-134`.

**Failure scenario:** Sell 50 shares at $100, then another 50 at $110. The second broker snapshot reports 100 filled at cumulative average $105. The engine records the second 50-share increment at $105 instead of $110. With entry $90, realized P&L is understated by $250. Fill/slippage evidence and trade classification are also wrong; the existing stored prior `avg_fill` is not used.

**Reproduced:** The ledger reported $1,250 total P&L instead of $1,500.

**Minimal fix:** Compute incremental execution value as `new_filled * new_avg - old_filled * old_avg`, then divide by the positive quantity delta, or consume broker execution IDs/prices directly. Keep position cost basis separate from incremental execution prices. Reject inconsistent/regressing cumulative snapshots instead of moving the watermark backward.

### F16 — High: order, fill and safety-state updates are not atomic with their ledger events

**Locations:** [alpha_pulse/ledger.py:63](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/ledger.py#L63), `ledger.py:83-94`; [alpha_pulse/engine.py:73-75](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/engine.py#L73), `engine.py:99-110`, `engine.py:112-134`; [alpha_pulse/cli.py:68-72](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/cli.py#L68).

**Failure scenario:** A fill creates a trade and audit events, then the process dies before updating the order's `filled_qty`. Recovery replays the same fill and creates another trade. Conversely, a halt reset commits mutable risk state before appending its reset event; an append failure leaves trading re-enabled without the required audit record. SQLite is in autocommit mode, so a sequence of `Store.x` calls is not a transaction.

**Reproduced:** Injecting failure at the fill-watermark update yielded two trade rows for one 100-share execution after retry, while `verify()` still returned true. A state mutation followed by failed ledger append similarly remains committed.

**Minimal fix:** Introduce explicit transactions covering each local state transition, its ledger event(s), and the fill watermark, with an idempotent execution key. Persist a submission intent/reservation and its audit event before making the external call; reconcile the inherently nontransactional broker result afterward. Make halt/reset state and their audit events atomic. Do not hold a database transaction open across broker network calls.

### F17 — High: concurrent legitimate ledger writers can fork the hash chain

**Locations:** [alpha_pulse/ledger.py:63-65](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/ledger.py#L63), `ledger.py:86-103`; [docker-compose.yml:17-33](file:///Users/smitshah/Documents/hackathon/alpha-pulse/docker-compose.yml#L17), `docker-compose.yml:44-49`.

**Failure scenario:** API and engine processes share the SQLite database. Each `Store` has its own Python lock. Both can read the same ledger head before either inserts; SQLite serializes the individual inserts, but not the read-head-plus-insert operation. Both appends succeed with the same predecessor, breaking the chain without an attacker.

**Reproduced:** Two independent connections appended successfully after a forced interleaving; verification returned `{"ok": false, "broken_at": 3, "entries": 2}`.

**Minimal fix:** Serialize head selection and insertion with an explicit database write transaction such as `BEGIN IMMEDIATE`, and commit/rollback as one unit. Support participation in the state-transition transactions in F16, with safe transaction ownership; merely adding another thread lock does not protect separate processes.

### F18 — High: detected ledger corruption does not stop new trading or fail health checks

**Locations:** [alpha_pulse/engine.py:21-32](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/engine.py#L21), `engine.py:465-485`; [alpha_pulse/ledger.py:96-103](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/ledger.py#L96); [alpha_pulse/server.py:178-180](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/server.py#L178).

**Failure scenario:** A damaged or edited ledger is loaded. The engine never calls `verify` and its safe-mode decision does not include integrity status. `/healthz` returns HTTP 200 and top-level `ok:true` even when its nested ledger field is false. The container healthcheck checks HTTP success only.

**Reproduced:** After corrupting a ledger payload, `verify()` was false, but an engine cycle returned `status:ok`, `safe_mode:false`, and placed two synthetic buys.

**Minimal fix:** Validate integrity before enabling entries and monitor/check the accepted head as the ledger advances; integrity failure must inhibit new risk and raise an explicit unhealthy status. Preserve a constrained, broker-reconciled liquidation path rather than blindly trusting corrupted local quantities/stops. Integrity checking alone does not solve F19.

### F19 — Medium: the chain cannot detect rollback or authenticate mutable risk state

**Locations:** [alpha_pulse/ledger.py:20-46](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/ledger.py#L20), `ledger.py:79-84`, `ledger.py:96-103`.

**Failure scenario:** Someone with database/schema or backup-file write access removes the final loss/halt events, restores an older valid database, or rewrites history and recomputes hashes. Verification starts from a fixed genesis and trusts whichever head is supplied, so a valid prefix passes. Changing `kv.risk_state_obj`, orders, positions or theses does not affect ledger verification at all. Append-only triggers are useful application safeguards, not a boundary against a database-file owner.

**Reproduced:** Removing the final halt event after dropping the delete trigger still passed verification. Changing a mutable halt from true to false left the entire verification result unchanged.

**Minimal fix:** Compare chain sequence/head against an independently protected, authenticated checkpoint and reject rollback; retain append evidence outside the writable database if tamper resistance is required. Reconstruct or verify safety-critical mutable state against authenticated transitions and broker reconciliation. Restrict database/schema access. Be explicit that a hash chain without a trusted external anchor is not tamper-proof. These scenarios require local/database write authority; no unauthenticated remote SQL path was demonstrated.

### F20 — High: malformed broker responses are silently treated as valid empty state

**Locations:** [alpha_pulse/brokers/moomoo.py:45-68](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/brokers/moomoo.py#L45), `brokers/moomoo.py:100-104`, `brokers/moomoo.py:198-209`, `brokers/moomoo.py:261-281`.

**Failure scenario:** A transport-success response contains an application error or a changed envelope. `_rows` returns an empty list, indistinguishable from an explicitly empty portfolio/order book. It can even select an unrelated list of warning dictionaries. The engine then deletes stop metadata or ages outstanding orders to LOST (F03/F05), instead of recording an unavailable snapshot. `_call` checks MCP-level `isError`, not every downstream operation's business-success envelope.

**Reproduced:** `{"error":"unavailable"}` parsed as `[]`; an empty orders list accompanied by warning rows can select the warning list. The response shapes are fault-injection cases, not a claim that a particular live Moomoo endpoint currently returns them.

**Minimal fix:** Parse a verified operation-specific response schema with required success indicators and fields. Accept emptiness only from an explicit valid empty result, preserve completeness/pagination metadata, and raise on unexpected structure. A failed read must never become proof of flatness or cancellation.

### F21 — High: numeric coercion and inconsistent status handling can hide exposure or invent completion

**Locations:** [alpha_pulse/brokers/moomoo.py:40-42](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/brokers/moomoo.py#L40), `brokers/moomoo.py:253-280`; [alpha_pulse/brokers/base.py:30-39](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/brokers/base.py#L30); [alpha_pulse/risk.py:39-44](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/risk.py#L39), `risk.py:126`, `risk.py:151`.

**Failure scenario:** `int(float(qty))` silently drops a fractional holding and truncates order/fill quantities; missing quantity defaults to zero and missing side becomes SELL. A malformed fractional order can appear fully filled after truncation. NAV `NaN` passes the broker's `nav <= 0` guard. A numeric-string market cap is preserved by the quote adapter and raises `TypeError` in the risk comparison. Status `FILLED_ALL` with zero filled quantity becomes terminal, whereas numeric status 4 with the same quantities remains UNKNOWN.

**Reproduced:** A 0.75-share holding disappeared; NaN NAV was accepted; string market cap crashed the verdict; `(4,10,0)` normalized to UNKNOWN but `('FILLED_ALL',10,0)` to FILLED. Fractional support at the actual broker is unverified, so unsupported fractions should be rejected, not presumed present. NaN risk state became NORMAL; this alone is not proof a full entry verdict approves NaN.

**Minimal fix:** Validate required broker fields, finite numeric values, positive NAV, recognized side and consistent `0 <= filled <= qty` at ingestion. Support fractional quantities end-to-end or reject them explicitly. Normalize prices/capitalization to validated numbers. Normalize status spelling first, then apply identical quantity consistency rules; contradictory terminal snapshots must remain unresolved rather than being discarded.

### F22 — Medium: paper-account assertions trust names and ignore contradictory metadata

**Locations:** [alpha_pulse/brokers/moomoo.py:155-163](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/brokers/moomoo.py#L155), `brokers/moomoo.py:246-259`; [alpha_pulse/models.py:29-34](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/models.py#L29); [alpha_pulse/risk.py:110](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/risk.py#L110), `risk.py:165`.

**Failure scenario:** A matching account-list row explicitly identifies itself as real, but `MoomooPaperBroker` checks only its ID and later hardcodes `is_paper=True`. The risk kernel checks a configuration boolean, not verified account identity/environment. MCP remapping allows any `sim_trade_`/`quote_` name for any operation, including a write-tool name mapped to a read operation. This weakens preflight/read-only guarantees under adapter misconfiguration or a changed/untrusted server.

**Reproduced:** A fake matching row with `trd_env:'REAL', is_paper:false` was accepted and returned as paper. No real account or real order endpoint was accessed. Prefix rejection and `sim` routing remain meaningful protections in the normal path.

**Minimal fix:** Reject contradictory account metadata, retain verified account/environment identity, and validate it before execution. Do not default unknown account environments to paper. Use reviewed per-operation tool mappings/schema checks, distinguishing read tools from mutation tools. Treat endpoint provenance and the actual server's simulation guarantees as part of the trust boundary; a tool-name prefix cannot establish them by itself.

### F23 — Medium: MCP SSE parsing can lose a valid result or accept the wrong response

**Locations:** [alpha_pulse/brokers/moomoo.py:168-192](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/brokers/moomoo.py#L168).

**Failure scenario:** An SSE stream contains a valid tool result followed by a notification. `_rpc` selects the last `data:` line, then raises because the notification has no `result`. It also does not verify the JSON-RPC response ID and does not combine multiline SSE data fields. On a placement call this creates UNKNOWN after a potentially successful order; on sync it can suppress the protective cycle. Initialization is also tied to session-ID presence, so a stateless server is initialized repeatedly.

**Reproduced:** A valid result followed by a notification raised `KeyError('result')` using a local HTTPX mock transport.

**Minimal fix:** Parse SSE event boundaries/data correctly and select the response matching the outstanding JSON-RPC ID, handling notifications independently. Track completed initialization separately from an optional server session ID; preferably use the official MCP transport client. On uncertain placement outcomes, retain reservations as in F01.

### F24 — Medium: session advancement commits before the new session is successfully initialized

**Locations:** [alpha_pulse/engine.py:422-425](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/engine.py#L422), `engine.py:436-450`, `engine.py:453-469`; [alpha_pulse/risk.py:41-44](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/risk.py#L41).

**Failure scenario:** The first cycle of a day stores the new session, then quote retrieval fails. The retry sees `new_day=False`, so `_new_session` never increments held-session counters and the daily risk baseline is not reset. A failure after `_new_session` but before account/risk initialization can likewise leave the previous day's baseline. Repeated opening failures can delay time stops and apply the wrong day's loss budget.

**Evidence:** The quote-timeout reproduction left the session key advanced even though no new-session risk state was written. The ordering is visible in the cited path.

**Minimal fix:** Make session initialization explicit and idempotent. Commit the completed session marker, held-session counters and successfully computed daily risk baseline atomically; a failed initialization must remain retryable without double-incrementing counters. Retain protection independently of research initialization.

### F25 — High: an accepted empty kill reason does not halt and can erase a pending request

**Locations:** [alpha_pulse/server.py:99-100](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/server.py#L99), `server.py:202-207`; [alpha_pulse/cli.py:68-69](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/cli.py#L68); [alpha_pulse/engine.py:471-477](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/engine.py#L471).

**Failure scenario:** An authenticated admin sends `{"reason":""}` or the local CLI receives an empty quoted reason. The request is accepted and stored, but the engine tests the string's truthiness, so it does not halt. Such a request can overwrite a nonempty kill request before the engine observes it. This does not clear an already-persisted latch.

**Reproduced:** A stored empty kill reason left the engine's latch condition false. The API model and CLI permit an empty string.

**Minimal fix:** Store kill intent as a separate explicit boolean/request object, with a monotonically handled request identity, and validate nonblank normalized reason text at API/CLI boundaries. An explanatory string must not be the safety signal. Keep the audit event and request update atomic (F16).

## Verification gaps and recommended repair order

1. **Order state machine first:** F01-F06 and F09. Add accepted-then-timeout, incomplete-list, cancel-race, cancel-failure, partial-fill, external-order and concurrent-engine tests. Assert reservations and total executable sell quantity, not merely unique local references.
2. **Protective execution next:** F07-F12, F24-F25. Exercise protection with missing bars, failed quote/history reads, delayed cycles, pre/post-market breaches, repeated halts and a populated-book dry-run. Use a fake clock and asynchronous broker snapshots.
3. **Atomicity and integrity:** F15-F19. Crash after each local state-write boundary; race independent database connections; test rollback against an independent checkpoint and deny new entries when integrity fails.
4. **Boundary contracts and policy:** F13-F14 and F20-F23. Add actual captured/redacted broker-schema fixtures, malformed-response cases, consistent terminal-status validation, finite-number tests, paper-environment contradictions and SSE notification ordering. Explicitly approve or remove alternate-strategy exceptions.

The existing crash-recovery test at `tests/test_system.py:173-182` restarts after a completed cycle rather than interrupting one at a dangerous boundary. The existing tamper test at `tests/test_system.py:118-127` checks a modified middle payload, not concurrent append, tail rollback or mutable safety-state edits. Passing the current 71 tests is therefore compatible with the reproduced failures above.
