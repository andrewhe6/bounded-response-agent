# Design notes

Detailed behavior of the agent. The [README](../README.md) and [demo.md](demo.md) cover setup and gives a short
summary; this page is the reference for how each part behaves and what it checks. Since plan
revision 6 the generic parts live in `product/` and `webapp/`, and everything that knows the lab in
its connector, `integrations/warehouse/` ([connectors.md](connectors.md)); the product's additions
are under [Detection](#detection), [Modes, revocation and durability](#modes-revocation-and-durability)
and [Headless and packaging](#headless-and-packaging). The retired reporting demo's sections are gone;
it is preserved at the `legacy-main` tag. Plan revision 7 adds [Contract systems](#contract-systems):
any system that serves the agent contract, through one generic connector and a reviewed manifest.

## The loop

Plan revision 11 (decision D41) names the one loop an attached system's agent runs:

1. **Attach** (Q18): the agent watches at once.
2. **Map** (Q24): the Mapper, a model role with read-only tools, drafts the system's map from what the
   system already holds, once at attach; the review pins it with the manifest. A scan never maps.
3. **Detect**: Detection, trusted code with no model (rules, thresholds, the anomaly detector), flags
   unusual activity and hands it to Investigation. The two keep their names (D37).
4. **Investigate**: Investigation, a model role, gathers the context and names the affected units and
   the target.
5. **Respond**: Response, a model role, compares the options and proposes one; the policy gate,
   trusted code, judges every request: automatic, approval, denied or recommendation (Q11).
6. **Act**: the Executor, trusted code, applies it, journaled and verified, at once within the
   policy's automatic limits or after a person approves. A rejection makes Response think again
   (Q26): at most twice per incident, without the rejected options, the reason handed to it as data;
   trusted code refuses a repeat or a more disruptive pick without its reason.
7. **Follow up** (Q27): after a settle period, Investigation analyzes what each control or undo did;
   trusted code checks its finding against Detection run again over the events since the action. A
   contained finding closes the incident, a continuing one lets Response propose the next step, and a
   side effect has the undo proposed. Then the loop goes back to step 3.

`/api/overview`'s `stage` says where the agent is (watching, mapping, investigating, responding,
waiting, acting, following up or paused), and each incident timeline entry names its `role`
(detection, mapper, investigation, response, gate, executor, or person with the source of the
answer: the dashboard, the terminal or the hub).

## Warehouse mode

### Automatic watch

The watch (`product/watch.py`, over the connector's scanner in `integrations/warehouse/watch.py`)
scans the lab every 2 seconds (`[watch] scan_seconds`; 5 before revision 9, Q10c). It runs from the server's start, whether or
not a dashboard is open, while it is switched on and the lab answers (N8). A scan makes no model
call: it reads `/ready`, `/health`, `/controls`, `/components`, `/metrics` and the event tail
through the read-only adapter, and keeps a run and sequence cursor so it looks only at new events.
The detection rules are reviewed data, the baseline's `detection_rules`, evaluated by
`product/detection/rules.py` (N5b). They flag, each with its ID in the log, the incident and the
evidence view (M3b):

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

When flagged activity has settled (one scan with no new events or, on a system
whose routine events never stop, such as health checks or a traffic generator,
three scans in a row with no new flag; `SETTLE_SCANS`, Q7), the watch first
decides whether a model is needed at all:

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
- **An analysis waits for a dashboard** unless the operator set `[watch]
  analyze_headless = true`: the flags wait, and the status and one log line say
  so (N8).
- Otherwise it starts one automatic analysis (`POST /api/analysis/start` runs
  the same path), with at most 2 model calls per stage (`investigation.ROUND_CAP`).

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

The dashboard's **Investigation** panel shows the whole log as a terminal and pins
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
spends from one budget that Investigation and Response share: decision 0002's 8 calls
and 150,000 tokens per analysis (P2.4d, `investigation.RunBudget`). Before each call
the runner reserves 20,000 tokens for the analysis's first call, then
`max_output_tokens` plus the previous call's input tokens. A call that would
pass either cap is refused, and the analysis stops with `budget_exhausted` and
no proposal. The usage the gateway reports is recorded; a call without usage
data counts as 25,000 tokens. The dashboard shows the analysis's use under
**Assessment**. A stage isn't retried within an analysis, since every retry
would spend calls; the watch may start one more analysis, as described above.

In their preflight, with no model call, Investigation and Response read the events,
the environment and every reviewed reference record through the capture-bound
read-only MCP tools, and Response also reads the impact analysis and simulation
of all six alternatives. The prompt then holds everything a tool could return,
so no tool is offered to the model in warehouse mode: each stage answers in one
call, plus at most one bounded citation correction. A tool call the model makes
anyway is refused.

When Investigation reports routine activity (and so asks for no Response review),
Response first runs its preflight and the checked comparison. If no eligible,
executable containment would stop observed activity, the application agrees with
Investigation, and Response calls no model: trusted code records `continue_monitoring`
from that comparison, with `selected_by: application`, and nothing needs
approval. The operator can still choose another eligible alternative from the
table (C6c) and approve it; the audit then records what it replaced, with
`replaced_selected_by: application`. If the checks find such containment, Investigation
and the checks disagree (an Investigation misled by event text, for example), so
Response's model reviews the evidence independently. An insufficient-evidence
report always goes to Response's model.

The reporting demo is unchanged on the server: its Investigation and Response routes
each run once, limited by `max_api_rounds`, and its model may call read tools.

### Approval-driven flow

The dashboard shows the Docker warehouse lab only. An analysis reviews the
whole run (a 60-minute window) and runs Investigation, then
Response independently captures current Docker read evidence and compares the
six alternatives (C4e). The model chooses and explains one proposal, or, when
Investigation found routine activity and the checks agree, trusted code records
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

`integrations/warehouse/adapter.py` uses fixed GET routes on `127.0.0.1:8765` for events,
health, gateway rules and the control state (`/controls`, contract 2.1). The whole run's events
come from one 100-event tail read when that holds them all, and otherwise from
`order=oldest` pages (contract 2.2), each checked to continue the last. Pages
that can't complete the run leave the history marked truncated, so it counts as
incomplete evidence. The model still sees at most the newest 100 events. Reads
have a two-second timeout, 64 KiB body limit, no proxy and no redirects. The
adapter never reads the Docker control credential, calls port 8766, uses a Docker
socket or starts/advances scenarios. Investigation and Response read a server-held
capture through the capture-bound read-only MCP tools in `integrations/warehouse/read_tools.py`
(P2.3). `integrations/warehouse/response.py` adds a policy lookup, the mission-impact analysis
and simulation (`integrations/warehouse/impact.py`, pure functions) and the deterministic
comparison; it exposes no control tools.

`integrations/warehouse/control.py` is the separate trusted adapter. Its fixed Docker Compose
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

The separate `reference/warehouse_reference.json` (`0.8.0-reviewed`) contains
warehouse assets, the mission dependencies, `BASE-WH-ORDERS` (with the approved processes,
flows and inventory reads), three behavior guides and `POL-WH-RESPONSE` (with its bounded
autonomy for `restrict_network_flow`). The baseline remains provisional. The response policy was
reviewed for this synthetic demo; it is not a production operational policy. The
proposal set is the registry's six alternatives, least disruptive first
(`integrations/warehouse/actions.py`, [action catalog](action-catalog.md)):

- `continue_monitoring`, with no target;
- `restrict_network_flow`, only `workstation-07/warehouse-helper>archive.example.test`;
- `block_one_destination`, only `archive.example.test`;
- `disable_account`, only `svc-warehouse-helper`;
- `activate_backup`, only `order-intake`;
- `isolate_workstation`, only `workstation-07`, and only while order intake is on
  `backup-station-01` (rule C12, baseline Q7).

Every one except monitoring requires human approval, and each has one registered
reversal. The grant is never returned to the dashboard or model; it is rechecked
and consumed once by the internal grant authority. A new Investigation or Response run
clears pending grants.

`integrations/warehouse/executor.py` checks readiness (contract 2.x, every peer on the bound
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

Proposals bind warehouse mode, Docker run ID, latest sequence, fixed Investigation
window, captured events, health/rules/controls and warehouse reference/policy digest.
Response rechecks these during review and before returning/displaying proposals.
Reset, new events, changed health/rules/controls or reference edits invalidate proposals.
Truncated, dropped, gapped, unavailable or empty evidence prevents a proposal.
A window omitting earlier run events cannot confirm a run-wide change bound;
that uncertainty is shown explicitly. Model prose is not a semantic truth gate:
compare its reasoning with the checked facts. Reports saved before the state
binding was introduced must be rerun through Investigation before warehouse Response.

### Warehouse walkthrough

This assumes [demo.md](demo.md)'s setup: the dashboard is running and
the lab is up. The
scenario command starts a new run, so preserve any evidence you need before
preparing it. From the `warehouse/` folder of your bounded-response-docker clone:

```powershell
docker compose exec -T orders python demo.py scenario suspicious
Invoke-RestMethod 'http://127.0.0.1:8765/health' -TimeoutSec 3 | ConvertTo-Json -Depth 6
```

Open `http://127.0.0.1:8000`. The watch starts the analysis by itself: Investigation
followed by Response over the whole run. Inspect the alternatives, and
under their details the checked mission-impact comparison, change checks,
uncertainties and original event/reference citations. If Response proposes a control, click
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
traces remain in dashboard session memory. A server or process crash can interrupt
verification or recovery; the operations journal records each control before it is sent, and the
next server reconciles it through a read-only lookup without resending it (N7). Inspect the lab
before acting again. Warehouse evidence is exposed through capture-bound tools on
the dashboard's MCP server, not a standalone warehouse MCP endpoint.

## Detection

Two kinds of detection run on every scan, and both only ask for an analysis: a flag is never proof
of intent and never grants anything.

**Rules over events (N5b).** The baseline's `detection_rules` pack (R1–R6 and I1) is reviewed data:
each rule matches an event type, runs one of the connector's named checks against the reviewed
baseline, and words its summary from a template. `product/detection/rules.py` evaluates any pack;
`integrations/warehouse/rules.py` supplies the checks and the default pack. The flags and summaries
equal the MVP's Python rules for every recorded run (W01–W09) and contract event.

**Repeated events and the standard rules (revision 9, Q10).** The rules are the Detection agent: no
model call. A rule with a `threshold` counts the events it matches in one group (the value at a
path, such as the client's address) within a window, and fires once, at the event that reaches the
count; it counts by event ID and event time, so the dashboard's second look counts nothing twice.
The standard rule `repeated_failed_logins` (S1: five failed sign-ins from one address within 60
seconds) reads the contract's standard `login` event, so a pack includes it by name and the same
rule reads a web app's sign-ins and an SSH server's. The watch hands every rule the common event
format (`product/events.py`), with the event's `source_id`, and scans every 2 seconds.

**Anomalies in counters (N5c, `product/detection/anomaly.py`).** The lab's `GET /metrics` (contract
3.1.0) carries labeled cumulative counters for ambient and step work alike: gateway requests and
modeled bytes per flow (host, process, account, destination, outcome), process runs, stock rows
read, orders per station and control denials. Each scan's counters become per-series deltas. The
detector learns each series' mean and spread during a warm-up (`[detection] warmup_seconds`,
default 120 and at least 6 scans), keeps the profile in the agent store so a restart doesn't
relearn, and then flags:

- **A1**, a series the warm-up never saw, for the series the connector marks (a new flow or reader);
- **A2**, a spike: above the learned mean by `spike_sigma` deviations (4), at least `spike_ratio`
  times the mean (3), and above it by the series' floor (1 MiB a minute for uploads, 5,000 rows a
  minute for stock reads), at most once a minute per series;
- **A3**, a steady series that stopped for 4 scans (a note: shown, never analyzed);
- **A4**, a reviewed limit from the baseline's `metric_limits` exceeded over the last minute. It
  applies during the warm-up too, and a scan after a pause spreads its volume over the time it
  covers. The reviewed baseline has one: L1, `inventory-reconciler`'s archive uploads above
  1 MiB a minute (reconciliation sends about 55 KiB).

Denied and failed outcomes are a control's effect and are never judged. The agent's own controls
and probes rebase the counters without judging them, and a new run starts over. An alert anomaly
opens an incident and waits for an analysis like a flagged event. The analysis freezes the run's
alert anomalies into both captures, so they are bound by the evidence digest; Investigation's report and
Response's proposal may cite their `ANOM-` IDs, which are checked against the capture. A flow an
alert anomaly names counts as suspicious in the checked comparison, the grant checks and the
Executor's preconditions (policy constraint 17). `/api/detection` shows the detector, and `POST
{"relearn": true}` forgets the learned rates, only once its audit entry is written.

## Modes, revocation and durability

**Modes (N6).** `POST /api/autonomy` takes `bounded_autonomy` (the default for a fresh store),
`approval_only` or `observe_only`. In observe-only the grant authority refuses every grant, human
or policy, at issue and again at consume; Response's proposal is kept for the record and no
approval is requested. A switch to a mode that lets the agent do less applies at once, even if it
can't be recorded; one that lets it do more applies only once its audit entry is written, and
bounded autonomy also needs the store.

**Revocation (N6).** Before every scan and every dashboard poll, the server checks the authority
still pending: a proposal awaiting approval or approved with its grant unspent, and an undo or
repair awaiting approval. If the reviewed reference changed under it (its file digest, or the
policy no longer being the pinned one), or the operator switches to observe-only, the held grant is
cleared, the approval request expires with the reason, the proposal no longer applies
(`stale_reason: authority_revoked`), and the log and an `authority_revoked` audit entry say why. The
watch doesn't analyze again on its own; Analyze now proposes under the current reference.

**The operations journal (N7, `product/operations.py`).** Every control, undo and repair is a row in
the agent store's `operations` table, written before anything is sent (`started`). The connector's
executor calls the core's `before_write(action, sequence)` immediately before each control write;
the store marks the write `dispatched`, with the event sequence before it, in the same transaction
that renews the writer lease, and the executor sends nothing unless that succeeds. The row is
settled as the executor reports (`finished`). At startup and before each scan, a row a stopped
server left unsettled is reconciled through the connector's read-only `lookup`
(`integrations/warehouse/operations.py`): the lab's own control event after the recorded sequence,
and the control state now, say `applied`, `reversed`, `not_applied` or `unknown`. It is settled as
`reconciled` (or `abandoned`, when nothing was ever sent), audited as `operation_reconciled` and
never sent again. An applied but unverified control counts as one outside the agent, which the
operator may lift. While anything is unsettled, nothing new is sent.

**The writer lease (N7).** One agent instance holds the `writer` lease in the store for 30 seconds,
renewed while it runs and in every dispatch's transaction. Another instance on the same store, or
an instance without a working store, observes only; the header's Writes line and every refused
approval say why. A clean shutdown releases the lease; after a crash it lapses.

## Headless and packaging

The watch starts with the server (N8) and scans whether or not a dashboard is open. An analysis
starts with no dashboard open only when `[watch] analyze_headless = true`; bounded autonomy can then
act with no one watching, which approval-only prevents. The private configuration folder is
`BRA_CONFIG_DIR`, else `~/.bounded-response-conf`; the setup checker fails one that is missing or
inside a git repository. `pyproject.toml` (version 4.0.0) installs the `bounded-agent` command, from a clone or as a program
(docs/install.md): `bounded-agent serve`, `bounded-agent check [--no-lab]` and `bounded-agent version`.

## Reference and runtime storage

| Location | Owner and purpose |
| --- | --- |
| `reference/warehouse_reference.json` | Operator-reviewed, versioned synthetic facts: assets, the baseline with its detection rules and metric limits, behavior guides, the response policy and mission dependencies. Its policy digest is pinned in `integrations/warehouse/grant.py`. The agent has no write tool for it. |
| `runtime/agent.sqlite3` | The agent store (M1c, schema 3): settings and the mode, the watch's cursor, restore offers, the agent's verified controls, the model and autonomy ledgers, incidents, the learned counter rates, the operations journal and the writer lease. Never a grant. |
| `runtime/reports.jsonl` | Accepted Investigation reports (`RPT-*`), one bounded record per line. |
| `runtime/audit.jsonl` | Proposals, approvals, authorizations, execution steps, mode changes, revocations, reconciliations and relearns (`AUD-*`). |
| `tests/warehouse_evaluation/` | Test-only answer keys, including the demo matrix (MX-01 to MX-10). Never loaded by the running server or MCP. |
| `manifests/<system>/` and `manifests/lock.json` | A contract system's reviewed manifest and reference, pinned by SHA-256 (revision 7). An unpinned or edited one observes only. |
| `tests/portal_evaluation/` | The portal's test-only answer key (PRT-01 to PRT-07). |

`runtime/` is ignored by Git and never committed; an agent for another system takes its own runtime
folder (`BRA_RUNTIME_DIR` or `bounded-agent serve --runtime-dir`).

## Contract systems

With a `[contract]` table instead of `[warehouse]`, the agent runs `integrations/contract/` over a
system that serves the [agent contract](contracts/agent-contract-v1/README.md), configured by its
reviewed manifest ([connectors.md](connectors.md#the-contract-connector)). What differs from the
warehouse mode above:

- **The scan** reads `/ready`, the new `/events`, `/controls`, `/health` and `/metrics`, each checked
  against the contract's schema and the run; once per run it checks that `/capabilities` still
  offers every action of the pinned manifest with the same kind, target and reversal, else the
  system is *incompatible* until reviewed.
- **Detection** is the reference's rule pack (or the manifest's), whose checks the manifest builds
  from the predicate library, and the anomaly detector over the counters the manifest scopes.
- **A capture** reads the whole run, `/health` and `/controls` twice to prove nothing moved, and
  binds them with the manifest's and the reference's digests. It neither shows nor binds
  `/health`'s business count, which moves with ambient work.
- **The comparison** is `product/comparison.py`'s engine over the manifest's model: units of
  suspicious activity and their companions, each action's effect, the mission and the business
  functions, two-step plans, covering changes and the model's uncertainties.
- **A control** goes over HTTP with the control token from the private folder, or through the one
  program `[contract] exec_program` names, run with `docker compose exec -T` in `exec_service`. It
  carries a fresh operation ID; the Executor verifies it by `/controls`, its own control event, the
  manifest's probe and the mission, rolls it back once if that fails, and looks an unknown outcome up
  at `/operations/{id}`, never resending it.
- **Docker runtime counters** (`[contract] docker_project`) are read only for a project carrying the
  `bounded-response.agent: read` label, on this computer's engine, never from a container.

## The Mapper

Section S (decision D28) adds a third model role. Its parts, in the order they run:

- **The flow graph** (`product/flowgraph.py`). Each scan, the watch hands the connector the new
  events, the latest counters and, for an opted-in project, the container reads
  (`flow_evidence`); the connector answers in its own entity keys (the warehouse's and the
  portal's: host, process, account, destination; the kiosk's: a till and a destination), with
  which key a flow starts at and which it reaches. The graph has a node per key value, a flow edge
  per observed flow (event count, first and last times, up to 12 event IDs, metered series,
  whether the baseline approves it and whether it is suspicious) and a link edge per container
  network. A metered flow joins every event flow it may be (equal or unknown on each key); one no
  event shows is its own edge, and never suspicious by itself. IDs are digests of what they name, so
  they hold from run to run. The graph is bounded (160 nodes, 320 edges, 480 tracked flows,
  suspicious and approved flows kept first) and stored per run (agent store schema 4); a restarted
  watch continues it.
- **The Mapper** (`product/mapper.py`). On the operator's request, the server captures the run,
  builds its graph with the watch's latest counters, and freezes it with the system's description
  (title, mission, known business functions, reviewed assets; never its dependency records or
  policy) into a map capture. The Mapper reads it through three read-only MCP tools and replies in
  a strict schema: functions with a criticality and the nodes and flows each depends on, routine
  flows, what it isn't sure of, and a summary. Every ID must be the graph's (two corrections at
  most); a scenario word or a claim of authority refuses the reply. Its budget is its own: 4 calls
  and 100,000 tokens (decision 0002).
- **The draft** (`product/flowmap.py`). The functions, the flows each depends on (suspicious ones
  left out, with a note), the routine flows, the entity groupings, a drawing in the manifest map's
  format, the functions as `DEP` records, a TODO list, and the differences from the pinned map and
  the reviewed reference, written to `drafts/<system>/map.json` with `MAP-TODO.md` in the private
  configuration folder. A person reviews it, removes its draft-only parts, dates it, saves it as
  `manifests/<system>/map.json` and pins its digest as the system's `map` in `manifests/lock.json`.
- **Caution before review.** During Response, trusted code reviews the comparison against the
  capture's graph and the pinned map: for each option, the flows it may cut besides the suspicious
  activity it targets that neither the baseline approves nor a pinned map covers. The review sits
  beside the comparison in Response's prompt and proposal; the card shows "May interrupt an
  unreviewed flow", and the gate's `flows_reviewed` refuses autonomy for such an option (and fails
  closed without a review).
- **A pinned map in the comparison.** The contract connector hands the engine its pinned map: its
  functions replace the manifest's of the same name (each works while its services are available
  and no control that may cut one of its flows is in effect, keeping the manifest's backup), and each
  option's rank moves by what the map changes in its business cost (a map that agrees with the
  manifest changes no rank), with the manifest's rank kept as `manifest_rank`. The warehouse's own
  connector keeps its coded comparison and no map.
- **Drift.** The System tab shows the run's graph, the pinned map, what the graph has that the map
  lacks (suspicious flows are the watch's to flag, not drift), and a button to map again.

## Verification scope

Verification includes focused warehouse execution and grant checks, the connector and
boundary tests, the anomaly, operations and topology tests, the demo matrix (MX-01 to MX-10) and
the full offline suite. There is no CI (decision
D12): the suite runs locally with Python 3.14 before every commit. The execution tests use the
lab's real service state machine in process, including successful containment
and a rollback that restores delivery without repairing the independent order
fault. Transport tests check the fixed arguments, routes and credential
boundary. They do not exercise live Docker or a live model.

All environment data is synthetic. There are no real identities, hosts or firewall controls. The
tests use mocked model replies and make no live model request; they read no lab on the computer
and no private settings. Live Investigation and Response runs use your configured gateway, and their
behavior is confirmed by live checks ([releases/v2.md](releases/v2.md)). The Executor makes no
model call.
