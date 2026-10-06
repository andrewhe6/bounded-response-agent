# Scenarios, Tools, and Development Guide

For the shortest setup and running instructions, start with [README.md](README.md).
[COMMANDS.md](COMMANDS.md) is the quick command reference.

## Project scope

This educational project extends synthetic SSH investigation with deterministic
response planning and approved synthetic containment. Nine MCP tools retrieve evidence, assess command
patterns, read response policy, predict mission impact, and compare containment
candidates. Three additional tools execute one approved external-flow block,
verify synthetic state, and roll back a failed attempt. No tool can grant approval.

The governing assignment is summarized in [PROJECT_CONTEXT.md](PROJECT_CONTEXT.md).
The user explicitly authorized this first execution workflow for live **Preserve
Cooling** proposals. Other containment alternatives, richer health modeling,
persistent approval storage, and multi-operator authorization remain deferred.

## Assignment alignment review (2026-10-06)

The implementation provides **investigation, planning, and one approved simulated
response workflow**. Its central achievement is comparing security
effectiveness with cooling-monitoring availability before recommending containment.
The external-flow workflow adds action-bound operator authority and observed
synthetic verification; it does not complete the assignment's remaining alternatives.

| Assignment requirement | Current implementation and why it aligns | Remaining work |
| --- | --- | --- |
| Investigation findings through MCP | Six tools retrieve synthetic SSH-shaped evidence, correlate activity, and explain deterministic command indicators. Commands are data and are never executed. | Scenario findings are hand-authored assumptions with event references; they are not a SOC agent's independently established compromise finding. |
| Mission dependencies and health evidence | Validated immutable flow/dependency snapshots model whether cooling monitoring remains available. Explicit observation/replay times and a ten-minute freshness constraint prevent unknown or stale evidence from becoming predictions. | Health is a historical availability boolean, not current telemetry, cooling-process dynamics, or backup readiness. |
| Compare alternatives; prefer the least disruptive effective response | Policy, three separate impact checks, and simulation compare monitoring, external blocking, and isolation. Selection requires policy permission, effective containment of every declared threat flow, and acceptable mission impact. | Selected flow restrictions, credential revocation, and backup transition are not modeled. The preference order and thresholds are documented educational defaults. |
| Explicit authority and policy checks | The LLM keeps its nine-tool read-only allowlist. A fixed controller invokes three control tools only after the local operator decides. Handlers revalidate source, policy, mission, scope, expiry, and simulation revision. | Other actions and operator roles remain deferred. MCP annotations alone are not enforcement. |
| Human approval and preconditions | A validated live egress proposal creates a five-minute review record bound to the run, action, asset, flow, destination, policy/evidence hash, and state revision. Approve authorizes one attempt plus failure rollback; Reject changes no flows. | API-cost confirmation and planning eligibility still do not grant approval. Local dashboard possession is the demo's operator boundary, not production identity authentication. |
| Execution monitoring and post-action verification | Dashboard phases expose containment executor, verifier, and rollback progress. Verification inspects actual synthetic state and requires threat containment, cooling availability, and exact scope. | This is an immediate synchronous simulation, without continuous physical telemetry or long-running control jobs. |
| Audit and rollback | Session audit and ignored sanitized traces include approval, preconditions, execution, verification, and recovery. Failed attempts restore only their owned pre-action flow map and verify restoration. | No durable approval service or process-crash recovery is provided. Expired or changed recovery authority prevents rollback and requires review; Reset restores the local baseline. |
| Maintainable demonstration | One MCP server supports in-process, HTTP, and stdio clients. Pure planning and validation logic are separate from orchestration and the local dashboard. Fixed case buttons, the launcher, and synthetic tests make the behavior repeatable. | Docker and live SSH are optional demonstration choices; neither was exercised during this review. |

The cooling-egress case demonstrates a useful response recommendation: blocking the
declared external flow is effective and preserves cooling monitoring, while isolation
would interrupt it. Cooling-lateral demonstrates that the agent must refuse all
current alternatives when effective containment conflicts with the required mission.
Cooling-unknown demonstrates honest uncertainty and avoids an unnecessary API request.
The investigation cases support these capabilities without treating a pattern match
as proof of compromise. The dashboard supports review and testing; it adds no model
authority. Its operator controls authorize only the implemented synthetic block.

The separation between source validation, pure predictions, workflow validation,
model proposal validation, and display keeps safety rules testable without a provider.
The model contributes a bounded proposal and unverified explanation. It does not
define effectiveness, select safety thresholds, grant approval, or determine whether
an action happened. Operator decisions and deterministic execution remain separate
from model orchestration, using the planner to recheck eligibility before mutation.

## Browser dashboard

Run `py project.py serve`. The same HTTP server serves the dashboard at
`http://127.0.0.1:8000` and MCP at `/mcp`; it automatically opens your default browser.
No separate web service, frontend build, or new dependency is needed. The layout
uses up to 1,800 pixels on wide screens and stacks its columns on small screens.

The left side contains seven case buttons, **Run All Demos**, **Run Automated Tests**,
**Reset System**, and a live scenario selector. The right side shows the console. Status cards show
server availability, the current run, the active/last tool, and API request/token
counts for that run. Results below include the validated recommendation, limitations,
planning completion, and saved trace path. Expand a tool entry to inspect sanitized
arguments and returned evidence. Model wording appears separately as an **unverified
explanation**; it cannot replace the validated decision or grant approval.
Each card and live selection includes a short expected-flow description. The
**Progress and results** section is expandable. Run All starts its individual results
collapsed; single runs open their result. Planning facts use labeled fields, explanations
use paragraphs, and test output uses a scrollable block. Model wording and saved trace
paths have their own expandable entries.

Live results put **API requests**, **input/output/total tokens**, **LLM validation**,
and the **accepted proposal** beside the MCP-validated planning decision. If the API
fails or its reply is rejected, the run is marked failed while the checked decision
and evidence remain visible. Expand the rejection or safe API failure details to
inspect the reason. A skipped request is explicitly labeled; unavailable token
usage is not presented as zero tokens spent.

Dashboard and terminal activity logs use **HST (UTC−10)**. The GUI also converts ISO
timestamps in explanations and tool displays to `Pacific/Honolulu`, including the
historical replay and activity windows. For example, `2026-09-27T20:06:00Z` appears
as **Sep 27, 2026, 10:06:00 AM HST**. Source files, typed MCP records, and saved traces
retain their original timestamps; conversion occurs only for display.

Each demo calls the actual running HTTP MCP endpoint. Run All executes the seven
cases in catalog order and stops at the first failed run. Expected outcomes such
as `not_found`, `no_safe_action`, and known insufficient evidence are successful
demonstrations when the workflow handles them honestly. A missing source or failed
workflow produces a failed run and stops the batch. The automated test button runs
the fixed pytest suite, using a unique ignored `.venv/pytest-*` directory and no
real LLM requests. Test output is streamed to both the terminal and browser console.

Choose `cooling-egress`, `cooling-lateral`, or `cooling-unknown` under **Live LLM**,
then confirm **Run Live API**. This permits the cost of one proposal/explanation request;
it is not containment approval. GUI runs use the existing private config or supported
environment variables, perform all five planning checks, and make at most one
Responses API request with no SDK retry. Output is capped at the smaller of the
configured limit and 800 tokens. Missing or inconsistent evidence prevents the
request; `cooling-unknown` completes with insufficient evidence and zero API calls.
Provider failures count as attempts and may leave token usage unavailable.

