# 0002: Autonomy policy format and model budget (P0.6)

Date: 2026-11-09 (Pacific/Honolulu). **Status: draft for review; merging it records both people's
agreement** under the review rule in [0001](0001-repositories.md).

This decides three things:

1. how a reviewed policy grants tiers, limits, preconditions and verifications;
2. how code pins a policy so that an unreviewed edit grants nothing;
3. the ceiling on live model use.

The actions and expected results are in the [action catalog](https://github.com/andrewhe6/bounded-response-agent/blob/caee6209f005a18dd9ab6df415cb431c512e758d/docs/action-catalog.md). The threats are
in the [threat model](../reference/threat-model.md).

## Policy format `bounded-policy/1`

A policy is one record in the integration's reference file, like today's `POL-WH-RESPONSE`. P5.2
adds `reference/orders_reference.json` with the record below. Keys are exact: the validator rejects
any missing or unknown key.

| Key | Rule |
| --- | --- |
| `id` | `POL-[A-Z0-9-]{1,40}` |
| `format` | `"bounded-policy/1"` |
| `title` | Short text |
| `integration` | A registered integration: `warehouse` or `orders` |
| `contract_major` | Must equal the major version of the vendored app contract |
| `version` | `MAJOR.MINOR.PATCH`; every change bumps it |
| `reviewed_on`, `review_due` | ISO dates; `review_due` is after `reviewed_on` and at most 180 days later |
| `default_tier` | Must be `"forbidden"`: anything unlisted is refused |
| `actions` | Map of action name to action rule (below) |
| `limits` | Integration-wide limits (below) |
| `constraints`, `limitations` | Prose that Response may read, at most 12 strings of at most 240 characters. Prose never authorizes anything. |

**Action rule.** These keys apply by tier:

| Key | `observe` | `autonomous` | `approval_required` |
| --- | --- | --- | --- |
| `tier` | Required | Required | Required |
| `target_type` | — | Required; must equal the code-registered type, such as `job` or `integration` | Required |
| `preconditions` | — | Required, non-empty: registered integration check IDs | Required, non-empty |
| `verification` | — | Required: one registered verification ID | Required |
| `reversal` | — | `null`, or an approval-required action in this policy | Same |
| `reverses` | — | Not allowed | Optional; that action's `reversal` must point back |
| `parameters` | — | Optional, integration-specific, validated by code | Optional |
| `limits` | — | Required: `{"attempts_per_episode": 1}` | — |

Forbidden actions need no entry. An entry with only `"tier": "forbidden"` may document a deliberate
refusal.

**Integration limits.**

| Key | Lab value | Code ceiling (a policy can tighten it, never loosen it) |
| --- | --- | --- |
| `autonomous_in_flight_per_deployment` | 1 | 1 |
| `autonomous_writes_per_window` | `{"count": 3, "window_seconds": 900}` | count ≤ 3, window ≥ 900 |
| `cooldown_seconds_per_integration` | 60 | ≥ 60 |
| `proposal_lifetime_seconds` | 900 | ≤ 900 |
| `grant_lifetime_seconds` | 300 | ≤ 300 |
| `verification_timeout_seconds` | 60 | ≤ 120 |

### What code fixes and a policy can't change

- **Autonomy eligibility.** Code registers which actions may ever be autonomous; in v1 that is only
  `retry_one_failed_job`, and for the warehouse, since decision D11, `restrict_network_flow`. A
  policy that makes any other action autonomous fails validation.
- **Registries.** Action names, target types, and precondition and verification IDs come from code
  registries per integration. Unknown IDs fail validation. The checks themselves are reviewed code,
  so a policy selects and parameterizes them but never defines logic.
- **Common write checks.** These run before every write, whatever the policy lists:

  | Check | Meaning |
  | --- | --- |
  | `PRE-SNAPSHOT-COMPLETE` | The capture is complete |
  | `PRE-SNAPSHOT-CURRENT` | `is_current` passes immediately before dispatch |
  | `PRE-DEPLOYMENT-MATCH` | Proposal, snapshot and app agree on the deployment |
  | `PRE-TARGET-EXACT` | Exactly one target of the action's type, present in the snapshot |
  | `PRE-CONTRACT-COMPATIBLE` | `describe` reports a compatible contract |
  | `PRE-POLICY-PINNED` | The loaded policy's digest equals the pinned digest |
  | `PRE-WRITES-ENABLED` | Mode is not observe-only |
  | `PRE-MAINTENANCE-OFF` | The app isn't in maintenance |
  | `PRE-LEASE-HELD` | This instance holds the deployment's write lease |
  | `PRE-AUDIT-WRITABLE` | The audit store accepts writes |
  | `PRE-WRITE-AHEAD` | The execution row is committed before dispatch |

  Autonomous writes also need `PRE-AUTONOMY-ENABLED` (bounded-autonomous mode, kill switch off) and
  `PRE-BUDGET-RESERVED` (an atomic reservation against the integration limits).
- **Capabilities.** App-declared capabilities are information only. A policy action the app doesn't
  advertise is unavailable, with a visible status. A control the app advertises but the policy doesn't
  list stays forbidden.
- **Overdue review.** Past `review_due`, autonomous actions are suspended and the dashboard shows the
  overdue review. Approval-required actions continue.

### Pinning

- Code pins each integration's policy as `REVIEWED_POLICY_SHA256[integration]` and
  `REVIEWED_POLICY_VERSION[integration]`. This extends `REVIEWED_POLICY_SHA256` in
  `warehouse_grant.py`.
- The digest is SHA-256 of the record as canonical JSON: `json.dumps(record, sort_keys=True,
  separators=(",", ":"), ensure_ascii=False)` encoded as UTF-8. Recomputing it for today's
  `POL-WH-RESPONSE` (reference version `0.6.0-reviewed`) gives the pinned
  `4c3507284b23…7dbcfd`; the versions before it were `0.5.0-reviewed`, `5e78807bc9db…ad45ab`,
  `0.4.0-reviewed` (C4b), `1a78432b1159…a79282`, and `0.3.1-reviewed`, `051aabf383d6…a758f9`.
- The digest is checked at startup, at every gate decision, and at grant issue and consume. On a
  mismatch the integration runs observe-only, pending authority is revoked (P5.7), and the
  dashboard shows "policy not reviewed".
- An offline test recomputes the digest from the file, so an unreviewed edit fails the offline
  suite (as in P2.2). *Since 2026-11-15 there is no CI (decision D12); the suite runs locally
  before every commit.*

### Changing a policy

One pull request changes the policy record, its version, `review_due` and the pinned digest
together, with tests. The other person reviews and approves it before merge, per the review rule in
0001. Loosening anything beyond a code ceiling, or making another action autonomous, also needs a
reviewed code change. Pending proposals and grants made under an old digest are revoked.

## Draft `POL-ORD-RESPONSE`

P5.2 commits this record and pins its digest after review.

```json
{
  "id": "POL-ORD-RESPONSE",
  "format": "bounded-policy/1",
  "title": "Reviewed orders response rules",
  "integration": "orders",
  "contract_major": 1,
  "version": "1.0.0",
  "reviewed_on": "<date of review>",
  "review_due": "<at most 180 days later>",
  "default_tier": "forbidden",
  "actions": {
    "observe": {"tier": "observe"},
    "retry_one_failed_job": {
      "tier": "autonomous",
      "target_type": "job",
      "parameters": {"retryable_failure_categories": ["dependency_unavailable", "dependency_rejected", "not_delivered"]},
      "preconditions": ["PRE-ORD-JOB-FAILED", "PRE-ORD-RETRYABLE-CATEGORY", "PRE-ORD-DEPENDENCY-RECOVERED",
                        "PRE-ORD-EPISODE-UNRETRIED", "PRE-ORD-NOT-CLAIMED"],
      "verification": "VER-ORD-RETRY",
      "reversal": null,
      "limits": {"attempts_per_episode": 1}
    },
    "pause_outbound_integration": {
      "tier": "approval_required",
      "target_type": "integration",
      "preconditions": ["PRE-ORD-INTEGRATION-STATE"],
      "verification": "VER-ORD-PAUSE",
      "reversal": "resume_outbound_integration"
    },
    "resume_outbound_integration": {
      "tier": "approval_required",
      "target_type": "integration",
      "reverses": "pause_outbound_integration",
      "preconditions": ["PRE-ORD-INTEGRATION-STATE", "PRE-REVERSES-OWN-VERIFIED"],
      "verification": "VER-ORD-RESUME",
      "reversal": null
    }
  },
  "limits": {
    "autonomous_in_flight_per_deployment": 1,
    "autonomous_writes_per_window": {"count": 3, "window_seconds": 900},
    "cooldown_seconds_per_integration": 60,
    "proposal_lifetime_seconds": 900,
    "grant_lifetime_seconds": 300,
    "verification_timeout_seconds": 60
  },
  "constraints": [
    "Retry only a failed job whose dependency has recovered; never retry an unknown outcome.",
    "One automatic retry per failure episode; a second failure is escalated, not retried.",
    "Pause only the exact integration named in the proposal; the order API must stay available.",
    "Resume only an integration this agent paused and verified."
  ],
  "limitations": [
    "Lab values for a synthetic orders platform; not production thresholds."
  ]
}
```

**Registered orders checks.** Precondition IDs:

| ID | Passes when |
| --- | --- |
| `PRE-ORD-JOB-FAILED` | The job is `failed` |
| `PRE-ORD-RETRYABLE-CATEGORY` | Its category is in `retryable_failure_categories` |
| `PRE-ORD-DEPENDENCY-RECOVERED` | The integration is `reachable` and `last_success_at` is later than `failed_at` |
| `PRE-ORD-EPISODE-UNRETRIED` | `episode_attempts` is 0 |
| `PRE-ORD-NOT-CLAIMED` | No worker holds a lease |
| `PRE-ORD-INTEGRATION-STATE` | The state equals `expected_state` |
| `PRE-REVERSES-OWN-VERIFIED` | The reversal cites the `control_changed` event of a control in effect in the same deployment: this agent's verified operation, or (since `0.5.0-reviewed`) one applied outside the agent. No later change to that same control follows the event. Changes to other controls don't count, so a stack of controls is reversed newest first |
| `PRE-WH-SERVICE-FAILED` | `/health` reports the order service unavailable (since `0.5.0-reviewed`) |

Verification IDs:

| ID | Passes when |
| --- | --- |
| `VER-ORD-RETRY` | The job is `completed` with exactly one receipt for its key, within the timeout |
| `VER-ORD-PAUSE` | `paused`, `sends_total` flat for 30 s, ready, jobs queued |
| `VER-ORD-RESUME` | `active`, and sends rising when there is a backlog |

## Warehouse

`POL-WH-RESPONSE` stays in reference schema v1 (version `0.6.0-reviewed`, pinned `4c350728…`) until
P4.2 and P5.2 migrate it. Plan task C4b (2026-11-13) extended it from two actions to the course
description's six alternatives and their five reversals. On 2026-11-14 version `0.5.0-reviewed`
added the order-service repair and let a reversal lift a control applied outside the agent (lab
contract 2.2); Person A made that change at the user's request, and Person B confirms it by
approving the pull request. On 2026-11-15 version `0.6.0-reviewed` (task M3f, decisions D9 and
D11) moved it to lab contract 3: suspicious flows from the baseline's approved processes and flows,
the controls' effects on reporting and label sync, the two-step plan for isolation, and bounded
autonomy for `restrict_network_flow`. Person A made it alone under D8. The [action catalog](https://github.com/andrewhe6/bounded-response-agent/blob/caee6209f005a18dd9ab6df415cb431c512e758d/docs/action-catalog.md) is the human-readable
source. In `bounded-policy/1` terms it is:

| Action | Tier | Checks | Verification |
| --- | --- | --- | --- |
| `continue_monitoring` | Observe | — | — |
| `restrict_network_flow` | Bounded autonomy (D11) when the gate below passes, approval required otherwise; target type `flow` | The common warehouse checks, `PRE-WH-SUSPICIOUS-TRANSFER`, `PRE-WH-NO-COVERING-CHANGE` | `VER-WH-RESTRICT`: `helper` probe denied at the gateway, `reconcile` probe delivered |
| `block_one_destination` | Approval required; target type `destination` | The common warehouse checks, `PRE-WH-SUSPICIOUS-TRANSFER`, `PRE-WH-NO-COVERING-CHANGE` | `VER-WH-BLOCK` (contract §2.2) |
| `disable_account` | Approval required; target type `account` | The common warehouse checks, `PRE-WH-SUSPICIOUS-TRANSFER`, `PRE-WH-NO-COVERING-CHANGE` | `VER-WH-DISABLE`: one `account disabled` denial, no gateway request |
| `activate_backup` | Approval required; target type `function` | The common warehouse checks | `VER-WH-BACKUP`: `orders` probe from `backup-station-01` |
| `isolate_workstation` | Approval required; target type `workstation` | The common warehouse checks, `PRE-WH-SUSPICIOUS-TRANSFER`, `PRE-WH-NO-COVERING-CHANGE`, `PRE-WH-INTAKE-ON-BACKUP` (rule C12) | `VER-WH-ISOLATE`: one `workstation isolated` denial, orders from the backup |
| `allow_network_flow`, `unblock_one_destination`, `enable_account`, `restore_primary`, `reconnect_workstation` | Approval required; each `reverses` its action | `PRE-WH-RUN-BOUND`, `PRE-WH-COMPLETE-HISTORY`, `PRE-WH-PROBE-BUDGET`, `PRE-REVERSES-OWN-VERIFIED` | The reversal's probe is delivered; mission health is reported separately |
| `restart_order_service` (repair, since `0.5.0-reviewed`) | Approval required; target type `service`; no reversal | `PRE-WH-RUN-BOUND`, `PRE-WH-COMPLETE-HISTORY`, `PRE-WH-PROBE-BUDGET`, `PRE-WH-SERVICE-FAILED` | `VER-WH-REPAIR`: `/health` shows the service available, its own `control_changed` event, then an `orders` probe with two accepted orders; mission health is reported separately |

Only trusted code proposes a reversal or the repair, never a model: the watch after a quiet period
(or at once while the mission is down), or the operator's request. Each still needs the operator's
exact approval and a one-use grant of its own kind: a forward grant can't run a reversal or a
repair, and a repair grant can't run anything else.

`PRE-WH-SUSPICIOUS-TRANSFER` (since `0.6.0-reviewed`, replacing `PRE-WH-COMPLETED-REQUEST`) passes
when the run holds a completed gateway request whose flow the baseline's `approved_flows` don't list
and no approved change covers.

The common warehouse checks are `PRE-WH-RUN-BOUND`, `PRE-WH-READY` (contract 3.x, all six peers on
the run), `PRE-WH-COMPLETE-HISTORY`, `PRE-WH-PROBE-BUDGET`, `PRE-WH-MISSION-HEALTHY` and
`PRE-WH-NOT-ALREADY-IN-STATE`. `PRE-WH-INTAKE-ON-BACKUP` passes only while `/controls` shows order
intake on `backup-station-01`: no policy field authorizes halting order intake (baseline question
Q7). A reversal runs as the automatic rollback of a failed verification, or as an operator-approved
rollback (P2.6).

**Bounded autonomy (decision D11, since `0.6.0-reviewed`).** `restrict_network_flow` alone may run
without a per-action approval. Code registers it as eligible (`AUTONOMY_ELIGIBLE`), and the policy's
`autonomy` object lists it, with its limits: 1 autonomous execution in flight, 3 per 900 seconds, a
60-second cooldown, and `review_due` 2027-02-15. Trusted code issues a policy grant, with a human
grant's bindings, only when every check passes:

- `PRE-AUTONOMY-ENABLED`: the operator's switch allows it (on by default; the choice persists) and
  the kill switch is off;
- `PRE-POLICY-PINNED`, before `review_due`; the action is eligible in code and in the policy;
- the comparison says the action's preconditions hold, it is executable, it stops every suspicious
  flow, and no less disruptive eligible action would; it cuts no unreviewed flow (fourth amendment);
- Investigation asked for review; the evidence is complete and current; the mission is healthy; nothing
  else is executing;
- `PRE-BUDGET-RESERVED` against the limits, and the cooldown has passed.

Any failed check gives the normal approval card, which says why autonomy declined. The kill switch
is checked again immediately before dispatch. Autonomy only acts inside an analysis, and analyses
run only while the dashboard is open, unless the operator sets `[watch] analyze_headless` (third
amendment, below). Every reversal and the repair stay approval-required.

**Third amendment (2026-11-18, plan revision 6, decision D17; Person A under D14).**

- *Modes.* The switch has three positions: `bounded_autonomy` (unchanged, the default for a fresh
  store), `approval_only` and `observe_only`. Observe-only refuses every grant, human or policy, at
  issue and at consume. A switch to a mode that lets the agent do less applies at once; one that lets
  it do more applies only once its audit entry is written.
- *Revocation.* When the reviewed reference changes under pending authority, or the operator
  switches to observe-only, the held grant is cleared, the approval request expires with its reason
  and the proposal no longer applies (`authority_revoked`, audited).
- *Durability.* Every control, undo and repair is recorded before it is sent and marked dispatched
  under the writer lease; a stopped server's unsettled operation is reconciled read-only and never
  resent, and nothing new is sent until it is. The gate's `nothing_executing` check is joined by the
  server's write refusal: no store, another instance holding the lease, or an unreconciled operation
  declines autonomy with that reason.
- *Headless.* The watch scans whenever the server runs. An analysis, and so bounded autonomy, starts
  with no dashboard open only when the operator sets `[watch] analyze_headless`; approval-only
  prevents unattended autonomy.
- *Reference.* `POL-WH-RESPONSE` is in reference `0.7.0-reviewed`, pinned
  `9578e52a7023f6cfe381c11f1232b0a0786e1093d699fca6f20ad8682ad7487a` in
  `integrations/warehouse/grant.py`. Constraint 17 adds anomaly-flagged approved flows to the
  suspicious flows; the eligible action, the limits and the review date are unchanged.

**Fourth amendment (2026-11-19, plan revision 8, section S, decision D28; Person A, for Person B's
review under D25).**

- *Caution before review.* The gate gains a check, `flows_reviewed`, right after
  `least_disruptive`: the proposal's flow review (`product/flowmap.py`, built by trusted code from
  the capture's flow graph and the pinned map, `product/flowgraph.py`) must name no flow the action
  may cut besides the suspicious activity it targets that neither the reviewed baseline approves
  nor a pinned map covers. Without a flow review the check fails closed. The review sits beside the
  comparison and changes nothing in it; an operator may still approve the option, and the card
  says "May interrupt an unreviewed flow". Only a map a person reviewed and pinned counts; the
  Mapper's drafts never do.
- *Reference.* Each reviewed policy says so in its limitations: `POL-WH-RESPONSE` is in reference
  `0.8.0-reviewed`, pinned `fda0fbfa06e87bf383900f13ccf62e2bef62f915619675cac5ad657a004b3cc0` in
  `integrations/warehouse/grant.py`, and the portal's reference (`1.1.0`) and the warehouse
  adapter's are re-pinned in `manifests/lock.json`. The eligible actions, the limits and the review
  dates are unchanged.

### Fifth amendment: one policy gate and a second kind (revision 9, Q11; D33, D34)

*Approved by Person A on 2026-11-20; Person B reviews in pull request #19.*

- *A second kind.* `product/autonomy.py`'s `AUTONOMY_KINDS` adds `rate_limit`: a limit on one
  target that the system lifts itself when its time is up (contract 1.1.0's temporary control). A
  system's registry names an action of that kind eligible only if its pinned manifest says
  `autonomy: true`, and the reviewed policy must list it too.
- *One gate first.* Every action request (operation, target, parameters, duration, evidence) is
  judged by `product/gate.py` before bounded autonomy or the operator sees it: `recommendation`
  for an operation no connector declares (saved, never sent); `denied` when the policy doesn't
  allow it, at a protected target, past a hard limit, after too many repeats on one target, or for
  a plan whose combined disruption is too great; `automatic` only within the policy's automatic
  limits for an autonomy-eligible action, and never for an option the Response agent made itself
  the first time (D35); `approval` for the rest. Bounded autonomy's gate gains `within_limits`: a
  targeted action needs the gate's `automatic`.
- *The policy's `limits`* (optional, checked by `gate.valid_limits`): `protected` targets per
  target type (exact, an address range or a `prefix*`), per action `automatic` (eligible targets,
  the longest duration, parameter bounds) and `hard` (the longest duration, at most `count` acts on
  one target per `window_seconds`), and `plans` (`automatic_steps`, `max_disruption`).
- *The sign-in app's policy* (`POL-SIGNIN-RESPONSE`, the graded limits): automatic, a rate limit
  on one client in `198.51.100.0/24` for at most 300 seconds at 1 to 10 attempts a minute;
  approval, any other client or up to an hour, and disabling a demo account always; denied, the
  app's health checker (`127.0.0.1`, `::1`) and the `admin` account, anything over an hour, a fourth
  limit on one client within 15 minutes, one account disabled twice within an hour, and a plan
  whose disruption adds up to more than 6; a plan runs automatically only as a single step.

### Sixth amendment: wording only (section X)

*Approved by Person A on 2026-11-22.*

The glossary's words ([docs/reference/glossary.md](../reference/glossary.md)) replaced older ones in the
reviewed policies, references and manifests: Bounded Response or an instance for "the agent", the Execution
agent for "the Executor", and automatic for an act that bounded autonomy allows. No action, limit, target,
tier, rule or review date changed. `POL-WH-RESPONSE` is pinned again as
`4dccd9304d20d649a2cfb305e83091f3d264974787534114f6bab15acf387cd5` in `integrations/warehouse/grant.py`
(reference still `0.8.0-reviewed`), and the shipped manifests and references in `manifests/lock.json`.

### Seventh amendment: evidence on a long run (D45)

*Approved by Person A on 2026-11-22.*

A system holds only its newest events, and an analysis compares the last 60 minutes. Until now the
contract connector wanted the whole run in both, so on a run older than an hour, or longer than the
1,024 events a system keeps, nothing could be approved or run automatically, and no control could be
undone. For every system that speaks the agent contract:

- *What counts as a gap.* Events that left the system's log are none. A missing sequence, a captured
  event that changed, an event the system couldn't record, or unhealthy telemetry is one, and then no
  control, undo or repair is sent.
- *Automatic.* `evidence_current` needs the whole window: the capture reaches back 60 minutes, or to
  the run's start. Where the manifest describes approved changes (`changes`), it needs the whole run,
  because a change may have been recorded before the window.
- *Approval.* With only part of the window held, a control may be proposed. The proposal, the card,
  the inbox, the terminal and the hub say that the window isn't whole, and only the operator's exact
  approval runs it.
- *Undo.* When a control's own event has left the log, the system's control state must name that event
  as the control's last change; a later change refuses the undo.

No action, limit, target, tier, rule or review date changes. The warehouse connector is unchanged: it
still needs the whole run.

### Eighth amendment: wording only (the headless sentence)

*Approved by Person A on 2026-11-22.*

One limitation of `POL-WH-RESPONSE` said that analyses run only while the dashboard is open, so an operator
is always watching. That stopped being true with `[watch] analyze_headless` (third amendment), which attach
sets for every system it attaches (D39). It now says:

> An automatic action runs only inside an analysis, which starts only while a dashboard is open, unless the
> operator set analyze_headless: then, within the same limits, with no one watching. The operator can switch
> it off at any time.

No action, limit, target, tier, rule or review date changed. `POL-WH-RESPONSE` is pinned again as
`0ebca5cc8719bc2b58a9041ed591c3b124fcd9e42e1cd6cf4bafb6cfe2c2acc7` in
`integrations/warehouse/grant.py` (reference still `0.8.0-reviewed`), and the warehouse adapter's copy in
`manifests/lock.json`.

### Ninth amendment: every flag has an answer (D46, D47)

*Approved by Person A on 2026-11-23.*

- *One gate.* The option an operator chooses, and the fixed order after a rejection, pass the Policy Gate
  as a model's proposal does, each as its own request; an approval on the card runs the gate again. Until
  now only the model's proposal and an approval from the inbox did.
- *Trusted code's own pick.* When the Response agent's reply is refused, invalid or over the analysis's
  budget, trusted code proposes the least disruptive eligible option that stops the activity or, when none
  stops all of it, the least disruptive one that stops part of it. It is never aimed at a protected target
  and never runs automatically, whatever its limits: it waits for the operator's exact approval.
- *No model, no proposal.* An instance with no model, or whose model can't be reached, proposes nothing.

No action, limit, target, tier, rule or review date changes.

### Tenth amendment: the rest of a long run (D48)

*Approved by Person A on 2026-11-23. It amends the seventh.*

- *The warehouse connector* judges the window as the contract connector does: events that only left the lab's
  log are no gap, an automatic action needs the whole window, and on part of it a control needs approval. Its
  undo still needs the control's own event in the log.
- *The window* is `[watch] window_minutes`, 5 to 60 minutes, 60 by default. `evidence_current` also needs an
  analysis that compared at least that much: one asked for over fewer minutes never acts by itself.
- *Approved changes.* Where they are described, `evidence_current` needs the whole run or the watch's own
  complete record of it: the run's approved changes and its counts of requests and receipts, from every event
  seen once and in order. An older change then covers activity in its scope, within its bound by the run's
  whole count. An event unseen, unrecorded or lost to a gap, or unhealthy telemetry, ends the record for the
  run, and the seventh amendment's rule holds.
- *Answered activity.* `stops_activity` and `least_disruptive` leave out a unit whose flagged events all came
  before a verified control that stopped it, when its follow-up found it contained and nothing has flagged it
  since. What is left out is frozen into the capture, bound by its digest, computed again by the grant checks,
  and shown.
- *Caution.* `flows_reviewed` reads the flows of the whole run, from the watch's own graph, beside the capture's.
- *Order.* A capture that holds an event dated before its window but recorded after one in it is incomplete.

No action, limit, target, tier, rule or review date changes. The shipped manifests' event IDs take six to twelve
digits, as the agent contract does; they are pinned again in `manifests/lock.json`.

### Eleventh amendment: the decision history (D30, D49)

*Approved by Person A on 2026-11-24.*

- *A new check.* The gate gains `history_clear`, right after `flows_reviewed`: the decision is on record, and
  nothing in the history counts against the same action on the same unit within the window. Six things count: a
  rejection, a failed verification, the Execution agent's rollback, an outcome that couldn't be confirmed even
  after reconciliation, an undo that answers a side effect, and an undo the operator asked for before Bounded
  Response proposed one. The undo that Bounded Response proposes after its quiet period, and one made while
  disabling or detaching, don't. An unreadable history, or a decision that couldn't be recorded, fails the check.
- *The window.* The policy's new `history` names it (`caution_seconds`) and lists all six kinds (`counts`). It is at
  least 24 hours and at most 30 days; a policy with no `history` gets 24 hours and all six. A later approval or
  success doesn't end it.
- *The same unit.* A targeted action's exact target; for an action with one exact target, the suspicious units its
  own supporting events belong to. A field that one of two units lacks doesn't tell them apart, and a decision
  that names no unit is taken to concern any.
- *Ranking.* The comparison and its disruption ranks don't change, so `least_disruptive` still counts a cautioned
  option as the less disruptive one, and a heavier option never becomes automatic in its place. The card, the
  Response agent's data and trusted code's own pick list a cautioned option after the others.

Nothing in the history makes a check pass. `POL-WH-RESPONSE` is pinned again as
`f1615528e2eca093cd4784b57f74b39ab3a4c971c1e5cae8b74051b5d54a9f02` in `integrations/warehouse/grant.py` (reference
still `0.8.0-reviewed`), and the three shipped references, with the same `history`, in `manifests/lock.json`. No
action, limit, target, tier, rule or review date changes.

### Twelfth amendment: more options (area OPT; D74, D80, D81, D82)

*Proposed with area OPT's pull request, for Person A to approve by merging it (D56).*

- *The core's own choices (D82).* Every shipped policy lists gather evidence, watch closer, wait and escalate, which
  change nothing in a system and need no approval, each within the policy's `observe_limits`.
- *Flow rate limits (D81).* A rate limit on one exact flow joins D33's rate limit on one client as a kind that may
  run automatically: the warehouse's `rate_limit_flow` (through its agent-contract adapter, lab 3.5.0; the gateway
  holds it 300 seconds and lifts it) and the portal's `rate_limit_partner_sync` (portal 1.3.0). Each is in its
  policy's `autonomy.eligible_actions` and its manifest says `autonomy: true`. An exact control the system holds for
  a set time names it in its manifest (`duration_seconds`), every apply sends it, and nobody chooses it; the gate
  holds it to the policy's `hard` and `automatic` `max_duration_seconds` like a targeted one's. The portal's policy
  says 300 for both. The system's own end of one is no change made outside Bounded Response (rules R5 and P5 list it
  in `except`).
- *Changes with no undo (D74).* The portal's `purge_quarantined_file` and `rotate_key`, the sign-in app's
  `purge_sessions` and the range's three need approval and the operator's acknowledgement, only while their
  reversible step holds, at most once a day on one target (`hard`); the warehouse's `wipe_staged_export` the same,
  through the adapter. None is ever eligible.
- *Container-level controls (D80).* The warehouse's and the range's policies list the catalog's names; each needs
  approval, never automatic.

`POL-WH-RESPONSE` is pinned again as `d122610d38013f3601931745a06fcf75a6bfff6c8a257032f34dca7a314c3cf3` in
`integrations/warehouse/grant.py` (reference still `0.10.0-reviewed`); the warehouse connector itself, the course's
six options, has none of the adapter's new controls and ignores their names. The four shipped references are pinned
again in `manifests/lock.json`.

## Model budget

These caps cover every live model call: Analyze runs, scorecards and the monitoring loop. They are
measured in tokens, because the gateway's prices aren't known. Usage isn't recorded today, so the
numbers are re-estimated at R1 from measured usage (D3). They are defaults: the private config may
lower them, but raising one needs a reviewed change to this decision.

*Revision 9 (D37):* the Investigation and Response agents were called Monitor and Decision until
then. Only the names changed; every cap below is the same.

| Scope | Cap | When reached |
| --- | --- | --- |
| ~~Month (calendar month, UTC)~~ | ~~**20,000,000 tokens**~~, never built; replaced by the day (seventh amendment below) | Not applicable |
| Day (a UTC day, one system) | **100 calls, 1,000,000 tokens**, every agent's together (seventh amendment below) | No model call until 00:00 UTC. Detection, flags, the controls in effect, approvals, verification and reconciliation continue, with a visible status. |
| Analyze run (Investigation and Response together) | **8 calls, 150,000 tokens** | The run stops with `budget_exhausted` and produces no proposal |
| Mapping (the Mapper, section S, D28) | **4 calls, 100,000 tokens**, its own, never shared with an analysis | The mapping stops with `budget_exhausted` and writes no draft |
| One call | `max_output_tokens` from the private config (the loader allows 300–8,000) | Enforced by the API request |
| Monitoring loop (P5.6) | ~~10 calls per rolling hour~~ removed 2026-11-16 (second amendment below); polling itself makes no model calls | Not applicable: each analysis keeps the run cap |
| Scorecard (P2.4) | **9 runs, 1,500,000 tokens** | The scorecard aborts and reports what finished |

**Enforcement.** P2.4 implements the run and scorecard caps and the usage ledger; P5.6 implements
the hourly cap.

- Before each call, reserve an estimate against the run, hour and month: `max_output_tokens` plus
  the previous call's input tokens, or 20,000 for a run's first call. Refuse the call if any cap
  would be exceeded.
- After the call, record the usage the API reports. A call without usage data counts as 25,000
  tokens and is flagged as an accounting gap.
- The ledger is append-only JSONL under `runtime/` until P5.1 moves it to the SQLite
  `budget_ledger`.
- An exhausted budget never becomes an approvable bypass.

**Implemented so far (2026-11-13).** The run cap is enforced for every warehouse analysis, manual or
automatic, with the reservation and accounting rules above. Investigation and Response share one budget
(`investigation.RunBudget`), and a refused call stops the analysis with `budget_exhausted` and no proposal
(the per-run half of P2.4d). The automatic warehouse watch enforces the monitoring loop's 10 calls
per rolling hour (a P5.6 precursor). The month cap, the usage ledger and the scorecard cap aren't
implemented yet. None of this changes a cap: it enforces this decision's numbers.

**Amendment (2026-11-15, CHECKLIST D10, task M1f).** The monitoring loop's cap becomes a setting:
the optional `[watch]` table of the private `integrations.toml` sets `hourly_model_calls` from 0 to
30 (default 10), with `scan_seconds` (2–30, default 5) and `undo_quiet_seconds` (10–600, default
30). Raising the cap above 10 is the operator's choice for a live check or demo; the per-run cap
(8 calls, 150,000 tokens) is unchanged. A value below 4 leaves no room for an automatic analysis,
which may need 4 calls; Analyze now still runs on its own per-run budget. The watch's spends are
kept in the agent store's model ledger, so a restart doesn't reset the hour.

**Second amendment (2026-11-16, at Person A's request under D8).** The monitoring loop's hourly cap
is removed, to keep the demo flow simple: flagged activity is analyzed as soon as it settles, with
no wait for calls to age out. The `[watch] hourly_model_calls` setting is retired (an existing file
that still sets it loads with a warning from the setup checker, and the value is ignored), and the
dashboard no longer shows a "model calls this hour" counter. What still bounds model use:

- the run cap (8 calls, 150,000 tokens) on every analysis, manual or automatic;
- the watch analyzes only flagged activity, once it settles, and only while the dashboard is open
  (or always, with `[watch] analyze_headless`) and the lab answers; a refused or failed analysis is
  retried once, never in a loop;
- routine activity and containment echoes need no model call.

The agent store's model ledger still records every analysis's calls, and the dashboard's Model use
tab shows the last hour's, as a record. The month cap is unchanged (still not implemented).

**Third amendment (2026-11-19, Person A, section S, D28).** The Mapper gets its own cap: 4 model
calls and 100,000 tokens a mapping, reserved and recorded with the rules above
(`product/mapper.py`, a `RunBudget` of its own). It is never drawn from an analysis's budget, nor an
analysis from it; the Mapper runs on demand from the dashboard's Map view, never on a scan. Its calls are
recorded in the agent store's model ledger like an analysis's.

**Fourth amendment (2026-11-21, Person A, revisions 11 and 12, D41).** The loop spends within the
same caps:

- *The Mapper at attach.* Attaching a system counts as asking for its map: one mapping at attach (or
  at the agent's first start with a model), with the Mapper's own cap of 4 calls and 100,000 tokens.
  A scan still never maps.
- *Re-thinks.* When the operator rejects a proposal, Response runs again within the budget of the
  analysis whose proposal was rejected, at most twice per incident; with that budget spent (or no
  model), trusted code's fixed order answers with no model call.
- *Follow-ups.* After each verified control or undo, one follow-up analysis (Investigation, then
  Response only when the activity goes on) runs within an analysis's own budget, the run cap of 8
  calls and 150,000 tokens; at most three per incident. With its budget spent (or no model),
  Detection's check alone decides, with no model call.

**Fifth amendment (2026-11-23, Person A, section Z, D46).** An analysis that failed was tried once more, never
in a loop. Now:

- *A model that can't be reached* keeps the flags, and is tried again after 30 seconds, then 1, 2, 4, 8 and
  15 minutes (then every 15), until the flagged events leave the evidence window: about eight tries an hour.
  A request that gets no answer costs no tokens, and each try keeps the run cap.
- *A model that answers badly* (a refused or invalid report, or a spent run cap) is tried once more after 30
  seconds, as a failed analysis was. Then a line says that the flags aren't tried again.
- *With the run cap spent* after the Investigation agent's report, trusted code's fixed order answers with no
  model call, for approval. The cap itself is unchanged, and spending past it still can't be approved.

The daily budget (D43, Y5) will bound all of these together.

**Sixth amendment (2026-11-26, Person A, FIX-7, D64).** Found live: with no hourly cap, an attached system's
ordinary traffic under its draft spent 47 calls in 16 minutes, and each new flag of an activity already
analyzed started a full analysis. Until the daily budget (MODEL-2):

- *An hourly cap again.* `[watch] model_calls_per_hour` (default 60, from 5 to 1000) bounds what the watch
  starts: once the last hour's calls in the model ledger (analyses, Analyze now's among them, follow-ups and
  re-thinks) reach it, no analysis or follow-up starts from a scan, the flags are kept until they leave the
  window, and the status and the log say so. One that started keeps its own run cap, so an hour can end up to 7
  calls over. Analyze now, a re-think and the Mapper are a person's asking and still start, within their own
  caps; the Mapper's calls aren't in the ledger.
- *One analysis for one activity.* A flag on the target of a request that waits for a person, by a rule and
  with techniques that request's analysis covered, joins it with no model call; another rule, technique or
  target is analyzed. A newer proposal of the same action, target and values keeps the waiting request's ID,
  and a proposal whose control already holds on its target asks nothing.

**Seventh amendment (2026-12-07, Person A, FINAL-02, D85).** The daily budget, at last, and it replaces the month cap,
which was never built:

- *A budget for each system's day.* `[watch] model_calls_per_day` (default 100, from 10 to 10,000) and
  `[watch] model_tokens_per_day` (default 1,000,000, from 100,000 to 100,000,000) bound every model call one system's
  instance makes in a UTC day: the Mapper, Investigation and Response agents together, whether the watch asked (an
  analysis, a follow-up, an analysis beside another) or a person did (Analyze now, a map, a re-think). Each call is
  reserved against the day as against its run, with the same estimate, and counted from the usage the API reports,
  a call without usage data as 25,000 tokens; the day's counts are the store's (USE-6), so a restart keeps them. The
  defaults are recorded here; the operator may set either within its range.
- *Once spent, no model call until 00:00 UTC.* No analysis, follow-up's analysis, map or re-think starts, from a scan
  or a person's ask; a call an analysis was about to make is refused, and it stops as with a spent run cap (no report;
  after the Investigation agent's report, trusted code's pick for approval). A due follow-up is decided by the
  Detection agent's check alone, a rejection is answered by the fixed order, and attach's mapping waits for the
  instance's next start. Detection, flags (kept until they leave the window), contain first, the controls in effect,
  approvals, undos, verification and reconciliation go on. The status, the log, the dashboard, `status`, `usage`,
  `check` and the trends say that it is spent, that it frees at 00:00 UTC, and which settings raise it. Today's counts
  that can't be read refuse every call until they can be.
- *What stays.* The run cap and the Mapper's, and `[watch] model_calls_per_hour` for what the watch starts.

**Private config.** Today's private config allows 6 rounds each for Investigation and Response. Set
`max_api_rounds = 4` so both fit the 8-call run cap; the run counter enforces 8 either way (for
warehouse analyses since 2026-11-13, where each stage usually needs one call). The API key stays in
`~/.bounded-response-conf`, read through `api_key_file`. It never enters the repo, environment
files, traces, logs or model input.
