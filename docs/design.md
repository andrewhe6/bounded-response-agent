# Design notes

Detailed behavior of the agent, moved verbatim from the README on 2026-11-10. The
[README](../README.md) covers setup and gives a short summary; this page is the
reference for how each part behaves and what it checks.

## Warehouse mode

### Automatic watch

`warehouse_watch.py` scans the lab every 5 seconds (`SCAN_SECONDS`). It runs
only while it is switched on, the dashboard has polled `/api/watch` in the last
15 seconds in warehouse mode, and the lab answers. A scan makes no model call:
it reads `/ready`, `/health`, `/controls` and the 100-event tail through the
read-only adapter, and keeps a run and sequence cursor so it looks only at new
events. Review rules flag, each with its ID in the log, the incident and the evidence view (M3b):

- R1, a process the reviewed baseline doesn't approve, with unknown approval, or running as an
  account the baseline doesn't expect;
- R2, an upload on a flow (host, process, destination) the baseline doesn't approve, whether
  completed, denied or failed;
- R3, an inventory read by a process outside the baseline's readers, a bulk export, or more rows
  than its bound;
- R4, a `control_denial`, or a control that denied an approved flow;
- R5, a `control_changed` (the agent's own are skipped);
- R6, an order-service outage, or an unhealthy `/health`.

An approved change record is logged as context (I1). Without a readable baseline nothing counts as
approved, so R1-R3 flag every process start, upload and read. A flag means "worth an
analysis", never proof of intent.

When flagged activity has settled (one scan with no new events), the watch
first decides whether a model is needed at all:

- **A containment echo needs none.** If every flagged event is a helper attempt
  that a control this agent applied and verified has already stopped, the watch
  logs `contained` and analyzes nothing. That covers the helper's upload denied
  under the agent's flow restriction or destination block, a refused activity
  under its account disable or isolation, and the helper's process start when the
  same batch holds its denied upload. Each must come after the agent's own
  control event. The control must still be in effect on `/controls`, the event
  tail must still reach back to that control event, and no later
  `control_changed` may have touched the control (an operator could have undone
  and reapplied it from the lab CLI). A completed upload, the approved
  reconciler's denied upload, a control changed outside the agent or an
  unhealthy mission is always analyzed.
- **Nothing is analyzed while the mission is down.** No containment is
  eligible then (`mission_healthy`), so flagged activity waits until the lab
  recovers, and a service-failure event is never queued for analysis. The
  watch asks for a restore proposal instead (below).
- Otherwise it starts one automatic analysis (`POST /api/analysis/start` runs
  the same path), with at most 2 model calls per stage (`monitor.ROUND_CAP`).

It records what the analysis used when it ends, in the agent store's model
ledger; there is no hourly cap (decision 0002's second amendment), and every
analysis keeps its own cap of 8 calls and 150,000 tokens. It never approves or
executes: a proposal waits for the operator as before. If the
analysis can't start, for example because the model settings are invalid or the
evidence capture failed, the watch logs why once, keeps the flags and tries
again every 30 seconds.

After an execution or rollback, the watch moves its cursor past the events
written meanwhile, because the Executor's verification probes produce helper
activity of their own. An analysis started through the API covers pending
flags. The server reports each finished analysis, execution and rollback to the
watch as it ends, so the log keeps them even when the operator acts before the
next scan.

**Analyze now.** The dashboard shows this button only while flagged activity
waits that the watch can't analyze yet because a start was refused. It calls
`POST /api/analysis/start`, which covers the pending flags. That analysis
spends from its own per-analysis budget (8 calls and 150,000 tokens) and isn't
retried; the watch logs its start and outcome.

**A second look, at most once.** The watch itself answers the two cases where
flagged activity would otherwise stay unanswered. When a model error or a change in the lab cuts an automatic analysis
short (`retryable`, `stale_evidence` or `stale_run`), it analyzes once more
after 30 seconds; that retry is never retried. When a proposal that waited for
the operator lapses because the lab changed under it (`stale_reason:
evidence_changed`), it analyzes the run again; a proposal that only expired is
logged and left. Each is one more analysis with its own per-analysis cap.

**Restores are proposed, never applied.** The server lists what could bring the
lab back to normal (`restore_candidates`), most urgent first, each keyed by the
event it answers:

1. The repair `restart_order_service`, when the scan shows the order service
   down, keyed by its latest failure event.
2. The undo of the agent's newest verified control still in effect. The
   server keeps a stack of them, so several controls are undone newest first.
3. The undo of each control applied outside the agent, keyed by the
   `control_changed` event that applied it.

The watch asks for the first candidate it hasn't proposed yet, once per key. A
repair is asked for at once. An undo waits until nothing has been flagged for
30 seconds (`UNDO_QUIET`), unless the mission is down, when it is asked for at
once too. No restore is asked for while another proposal waits. A flagged
event, including an attempt a control stopped, starts the quiet period over.
The proposal is built by trusted code from a fresh read, marked `proposed_by:
agent`, audited, and changes nothing until the operator approves it. The
dashboard's request button asks for the same candidate.

**One line per tick.** Every tick logs one line that names what the agent was
doing when it ran: a health check (`scan`, or `down` when the mission is
unhealthy), a stage or settling activity (`busy`), or waiting for the operator
(`wait`). `Watch.activity` gives the same answer between ticks, and
`GET /api/watch` returns it as `activity`.

The dashboard's **Monitor** panel shows the whole log as a terminal and pins
the current action under it. The latest scan also feeds the lab status bar
across the top (P2.5a): whether the lab can be read, mission health, the orders
processed and the controls in effect, marked when this agent did not apply
them. When the lab's readable history no longer covers the run, a banner warns
that every containment would be refused (P2.5b). When the warehouse settings
are invalid or the lab is too old, a banner names the fix and approvals are off
(P1.3d). The page only reads the watch; `POST /api/watch` can still switch it
off. The cursor, the log and the budget ledger live in server memory, so a
restarted server reviews the current run's whole history as new.

### Model calls

A warehouse analysis, manual or automatic, makes one attempt per stage and
spends from one budget that Monitor and Decision share: decision 0002's 8 calls
and 150,000 tokens per analysis (P2.4d, `monitor.RunBudget`). Before each call
the runner reserves 20,000 tokens for the analysis's first call, then
`max_output_tokens` plus the previous call's input tokens. A call that would
pass either cap is refused, and the analysis stops with `budget_exhausted` and
no proposal. The usage the gateway reports is recorded; a call without usage
data counts as 25,000 tokens. The dashboard shows the analysis's use under
**Assessment**. A stage isn't retried within an analysis, since every retry
would spend calls; the watch may start one more analysis, as described above.

In their preflight, with no model call, Monitor and Decision read the events,
the environment and every reviewed reference record through the capture-bound
read-only MCP tools, and Decision also reads the impact analysis and simulation
of all six alternatives. The prompt then holds everything a tool could return,
so no tool is offered to the model in warehouse mode: each stage answers in one
call, plus at most one bounded citation correction. A tool call the model makes
anyway is refused.

When Monitor reports routine activity (and so asks for no Decision review),
Decision first runs its preflight and the checked comparison. If no eligible,
executable containment would stop observed activity, the application agrees with
Monitor, and Decision calls no model: trusted code records `continue_monitoring`
from that comparison, with `selected_by: application`, and nothing needs
approval. The operator can still choose another eligible alternative from the
table (C6c) and approve it; the audit then records what it replaced, with
`replaced_selected_by: application`. If the checks find such containment, Monitor
and the checks disagree (a Monitor misled by event text, for example), so
Decision's model reviews the evidence independently. An insufficient-evidence
report always goes to Decision's model.

The reporting demo is unchanged on the server: its Monitor and Decision routes
each run once, limited by `max_api_rounds`, and its model may call read tools.

### Approval-driven flow

The dashboard shows the Docker warehouse lab only. An analysis reviews the
whole run (a 60-minute window) and runs Monitor, then
Decision independently captures current Docker read evidence and compares the
six alternatives (C4e). The model chooses and explains one proposal, or, when
Monitor found routine activity and the checks agree, trusted code records
monitoring; the application checks its scope, evidence and eligibility. An
approval-required proposal is put to the operator through the
`request_operator_approval` MCP tool (C6a), which records the request and grants
nothing. Approving with **Approve and execute: …**, confirmed in a browser prompt
that names the action and target, issues a one-use, five-minute server-held
grant after fresh evidence and reviewed-policy checks. The operator may instead
choose another eligible alternative from the comparison table (C6c); trusted code
then builds that proposal from the same evidence, digest and policy, records
`selected_by: operator`, and it still needs the same approval. Rejection and
monitoring issue no control grant.

A rejected containment gets the agent's answer, built by trusted code from the
same checked comparison, with no model call (`after_rejection` in `server.py`):

- The next less disruptive candidate that is eligible, executable and would stop
  the observed activity, skipping what the operator already rejected. The
  proposal carries `after_rejection: less_disruptive` and `selected_by:
  application`.
- When there is none, the agent's own recommendation once more, as a new
  proposal with `after_rejection: resuggested`. An action the operator chose
  themselves is never suggested back.
- Rejecting a re-suggested proposal is final: the agent stands down and keeps
  monitoring.

Each answer keeps the rejected proposal's report, evidence digest, policy,
comparison and expiry, is audited as `warehouse_followup_proposed`, and needs
the same exact approval as any proposal.

After an approval the Executor starts immediately, through the
action's MCP control tool (C7b), applies only the approved exact control, and
verifies the control's effect and order processing separately. Failed
verification triggers at most one automatic reversal when fresh evidence still
identifies the Executor's own control. The reporting demo retains its approval
and execution workflow on the server; the dashboard no longer shows it.

`warehouse_adapter.py` uses fixed GET routes on `127.0.0.1:8765` for events,
health, gateway rules and the control state (`/controls`, contract 2.1). The whole run's events
come from one 100-event tail read when that holds them all, and otherwise from
`order=oldest` pages (contract 2.2), each checked to continue the last. Pages
that can't complete the run leave the history marked truncated, so it counts as
incomplete evidence. The model still sees at most the newest 100 events. Reads
have a two-second timeout, 64 KiB body limit, no proxy and no redirects. The
adapter never reads the Docker control credential, calls port 8766, uses a Docker
socket or starts/advances scenarios. Monitor and Decision read a server-held
capture through the capture-bound read-only MCP tools in `warehouse_mcp.py`
(P2.3). `warehouse_decision.py` adds a policy lookup, the mission-impact analysis
and simulation (`warehouse_impact.py`, pure functions) and the deterministic
comparison; it exposes no control tools.

`warehouse_control.py` is the separate trusted adapter. Its fixed Docker Compose
argument list runs a constant helper inside `orders`, passing the approval-bound
run ID explicitly. The credential is read only inside that container and never
returned to the host. The helper can send only the registry's ten `/control`
pairs (the five controls and their five reversals, each with its exact target)
and the fixed `helper`, `reconcile` and `orders` probe steps, on the container's
control listener (the same listener published as port 8766). No reset, fault,
authorization, `bulk`, arbitrary URL or arbitrary command is accepted. Responses
and rejection categories are sanitized; raw subprocess output and diagnostics
never enter dashboard traces. See [warehouse-integration.md](warehouse-integration.md)
for how the agent connects to the lab repository.

The separate `reference/warehouse_reference.json` (`0.6.0-reviewed`) contains
warehouse assets, the mission dependencies, `BASE-WH-ORDERS` (with the approved processes,
flows and inventory reads), three behavior guides and `POL-WH-RESPONSE` (with its bounded
autonomy for `restrict_network_flow`). The baseline remains provisional. The response policy was
reviewed for this synthetic demo; it is not a production operational policy. The
proposal set is the registry's six alternatives, least disruptive first
(`warehouse_actions.py`, [action catalog](action-catalog.md)):

- `continue_monitoring`, with no target;
- `restrict_network_flow`, only `workstation-07/warehouse-helper>archive.example.test`;
- `block_one_destination`, only `archive.example.test`;
- `disable_account`, only `svc-warehouse-helper`;
- `activate_backup`, only `order-intake`;
- `isolate_workstation`, only `workstation-07`, and only while order intake is on
  `backup-station-01` (rule C12, baseline Q7).

Every one except monitoring requires human approval, and each has one registered
reversal. The grant is never returned to the dashboard or model; it is rechecked
and consumed once by the internal grant authority. A new Monitor or Decision run
clears pending grants.

`warehouse_executor.py` checks readiness (contract 2.x, every peer on the bound
run), matching run IDs, complete gapless history, a healthy mission, a control
not already in effect, the action's own preconditions (for containment, a
completed exact-target helper request no approved change covers) and step budget
for its probes and its reversal's probes before consuming the grant. It rechecks
the grant's proposal, report, run, window, evidence and pinned reviewed policy,
then checks freshness and the approval deadline again before writing. No rejected
or missing control response is blindly retried. A lost response requires exactly
one matching fresh control event plus a state read-back before proceeding.

Each action has a check function: what proves the control took effect (a helper
probe denied at the gateway for the block and the flow restriction, an
`account disabled` denial for the account, order connections from the backup for
the backup, a `workstation isolated` denial for the isolation) and what proves
its reversal restored the path. The mission requirement is the same for every
action: two accepted orders, exactly two more processed orders and a healthy
mission; the flow restriction also needs the approved reconciler's request
delivered. Control effect and mission health are reported separately. **Path
restored, mission not restored** means the reversal worked but trusted operator
recovery is still required. Run changes, foreign controls, unavailable probes,
incomplete history and failed rollback never count as successful containment.
Execution phases and outcomes are audited using bounded records.

An operator can also approve the rollback of a verified action (P2.6). Trusted
code builds the reversal proposal from the execution record, with no model call,
and only while the run is the same, the agent's own control event is present, no
control has changed since and the control is still in effect. The rollback has
its own one-use grant and verifies the restored path and the mission separately.

The checked comparison shows completed versus denied/failed requests, receiver
citations, current order/workstation health and controls, expected orders per
completed step, and for each of the six alternatives its exact target, disruption
rank, whether it would stop the observed helper requests, the functions it
affects, the predicted mission result, whether its preconditions hold and whether
it is executable. Its `less_disruptive_eligible` list warns the operator when a
less disruptive eligible alternative would also stop the activity. Containment
requires a cited, observed, completed helper request; a denied/failed request
alone cannot support it. Scoped change records are checked against run ID, asset,
process, destination, recognized purpose and request bound. The helper's unknown
approval field does not negate a matching separate change record. Recorded
purpose and approval authenticity remain unverified; no host-cleanliness,
payload-safety or malicious-intent verdict is inferred from names, gateway rules
or completed requests.

Proposals bind warehouse mode, Docker run ID, latest sequence, fixed Monitor
window, captured events, health/rules/controls and warehouse reference/policy digest.
Decision rechecks these during review and before returning/displaying proposals.
Reset, new events, changed health/rules/controls or reference edits invalidate proposals.
Truncated, dropped, gapped, unavailable or empty evidence prevents a proposal.
A window omitting earlier run events cannot confirm a run-wide change bound;
that uncertainty is shown explicitly. Model prose is not a semantic truth gate:
compare its reasoning with the checked facts. Reports saved before the state
binding was introduced must be rerun through Monitor before warehouse Decision.

### Warehouse walkthrough

This assumes the README's [Quick start](../README.md#quick-start): the dashboard is running and
the lab is up. The
scenario command starts a new run, so preserve any evidence you need before
preparing it. From the `warehouse/` folder of your bounded-response-docker clone:

```powershell
docker compose exec -T orders python demo.py scenario suspicious
Invoke-RestMethod 'http://127.0.0.1:8765/health' -TimeoutSec 3 | ConvertTo-Json -Depth 6
```

Open `http://127.0.0.1:8000`. The watch starts the analysis by itself: Monitor
followed by Decision over the whole run. Inspect the alternatives, and
under their details the checked mission-impact comparison, change checks,
uncertainties and original event/reference citations. If Decision proposes a control, click
**Approve and execute: …**, or choose another eligible alternative first. Approval
records the choice, issues a one-use server-held grant, and starts Executor
immediately. Executor rechecks policy and evidence before applying the exact control. Execution runs in the
background; poll the dashboard for the outcome instead of resending a timed-out
request. Pause operator activity during review and execution; if the lab
changes under a waiting proposal, the watch analyzes the run again. Monitoring
recommendations need no approval or execution.
To prepare new comparable runs yourself,
follow the warehouse lab's README in bounded-response-docker for trusted `normal`, `suspicious`
and `benign_bulk` scenario commands. Scenario preparation is separate from the
read-only agents. To exercise recovery, prepare `scenario verification_failure`
instead of `scenario suspicious` before running the same dashboard flow. Its
independent order fault persists after unblock; Executor cannot clear it. Scenario
names and expected answers stay in operator/test material, outside model evidence.
Do not reset a run whose evidence you still need. A verified control remains active
until you approve its rollback in the control panel (the agent proposes it after
30 quiet seconds), or a trusted operator undoes it from the lab CLI. Stacked
controls are undone newest first; `PRE-REVERSES-OWN-VERIFIED` refuses a rollback
only when the same control changed after its event. A failed order service gets
a repair proposal instead, so the lab returns to normal without `demo.py reset`.

Limitations: the lab retains the newest 1,024 events of a run and allows 60
steps; older events can't be read. Process telemetry is modeled; fixed windows can omit change
records. Reads are bounded snapshots, not continuous monitoring or atomic
cross-service transactions. `/ready` checks listeners but cannot prove every peer
retained its run after a restart. The dashboard revalidates on polling; an already
rendered view can age until the next successful poll. Audit entries record
proposed action/report identifiers and execution outcomes; proposals, grants and
traces remain in dashboard session memory. A server/process crash can interrupt
verification or recovery: there is no durable execution queue or automatic restart
recovery. Inspect the lab before acting again. Warehouse evidence is exposed through capture-bound tools on
the dashboard's MCP server, not a standalone warehouse MCP endpoint.

## Reporting demo

Interactive, local-only reporting workstation simulation for a bounded response
agent demonstration. A Monitor LLM inspects synthetic evidence through a
read-only MCP tool allowlist and writes an evidence-cited report. A separate
Decision LLM checks that report against raw events, the reporting baseline,
mission dependencies, and response policy. After operator approval, a
deterministic Executor uses an approval-bound MCP tool to apply and verify one
synthetic control action. No real system control is connected.

### Configuration and endpoints

The dashboard is at <http://127.0.0.1:8000> and the MCP endpoint at
<http://127.0.0.1:8000/mcp> (or the port you chose with `--port`).

Monitor and Decision read `.bounded-response-conf\overrides.toml` in your user
profile at run time for the model, gateway, private key-file path, and call limits. The API key
is read only when you start an agent run; it is never copied into the project
or returned by the dashboard. Keep this private directory outside source
control. The configured MCP URL must be local; dashboard Monitor runs connect
to this process's MCP server in-process, including when you choose another
loopback port. The private `trace_directory` setting is not used in this stage:
the visible traces and Decision proposals are session-only, while accepted
Monitor reports and operator-decision audit entries go to ignored `runtime/` JSONL files.

## Demonstrate it

Use **Normal activity**, **Unusual activity**, **Incomplete evidence**, **Benign
lookalike**, or **Denied attempt**. Each button resets the synthetic workstation,
runs its commands, and leaves the resulting events visible. The benign lookalike
has a scoped change record for a one-time bulk transfer; the denied attempt
contains a failed archive sync followed by a completed partner sync. Neither
scenario label nor expected conclusion is included in MCP evidence.

For a classroom walkthrough, choose a scenario under **Stepwise replay**, click
**Start stepwise**, then click **Next step** after each observation or Monitor
read. Starting a scenario resets the workstation and creates a new `run_id`.
Full and stepwise playback generate the same events and timestamps. Entering an
individual command cancels any remaining stepwise playback. `help` displays
every supported command; `reset` clears the current run. Inputs are exact
synthetic command names. Nothing is passed to an operating-system shell or a
real network.

After events appear, choose a **Review window** and click **Run Monitor**. The
dashboard shows required MCP evidence reads, model-selected reference lookups,
the model's assessment, and any rejected output. The selected window is in
simulated replay time: **Incomplete evidence** leaves earlier events outside a
five-minute window; choose ten minutes to include its full stream. Run Monitor
uses the configured gateway and may consume API usage. It disables command
changes while a run is active. It may make one bounded citation-correction
request, but the provider client makes no automatic network retry.

When Monitor has an accepted report, click **Run Decision**. Decision rereads
the synthetic events, environment, policy, and baseline through read-only MCP.
It may disagree with Monitor, compares all three allowed actions, and displays
one exact proposal, target, mission impact, alternatives, uncertainties,
preconditions, citations, and tool trace. **Approve proposal** or **Reject
proposal** records your operator choice. A continued-monitoring recommendation
uses **Accept recommendation**. Approval alone changes no control. Click **Run
Executor** to apply the exact approved action. It checks policy, current replay
evidence, target, and one-use approval, then shows before and after synthetic
state and the verification result. Continued monitoring leaves state unchanged.
Blocking `archive.example.test` denies later synthetic archive syncs; isolating
`workstation-07` denies later synthetic workstation commands. **Reset** restores
all synthetic controls. The Executor does not ask another LLM to choose a tool:
Decision already chose the action, and the approved action must not be changed.

The proposal is bound to the current replay and reference digest and expires
after 15 real minutes. New replay activity, a Monitor rerun, or a server restart
invalidates the pending review. If policy or evidence changes, the dashboard
will refuse the choice or execution. A failed verification or audit write after
a state change triggers rollback of that synthetic change. Reset or a new
scenario clears any unused approval. The local dashboard token protects these
routes for the classroom simulation; it is not multi-operator identity
authentication. Model-written preconditions remain visible for operator review;
the Executor enforces the machine-checkable policy, scope, evidence, and state
preconditions.

For a manual classroom check, try **Normal activity** first and compare the
Monitor and Decision explanations. Then try **Unusual activity** and inspect
whether a proposed destination block is scoped to `archive.example.test` and
describes reporting impact. In **Denied attempt**, the archive sync was denied
because no report had been prepared; the later partner sync completed. See
whether Decision corrects an overconfident Monitor claim. Use **Incomplete
evidence** and **Benign lookalike** to discuss uncertainty and authorized
change context. Model conclusions are not predetermined, so evaluate the
evidence and alternatives rather than expecting a fixed label.

The browser shows ordinary simulated command output and event evidence. An MCP
client connected to the same running HTTP server can call:

- `get_it_environment()` for the known workflow, dependencies, and current state;
- `get_it_recent_events(minutes=5, limit=50)` for bounded events relative to the
  replay clock, including `run_id`, window bounds, and limitations when older
  retained events are outside the window or results are truncated;
- `get_reference_catalog()` for reference IDs, version, review date, and digest;
- `get_reference_asset(asset_id)`, `get_reference_baseline(baseline_id)`,
  `get_behavior_guide(guide_id)`, and `get_response_policy(policy_id)` for one
  reviewed record each. These evidence tools are read-only.

The MCP server also exposes `execute_approved_response`. It refuses calls
without the server-held, one-use grant created by the matching dashboard
approval. The grant is never returned to the browser or model.

## Reference and runtime storage

| Location | Label | Owner and purpose |
| --- | --- | --- |
| `reference/reference_data.json` | `ASSET-*`, `BASE-*`, `BEH-*`, `POL-*` | Operator-reviewed, versioned synthetic facts and planning guidance available through bounded MCP lookups. `schema_version`, `version`, `reviewed_on`, and a returned SHA-256 digest identify the source. Edit and review this file deliberately; the agent has no write tool for it. |
| `scenarios/*.json` | Scenario name | Operator-side, version 2 scripts. Each step contains an allowlisted command, an extra `delay_seconds` of 0–600, and an `omit_process` flag valid only for sync commands. A script has at most 12 steps and 30 minutes of extra delay. MCP does not expose script names or verdicts as evidence. |
| `tests/expected_outcomes.json` | Scenario name | Test-only evaluation labels. Never loaded by the running server or MCP. |
| `runtime/reports.jsonl` | `RPT-*` | Accepted Monitor reports, one bounded JSON record per line. |
| `runtime/audit.jsonl` | `AUD-*` | Decision, operator-choice, and Executor audit entries, one bounded JSON record per line. |

`runtime/` is created only when trusted application code first appends a record
and is ignored by Git. Accepted Monitor reports are appended there. Audit
entries record Decision proposals, operator choices, and Executor outcomes.
`RuntimeJournal` is an application-side storage helper, not an MCP tool. Its
records are synthetic and bounded. Execution grants and control state exist
only for the current server session.
The event stream remains in memory and is cleared by Reset or server restart.
Event IDs restart at `it-0001` for each run; the neutral `run_id` distinguishes
replays within a server session. Each event has a replay timestamp, user,
workstation, type, command, detail, and outcome. The **Incomplete evidence**
script pauses five simulated minutes before its last event, demonstrating that
the Monitor's default five-minute window may omit earlier retained events.

Missing, oversized, or invalid reference data returns `unavailable` with a
limitation instead of silently using old facts. A missing or invalid scenario
script is rejected before the environment resets.

The event source contains no scenario verdict or prescribed action. The other
destination is recorded as *not established*, and a missing process value remains
missing. This lets an agent investigate instead of reading an answer key.

## Monitor boundaries

This section and the next describe the reporting demo; warehouse mode differs as
described under [Model calls](#model-calls). In the reporting demo, the Monitor
sees only `get_it_environment`, `get_it_recent_events`,
`get_reference_catalog`, `get_reference_asset`, `get_reference_baseline`, and
`get_behavior_guide`. After an event and catalog preflight, the model
must choose and read one relevant reference record before it can write a report;
later read-only lookups remain optional. Tool names and arguments are checked again before
execution. A completed report must cite retrieved event IDs and reference IDs;
the application rejects invented citations, changed replay evidence, malformed
output, excess calls, or unavailable sources. An invalid citation gets one
bounded model correction attempt; the model may open another reference or revise
its citations. The dashboard shows a safe reason if validation rejects an
answer. Its risk assessment is the model's
reasoned opinion, not a deterministic malicious-intent verdict. The dashboard
shows tool calls, returned synthetic evidence, and the written assessment, not
the model's private chain of thought. No Monitor tool can approve or execute a
response.
The Monitor's assessment is displayed as its own opinion. The application does
not reject it based on prose or a disputed interpretation of unusual activity.
Decision checks the underlying events independently and shows the measured
differences from the routine baseline for operator review.

## Decision and approval boundaries

Decision receives the accepted Monitor report as application handoff, then
independently reads current evidence and `POL-RESPONSE-01` through read-only MCP
tools. The model may choose additional read-only lookups. Application validation
requires an allowed action, an exact synthetic target, alternatives, only opened
reference citations, observed event citations, and an action
bound to the current evidence. A proposed destination block must have an
observed completed transfer to that destination; a denied attempt alone cannot
support it. Missing or stale evidence and invalid policy stop the proposal.
An empty or overlong Decision explanation is rejected. Unknown citations get one bounded correction
attempt using only IDs Decision actually received. Invalid actions, targets, and
policy still stop the proposal; citations remain strictly checked. A correction
may add one model round to the review.
Decision also receives an objective comparison of observed export count, destination,
process approval status, and any approved change record against the routine baseline.
The dashboard shows that checked comparison and the policy and baseline records
opened by the application beside the model's reasoning. The model still chooses
and explains the action itself. Prose is not a safety gate; operators should
compare it with the checked evidence before accepting a recommendation.

Dashboard approval or rejection matches the exact proposal ID, action, and
target, and writes a synthetic audit entry. The Executor MCP tool requires an
unspent, server-held grant from that approval and rechecks policy, scope,
current evidence, and control state. A rejected, expired, reused, or mismatched
approval cannot change state. It verifies the synthetic result and records the
outcome; an audit or verification failure after mutation attempts rollback.

## Verification scope

Verification includes focused warehouse execution/grant checks, the reporting
Decision/Executor tests, and the full offline suite. There is no CI (decision
D12): the suite runs locally with Python 3.14 before every commit. The execution tests use the
lab's real service state machine in process, including successful containment
and a rollback that restores delivery without repairing the independent order
fault. Transport tests check the fixed arguments, routes and credential
boundary. They do not exercise live Docker or a live model.

All environment data is synthetic. Runtime event and control state remain in process memory.
There are no real identities, hosts, or firewall controls. The tests use mocked
model replies and make no live LLM/API requests. Browser Monitor and Decision
runs use your configured live gateway; their live behavior must be confirmed by
your own test. The Executor makes no model call.