Startup and status polling never contact the LLM or read the key file's contents.
The live button is disabled when model/key settings are unavailable. Restart the
server after correcting settings to refresh the configuration indicator.
Only one job can run across all browser tabs; buttons are disabled while busy and
the server also rejects concurrent starts. Jobs have a 240-second timeout; tests
have a 300-second timeout. No requests are automatically repeated.

**Reset System** remains available during a run. It cancels the active agent/test
job, waits for client/process cleanup, then clears displayed results, tool details,
per-run counters, and console history. The server and private configuration stay
available. Concurrent starts and duplicate resets are rejected until cleanup ends.
The reset restores the synthetic flow map from the current validated source. It
does not delete saved traces, alter source fixtures, undo paid requests,
or replenish Codex's development API allowance. If the previous run started an API
request, a new log entry warns that already-spent tokens are not refunded.

Button clicks, tool progress, validation, and completion are logged to the terminal
and dashboard. Both use phase headers such as `- [MCP evidence] -`,
`- [LLM request] -`, `- [Validation] -`, and `- [Result] -`; each scenario also has
its own descriptive header. Browser headers have spacing and bold text.
Reset restores the ready-state instructions and clears earlier evidence displays.
Dashboard requests time out after ten seconds if stalled. Status polling can recover
and clears connection errors after reconnecting; failed run-start requests are never
automatically repeated. Controls stay locked until a fresh status read follows a
button request, so an older idle poll cannot unlock an accepted job.
Routine HTTP access logs are suppressed. The console keeps the last
250 entries, test output the last 20,000 characters, and large tool displays are
explicitly shortened. Full returned evidence remains in the ignored saved traces.
Secret-bearing fields are redacted and untrusted text is rendered as text, not HTML.
The dashboard accepts only fixed run actions and listed cases; it cannot accept
commands, paths, credentials, policies, or approval assertions from HTTP callers.
Operator routes check a per-server token, local Host/Origin, and bounded strict JSON.
They are not MCP tools and are only served on a loopback binding.

Closing the tab leaves the server running. Stop it with **Ctrl+C** in the terminal;
an active job is cancelled and any test process started by that job is terminated.
Use `py project.py serve --no-browser` to open the page manually, or `--headless`
for HTTP MCP alone. Stdio remains headless with `py project.py serve --stdio`.

## Scripted cases

`py project.py` runs all seven cases; `py project.py demo <case>` runs one.
`py project.py cases` lists their prompts and tool chains.
Each case calls actual MCP tools through a scripted controller with zero API tokens.
Arguments are scripted. Investigation explanations use returned statuses,
assessments, and advisory results; planning explanations use validated simulation
results. Unavailable evidence is reported in the explanation. These demonstrations
do not show an LLM choosing tools.

| Demo name | CLI case | Expected flow |
| --- | --- | --- |
| Suspicious Command Review | `dependent` | Retrieve `evt-002` → assess patterns → advisory human review. |
| Event List and Inspection | `alternate` | List two events → inspect `evt-003` → report evidence. |
| Missing Event Handling | `unknown` | Look up an unknown ID → `not_found` → explain missing evidence. |
| User and IP Activity Correlation | `activity` | Query seven days for the user and IP → report counts and windows. |
| External Threat: Preserve Cooling | `mission-aware` | Read policy → three impacts → simulation → scoped blocking, approval required. |
| Lateral Threat: Cooling Conflict | `mission-conflict` | Read policy → three impacts → simulation → `no_safe_action`, human review. |
| Missing Cooling Dependency Evidence | `mission-unknown` | Read policy → impacts → simulation → `insufficient_evidence`; live mode skips the LLM. |

The combined scripted case set exercises all nine investigation/planning tools.
The approved live egress path exercises execution and verification; fault tests
exercise rollback. Scripted demos cannot create operator approvals.

## Approve or reject Preserve Cooling

1. Select **External Threat: Preserve Cooling** under Live LLM, click **Run Live API**,
   and confirm the single paid request.
2. After the model's proposal passes deterministic validation, review the exact
   workstation, external destination, flow, and HST deadline under **Simulated response**.
3. Click **Approve Simulated Block** to execute and verify, or **Reject Recommendation**
   to record rejection without changing flows. Neither button makes another LLM request.
4. Inspect the response outcome, synthetic cooling/threat state, console phases, and
   expandable approval/execution audit. Use **Reset System** to restore all baseline flows.

The actors are deterministic handlers: **Containment executor** calls
`block_network_flow`, **State verifier** calls `verify_system_state`, and a failure
dispatches the **Rollback handler** through `rollback_action`. These are runtime
roles, not additional LLM agents. Success adds two MCP calls (seven total); recovery
normally adds one more. A failed execution skips verification and goes straight to recovery.
If the verifier's reply is unavailable, the controller rechecks the same action once
before deciding whether recovery is needed. It never repeats the block. The second
reply must pass the same scope, source, revision, cooling, and containment checks.
Expired authority, changed state, or another unavailable reply cannot become success.
This extra read-only check appears in progress, logs, and the response trace; it uses
no additional model requests. Malformed or contradictory evidence still triggers recovery.

The approved scope is `engineering-ws-01`'s `external-suspect` flow to `203.0.113.66`.
Policy/evidence and mission dependencies are rechecked immediately before mutation.
Only this flow may become inactive. Verification requires all declared threat flows
inactive, cooling-monitoring dependencies active, and the exact expected flow map.
The panel reports observed synthetic memory, while the original planning explanation
remains labeled as preceding the operator decision.

Pending review expires after five minutes. Approval starts a fresh five-minute
execution/recovery window and is single-use. New runs and Reset revoke unused
authority; changed policy, evidence, or simulation revision invalidates it. A blocked
flow cannot be approved again until Reset. No approval is created for scripted demos,
rejected/failed API output, cooling conflict, or missing mission evidence.

Approval includes restoring the owned pre-action synthetic flow map if execution
or verification fails. Restoration is separately checked. Unchanged source and state
revision and valid authority are required; otherwise the UI reports unverified recovery
and asks for human review. It never labels rollback as successful containment.
Cancellation attempts recovery; Reset waits for cleanup and restores the baseline.

The operator route requires the per-server dashboard token and local Host/Origin.
It accepts only Approve/Reject and the displayed approval/run IDs; the model cannot
invoke this route through MCP. This is a single local operator demonstration.
State and authority live in memory, so restarting the server begins from baseline
with no usable previous approval. Decision evidence is saved before dispatch;
failure to save blocks execution. Final outcome evidence is saved separately and
available in the session audit. Saved files remain ignored and are not executable grants.

### mission-aware: effective containment with cooling preserved

Run `py project.py demo mission-aware`.

The synthetic engineering workstation has a declared suspicious external flow,
a lateral flow to an engineering peer, and a cooling telemetry flow. The finding
requires containment of the external flow. Cooling monitoring depends on telemetry.

The tool chain has five calls: `get_response_policy` → `analyze_mission_impact`
for monitoring, external blocking, and isolation → `simulate_response`.
Every call uses the requested scenario and must return the same source revision,
snapshot identity, replay time, and evidence references.

| Candidate | Effective | Cooling available afterward | Eligible |
| --- | --- | --- | --- |
| Continue monitoring | No | Yes | No |
| Block the declared external destination | Yes | Yes | Yes |
| Isolate the workstation | Yes | No | No |

