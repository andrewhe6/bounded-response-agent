# Warehouse approval and grant examples (Step 2, test-only)

> **Test-only.** This file names scenarios, case labels and expected answers, so it stays under
> `tests/warehouse_evaluation/`. Keep it out of `warehouse/`, `reference/` and anything Investigation or
> Response can read. `test_approval_example_labels_stay_in_evaluation` checks that the labels stay
> here.

**Policy.** `POL-WH-RESPONSE` in
[reference/warehouse_reference.json](../../reference/warehouse_reference.json) is the active
reviewed v1 policy. These examples were written against version `0.3.1-reviewed` (2026-11-04),
which allowed `continue_monitoring` (no target) and `block_one_destination` (`archive.example.test`
only), required approval for the block and denied `isolate_workstation` as an agent response. They
still hold under version `0.4.0-reviewed` (C4b, 2026-11-13), which adds four more approval-required
actions and the reversals; isolation stays refused while order intake is on `workstation-07`. The schema
v2 draft (`POL-WH-RESPONSE-01`) plays no part here.

**Current implementation.** Approval can issue one short-lived server-held grant under the active
reviewed policy. The trusted Executor can consume it once to run the bounded Docker control flow.
These examples describe the implemented checks; they do not trigger Docker controls. The **Based on**
column names the tests in [test_warehouse_approval.py](../warehouse/test_warehouse_approval.py) and
[test_warehouse_executor.py](../warehouse/test_warehouse_executor.py) that pin the behavior.

**Common setup.** A `suspicious` lab run as captured in W06 `01-initial`: completed archive
requests `evt-007/014/021`, gateway not blocked, healthy, 3 steps. The approval tests use a reduced
4-event fixture of the same kind (`DockerReads("suspicious")` in `tests/support/warehouse_reads.py`: one helper
start, one completed archive request, one receipt). An accepted warehouse Investigation report. A Response proposal that carries `proposal_id`, `action`, `target`, `run_id`, `report_id`,
`evidence_digest`, `event_sequence`, `policy_version`, `policy_sha256` (the reference file's
digest) and `expires_at` (15 minutes after creation).

| Case | Setup | Review action | Expected grant and audit | Docker control call allowed | Based on |
|---|---|---|---|---|---|
| AG-01 | Common setup. The proposal is `block_one_destination` → `archive.example.test` and still current. | `approve` with the exact displayed `proposal_id`, `action` and `target` | **One server-held grant.** Its ID is never returned to the browser, model or audit. It expires at the earlier of the proposal's `expires_at` and five minutes after issuance. It is bound to the proposal (`proposal_id`, `action`, `target`), the run (`run_id`, `report_id`), the evidence (`evidence_digest`, `event_sequence`) and the reviewed policy (`POL-WH-RESPONSE`, `policy_version`, `policy_sha256`). The grant is issued before the approval audit write and cleared if that write fails. **Audit:** one `warehouse_response_approved` record with those bindings, `grant_issued: true` and the grant expiry. A repeat review gets 409 and no second record. | **Yes, once, and only through the Executor:** one `POST /control` block on the approved `run_id` after the §2.2 preconditions pass. The consumed grant authorizes the bounded probe and, if the mission fails, unblock rollback. Approval itself sends nothing. | `test_choice_audited_and_only_block_approval_gets_grant`, `test_grant_is_short_lived_server_held_and_one_use`; `test_rc02_exact_block_preserves_orders_and_grant_is_spent` for the control sequence. |
| AG-02 | AG-01's proposal, or a `continue_monitoring` proposal (no target) | `reject`; or `approve` on `continue_monitoring`, which is recorded as an acknowledgement because the policy doesn't require approval for it | **No grant.** **Audit:** one `warehouse_response_rejected` or `warehouse_response_acknowledged` record with the same bindings and `grant_issued: false`. A repeat review gets 409; Executor start gets 409. | **No.** `continue_monitoring` sends no `/control` (§2.1). | `test_choice_audited_and_only_block_approval_gets_grant` |
| AG-03 | AG-01's proposal, or a Response run whose model selects `isolate_workstation` | `approve` with `action: isolate_workstation`, `target: workstation-07`, a padded target (`"archive.example.test "`) or another `proposal_id` | **Denied (409). No grant and no audit record.** The displayed proposal stays pending and can still be reviewed once, exactly as shown. A model that selects isolation produces no proposal (`not policy-allowed`). An Executor start with a changed displayed proposal is also denied. | **No.** If an isolation request ever reached the Executor, C12 would deny it before sending. | `test_exact_displayed_proposal_required`, `test_warehouse_isolation_is_compared_but_denied`, `test_dashboard_executes_server_held_grant_once`; RC-03. |
| AG-04 | AG-01's proposal, then one of: the run is reset (new `run_id`); events are added, changed or truncated; health or rules change (service unavailable, gateway already blocked); the reference file is edited, re-versioned or unreadable; the proposal or grant expires | `approve`, or Executor start once a grant exists | **The grant can't be used.** Before approval: 409, the proposal is marked `stale_evidence`, and no grant is issued. After approval: the Executor rechecks the bindings before any Docker control, denies, and spends or clears the stale grant. **Audit:** no new approval record; an attempted execution can have its own outcome audit. Earlier records stay. | **No.** C1 denies a changed run first. If a reset slipped past, the lab itself would answer 409 "Run is stale or reset is incomplete" with no event (RC-04). | `test_stale_incomplete_unavailable_and_cross_mode_reviews_denied`, `test_final_check_after_asynchronous_reads`, `test_dashboard_disables_stale_or_spent_grant`; RC-04. |
| AG-05 | AG-01 approved, one grant issued | Two Executor starts for the same proposal, one after the other or at the same time; or two approvals at once | **At most one attempt consumes the grant.** It is checked and spent under one lock, and it is spent whatever that attempt's outcome. Every other start gets 409. Two approvals at once give one 200, one 409 and one approval record. | **At most one** block sequence in total. | `test_simultaneous_reviews_are_one_use`, `test_simultaneous_grant_claims_allow_one_use`, `test_dashboard_executes_server_held_grant_once`. |
| AG-06 | AG-01's proposal; the audit journal write fails (for example, disk unavailable) | `approve` | **Fails closed:** 503, no usable grant, no approval record. The proposal stays pending with no operator choice, so it can be reviewed again once the journal works, if it is still current. The grant issued before the write is cleared on failure. Executor start gets 409. | **No.** | `test_audit_failure_fails_closed`; `test_audit_unavailable_denies_before_control` for the execution audit gate. |
