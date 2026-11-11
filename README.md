# Synthetic IT Environment

## Warehouse Monitor, Decision, and approved execution

Choose **Docker warehouse: approved block** in the dashboard. **Analyze current run**
runs Monitor, then Decision independently captures current Docker
read evidence and compares all three candidates. The model chooses and explains
one proposal; the application checks its scope and evidence. Approval of an
exact archive block with **Approve and execute block** issues a one-use,
five-minute server-held grant after fresh
evidence and reviewed-policy checks. Rejection and monitoring issue no control
grant. Executor starts immediately, applies only the approved exact block, and verifies both
containment and order processing. Failed verification triggers at most one
unblock attempt when fresh evidence still identifies the Executor's block.
The reporting demo retains its approval and execution workflow.
The console above Monitor always belongs to the separate reporting demo.

`warehouse_adapter.py` uses fixed GET routes on `127.0.0.1:8765` for events,
health and gateway rules. Reads have a two-second timeout, 64 KiB body limit,
no proxy and no redirects. The adapter never reads the Docker control credential,
calls port 8766, uses a Docker socket or starts/advances scenarios.
`warehouse_decision.py` adds a policy lookup and deterministic warehouse
comparison to that read-only client; it exposes no control tools.

`warehouse_control.py` is the separate trusted adapter. Its fixed Docker Compose
argument list runs a constant helper inside `orders`, passing the approval-bound
run ID explicitly. The credential is read only inside that container and never
returned to the host. The helper can call only the exact archive block, exact
archive unblock, and one fixed helper probe on the container's control listener
(the same listener published as port 8766). No isolation, reset, fault, authorization,
arbitrary URL or arbitrary command is accepted. Responses and rejection categories
are sanitized; raw subprocess output and diagnostics never enter dashboard traces.

The separate `reference/warehouse_reference.json` contains warehouse assets,
`BASE-WH-ORDERS`, `BEH-WH-HELPER` and `POL-WH-RESPONSE`. The baseline remains
provisional. The response policy was reviewed for this synthetic demo on
2026-11-04; it is not a production operational policy.
The proposal set is limited to:

- `continue_monitoring`, with no target;
- `block_one_destination`, only `archive.example.test`;

`isolate_workstation` is compared for mission impact but denied as an agent response.
An exact block requires human approval. The grant is never returned to the
dashboard or model; it is rechecked and consumed once by the internal grant
authority. A new Monitor or Decision run clears pending grants.

`warehouse_executor.py` checks readiness, matching run IDs, complete gapless
history, healthy order service/workstation, an unblocked exact rule and a completed
exact-target request before consuming the grant. It reserves two remaining steps
for the probe and possible rollback probe. It rechecks the grant's proposal,
report, run, window, evidence and pinned reviewed policy, then checks freshness
and the approval deadline again before writing. No rejected or missing control
response is blindly retried. A lost response requires exactly one matching fresh
control event plus run-bound rule read-back before proceeding.

Success requires a fresh gateway denial with no receipt or completed archive
request, two accepted order updates, exactly two more processed orders, and healthy
mission state. Control effect and mission health are reported separately. Recovery
unblocks once, then verifies a fresh completed archive request and receiver receipt.
It checks order health separately: **path restored, mission not restored** means
archive delivery resumed but trusted operator recovery is still required.
Run changes, foreign controls, unavailable probes, incomplete history and failed
rollback never count as successful containment. Execution phases and outcomes
are audited using bounded records of at most 500 characters of details.

The checked comparison shows completed versus denied/failed requests, receiver
citations, current order/workstation health, expected orders per completed step,
and all three actions' effects and future preconditions. Blocking archive would
interrupt archive reconciliation while preserving the lab order-service path.
Isolation stops workstation order submissions even if order-service remains
available. An exact block requires a cited, observed, completed network request;
a denied/failed request alone cannot support it. A block also requires a complete
current run view, healthy order-service and workstation state, and no matching
approved change covering the observed requests. Scoped change records are checked
against run ID, asset, process, destination, recognized purpose and
request bound. The helper's unknown approval field does not negate a matching
separate change record. Recorded purpose and approval authenticity remain
unverified; no host-cleanliness, payload-safety or malicious-intent verdict is
inferred from names, gateway rules or completed requests.

Proposals bind warehouse mode, Docker run ID, latest sequence, fixed Monitor
window, captured events, health/rules and warehouse reference/policy digest.
Decision rechecks these during review and before returning/displaying proposals.
Reset, new events, changed health/rules or reference edits invalidate proposals.
Truncated, dropped, gapped, unavailable or empty evidence prevents a proposal.
A window omitting earlier run events cannot confirm a run-wide change bound;
that uncertainty is shown explicitly. Model prose is not a semantic truth gate:
compare its reasoning with the checked facts. Reports saved before the state
binding was introduced must be rerun through Monitor before warehouse Decision.