The recommendation is `block_external_destination` targeting `203.0.113.66`.
It requires human approval. Isolation is permitted by the policy allowlist but
fails the mission constraint; `policy_eligible` and overall `eligible` are separate.
These predictions do not represent observed containment or approval.

### mission-conflict: no safe effective action

Run `py project.py demo mission-conflict`.

The finding requires containment of both the external and lateral flows.
External blocking leaves the lateral threat path. Isolation removes both paths
but also removes the cooling telemetry dependency. Monitoring contains neither.

The same three planning tools return `no_safe_action`, with rejection reasons
for every candidate and required human review. There is no executable recommendation.
A changed synthetic mission dependency can change the result; see the custom-input
instructions below.

### mission-unknown: missing mission evidence

Run `py project.py demo mission-unknown`.

The source explicitly sets the mission snapshot to null. Policy can still be read,
but impact analysis and simulation return `insufficient_evidence` with no candidate
predictions or response recommendation. The agent reports unavailable evidence.
An unknown scenario instead returns `not_found`; an unreadable source returns
`unavailable`. These conditions must not be presented as a safe outcome.

### dependent: investigation before an advisory recommendation

Run `py project.py demo dependent`.

The chain is `get_event("evt-002")` → `assess_command_behavior` →
`recommend_bounded_response`. The fixture's download-and-shell command matches
a deterministic rule and receives `high_review`, leading to
`escalate_to_human_operator`. The command is treated as text and never executed.
Pattern matches are indicators for review, not proof of malicious intent.

The advisory allowlist is `no_action`, `review_event`, `review_related_activity`,
and `escalate_to_human_operator`. The fixed mapping preserves the original
investigation contract and is separate from mission-aware containment planning.

### alternate: another evidence path

Run `py project.py demo alternate`.

The script calls `list_security_events(limit=2)`, then retrieves `evt-003`.
The list contains the newest valid source records, regardless of their age.
It demonstrates a different tool combination from the dependent assessment chain.
The trace contains the returned evidence; no containment decision is executed.

### unknown: an invalid investigation target

Run `py project.py demo unknown`.

`get_event("evt-does-not-exist")` returns `not_found` and no event.
The script reports missing evidence. Unknown IDs are different from malformed
arguments and unavailable source files; tests exercise each condition.

### activity: current-time correlation

Run `py project.py demo activity`.

The script calls `get_recent_user_activity` and `get_source_ip_activity` with a
seven-day lookback and a limit of 50. It reports returned counts, total matches,
truncation, and actual UTC window boundaries from the results.

The hand-authored fixtures are dated, so current-time queries may return zero
matches. Zero recent matches do not prove that suspicious activity is absent.
If the source is unavailable, the explanation reports that limitation rather than
inventing a count. Planning replay and activity filtering use different clocks:
planning uses an explicit historical reference; these queries use the current time.

## Mission scenarios and selection rules

`examples/response_scenarios.json` contains the three mission snapshots and their
shared policy. The snapshots replay `2026-09-27T20:06:00Z`, with observations at
`2026-09-27T20:05:00Z`. Evidence must be within the policy's ten-minute freshness
window and cannot be future-dated relative to the replay time.

The suspicious external flow and destination are explicitly declared in the source.
They are not inferred from an SSH destination or command-pattern match. Findings
and their event references are hand-authored scenario assumptions.

Only three actions are compared in this milestone:

- `continue_monitoring`: leaves workstation connectivity unchanged.
- `block_external_destination`: removes only the declared suspicious external flow.
- `isolate_workstation`: removes all active workstation flows.

An action is eligible only if it is permitted, contains every declared threat flow,
and satisfies the required cooling-monitoring constraint. Among eligible choices,
the deterministic planner prefers monitoring, then blocking, then isolation.
Monitoring is effective only when the finding declares no active threat.

If no candidate is eligible, simulation returns `no_safe_action` and requires human review.
Missing or stale mission/threat evidence produces `insufficient_evidence` without
predictions or a recommendation. Human approval requirements are metadata;
the planner cannot grant approval.

## Required planning workflow

The three planning demos and `py project.py live` share one enforced workflow:

1. Read the policy for the requested scenario.
2. Analyze monitoring, scoped external blocking, and isolation individually.
3. Compare all candidates through `simulate_response`.
4. Validate output schemas, consistent source identity, mission/policy eligibility,
   approval requirements, and the least disruptive effective choice.
5. In live mode, send policy and candidate predictions to the LLM for one JSON proposal and explanation, then validate that proposal locally.

