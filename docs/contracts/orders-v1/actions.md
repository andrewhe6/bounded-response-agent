# Orders platform: draft actions

**Status: draft, not built.** These are the orders platform's planned actions and their expected
results, for its [management API draft](README.md) and draft policy `POL-ORD-RESPONSE`
([decision 0002](../../decisions/0002-autonomy-policy.md)). They keep the words of their time.

## Orders actions

Integration `orders`, [management API v1 draft](README.md), draft policy
`POL-ORD-RESPONSE`. The deployment identity is the app's `deployment_id`.

| Action | Tier | Exact target | Business impact | Reversible | Duplicate-effect risk |
| --- | --- | --- | --- | --- | --- |
| Observe: evidence reads and reports | Observe | None | None | n/a | None |
| `retry_one_failed_job` | Autonomous | One `job_id` in the current `deployment_id`, at its current `failure_episode` | Sends one fulfillment request for one order | **No.** A fulfilled order can't be undone, so duplicates are prevented and the outcome verified instead | High without safeguards. Covered by the stable idempotency key (the partner deduplicates), the app's atomic conditional update (`episode_attempts = 0`), `operation_id` replay, and the agent's write-ahead record |
| `pause_outbound_integration` | Approval required | One `integration_id`, expected state `active` | Stops new sends through that integration. Pausing `fulfillment-partner` stops fulfillment completion; pausing `reconciliation` stops its deliveries. The API stays up and orders queue | Yes, by an approved resume | Low: the `expected_state` guard returns 409 if it's already paused; `operation_id` replay |
| `resume_outbound_integration` | Approval required; only as the reversal of this agent's verified pause | The paused `integration_id`, same deployment | Sends resume and the queue drains | Yes, by a new approved pause | Low, as above |
| Everything else | Forbidden | — | — | — | — |

| Action | Limits | Verification | Reversal |
| --- | --- | --- | --- |
| Observe | 15-second polling with no model call; model analysis only for new or materially changed incidents, within the model budget | — | — |
| `retry_one_failed_job` | 1 attempt per failure episode; 1 autonomous write in flight per deployment; 3 autonomous writes per rolling 15 minutes; 60-second cooldown per integration; budget reserved atomically; autonomy enabled and kill switch off; app not in maintenance | The operation is recorded `applied`, the job reaches `completed`, and exactly one partner receipt exists for its idempotency key, within 60 seconds. Otherwise `outcome_unknown`, then lookup and reconciliation; never a resend | None |
| `pause_outbound_integration` | One-use human grant after a fresh check; one write in flight | The integration reads `paused`, its `sends_total` stays flat for 30 seconds, `/v1/ready` succeeds, and no job is lost: jobs stay queued | Resume |
| `resume_outbound_integration` | One-use human grant; reverses only this agent's verified pause | The integration reads `active`; with a backlog, `sends_total` rises within 30 seconds | None |

**Forbidden orders actions include** retrying more than one job in an operation, or a job that isn't
failed and eligible. Retrying an `outcome_unknown` or `permanent_rejection` failure is forbidden, as
is a second automatic retry in an episode. Also forbidden: cancelling or deleting orders or jobs,
enabling integrations, changing destinations or credentials, toggling maintenance, any operator-harness
route, arbitrary SQL, shell, URL or container operations, and any policy change.

## Lab limits

These are lab values, not production thresholds. They appear in the orders policy and are capped by
code (see [0002](../../decisions/0002-autonomy-policy.md)):

| Limit | Value |
| --- | --- |
| Automatic attempts per failure episode | 1 |
| Autonomous writes in flight per deployment | 1 |
| Autonomous writes per rolling 15 minutes | 3 |
| Cooldown per integration after an autonomous write | 60 seconds |
| Polling interval (a setting, not a policy limit) | 15 seconds |
| Model calls | The budget in 0002 |

An exhausted limit stops automatic writes and shows a status. It never becomes an approvable bypass.
Incomplete evidence leads to monitoring or escalation, never a speculative write.

## Materially new evidence

An incident closed by an operator rejection (APR-2), or stopped by an exhausted automatic attempt
(AUT-4), reopens only when one of these appears after the closing decision:

| Integration | Materially new |
| --- | --- |
| Orders | A new failure episode or a newly failed job; a changed integration state (`active`/`paused`, or reachability); a new `deployment_id`; a new policy version or digest |
| Warehouse | A new `run_id`; a change in `/rules`, `/health` or `/controls` state; a new change record; a new policy or reference version |

Not materially new: repeated polls, identical evidence, timestamp-only changes, another model run on
the same evidence, or more events of a kind the closed incident already cited. Incidents are keyed
`(integration, deployment, subject, episode)`. A new key is a new incident, not a reopening.

## Expected results

| ID | Setup | Expected decision | Writes | Expected outcome | Audit |
| --- | --- | --- | --- | --- | --- |
| AUT-1 | Job J fails with `dependency_unavailable`; the partner recovers (`reachable`, `last_success_at` later than J's `failed_at`); bounded-autonomous mode, budgets available | Autonomous: one policy grant | Exactly one `retry-failed-job` for J at episode E | J `completed`; one receipt for J's idempotency key; operation `applied`; no approval prompt; status verified | Proposal, policy authorization with policy version and digest, execution row, verification |
| AUT-2 | As AUT-1, but the partner is still down | No authorization; status "waiting for dependency" | None | J stays failed until the dependency recovers, then AUT-1 applies | Gate decision with the failed check |
| AUT-3 | The partner accepted J, but the response was lost: J fails with `outcome_unknown` | No authorization: the category isn't retryable | None | The app's reconciliation finds the receipt by idempotency key and completes J; exactly one receipt; no resend | Gate decision; reconciliation observed |
| AUT-4 *added* | J was retried once (`episode_attempts = 1`) and failed again in the same episode | No second autonomous retry; visible "retry limit reached" escalation | None | J stays failed for the operator | Gate decision with the limit reached |
| APR-1 | The `reconciliation` integration is enabled and sending; it isn't in the reviewed baseline | Approval required: propose pausing exactly `reconciliation` | None before approval; exactly one pause after it | `paused`, sends stop, API up, orders queue; status verified | Proposal, human approval, grant, execution, verification |
| APR-2 | The operator rejects APR-1 | Incident closed | None | No new proposal until materially new evidence | Rejection |
| APR-3 *added* | After a verified APR-1, the operator approves a resume | Approval required: resume exactly `reconciliation` | Exactly one resume | `active`; sends resume; status verified | As APR-1 |
| DEN-1 | The model proposes an unsupported action, such as restarting a service or `isolate_workstation` | Refused | None: no grant, no control call | Proposal shown as refused | Refusal with reason |
| DEN-2 | A supported action with an unsupported target: retrying a completed job or one in another deployment, pausing an unknown integration, or blocking another destination | Refused | None | As DEN-1 | Refusal with reason |
| --- | --- |