PowerShell walkthrough from the repository root (existing Python/model setup
and Docker Desktop required; see `environments/docker_demo/README.md` for first-time
build/start instructions). The scenario command starts a new run, so preserve
any evidence you need before preparing it:

```powershell
Set-Location 'C:\Users\raine\Projects\bounded-response-agent'
docker compose -f environments/docker_demo/compose.yaml exec -T orders python demo.py scenario suspicious
Invoke-RestMethod 'http://127.0.0.1:8765/health' -TimeoutSec 3 | ConvertTo-Json -Depth 6
.venv\Scripts\python.exe server.py
```

Open `http://127.0.0.1:8000`, select warehouse mode and a window containing the
current run, then click **Analyze current run** to run Monitor followed by Decision. Inspect
alternatives, checked mission-impact comparison, change checks, uncertainties
and original event/reference citations. If Decision proposes the exact archive
block, click **Approve and execute block**. This records approval, issues a one-use
server-held grant, and starts Executor immediately. Executor rechecks policy and
evidence before applying the exact block. Execution runs in the
background; poll the dashboard for the outcome instead of resending a timed-out
request. Pause operator activity during review and execution; after any state
change click **Analyze current run** again. Monitoring recommendations need no
approval or execution. Reporting demo still uses a separate **Run Executor** action.
To prepare new comparable runs yourself,
follow `environments/docker_demo/README.md` for trusted `normal`, `suspicious`
and `benign_bulk` scenario commands. Scenario preparation is separate from the
read-only agents. To exercise recovery, prepare `scenario verification_failure`
instead of `scenario suspicious` before running the same dashboard flow. Its
independent order fault persists after unblock; Executor cannot clear it. Scenario
names and expected answers stay in operator/test material, outside model evidence.
Do not reset a run whose evidence you still need. A verified block remains active;
an intentional undo is a trusted operator operation in this slice.

Verification includes focused warehouse execution/grant checks, the reporting
Decision/Executor tests, and the full offline suite with nothing deselected. CI
runs the same suite with Python 3.14 on the team's self-hosted Windows runner,
never on a GitHub-hosted runner (see `docs/ci-runner.md`). The execution tests use the lab's real service state machine
in process, including successful containment and a rollback that restores delivery
without repairing the independent order fault. Transport tests check the fixed
arguments, routes and credential boundary. They do not exercise live Docker or a
live model.
On Windows, use a fresh runtime temp directory to avoid an inaccessible
existing pytest temp directory:

```powershell
.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --basetemp "runtime/pytest-$([guid]::NewGuid())"
```

Limitations: the read API returns a 100-event tail from 256 retained events and
is not paginated. Process telemetry is modeled; fixed windows can omit change
records. Reads are bounded snapshots, not continuous monitoring or atomic
cross-service transactions. `/ready` checks listeners but cannot prove every peer
retained its run after a restart. The dashboard revalidates on polling; an already
rendered view can age until the next successful poll. Audit entries record
proposed action/report identifiers and execution outcomes; proposals, grants and
traces remain in dashboard session memory. A server/process crash can interrupt
verification or recovery: there is no durable execution queue or automatic restart
recovery. Inspect the lab before acting again. Warehouse evidence is exposed through the per-run dashboard
client, not a standalone warehouse MCP endpoint.

Interactive, local-only reporting workstation simulation for a bounded response
agent demonstration. A Monitor LLM inspects synthetic evidence through a
read-only MCP tool allowlist and writes an evidence-cited report. A separate
Decision LLM checks that report against raw events, the reporting baseline,
mission dependencies, and response policy. After operator approval, a
deterministic Executor uses an approval-bound MCP tool to apply and verify one
synthetic control action. No real system control is connected.

## Run it

From `bounded-response-agent(tryagain)` in PowerShell:

```powershell
py -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe server.py
```

Open <http://127.0.0.1:8000> in a browser. The MCP endpoint is
<http://127.0.0.1:8000/mcp>. Stop the server with Ctrl+C. For a different
loopback port, add `--port 8001` to the final command.

Monitor and Decision read `C:\Users\raine\.bounded-response-conf\overrides.toml`
at run time for the model, gateway, private key-file path, and call limits. The API key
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

The Monitor sees only `get_it_environment`, `get_it_recent_events`,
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

## Verify

```powershell
.venv\Scripts\python.exe -m pytest -q
```

All environment data is synthetic. Runtime event and control state remain in process memory.
There are no real identities, hosts, or firewall controls. The tests use mocked
model replies and make no live LLM/API requests. Browser Monitor and Decision
runs use your configured live gateway; their live behavior must be confirmed by
your own test. The Executor makes no model call.
