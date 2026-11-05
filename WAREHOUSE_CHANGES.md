# Warehouse evidence package: what changed

**Status:** Andrew's proposal for joint review with rainem. Merged into `rainem-bigChanges` (PR #4,
then `6aa3cbb`); later changes are on `andrew-proposal`. Every change is in files this package
added. No agent, policy, MCP or lab file was changed.

**Active reference.** Warehouse runs load rainem's `reference/warehouse_reference.json` (schema v1,
`0.3.0-reviewed`). Its policy, `POL-WH-RESPONSE`, was reviewed for this demo on 2026-11-04. Its
baseline, `BASE-WH-ORDERS`, is still provisional. This package's schema v2 reference and lab patches
are optional drafts.

## What was implemented

1. **Ran the Docker lab** from the demo README. The lab's `verify.py` passed.
2. **Captured evidence** from the read API (`/events`, `/health`, `/rules`) after every step and
   control in the README sequences, for 9 runs:
   - `normal`, 5 times
   - `suspicious`, then block and unblock with a test step after each
   - `benign_bulk`, plus a short 5-event view as the incomplete-evidence case
   - `verification_failure`, then block, unblock and fault clear
   - the README isolation sequence
3. **Proposed a warehouse baseline** and draft reference data based on those captures.
4. **Wrote a test matrix** of what Monitor, Decision and Executor should conclude for each run.
5. **Added a test** that checks the package: file hashes match, the 5 normal runs are identical, no
   scenario names leak into the evidence, and no credential appears anywhere.
6. **Wrote a response verification contract** for the Executor. It comes with a test-only reference
   implementation, a recorded 20/20 lab run and optional lab patch drafts.
7. **Added approval and grant examples** (Step 2) for the reviewed v1 policy, with expected audit
   and one-use outcomes.

## New files

| Path | Contents |
|---|---|
| `warehouse/evidence/` | Captured API responses (W01–W09), a manifest with hashes, and short notes for each run |
| `warehouse/baseline/warehouse_baseline_proposal.md` | Baseline rules, the event fields behind each one, ambiguities, and open questions |
| `warehouse/baseline/warehouse_reference.proposed.json` | Optional schema v2 draft of the reference data. Nothing loads it. Its draft policy is superseded by the reviewed `POL-WH-RESPONSE`. |
| `tests/warehouse_evaluation/` | Scenario map, test matrix (Markdown and JSON), capture script and command transcript. Also the response verification contract, its reference implementation and recorded lab results, the approval and grant examples, and the optional lab patch drafts (`lab_patch/`). |
| `tests/test_warehouse_evidence.py` | Offline checks for the package |
| `tests/test_response_contract.py` | Offline checks for the contract's reference implementation |

Scenario names and expected conclusions appear only under `tests/warehouse_evaluation/`. They are
kept out of `warehouse/`, which is the evidence the agent can see.

## Key findings

- **Routine baseline:** the 5 `normal` runs match apart from run ID and timestamps. Each step has 2
  accepted orders, the only process observed in this modeled telemetry is `fulfillment-client`, the
  only destination is `order-service`, and the system stays healthy.
- **`suspicious` and `verification_failure` look the same before a response.** They differ only
  after the block is applied.
- **The short event view hides the change record,** so authorized work looks unauthorized.
- **Ambiguities to discuss:**
  - a connection can read "completed" even when its order failed;
  - the outage event has the same timestamp as the block;
  - the change record has no approver and no expiry.

## Safety

- **Credential:** the control credential never left the container. A check against the live
  credential came back clean, and the credential volume was deleted afterwards.
- **No sensitive data:** no host logs or personal data were collected, and no real attacks were run.

## Not changed

Agent, policy and MCP files, the Docker lab, `reference/reference_data.json`, and rainem's
`reference/warehouse_reference.json`.

## Next step

Review the provisional `BASE-WH-ORDERS` against this proposal with rainem. Still open: questions 1–3,
6 and 7 in section 8 of the baseline proposal (4 and 5 are answered), and whether to adopt the
optional lab patches. Warehouse grant issuance and the Executor stay disabled until they are built
against the approval and grant examples.
