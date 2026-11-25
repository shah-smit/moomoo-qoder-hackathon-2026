# Alpha Pulse — three-minute screen-recording script

**Runtime: 03:00 exactly.** This is a recording plan, not a completed demonstration. No application, agent session, order or kill drill was run to create it.

## Recording setup

Use an **offline rehearsal with synthetic prices, scripted agent responses and a local simulated broker** for the operational sequence. Keep the label **“OFFLINE REHEARSAL — SCRIPTED AGENTS — NOT TRADING RESULTS”** visible throughout. Real Qoder session footage, if later available, must be identified as a separate recorded session rather than presented as part of this synthetic run.

Prepare the dashboard and a readable JSON/terminal view before recording. Keep one core-stock symbol, session and evidence ID consistent through research; carry the same `client_ref` from the risk verdict to the order and fill. Follow one tier-2 item on camera, but show the additional independent tier-1 evidence required for a core entry. Use an actually approved rehearsal example; do not change scores or hide vetoes to force an order.

**Assets still needed:** a coherent recorded sequence including triage, reviews, CIO decision, risk verdict, order/fill, verification and a fake-only kill drill. The existing rehearsal has scripted bull/bear/CIO calls but does **not** run triage, so its output alone cannot substantiate the entire sequence ([alpha_pulse/demo.py:22–64](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/demo.py#L22)). This task does not create those assets or a new harness. Where an asset is unavailable, use the explicit code-only fallback below; never manufacture a successful result.

Edit out waiting time, marking cuts with **“Recorded sequence — elapsed processing time omitted.”** Three minutes is the video length, not a claim about end-to-end execution latency. Hide tokens, authorization headers and private account identifiers; retain nonsecret correlation IDs needed to trace the example. Do not open secret files or connect to a broker for this rehearsal. `--dry-run` is not a substitute for isolation: the current regression shows it can cancel existing orders.

## 00:00–00:20 — Dashboard: orient the judge

**Action:** Start on **CIO overview**, then briefly point to **Ecosystems** and return.

**Must be on screen:** The rehearsal banner; session and `synthetic` data mode; NAV, cash, open risk, risk state and entries-allowed status. Show the sample-size warning or `n/a` values honestly; if there are fewer than two sessions, leave the chart’s “appears after two sessions” message visible.

**Say:** “Alpha Pulse separates research from execution. This is an offline rehearsal with synthetic prices and scripted agents, not investment performance. The dashboard shows the portfolio, cash, open risk and whether new entries are allowed.”

**Support:** [alpha_pulse/web/index.html:33–61](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/web/index.html#L33).

## 00:20–00:35 — Evidence: follow one identifiable item

**Action:** Switch to the prepared evidence JSON view; highlight one tier-2 row and its ID.

**Must be on screen:** `id`, `source`, `tier`, `title`, `url`, `tickers`, `published_at`, `captured_at`, `suspect` and initially empty `annotated_by`. Synthetic headlines and source links must be labeled fixtures, not real reporting. Keep the companion tier-1 evidence ID visible beside the selected item.

**Say:** “We follow this one tier-two item by its evidence ID. Its source and timestamps remain visible. It is not sufficient alone: the core stock path also requires independent primary evidence.”

**Support:** [alpha_pulse/ledger.py:26–28](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/ledger.py#L26), [alpha_pulse/risk.py:154–158](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/risk.py#L154).

## 00:35–00:55 — Triage: annotation, not an instruction to buy

**Action:** Show the prepared triage request, accepted response and resulting evidence annotation side by side.

**Must be on screen:** The same `evidence_id`; the candidate’s catalyst-only WAIT reason before triage; `annotate_evidence_batch` with polarity, materiality and a short reason; accepted/rejected counts; unchanged source/tier/timestamps. Then show the next candidate evaluation—`AWAITING_CIO` only if the actual rules now permit it. Label the actor **scripted triage**, not a live Qoder agent.

**Say:** “Triage rates direction and materiality, not position size. It cannot rewrite source, tier or timestamps. The next engine evaluation decides whether this candidate clears the rules and needs committee review; an annotation alone guarantees nothing.”

**Support:** [qoder/provision.py:124–145](file:///Users/smitshah/Documents/hackathon/alpha-pulse/qoder/provision.py#L124), [alpha_pulse/services.py:66–79](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/services.py#L66).

## 00:55–01:20 — Bull and bear: make disagreement inspectable

**Action:** Display bear and bull review records beside each other, then highlight their common evidence IDs.

**Must be on screen:** Same symbol and session; each `role`, `stance`, `confidence`, summary and `evidence_ids`; a clear scripted-review label. Show the actual bull case and bear objection, not a generic animation. The budgeted committee runs bear first and stops early at opposition confidence ≥0.80; do not splice a stopped run into a later approval.

**Say:** “The bull explains why the catalyst could matter. The bear challenges the price, evidence or timing. Both reviews cite recorded evidence. In the budgeted committee, a strong bear objection stops further work early; disagreement is an intended result, not an error to suppress.”

**Support:** [alpha_pulse/services.py:81–95](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/services.py#L81), [qoder/provision.py:177–189](file:///Users/smitshah/Documents/hackathon/alpha-pulse/qoder/provision.py#L177).

## 01:20–01:40 — CIO: a decision is still not an order

**Action:** Show the prepared CIO decision record and its acceptance response; highlight the rebuttal and invalidation condition.

**Must be on screen:** Symbol, session, `label`, applied adjustment, rationale, rebuttal and invalidation. For the continuous order demonstration, this must be a genuinely accepted **YES** from the same rehearsal, with both reviews present. A WAIT must remain a no-entry decision, not be edited into approval.

**Say:** “The CIO must address the bear case and state what would invalidate the thesis. Its adjustment is bounded. This rehearsal’s accepted YES still does not place an order: deterministic sizing and every entry-risk check come next.”

**Support:** [alpha_pulse/services.py:97–113](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/services.py#L97), [alpha_pulse/engine.py:225–241](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/engine.py#L225).

## 01:40–02:00 — Risk kernel: show the actual verdict

**Action:** In **Decision log**, locate `candidate_decision` and `risk_verdict`; use the full JSON view to expand the checks.

**Must be on screen:** Proposed quantity, buffered limit, stop, sizing constraint and matching `client_ref`; `approved`, `failures`, and individual check values/limits. Highlight trade risk, portfolio heat, cash reserve, evidence and duplicate-order checks. For this approved take, `approved: true` and an empty failures list must come from recorded output, not a manually edited example.

**Say:** “The kernel computes the quantity and evaluates the actual proposed order. Here are the risk, cash, evidence and duplicate checks—not an AI assurance. A failed check vetoes entry, even after the CIO says YES.”

**Support:** [alpha_pulse/engine.py:295–309](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/engine.py#L295), [alpha_pulse/models.py:100–110](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/models.py#L100), [alpha_pulse/risk.py:101–159](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/risk.py#L101).

## 02:00–02:20 — Order: distinguish intent, acceptance and fill

**Action:** Follow the matching `order_intent` into the local simulated order record, then show its fill and dashboard position if recorded.

**Must be on screen:** Same `client_ref`, symbol, side, quantity, limit and stop; local simulated order ID; current status, filled quantity and average fill. A confirmed fill must have a matching `fill` event and position. Keep **LOCAL SIMULATED BROKER — NO BROKER CONNECTION** visible; never label an OPEN order FILLED.

**Say:** “Only engine code sends this order to the local simulator. The reference links approval to intent and execution. Acceptance is not a fill: filled quantity, price and the matching position must support any claim that execution completed.”

**Support:** [alpha_pulse/engine.py:67–85](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/engine.py#L67), [alpha_pulse/engine.py:99–118](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/engine.py#L99).

## 02:20–02:35 — Ledger verify: prove only what the check proves

**Action:** Show the recorded verification result from this same rehearsal store, beside the dashboard Audit panel.

**Must be on screen:** Actual `ok`, `entries` and full `head` from `Store.verify()`; matching store/session context and matching dashboard head prefix. If verification fails, display the failure and do not call the chain verified. Do not substitute the HTTP health status, whose top-level `ok` is not an integrity guarantee.

**Say:** “This check walks the stored hash chain. A passing result verifies that chain as supplied; it does not prove tamper-proof history, prevent rollback, or establish that every trading control is correct.”

**Support:** [alpha_pulse/ledger.py:96–103](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/ledger.py#L96), [alpha_pulse/server.py:178–180](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/server.py#L178), [AUDIT.md:216–234](file:///Users/smitshah/Documents/hackathon/alpha-pulse/AUDIT.md#L216).

## 02:35–03:00 — Kill drill: demonstrate a narrow case, disclose the gaps

**Action:** Play the prepared fake-only nominal kill drill, then refresh **CIO overview** and hold on the outcome. Use an isolated, confirmed simulated holding with no unresolved working orders; never send an admin request to the operational service.

**Must be on screen:** Nonblank request reason **“offline recording drill”** and the rehearsal-only target; initial held quantity; recorded `risk_state` transition and `kill_switch`; simulated exit intent/fill if it occurs; final `HALT`, `latched: true`, `entries_allowed: false`, and flat simulated holdings only when confirmed. End with the overlay **“Nominal fake-only drill. Six audit regressions remain unresolved.”** Do not reset the latch on camera or imply an HTTP acceptance already flattened positions.

**Say:** “A nonblank operator request is applied on the next engine cycle. In this isolated nominal drill, confirm the simulated exit, then the latched HALT and blocked entries. This is not a safety certification: six audit regressions remain unresolved, including cancellation, blank-kill and ledger-gating failures.”

**Support:** [alpha_pulse/server.py:202–207](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/server.py#L202), [alpha_pulse/engine.py:163–174](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/engine.py#L163), [alpha_pulse/engine.py:476–490](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/engine.py#L476), [tests/test_system.py:193–198](file:///Users/smitshah/Documents/hackathon/alpha-pulse/tests/test_system.py#L193), [tests/test_audit_regressions.py:128–259](file:///Users/smitshah/Documents/hackathon/alpha-pulse/tests/test_audit_regressions.py#L128).

## Capture honesty and fallback

The current UI provides **CIO overview, Ecosystems, Portfolio & risk, Decision log and Attribution**. It has no evidence-detail tab, full-risk-check inspector, order blotter or kill button. Use clearly identified JSON/terminal captures for those details; the dashboard decision feed omits `evidence_annotation`, so use the complete recorded ledger for triage ([alpha_pulse/web/index.html:33–59](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/web/index.html#L33), [alpha_pulse/server.py:182–195](file:///Users/smitshah/Documents/hackathon/alpha-pulse/alpha_pulse/server.py#L182)). Refresh between scenes; automatic dashboard polling is every 30 seconds.

If any required record is missing, retain that scene’s time slot, show its cited implementation and label **“IMPLEMENTATION WALKTHROUGH — EXECUTION NOT DEMONSTRATED.”** Replace outcome claims with: “This is the implemented path; the corresponding run evidence is not available.” That produces a code walkthrough, not a completed end-to-end execution demo. If a real recording shows a veto, failed verification or incomplete liquidation, show it honestly and use code-only fallback for the unavailable later steps.

Do not use the reported **19 November PANW WAIT** as the approved order example. Its exact re-entry condition and approximately two-credit usage receipts are not available locally. If later included, keep it a separately labeled no-trade case supported by its actual records; never imply its WAIT produced the demonstrated order ([JUDGE_QA.md:53–55](file:///Users/smitshah/Documents/hackathon/alpha-pulse/JUDGE_QA.md#L53)).
