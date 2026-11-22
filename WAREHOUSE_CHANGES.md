# Warehouse evidence package: what changed

**Status:** Evidence proposal merged; its baseline questions were answered on 2026-11-12 (P2.2b).
Every change in the original package was in files that package added; it did not change agent,
policy, MCP or lab files. The agent has since grown to the six response alternatives (plan tasks
C4–C7, against lab `warehouse-v2.1.0`); this page describes only the evidence package.

**Active reference.** Warehouse runs load `reference/warehouse_reference.json` (schema v1, now
`0.7.0-reviewed`: `0.5.0` added the repair, `0.6.0` lab contract 3 and bounded autonomy, and
`0.7.0` the detection rules as reviewed data, the metric limit L1 and constraint 17 on
anomaly-flagged flows). When this package was proposed it was `0.4.0-reviewed`. Its policy, `POL-WH-RESPONSE`, was reviewed for this demo on 2026-11-04 and
extended on 2026-11-13 (plan task C4b) to the six response alternatives and their reversals. Its
baseline, `BASE-WH-ORDERS`, was reviewed on 2026-11-12 (P2.2b) and keeps its provisional wording. This package's schema v2 reference and lab patches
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
4. **Wrote a test matrix** of what Investigation, Response and Executor should conclude for each run.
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
| `tests/warehouse_evaluation/` | Scenario map, test matrix (Markdown and JSON), capture script and command transcript. Also the response verification contract, its reference implementation and recorded lab results, and the approval and grant examples. The optional lab patch drafts (`lab_patch/`) were removed in P1.3g: lab contract version 2 adopted them in bounded-response-docker. |
| `tests/warehouse/test_warehouse_evidence.py` | Offline checks for the package |
| `tests/core/test_response_contract.py` | Offline checks for the contract's reference implementation |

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

Agent, policy and MCP files, the Docker lab, `reference/reference_data.json`, and the active
`reference/warehouse_reference.json`.

## Next step

None for the package. Questions 1–7 of the baseline proposal are answered (4 and 5 by the
reviewed reference, the rest in its section 9), and lab contract version 2 adopted the G1, G2 and
G4 patches. `BASE-WH-ORDERS` keeps its provisional wording. Warehouse grant issuance and the
Executor are implemented against the approval, grant and response-verification examples, now for
all six alternatives.
