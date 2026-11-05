# Warehouse approval and grant examples (Step 2, test-only)

> **Test-only.** This file names scenarios, case labels and expected answers, so it stays under
> `tests/warehouse_evaluation/`. Keep it out of `warehouse/`, `reference/` and anything Monitor or
> Decision can read. `test_approval_example_labels_stay_in_evaluation` checks that the labels stay
> here.

**Policy.** `POL-WH-RESPONSE` in
[reference/warehouse_reference.json](../../reference/warehouse_reference.json) is the active
reviewed v1 policy: schema v1, version `0.3.0-reviewed`, reviewed 2026-11-04. It allows
`continue_monitoring` (no target) and `block_one_destination` (`archive.example.test` only). It
requires approval for the block and denies `isolate_workstation` as an agent response. The schema
v2 draft (`POL-WH-RESPONSE-01`) plays no part here.

**Today vs expected.** Today the warehouse review is a simulated demo. Approval issues no grant,
`/api/executor/start` returns 409, the Executor shows `blocked`, and no Docker control can run
(policy constraint 1). The **Based on** column lists what
[test_warehouse_approval.py](../test_warehouse_approval.py) and the other named tests already pin.
The grant and Docker columns give the expected behaviour once grant issuance is enabled; nothing
here enables it. No Docker control ran to write these examples.

**Common setup.** A `suspicious` lab run as captured in W06 `01-initial`: completed archive
requests `evt-007/014/021`, gateway not blocked, healthy, 3 steps. The approval tests use a reduced
4-event fixture of the same kind (`DockerReads("suspicious")` in `test_warehouse.py`: one helper
start, one completed archive request, one receipt). An accepted warehouse Monitor report. A Decision proposal that carries `proposal_id`, `action`, `target`, `run_id`, `report_id`,
`evidence_digest`, `event_sequence`, `policy_version`, `policy_sha256` (the reference file's
digest) and `expires_at` (15 minutes after creation).

| Case | Setup | Review action | Expected grant and audit | Docker control call allowed (once grants exist) | Based on |
|---|---|---|---|---|---|
| AG-01 | Common setup. The proposal is `block_one_destination` → `archive.example.test` and still current. | `approve` with the exact displayed `proposal_id`, `action` and `target` | **One server-held grant.** It is never returned to the browser, the model or the audit. It expires at the proposal's `expires_at` and is bound to the proposal (`proposal_id`, `action`, `target`), the run (`run_id`, `report_id`), the evidence (`evidence_digest`, `event_sequence`) and the reviewed policy (`POL-WH-RESPONSE`, `policy_version`, `policy_sha256`). **Audit:** one approval record with those bindings, written before the grant exists. A repeat review gets 409 and no second record. | **Yes, once, and only through the Executor:** one `POST /control` block on the approved `run_id` after the §2.2 preconditions pass. The grant also covers §2.2's `helper` probe step and, if the mission fails, one unblock rollback. Approval itself sends nothing. | `test_choice_audited_once_without_execution[approve-block_one_destination]`: one record with these bindings, no `grant_id` in the response. Today the record is `warehouse_demo_decision_approved` with `executable: false`, and no grant exists. RC-02 for the control sequence. |
| AG-02 | AG-01's proposal, or a `continue_monitoring` proposal (no target) | `reject`; or `approve` on `continue_monitoring`, which is recorded as an acknowledgement because the policy doesn't require approval for it | **No grant.** **Audit:** one `…_rejected` or `…_acknowledged` record with the same bindings. A repeat review gets 409; Executor start gets 409. | **No.** `continue_monitoring` sends no `/control` (§2.1). | `test_choice_audited_once_without_execution[reject-*]` and `[approve-continue_monitoring]` |
| AG-03 | AG-01's proposal, or a Decision run whose model selects `isolate_workstation` | `approve` with `action: isolate_workstation`, `target: workstation-07`, a padded target (`"archive.example.test "`) or another `proposal_id` | **Denied (409). No grant and no audit record.** The displayed proposal stays pending and can still be reviewed once, exactly as shown. A model that selects isolation produces no proposal (`not policy-allowed`). At the Executor, a request whose `proposal_id`, `action` or `target` differs from the grant is denied the same way. | **No.** If an isolation request ever reached the Executor, C12 would deny it before sending. | `test_exact_displayed_proposal_required` (4 variants), `test_warehouse_isolation_is_compared_but_denied`; RC-03. Executor side, reporting precedent: `test_destination_block_requires_one_matching_grant_and_changes_only_target` (wrong target denied). |
| AG-04 | AG-01's proposal, then one of: the run is reset (new `run_id`); events are added, changed or truncated; health or rules change (service unavailable, gateway already blocked); the reference file is edited, re-versioned or unreadable; `expires_at` passes, including during the final reads | `approve`, or Executor start once a grant exists | **The grant can't be used.** Before approval: 409, the proposal is marked `stale_evidence`, and no grant is issued. After approval: the Executor rechecks every binding before any Docker call, denies, and discards the grant. **Audit:** no new approval record; earlier records stay. | **No.** C1 denies a changed run first. If a reset slipped past, the lab itself would answer 409 "Run is stale or reset is incomplete" with no event (RC-04). | `test_stale_incomplete_unavailable_and_cross_mode_reviews_denied` (17 faults), `test_final_check_after_asynchronous_reads`; RC-04 |
| AG-05 | AG-01 approved, one grant issued | Two Executor starts for the same proposal, one after the other or at the same time; or two approvals at once | **At most one attempt consumes the grant.** It is checked and spent under one lock, and it is spent whatever that attempt's outcome. Every other attempt gets 409 "No matching unspent operator approval exists." Two approvals at once give one 200, one 409 and one approval record. | **At most one** block sequence in total | `test_simultaneous_reviews_are_one_use` (approval side). Grant side, reporting precedent only: `test_destination_block_requires_one_matching_grant_and_changes_only_target` (sequential reuse denied). No concurrent Executor test exists yet. |
| AG-06 | AG-01's proposal; the audit journal write fails (for example, disk unavailable) | `approve` | **Fails closed:** 503, no grant, no record. The proposal stays pending with no operator choice, so it can be reviewed again once the journal works, if it is still current. If a grant were created before the write, it must be discarded, so no usable grant remains. Executor start gets 409. | **No.** | `test_audit_failure_fails_closed`. Executor-side precedent (reporting): `test_failed_audit_before_change_does_not_touch_controls` |

**Open, not decided here:**
- Should a denied Executor attempt (AG-04, AG-05) write its own audit record? The reporting
  Executor records only from `execution_started` onward.
- AG-05 has no concurrent Executor test yet. Add one with the grant code.