All five MCP calls are selected by the workflow. The model receives no tools during
the proposal request. Its scenario, source revision, status, recommendation,
approval requirement, and no-action flag must match the validated simulation exactly.
The model input omits the selected recommendation and outcome. A strict `text.format`
JSON schema binds the scenario/source identity and fixes `automatic_action_taken=false`. It allows
only eligible actions and their approval requirements. If no candidate is eligible,
only `no_safe_action`, a null recommendation, and required human review are permitted.
Where multiple candidates are eligible, the model can propose any of them; local
validation still rejects a choice that violates the documented preference order.
A dedicated proposal prompt replaces the investigation/tool-selection instructions.
Local validation enforces the contract even if a gateway ignores the schema.
See the [official OpenAI Structured Outputs guide](https://developers.openai.com/api/docs/guides/structured-outputs?api-mode=responses).
The displayed recommendation and rejection reasons come from those MCP results.
The model's free-form explanation is kept in the trace with
`explanation_verified=false`; checking decision fields does not verify its prose.
An accepted proposal is retained separately with `proposal_verified=true` and appears
in the CLI/dashboard beside the deterministic result. A rejected proposal is never
displayed as an accepted recommendation.

Missing tools, an insufficient tool budget, a failed tool, invalid records, or a
source change stop the flow and prevent an LLM request. Known insufficient mission
evidence completes a valid comparison with no recommendation and also skips the LLM.
A model/provider failure preserves the validated comparison in the trace and marks
the run unsuccessful. A rejected model response cannot replace the verified decision.

### LLM response validation and diagnostics

An approved live `cooling-egress` test completed all five MCP checks and received
one successful HTTP response from `gpt-4.1-nano` (992 input + 217 output tokens).
The agent then returned `model_output_invalid`. The old trace retained only
`model_response.status=rejected`; it discarded the response text and rejection
reason. The precise historical formatting error or field mismatch cannot be
reconstructed from that trace. The workflow and transport succeeded; response
validation failed after the model request.

The defects found in code were a strict JSON contract requested only through
prompt text, reuse of conflicting investigation/tool-selection instructions, and
a catch-all validation handler that lost the cause. The response module now binds
the request schema to the validated plan, uses a dedicated prompt, checks completion
and refusals, and retains safe error categories. The current schema bounds proposals
to eligible choices rather than asking the model to copy the selected decision.
It keeps raw rejected output,
unknown field names, actual mismatched values, and provider error bodies out of traces.

| Diagnostic code | Meaning and next check |
| --- | --- |
| `invalid_json` | Non-JSON or incomplete syntax; the trace records line/column without raw text. Check schema support at the gateway. |
| `ambiguous_or_unbounded_json` | Duplicate fields, non-finite numbers, or excessive nesting. The reply is rejected. |
| `schema_fields_invalid` | Missing/extra fields; known missing names and the extra-field count are recorded. |
| `decision_mismatch` | Returned values or types differ from the plan. Only the known mismatched field names are recorded. |
| `response_incomplete` | The provider marked the response incomplete. The trace identifies a known reason such as `max_output_tokens`. |
| `model_refusal` | The provider returned a refusal. No refusal text is saved. |
| `response_not_completed` | Failed, pending, cancelled, missing-status, or provider-error response; it cannot complete the run. |
| `unexpected_output`, `invalid_response_shape`, `response_metadata_inconsistent` | Unrequested tool/content output or inconsistent provider metadata; no completion is accepted. |
| `invalid_explanation`, `empty_output`, `output_too_large` | The explanation or output violates the bounded contract. |
| `duplicate_tool_call`, `unexpected_parallel_calls` | Investigation calls violate the sequential contract; repeated identifiers or parallel batches are rejected before dispatch. |
| `evidence_not_requested` | The model ended an investigation without requesting MCP evidence. Its unsupported conclusion is rejected. |

The CLI prints the validation code and relevant known field names. A completed
planning comparison remains available when the explanation fails, and the run
exits unsuccessfully. The gateway must support Responses API JSON-schema output.
An unsupported-format HTTP error is reported as `model_error` with the safe error
class, HTTP status, and recognized format-error code/parameter when supplied by the
provider. Unrecognized codes/parameters and error messages are excluded.
No automatic retry or weaker-format fallback spends an additional request.
Fresh live verification of this fix requires explicit permission.

Each planning run prints `Planning checks: 5/5; complete=True` when the chain passes.
Inspect both the run status and the simulation status: a completed comparison can
correctly produce `no_safe_action` or `insufficient_evidence`. A stopped workflow
prints a non-complete check count and exits unsuccessfully.

Custom investigation prompts retain bounded, sequential model tool selection. Completed
provider status, bounded output, refusal/error metadata, continuation IDs, and unique
call IDs are checked before tool dispatch. Event-based results must match the requested
event ID. Final investigation summaries come from returned evidence and the advisory
allowlist; model prose is retained separately as unverified and cannot claim containment.
If that path uses
planning tools, its final answer is still checked against the full ordered chain;
skipping simulation cannot produce a response recommendation. Use `--scenario`
for comparisons so all required planning stages run automatically.

## MCP tools

| Tool | Inputs and behavior |
| --- | --- |
| `list_security_events` | `limit=50`, allowed 1–100; newest valid events and available-record count. |
| `get_event` | Bounded nonempty `event_id`; one event, `not_found`, or an explicit limitation. |
| `get_recent_user_activity` | Bounded `username`, `minutes` from 1–10,080, `limit=50` capped at 100. |
| `get_source_ip_activity` | IP-address string up to 64 characters, same window and limit bounds. |
| `assess_command_behavior` | Bounded `event_id`; seven deterministic command-pattern rules. |
| `recommend_bounded_response` | Bounded `event_id`; fixed advisory recommendation and human-review requirement. |
| `get_response_policy` | Bounded `scenario_id`; policy, mission constraints, and approval requirements. |
| `analyze_mission_impact` | `scenario_id` and one enumerated action; one predicted candidate. |
| `simulate_response` | `scenario_id`; all candidates, deterministic choice, or no safe action. |
| `block_network_flow` | Strict 32-character `approval_id`; single-use, scoped synthetic external block after operator approval. |
| `verify_system_state` | Strict 32-character `action_id`; observed synthetic containment, cooling, and exact scope checks. |
| `rollback_action` | Strict 32-character `action_id`; restore a failed/unfinished approved attempt and verify restoration. |

Identifiers and usernames are capped at 128 characters. Scenario IDs start with a
letter or digit and otherwise use letters, digits, dots, hyphens, and underscores.
MCP schemas reject booleans and numeric strings for integer arguments instead of
silently coercing them. Invalid IP syntax produces an explicit invalid-argument result.

The LLM agent dispatches only the first nine tool names and their documented arguments.
The approved controller has a separate fixed three-tool dispatch table. Control schemas
reject extra fields as well as invalid identifiers; targets/policies/approval assertions
cannot be supplied. The server stores and checks the operator record for every mutation.
Model arguments cannot select source files, replace policies, or assert approval.
Invalid tool arguments and MCP failures return a limitation to the controller;
the tool-call budget still applies. Read-only MCP annotations describe behavior
and do not enforce authority by themselves.

Activity outputs include `returned`, `total_matches`, `truncated`, and the UTC
`window`. Planning outputs include evidence references, source revision, snapshot
version, replay time, limitations, recommendation, and required approval.
The three planning tools publish typed output schemas. Candidate outputs separate
`policy_eligible`, `mission_safe`, `effective`, and overall `eligible`.
All planning results identify `simulation_only=true`, `historical_replay=true`,
and `automatic_action_taken=false`.

The command rules cover download/execute chains, destructive file operations,
credential/key paths, encoded execution, account administration, privilege requests,
and basic system discovery. Their assessment logic remains deterministic.

## Source validation and custom inputs

The default event source is `tests/fixtures/security_events.jsonl`.
Event reads are capped at 8 MiB. Records over 64K characters are skipped with
limitations, and an oversized source returns `unavailable` without partial results.
Valid records survive malformed records and an incomplete final JSONL record.
Duplicate event IDs are reported; command text is capped at 4,096 characters.
Invalid timestamps, including UTC-conversion overflow, are rejected.
Every source-reading investigation tool returns at most 50 sampled source diagnostics
in `limitations`, followed by an omitted-count summary if needed. The `diagnostics`
record reports `total`, `returned`, `omitted`, `truncated`, and counts by diagnostic
kind. `returned` counts samples, excluding the summary and query-specific limitations.
The loader keeps validating later records after reaching the sample cap; valid events
are still returned. Activity-result truncation remains separate from diagnostic truncation.

The scenario source is capped at 1 MiB, 100 scenarios, and 100 flows per scenario.
Its root has exactly `schema_version`, `policy`, and `scenarios`.
Version 1 requires the fields in the example. Duplicate identifiers, unknown fields,
invalid references, inconsistent destinations, and unsupported versions are rejected.
Scenario destinations must use documentation IP ranges. A null `finding` or
`mission` denotes explicitly unavailable evidence.

Both sources and model argument JSON reject duplicate keys, non-finite numbers,
and nesting beyond 32 levels. Core validation uses the standard library.

To try a changed mission dependency, copy the example into ignored `runtime`.
The following commands use PowerShell. Use a fresh destination name if that file
already exists:

```powershell
New-Item -ItemType Directory -Path runtime -Force | Out-Null
Copy-Item -LiteralPath examples/response_scenarios.json -Destination runtime/custom-scenarios.json
```

Open `runtime/custom-scenarios.json` in your editor. For example, change `cooling-lateral`'s
mission `depends_on_flow_ids` to an empty list. Isolation then becomes eligible
if the other policy and evidence checks hold. Setting `mission` to null instead
produces `insufficient_evidence`. Retain the IDs used by the scripted cases.

Run with that copy, then reset the source setting:

```powershell
$env:RESPONSE_SCENARIOS_FILE = (Resolve-Path runtime/custom-scenarios.json).Path
py project.py demo mission-conflict
Remove-Item Env:RESPONSE_SCENARIOS_FILE
```

`SECURITY_EVENTS_FILE` selects a different synthetic JSONL file.
Set source variables in the demo/live terminal, or before starting an HTTP server.
Reset them afterward to restore the defaults. These are operator settings, not tool
arguments. Use synthetic inputs only and keep generated events out of Git.

## LLM configuration

`py project.py live` discovers `~/.bounded-response-conf/overrides.toml`.
Use `--config "C:\path\to\overrides.toml"` to choose another private file.
The default live run compares `cooling-egress` through the required workflow.
Choose another scenario, optionally supplying a question about that comparison:

```powershell
py project.py live --scenario cooling-lateral
py project.py live --scenario cooling-egress "Explain why isolation is rejected."
```

To use model-selected tools for an investigation request:

```powershell
py project.py live "Review synthetic event evt-002 and recommend a bounded response."
```

For first-time setup:

1. Create `.bounded-response-conf` in your home folder, outside the repository.
2. Copy `config/overrides.example.toml` there as `overrides.toml`. Preserve any existing configuration.
3. Set `model` and `base_url` for your gateway. Replace the placeholder URL; the gateway must support the Responses API, JSON-schema outputs for planning, and function tools for custom investigation requests.
4. Save your key privately in `llm_gateway_key.txt` beside the TOML file, containing only the key. The template's relative `api_key_file` setting already points there.
5. Keep `trace_directory = "runtime/traces"` and choose appropriate call and output-token limits.

On Windows the default directory is `%USERPROFILE%\.bounded-response-conf`.
On macOS/Linux it is `~/.bounded-response-conf`. Use forward slashes in TOML paths
as shown in the template. Relative key paths resolve against the TOML file's folder.
Gateway URLs must be absolute HTTP/HTTPS URLs without embedded credentials, query
parameters, or fragments; credentials belong in the private key file.

Configuration values take precedence over environment variables. Without an override,
the agent supports `OPENAI_MODEL`, `OPENAI_BASE_URL`, `OPENAI_API_KEY_FILE`, and
`OPENAI_API_KEY`. Prefer a private key file to avoid keys in shell history.
Environment templates are examples; the program does not automatically load `.env`.

Live mode prints its API limits and requires typing `YES` before loading credentials
or creating the model client. Invalid limits fail before this confirmation.
Defaults are eight tool calls, six API response rounds, and 800 output tokens
per response. Maximum configured bounds are 32 calls, 16 rounds, and 100,000 output
tokens per response; the Responses API output ceiling must be at least 16 tokens.
Scenario planning requires at least five tool calls and uses
at most one API response; the configured round/token limits still apply.
Real calls consume gateway tokens.

MCP tool calls and LLM requests have 30-second timeouts. SDK automatic retries are
disabled so a failed provider request does not silently add attempts. An outer async
deadline also cancels a stalled request. The model client closes on success and failure.
Investigation provider failures retain already-collected evidence and known usage;
`requests_attempted` counts failed attempts independently of responses received.
Missing or inconsistent usage totals are explicitly unavailable. Provider error bodies
and rejected model text are suppressed.

GPT-4.1 and GPT-4o family requests use `temperature=0`. Other model families retain
their provider sampling defaults to avoid assuming unsupported parameters. Investigation
requests disable parallel calls and enforce this locally if a gateway ignores the
setting. These choices reduce variation; they do not guarantee identical prose or
tool choices. Determinism comes from fixed rules and locally checked decision fields.
See the official [Responses request reference](https://developers.openai.com/api/reference/python/resources/responses/methods/create)
and [function-calling guidance](https://developers.openai.com/api/docs/guides/function-calling).

Code review and fresh explicit user permission are required before Codex verifies
real LLM/API calls. Offline tests and earlier one-run approvals do not authorize
another live test. Planning stage completion is enforced by code; investigation
tool selection remains model-driven.

## HTTP and stdio

Default demos and live mode use the same MCP server in-process and need no listener.
For an external client or an HTTP transport check, start this in one terminal:

```powershell
py project.py serve
```

This opens the dashboard at `http://127.0.0.1:8000`. The MCP endpoint remains
`http://127.0.0.1:8000/mcp`. In another terminal:

```powershell
py project.py demo all --http
py project.py live --http
```

Stop the server with `Ctrl+C`. HTTP demos default to the local endpoint; HTTP live
mode uses the configured `mcp_server_url`. Use `--mcp-url` with `--http` to override it.

`py project.py serve --stdio` exposes the same server for an external stdio client.
Original module entrypoints remain available through `.venv/Scripts/python.exe`
on Windows or `.venv/bin/python` on macOS/Linux.

## Automated test cases

`py project.py test` runs the full suite without real credentials or API calls.
The launcher creates a unique ignored `.venv/pytest-*` directory on every run.
Use a test path or put `--` before pytest flags:

```powershell
py project.py test tests/test_events.py
py project.py test tests/test_mcp_tools.py tests/test_agent.py
py project.py test -- -k "stale or unavailable"
py project.py test -- -k "isolation or policy"
```

| Test file | What its cases verify |
| --- | --- |
| `tests/test_events.py` | Ordering, known/unknown IDs, time windows, IPv6 normalization, truncation, bounded sources, partial/malformed/duplicate/nested records, invalid arguments, timestamp overflow, and capped diagnostics with complete counts. |
| `tests/test_detector.py` | Deterministic rule matches, assessment levels, advisory allowlist, and invalid command evidence. |
| `tests/test_planning.py` | External blocking, no safe action, missing/stale/future evidence, changed dependencies, isolation when safe, policy rejection, replay determinism, and unchanged sources. |
| `tests/test_workflow.py` | Required ordering/completion, snapshot binding, malformed outputs, approval/mission/selection consistency, and prevention of incomplete recommendations. |
| `tests/test_model_output.py` | Strict response schemas, safe rejection diagnostics, completed/refused/truncated replies, and actual SDK serialization/parsing through an in-memory HTTP transport without external calls. |
| `tests/test_mcp_tools.py` | Discovery of twelve tools with correct read-only/control annotations, structured results, typed planning schemas, strict bounded inputs, invalid IDs/actions, unavailable sources, and diagnostic bounds across all six investigation tools. |
| `tests/test_agent.py` | Tool/argument allowlists, complete planning with mocked summaries, source changes, rejected model decisions, incomplete legacy planning, budgets, protocol errors, timeouts, traces, cancellation, and client cleanup. |
| `tests/test_project.py` | Setup reuse/failure, default all-case run, argument forwarding, private config discovery, HTTP/stdio commands, and test temp directories. |
| `tests/test_dashboard.py` | No startup API calls, local token/origin checks, invalid/oversized requests, live confirmation, concurrency, first-failure stopping, timeouts, test-process cleanup, streaming output, fixed live limits, reset/cleanup races, cancelled model-client cleanup without another request, and preservation of SDK lifespan/transport behavior. |
| `tests/test_response.py` | Action-bound authority, rejection, expiry, policy/evidence/state changes, exact scope, verification, partial execution/rollback failure, real in-process MCP dispatch, malformed results, control schemas, and bounded reconciliation after lost verification replies. |
| `tests/test_dashboard_response.py` | Real planning and control MCP calls with a mocked provider: Approve/Reject, access guards, decision audit before dispatch, duplicate submissions, cancellation, rollback, Reset, unchanged sources, reconciliation progress, and truthful saved response statuses. |
| `tests/test_response_http.py` | Complete local Streamable HTTP workflow, approved execution and fault recovery, duplicate rejection, and Reset with a mocked provider. |
| `tests/test_stdio.py` | Production stdio startup, all twelve tools, event lookup, the complete planning chain, unapproved containment rejection, and unchanged fixtures with no provider. |

A nonzero exit code means a command failed. Pytest identifies the failing test.
No test executes logged commands or changes external security controls.

## Baseline and offline CI

This baseline includes the complete investigation, planning, optional model proposal,
dashboard, and approved synthetic external-block workflow. It is a local Git checkpoint
on `andrew-dev`; future work should build on its tested contracts. Other actions,
durable approvals, and crash recovery remain deferred. Generated traces, virtual
environments, and private settings stay outside the committed baseline.

Before changing the project, and after a focused fix, run:

```powershell
py project.py test
node --test tests/dashboard_ui.test.cjs
py project.py demo all
```

Node 24 runs the optional browser-controller tests using its built-in runner; no npm
install or frontend build is needed. It is unnecessary for running the dashboard or
Python suite. On macOS/Linux, replace `py` with `python3`.

[Offline CI](.github/workflows/ci.yml) runs these checks on pushes, pull requests,
and manual dispatch. Its matrix covers Windows/Linux with Python 3.12/3.14, uses
the existing pinned requirements, and checks that source fixtures remain unchanged.
Python tests start and clean up their own temporary HTTP/stdio servers. CI never
invokes live commands, receives LLM credentials, or uploads generated traces.
Actions are pinned to commit IDs with read-only repository permissions, using the
official [checkout](https://github.com/actions/checkout),
[Python](https://github.com/actions/setup-python), and
[Node](https://github.com/actions/setup-node) actions.

The hosted matrix runs after the baseline is pushed to GitHub; committing locally
does not run GitHub Actions. Local verification and hosted CI results are separate.

## Traces

Every demo/live run prints its sanitized trace path under ignored `runtime/traces`.
Open that path in your editor to inspect the prompt, tool names and arguments,
returned results, final explanation, synthetic host name, model, and token counts.

Offline traces identify `execution_mode=offline`, an `offline-scripted:*` model,
and zero API tokens. Live traces identify the configured model.
Each call identifies `selected_by` as `workflow`, `script`, or `model`.
Planning traces include a `workflow` record with completion counts, source revision,
decision status, recommendation, and required approval. Live planning traces also
identify whether `model_response` was accepted, rejected, unavailable, or unnecessary.
Known numeric usage counters are preserved; `usage_available=false` identifies
missing/invalid counters rather than asserting zero actual usage. Secret-bearing
fields are redacted.
`api_usage.requests_attempted` counts real requests initiated, including failures;
scripted controller rounds do not count as real API requests. Accepted planning
proposals are recorded independently of the unverified explanation. Provider failures
preserve partial investigation evidence without requiring another paid request.
Keep secrets out of prompts and inputs, and do not commit generated traces or events.
Response traces retain the original five planning calls and alternatives, then add
`operator_response` (bound approval, preconditions, execution, verification, rollback,
audit, and state) and `response_outcome`. Execution tool calls identify
`selected_by=approved_workflow` and their actor. `response_api_requests=0` distinguishes
the deterministic follow-up from the initial model request. Reset preserves saved traces.
Response traces identify `trace_kind=response`. Their top-level `status` and
`final_answer` describe the response, while `planning_status` and
`planning_final_answer` preserve the preceding planning result. `response_status`
distinguishes approved, rejected, verified, rolled_back, recovery_failed, cancelled,
and unavailable outcomes. Approval saved before dispatch has `status=running`;
it does not claim execution success. A rolled-back response has `status=failed`
even when `restoration_verified=true`. Reset records current baseline state and
labels the previous response outcome as historical.

## Module layout

- `project.py`: setup and running shortcuts, private config discovery, and test launch.
- `bounded_response/json_input.py`: shared strict JSON decoding and nesting checks.
- `bounded_response/events.py`: read-only event validation and queries.
- `bounded_response/detector.py`: deterministic assessment and advisory recommendations.
- `bounded_response/planning.py`: immutable scenarios, policy checks, impact predictions, and selection.
- `bounded_response/workflow.py`: required stage ordering, typed output validation, snapshot binding, and decision consistency.
- `bounded_response/model_output.py`: eligible proposal schemas, shared provider-response checks, and safe diagnostics.
- `bounded_response/response.py`: operator records, isolated synthetic state, atomic preconditions/execution, verification/rollback, and audit.
- `bounded_response/response_agent.py`: deterministic MCP dispatch after human approval; no provider calls.
- `mcp_server/server.py`: thin tool registration and transport entrypoints.
- `bounded_response/agent.py`: bounded orchestration, allowlists, and scripted controllers.
- `bounded_response/dashboard.py` and `dashboard.html`: local run controls, bounded progress/logs, and a simple browser UI on the existing server.
- `bounded_response/trace.py`: sanitized trace output.

No dependencies were added. Planning and input parsing use the standard library;
schema constraints use Pydantic, already required by the pinned MCP SDK.

## Review and verification

### Stabilized baseline (2026-10-06)

The three reproduced defects now have focused regression coverage: an unavailable
verification reply is reconciled once through the same bound read-only tool; event
diagnostics are capped with complete totals; and response traces distinguish planning
completion from execution/recovery outcomes. Verification uses synthetic fixtures and
mocked model replies only. No new model/API requests are authorized by this baseline.
The server remains stopped after verification. Docker and live SSH are not exercised.
The final local checks passed **592 Python tests**, **10 Node controller tests**,
all seven in-process scripted demos, and `pip check`. Python tests exercised the
production stdio entry point and two actual local HTTP approval/execution workflows.
Both hand-authored source fixtures remained unchanged. The CI matrix is configured;
hosted Windows/Linux results have not been claimed before a GitHub run.

### Approved external-block milestone (2026-10-06)

The final complete pytest suite passed **572 tests**; the optional Node controller
suite passed **10 tests**. All seven scripted cases completed with zero real API
requests. Tests exercised the real in-process MCP surface and two complete temporary
Streamable HTTP workflows using a mocked provider: successful containment/verification
and deliberate scope failure followed by verified restoration.

The browser's explicitly labeled mock fixture verified pending scope/HST expiry,
Reject with five unchanged planning calls and active flows, Approve with seven calls
and observed cooling preservation, disabled consumed buttons, expandable audit, and
baseline Reset. These are mocked provider checks, not evidence of live gateway behavior.
Codex initiated no real API request for this milestone's verification. The LLM's nine-tool allowlist remains
unchanged, while the MCP server advertises twelve tools. Docker/live SSH were not tested.

To repeat the focused tests without credentials:

```powershell
py project.py test tests/test_response.py tests/test_dashboard_response.py tests/test_response_http.py
node --test tests/dashboard_ui.test.cjs
```

The fixture `tests/fixtures/approval_http_server.py` is test-only. With the project
Python, `--port 8001` serves its clearly labeled mocked-provider dashboard for browser
checks; adding `--fault scope` tests failure rollback. This fixture never loads real
credentials or constructs a real provider client. Start the normal application with
`py project.py serve` for an actual classroom live run.

### Dashboard demonstration review (2026-10-06)

The subsequent dashboard demonstration review covers the existing seven demos,
Run All, the test-suite button, reset/cancellation, live confirmation, the three
live scenario choices, evidence expansion, HST, and API failure presentation.
It adds no response tools or runtime dependencies. Browser-controller regressions
can also be run with Node's built-in runner, if Node is available:

```powershell
node --test tests/dashboard_ui.test.cjs
```

This optional check uses an in-memory DOM and fake requests. It needs no npm packages,
browser, credentials, or server and does not replace real GUI demonstration checks.
The Python setup and `py project.py test` remain sufficient for the core test suite.

| Feature | Checked behavior | Verification |
| --- | --- | --- |
| Startup and configuration | HTTP dashboard and MCP share one listener. Startup/status do not request the LLM or read key contents. Model/key absence disables live starts. | Running local server and mocked startup/configuration tests. Automatic browser opening was checked with mocks; this review used `--no-browser`. |
| Seven demo buttons | Investigation, event lookup, missing events, activity correlation, scoped containment planning, mission conflict, and missing mission evidence produce their documented results. | Every button exercised through the real HTTP MCP server; zero API requests. Activity correctly returned no matches for fixtures outside the current seven-day window. |
| Run All | Seven collapsed result entries, 23 completed MCP calls, zero API requests. Expected limitations count as handled outcomes. | Real GUI batch; synthetic returned-failure and exception tests verify stopping at the first failure. |
| Automated tests | The fixed pytest command streams output without using the LLM. | Final GUI suite and CLI suite: **482 passed**. Separate browser-controller suite: **8 passed**. |
| Busy controls and reset | Run buttons disable while busy; reset remains available, cancels the owned job, and restores ready-state instructions. | Active GUI test run cancelled successfully; mocked live-client/process cleanup and concurrent-tab/reset tests passed. |
| Live confirmation | Scenario/model/token cap are shown before dispatch; cancelling sends no request. | Real GUI confirmation/cancellation plus server-side confirmation/configuration validation tests. |
| Missing mission evidence | Five coherent MCP checks finish with no recommendation, a skipped-model label, and zero requests/tokens. | Real GUI `cooling-unknown` run. |
| Live proposals | One structured Responses API request follows five checks. Accepted decision fields match the deterministic comparison and approval requirement. | Four real `gpt-4.1-nano` requests, including both main scenarios after the prompt clarification below. |
| Failed or rejected API response | Checked MCP decision/evidence remain visible. No rejected proposal/prose or raw provider error is shown. Failed attempts retain counters; unknown usage stays unknown. | Real in-process MCP with mocked provider error, decision mismatch, and incomplete reply; SDK serialization/error tests. No real failure was intentionally induced. |
| Polling and repeated clicks | Stale idle reads cannot unlock a newly accepted job; stalled requests time out; successful reconnection clears connection errors. Run-start requests are never automatically repeated. | Eight Node controller regressions using fake requests/DOM; server concurrency tests. |
| Logs and evidence | Both consoles use HST phase headers; impact calls identify their action. Progress, wording, traces, and tool evidence expand independently. | Actual GUI/terminal output, evidence expansion, HST conversion, bounded-log and redaction tests. |
| Responsive layout | Controls and console sit side by side on a wide screen and stack on a narrow screen. | Actual browser checks at 1,600 and 600 pixels; no horizontal overflow. Temporary viewport override restored. |
| Read-only behavior | No approval or containment occurs; reset preserves source/configuration/traces. | Source fixture SHA-256 values unchanged after all checks; simulated action flags remain false. |

The first live conflict proposal passed decision validation, but its free-form wording
mistakenly called monitoring effective and blurred approval with planning eligibility.
The prompt now explicitly uses each candidate's booleans and rejection reasons and
states that requiring approval does not make a planning candidate ineligible. The
rechecks correctly described ineffective monitoring/blocking, isolation's mission
conflict, and eligible blocking that still requires approval. The GUI clarifies that
only decision fields are verified; generated wording remains unverified. A prompt
clarification cannot guarantee future wording. The deterministic grounded explanation
and checked decision remain authoritative.

| Live check | Validated decision | Input / output / total tokens |
| --- | --- | --- |
| Initial external threat | External blocking; approval required. | 1,011 / 119 / 1,130 |
| Initial cooling conflict | `no_safe_action`; human review required. Unverified wording prompted the clarification. | 1,048 / 130 / 1,178 |
| Conflict after clarification | `no_safe_action`; explanation identifies effectiveness and cooling conflict. | 1,148 / 157 / 1,305 |
| External threat after clarification | External blocking; explanation distinguishes eligibility from approval. | 1,111 / 143 / 1,254 |

This task used **4 of 5 authorized requests**, **4,867 reported tokens**, no SDK retry,
and an 800-output-token ceiling per request. The remaining request was not used.
Saved live records stay ignored under `runtime/traces`: `trace-20261006T191218Z-23421a3e.json`,
`trace-20261006T191342Z-07abfb5c.json`, `trace-20261006T191806Z-e2416b7b.json`, and
`trace-20261006T192021Z-316c7066.json`. Docker, live SSH, and new response execution
were not exercised or implemented. The concise classroom talking points were requested
in the final response only.

### Earlier assignment-alignment review

The assignment-alignment review on **2026-10-06 (HST)** strengthened the current
features without adding tools, dependencies, configuration changes, or response
execution. The baseline was 446 passing tests; the final suite passed **477 tests**
with synthetic fixtures and mocked provider responses.

The important defects were incomplete investigation replies being accepted as final,
provider failures losing partial investigation traces, model prose being displayed
as the main investigation conclusion, and the proposal schema permitting ineligible
actions. Shared response checks, deterministic evidence summaries, attempt accounting,
and an eligible-only proposal schema address those defects. Strict workflow validation
also rejects unknown fields and impossible removal-only predictions.

Verification exercised `py project.py test`, all seven cases through
`py project.py demo all` and `py project.py demo all --http`, the dashboard's Run All
and automated-suite endpoints, and actual stdio discovery with all five planning
checks. The dashboard batch completed 23 MCP calls without an API request; its suite
button passed 475 tests before the last two SDK/schema regression cases were added.
The final 477-test suite includes an actual installed-SDK investigation round trip
using an in-memory transport, validating sequential requests, continuation, evidence,
usage counters, cleanup, and exclusion of invented containment claims from the
grounded summary. This does not claim a new live custom-investigation check.

After review/offline checks, the five authorized real requests used the configured
`gpt-4.1-nano` gateway. Each completed all five read-only planning stages and made
one request capped at 800 output tokens, with no retry:

| Check | Result | Input / output / total tokens |
| --- | --- | --- |
| Dashboard egress proposal | Accepted: external blocking, cooling preserved, approval required. | 1,022 / 111 / 1,133 |
| CLI HTTP replay of egress | Accepted: the same decision fields and grounded conclusion. | 1,022 / 117 / 1,139 |
| Conflict proposal before eligible-only schema | Safely rejected: status, recommendation, and approval requirement disagreed with `no_safe_action`. | 1,066 / 125 / 1,191 |
| Conflict proposal after schema fix and another offline review | Accepted: `no_safe_action`, no recommendation, human review required. | 1,055 / 123 / 1,178 |
| Final dashboard egress proposal | Accepted with the final schema: external blocking and approval required. | 1,011 / 119 / 1,130 |

The failed proposal was a model-decision mismatch after a completed provider response,
not a failed MCP workflow or transport. The broad schema permitted decisions already
rejected by the comparison. The fix derives schema options from eligible candidates;
when none are eligible, the schema permits only the no-safe-action outcome. Local validation
continues to enforce the least disruptive choice, including when several candidates
are eligible or a gateway ignores the schema. No model/provider retry was added.

The additional GUI `cooling-unknown` check completed with insufficient evidence,
no proposal, and **zero API requests/tokens**. In the browser, the final egress result
showed five completed checks, the accepted proposal, required approval, separate
unverified wording, and HST logs. All **five requests are consumed**, totaling
**5,771 reported tokens**; further development calls require fresh approval.
Repeated requests agreed on decisions but varied in wording/token counts. Neither
low temperature nor these checks proves identical future model output.

Both source fixtures retained their SHA-256 hashes. Credentials/private configuration
were unchanged; generated traces remain ignored. Docker, live SSH, response execution,
approval services, post-action verification, and rollback were not exercised.

### Historical verification records

The following records describe earlier revisions and their then-current API allowances.
The current behavior and exhausted allowance are described above.

Review covered source loading, argument schemas, selection rules, tool dispatch,
call budgets, exception handling, client lifecycle, configuration, and trace output.
Targeted robustness fixes address:

- Numeric argument coercion at the MCP boundary.
- Integer/IP type confusion and oversized event input.
- Duplicate/non-finite/deep JSON and UTC-conversion overflow.
- Invalid or extra model arguments and MCP error flags.
- Tool timeouts, safe provider errors across MCP task groups, and client cleanup.
- Invalid live limits before credential loading and unintended SDK retries.
- Incomplete planning chains, mixed source revisions, conflicting simulation/impact decisions, and model attempts to change verified decisions.

Before the response-contract fix, local verification passed all **318 tests** using synthetic
fixtures and fake model responses. The installed LLM SDK was constructed and closed
with a synthetic key without making a request. The default `py project.py` run and
`demo all --http` both passed all seven scripted cases and exercised all nine tools
with zero API tokens. All 14 generated traces passed validation, including six
complete five-call planning workflows. Documentation link targets and anchors
passed validation, and both source fixtures retained their original hashes.
The default configured live command was exercised with `NO` and cancelled before
any API request. The temporary HTTP server was stopped and port 8000 was released.
A subsequent approved live check failed response validation as described above.
Docker, SSH, and stdio transport were not exercised in this verification.

After the response-contract fix, **371 tests passed**. The six SDK transport cases
covered valid and no-safe-action comparisons, changed decision fields, refusal,
incomplete output, and an unsupported-format error using in-memory HTTP responses.
The public `py project.py` command passed all seven scripted cases, and both source
fixtures retained their hashes. No external LLM/API calls were made for this fix;
the configured gateway's JSON-schema behavior remains unverified.

The subsequent dashboard milestone verified the response-contract fix against the
configured `gpt-4.1-nano` gateway before GUI work: all five MCP checks and one
request passed for `cooling-egress` (1,024 input + 121 output = 1,145 tokens).
A second authorized check through the GUI passed `cooling-lateral`: five checks,
one request, accepted schema-bound `no_safe_action`, and 1,062 input + 104 output
= 1,166 tokens. Both required human review and changed no source or control state.
Two of the three authorized development API attempts were used; the third remains
unused. The allowance applies to development verification, not a permanent GUI quota.
Every operator live run still requires its own cost confirmation.

Dashboard verification initially passed **427 tests** without real API requests, and the
browser's Run All button completed all seven cases with 23 HTTP MCP calls and zero
API calls. The automated test button also ran the suite successfully. Browser checks
verified busy controls, expandable evidence, confirmation cancellation, reset during
an active test run, successful execution after reset, the requested
two-column layout, and wider-screen use. Automatic browser opening was exercised;
both synthetic fixtures retained their hashes. Stdio dispatch was mocked in tests;
Docker, SSH, and an actual stdio client were not exercised for this milestone.

The subsequent robustness review passed **446 tests**. Targeted fixes validate MCP
HTTP URLs and live limits before client creation, use a synthetic default trace
hostname, reject non-ASCII dashboard tokens safely, and reject numeric overflow or
excessive JSON nesting. Scenario names/descriptions share one display catalog;
formatting helpers keep display changes separate from validated evidence.
Final API counters come from the saved result, independently of progress notifications.
All seven cases passed again through the actual HTTP GUI. Native expand/collapse
controls and the HST historical time were verified in the browser. The actual stdio
client discovered all nine tools and completed one event lookup plus the five-step
planning chain with zero API calls.

After review and offline checks, the user granted three additional real API requests.
One GUI `cooling-egress` run passed all five checks and strict model validation,
using 1,024 input + 127 output = **1,151 tokens**. A separate, model-selected lookup
of `evt-001` made exactly one `get_event` call and two API requests, using 2,130 input
and 68 output = **2,198 tokens**. The returned ID, synthetic user, source IP, and recorded
command matched the fixture. All three additional requests have been consumed.
No more development API requests are authorized without new permission. Both fixtures
retained their hashes. Docker and SSH were not exercised in this review.

Historical verification on 2026-10-05: the earlier launcher revision passed 159 tests
and all six then-available scripted cases through in-process MCP and Streamable HTTP.
One explicitly approved `gpt-4.1-nano` run used two API responses and four read-only
calls (2,946 input + 396 output tokens). It recommended external blocking with
human approval using policy and three impact results, but skipped `simulate_response`.
Both synthetic source files remained unchanged. That approval covered only that run.
A second approved run also skipped simulation (3,376 input + 228 output tokens).
The required workflow fixes that omission; fresh live verification still requires
explicit permission.

## Troubleshooting

- **Python command unavailable:** install Python 3.12+; use `python3` on macOS/Linux or an installed Python launcher on Windows.
- **Missing environment/packages:** run `py project.py setup` and retry. Activation is unnecessary.
- **Package download fails:** check network/package-index settings and rerun setup. Installation needs no LLM key.
- **Incomplete or old `.venv`:** setup preserves it; repair the environment with Python 3.12+ before retrying.
- **Unknown case:** run `py project.py cases` and choose a listed name.
- **Zero recent activity:** check the returned query window against the dated fixture timestamps.
- **Missing config/model/key:** check the private file location and model setting. A key file contains only the key.
- **Provider error:** review gateway/model/Responses API support privately. Error bodies are suppressed.
- **Rejected planning explanation:** check the printed validation code and the trace's `model_response.validation` record. The decision remains bound to MCP evidence. Use a gateway that supports `text.format` JSON schemas; repeated live requests require fresh permission.
- **Connection refused with `--http`:** start `py project.py serve` and check the endpoint. Default runs need no HTTP server.
- **Dashboard did not open:** visit `http://127.0.0.1:8000` while the terminal server is running.
- **Dashboard disconnected after restart:** refresh the page to obtain the new server token. This does not repeat a live request.
- **Live GUI button disabled:** configure the private model/key, ensure the tool budget is at least five, and restart the server.
- **Port 8000 already in use:** stop the earlier project server with Ctrl+C before starting another. Do not stop an unrelated process.
- **Cancel live mode:** answer anything other than `YES`, or press `Ctrl+C` during the run.

## Deferred work

Other containment actions, selected flow restrictions, credential revocation,
backup transition, richer telemetry, persistent approvals, and multi-operator
authorization remain future milestones. Docker packaging can
follow a stable simulated response workflow. Real enforcement and arbitrary command
execution remain outside the project's scope.
