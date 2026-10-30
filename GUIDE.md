# Scenarios, Tools, and Development Guide

Start with [README.md](README.md) for setup and [COMMANDS.md](COMMANDS.md) for commands.
[PROJECT_CONTEXT.md](PROJECT_CONTEXT.md) and [AGENTS.md](AGENTS.md) govern the project.
Read [ARCHITECTURE.md](ARCHITECTURE.md) for module ownership, adapter contracts and
the prerequisites for a future real-network implementation.

## Project scope

This educational MVP extends synthetic investigation into six response alternatives,
bound human approval, observed verification, automatic failure rollback, and separately
approved undo. Eighteen MCP tools use one server implementation for in-process,
Streamable HTTP, and stdio clients. Controls change isolated session memory only.

The model proposes an enumerated alternative after checked MCP evidence. Deterministic
code supplies targets and steps, enforces policy and authority, and verifies observed
effects. The model cannot grant approval or inject faults. Pattern matching in the
investigation tools is an indicator for review, not proof of malicious intent.

Cooling safety means monitoring availability and fresh evidence at the declared
historical replay time. Physical temperatures, cooling dynamics, real infrastructure,
durable approval storage, process-crash recovery, and multiple operators are outside
this MVP. Restarting the server begins a new synthetic session.

## Browser dashboard

`py project.py serve` opens `http://127.0.0.1:8000`; MCP is on the same listener at
`/mcp`. No frontend build or additional service is needed. The layout retains controls
on the left, HST console on the right, expandable progress/results/evidence, and token
visibility. Columns stack on narrow screens.

The light theme uses consistent spacing, buttons, and status colors. **Next operator
step** highlights current cooling/threat conditions and links to the relevant section.
Its links only navigate the page. Blue marks planning and response review, green marks
verified containment or available cooling, amber marks undo review and restored state
after failure, and red marks interrupted cooling or unverified recovery. Unknown or
disconnected evidence stays explicitly unknown. Preparation, execution, restoration,
and their verified outcomes have distinct labels.

The menu includes 15 scripted cases and 11 live planning scenarios. Every entry
describes its purpose. Live LLM is the primary panel and defaults to `mvp-egress`.
Scripted demos are a collapsed expandable menu. They use the actual MCP tools and
synthetic evidence with a fixed offline controller; they do not create operator
approval or make API requests.
Run All stops at the first failed case. Expected `not_found`, `no_safe_action`, and
insufficient evidence remain honest successful demonstrations.
The scripted catalog scrolls within its panel so the live controls remain easy to reach.

Live mode requires cost confirmation for one proposal request after nine evidence
calls. Output is capped at the smaller of the private limit and 800 tokens. The six-row
comparison shows eligibility, effectiveness, mission safety, rejection reasons, scope,
steps, and predicted effects. Accepted proposals and unverified model wording remain
separate. Failed or rejected replies retain the comparison and cannot enable execution.
The checked recommendation is highlighted; the comparison remains a prediction and
cannot establish execution success. Approval scope names exact flow, account/session,
endpoint, and provider targets in readable lines; full structured evidence stays expandable.
The approval panel links directly to the checked comparison. Yes/No cells use green/red
labels; unavailable boolean evidence remains Unknown. The stage strip distinguishes
evidence, proposal, decision, and observed outcome, including a fresh undo decision.

The response panel displays observed flows, endpoint isolation, accounts and sessions,
monitoring provider, health, telemetry freshness, exact approval scope, checkpoints,
and restoration. Predictions appear in the planning result; checkpoint samples are
observations. Intermediate backup success is never labeled final containment.
The observed scenario label identifies the state being displayed even when a different
scenario is selected for the next run. Flow state lists exact IDs, and missing or
malformed identity, endpoint, or provider values cannot appear healthy.

The server enforces one active job and one simulation across tabs. A modified scenario
stays active until Undo or Reset restores it; the selector reflects that scenario.
Run All and scenario switching require Reset when controls are modified. A new run
revokes unused authority. Browser requests have ten-second deadlines and are never
automatically retried. Fresh status reads after mutations prevent old polls unlocking
duplicate clicks. Reconnection clears connection errors without hiding other failures.

Reset cancels the active task, waits for client/process and recovery cleanup, invalidates
authority, restores all domains of the selected scenario from validated source, and clears displayed
results, counters, and logs. It preserves saved traces, source fixtures, server settings,
and already-spent tokens. Reset also rereads the private LLM settings without loading
credential contents or contacting the provider. Closing a tab leaves the server running;
Ctrl+C stops it.

HST formatting is display-only. Typed records and traces retain their original UTC
timestamps. Console entries summarize eligibility, mutation scope, passing checkpoint
observations, and restoration order; complete evidence remains expandable. The console
retains 250 entries and reports how many older entries were omitted. Large evidence displays are explicitly
truncated at 20,000 characters; full evidence is in the trace. Untrusted text is rendered
as text. Operator routes require a per-server token, local Host/Origin, and bounded
strict JSON. This is one local operator's demo boundary, not production authentication.

## Scripted cases

`py project.py` runs all 15 cases; `py project.py cases` lists prompts and tool chains.
The original seven remain available with their original teaching purposes and action
restrictions. Their planning chains now compare all six candidates; unsupported
capabilities are explicit rather than silently enabled.

| CLI case | Teaching purpose / expected result |
| --- | --- |
| `dependent` | Retrieve `evt-002`, assess command indicators, recommend human review. |
| `alternate` | List events and inspect `evt-003` using another tool combination. |
| `unknown` | Unknown event ID: report `not_found` without invented evidence. |
| `activity` | Bounded seven-day user/IP correlation; old fixtures can yield zero matches. |
| `mission-aware` | Original external-flow containment preserves cooling; approval required. |
| `mission-conflict` | Original lateral threat: isolation interrupts cooling, so `no_safe_action`. |
| `mission-unknown` | Original missing mission evidence: insufficient evidence, live API skipped. |
| `mvp-monitor` | No declared active threat requirements: observe without changing controls. |
| `mvp-egress` | Block only the declared external threat flow. |
| `mvp-flows` | Restrict the external and peer threat flows; keep cooling dependencies. |
| `mvp-identity` | Disable `synthetic-suspect` and invalidate only its associated sessions. |
| `mvp-isolate` | Isolate the workstation while independent monitoring stays available. |
| `mvp-backup` | Verify independent backup monitoring, then isolate and verify containment. |
| `mvp-conflict` | Isolation is required and backup is explicitly absent: no safe action. |
| `mvp-unknown` | Missing capability evidence cannot become healthy identities or a backup. |

Live IDs for the original planning cases are `cooling-egress`, `cooling-lateral`,
and `cooling-unknown`; the new cases use their `mvp-*` IDs. The original conflict was
not changed into a success case. The separate backup scenario supplies explicit
additional evidence. All demonstration events, accounts, sessions, endpoints, and
documentation-range IPs are synthetic.

## Mission scenarios and selection rules

`examples/mvp_scenarios.json` is the version-2 default, with the original three planning
cases and eight explicit MVP cases. `examples/response_scenarios.json` remains an
unchanged version-1 legacy source. `RESPONSE_SCENARIOS_FILE` selects another trusted
source at server startup; an MCP caller cannot supply file paths.

The fixed user-selected order is monitoring, external block, selected flows, account
disablement, workstation isolation, then backup transition plus isolation. Selection
uses the first permitted, effective, mission-safe candidate. A global allowlist and
per-scenario capability restrictions both apply. Eligibility is never approval.

Version 2 explicitly declares identity/session associations, bounded restriction flows,
primary/backup providers and dependencies, provider readiness/health/freshness, and
required identity disablement or isolation. Disablement invalidates only the named
account's modeled sessions. Isolation removes workstation connectivity. Backup
transition alone cannot meet a declared isolation requirement.

Missing capability evidence (`capabilities: null`) produces insufficient evidence.
An explicitly absent backup (`backup_provider_id: null`) is a known unavailable
capability. Unhealthy, unready, stale, or dependent backups cannot make the compound
candidate eligible. Legacy input retains its original monitoring/block/isolation
capabilities and policy restrictions; it cannot acquire identity or backup permission.

Evidence freshness is checked against the scenario's explicit replay reference, not
the wall clock. Provider observations shown in the UI remain synthetic historical
telemetry. Required monitoring must remain available at every planned step and
observed checkpoint. Replanning the active scenario uses observed synthetic state and
its revision, including action-bound health faults; it does not reuse a hidden baseline.

## Required planning workflow

The fixed chain is **context → policy → six individual impact checks → simulation →
one LLM proposal → local validation**. There are nine MCP evidence calls. Defaults
and examples set a 12-call evidence budget; the planning chain still makes nine calls.
A private budget below nine is rejected explicitly.
Approval/execution progress counts their actual additional calls separately and is
derived from the sequence rather than the previous external-block totals.

Every result must match the scenario, source hash, snapshot version, simulation
revision, replay time, and finding/mission/policy references. Strict output validation
reconstructs the context, recomputes all candidate effects, checks identity/session
scope and provider changes, validates intermediate mission checkpoints, and enforces
final containment requirements. Unknown or inconsistent evidence stops the workflow.
Known insufficient evidence skips the API.

The proposal schema admits only an enumerated eligible alternative (or `no_safe_action`
when none is eligible), with bound decision fields and `automatic_action_taken: false`.
Local validation enforces the first eligible policy choice. Targets and ordered steps
come from the server plan, never model arguments. An accepted explanation remains
unverified prose. A malformed, mismatched, incomplete, refused, or provider-error reply
cannot register an executable proposal. Safe diagnostics suppress raw provider errors,
rejected output, secret values, and unrecognized fields.

## Approval, execution, and recovery

Trusted dashboard orchestration registers an accepted validated proposal. The MCP
approval-request tool resolves that server-owned proposal and creates/returns its review;
requesting review grants no authority. The human decides on the guarded dashboard route.
Headless clients without an applicable approved record receive a denied result.

Approval binds run, scenario, source, policy, snapshot/state revisions, exact targets,
ordered steps, expected effects, monitoring, before-state, recovery scope, and selected
fault preset. Pending review has five minutes. Approval begins a fresh five-minute
execution/recovery window. Decision evidence is saved before dispatch; a trace-write
failure blocks execution. Reset, new runs, changed evidence, or incompatible state
invalidate unused authority. Each mutation independently rechecks authority and the
expected next step; repeated calls return recorded outcomes without repeating changes.

The deterministic controller performs three observations at approximately 0, 2, and
4 seconds per checkpoint. Tests inject a clock. Repeated reads at the same time do not
create samples or advance simulation. Backup transition must preserve primary
connectivity and pass its mission checkpoint before endpoint isolation may begin.
Final containment requires observed security, healthy/fresh cooling monitoring, and
exact authorized scope throughout the observation window. Continue monitoring performs
three read-only observations without granting containment authority.

One unavailable verifier reply permits one read-only reconciliation of the same action.
The controller uses the actual validated observation count when a delayed reply includes
more than one spaced sample; previously verified checkpoint evidence cannot be rewritten.
The mutation is never replayed. Persistent uncertainty or malformed evidence triggers
bounded recovery and cannot become success. Automatic failure rollback restores only
changes owned by the sequence in reverse order and verifies restoration. Source,
expiry, revision, and the exact recorded state must still match. Unsafe or failed
restoration reports recovery review; it does not recursively invent another plan.

Verified containment cannot use its original failure authority for manual undo.
Read-only verification of an already verified response remains available after its
execution window expires, while source, current state, and health checks still apply.
This does not extend execution or failure-recovery authority.
**Request Undo Review** builds a restoration proposal from recorded before/after state.
The UI shows exact restoration and warns that previous threat access may reopen.
**Approve Undo** supplies fresh authority while source and current state still match.
For backup/isolation, restoration reconnects and verifies primary dependencies before
switching monitoring back. Undo reports restoration separately from containment;
failed undo stops with recovery failure. Rejected undo can be requested again through
a new review. Reset is a separate baseline operation, not manual undo approval.

Repeated runs and resets do not permanently consume review capacity. When the
100-record limit is reached, obsolete terminal authority and related undo records
are retired together, with an audit entry. Pending/approved records and evidence
needed for current recovery or undo are retained. Retired identifiers are unknown
and cannot execute; saved traces remain available.

### Fixed demonstration conditions

Select conditions before confirming a live run; they bind to its proposal.

| Preset | Observed behavior |
| --- | --- |
| Normal operation | Declared healthy monitoring and approved response pass. |
| Delayed mission-health failure | Active monitoring becomes unhealthy at the second sample; rollback restores the owned changes. |
| Backup failure | Backup monitoring fails at its second sample; isolation never starts. Available only for `mvp-backup`. |
| Rollback failure | Delayed health failure is followed by a fixed restoration failure; report recovery failure and use Reset for the demo baseline. |

Faults are fixed synthetic observations keyed to elapsed time; status reads cannot
manufacture them. Neither model output nor arbitrary MCP parameters can inject faults.
Response-failure presets appear only for applicable containment scenarios. Monitoring,
refusal, and missing-evidence cases offer normal operation and reject response faults.

## MCP tools

All inputs are strict and bounded; extra fields are rejected. Investigation results
include explicit status, evidence, limitations, and bounded/truncation metadata.
Planning records also carry coherent source/state/snapshot bindings. Control results
identify authorization, actual execution, observed state, and limitations.

| Tool | Inputs / contract |
| --- | --- |
| `list_security_events` | `limit=50`, 1–100; newest valid synthetic JSONL records. |
| `get_event` | Bounded `event_id`; return evidence or honest `not_found`/unavailable. |
| `get_recent_user_activity` | Bounded synthetic username, lookback, and limit. |
| `get_source_ip_activity` | Validated source IP, lookback, and limit. |
| `assess_command_behavior` | Bounded event ID; deterministic indicators only. |
| `recommend_bounded_response` | Bounded event ID; existing advisory allowlist, no controls. |
| `get_response_context` | `scenario_id`; declared findings/dependencies/identity/provider evidence, current synthetic state and read-only observation. |
| `get_response_policy` | `scenario_id`; permitted alternatives, approval requirements, mission/freshness constraints. |
| `analyze_mission_impact` | `scenario_id`, enumerated `action`; scope, ordered steps, effects, eligibility and rejection reasons. |
| `simulate_response` | `scenario_id`; all six candidates and deterministic selection or honest limitation. |
| `request_operator_approval` | `proposal_id`; create/return review or recorded decision, never approve. |
| `block_network_flow` | `approval_id`; execute the bound external block or selected-flow restriction. |
| `disable_account` | `approval_id`; disable bound account and invalidate bound sessions. |
| `isolate_endpoint` | `approval_id`; execute the approved next isolation step only. |
| `transition_to_backup` | `approval_id`; execute the approved provider transition before isolation. |
| `verify_system_state` | `action_id`; applicable intermediate/final observed checkpoint. |
| `rollback_action` | `action_id`, optional fresh `approval_id`; automatic failure recovery or separately approved undo. |
| `get_response_audit` | `approval_id`, `after_sequence=0`, `limit=50` (1–100); sanitized lifecycle records with pagination/history truncation. |

Proposal, approval, and action IDs are exactly 32 lowercase hexadecimal characters;
run IDs are eight. Audit sequences are integers from 0 through `2**53 - 1`.
Scenario identifiers are 1–128 letters/digits/dots/underscores/hyphens and begin with
a letter/digit. Model orchestration has ten read-only investigation/planning tools;
approval, audit, and controls are excluded from its allowlist. Fixed response handlers
invoke controls after the human decision. An annotation is not authority enforcement.

## Source validation and custom inputs

Sources reject unknown fields, duplicate IDs, invalid references, ambiguous/non-finite
JSON, invalid booleans, real destination addresses, missing required fields, and
unsupported versions. Scenario files are capped at 1 MiB, 100 scenarios, and 100
records per flow/account/session/provider collection. Dependencies must resolve;
active sessions cannot belong to disabled accounts. Version-2 capability fields must
be present explicitly, even when their value is null/empty. Use the checked example
as the schema reference; changes to a source require Reset and fresh planning.

The default event file is `tests/fixtures/security_events.jsonl`; the default scenario
file is `examples/mvp_scenarios.json`. Set `SECURITY_EVENTS_FILE` and/or
`RESPONSE_SCENARIOS_FILE` in the server process environment before startup to use
another operator-selected synthetic source. Use explicit file paths; MCP arguments
cannot select source files. Identifiers are validated for format and references;
operators must supply synthetic names and data.

Event reads are capped at 8 MiB; individual records at 64K characters and nesting at
32 levels. A trailing incomplete JSONL record is tolerated and reported. Diagnostics
retain at most 50 samples plus complete counts and an omission summary. The parser
continues validating later records after the diagnostic cap. Source files are read-only.

## LLM configuration

`py project.py live` discovers `~/.bounded-response-conf/overrides.toml`.
The dashboard reads that same file, including its relative `api_key_file` setting.
An evidence budget below nine blocks Live API mode even when both files are found;
the dashboard shows the loaded model and exact insufficient budget. After editing
settings, click **Reset System** to reload them, or restart the server. Reset also
restores the simulation baseline. Use terminal `live --config` for another existing
private file. For first-time setup:

1. Create `.bounded-response-conf` in your home folder, outside the repository.
2. Copy `config/overrides.example.toml` as `overrides.toml`; preserve existing settings.
3. Set your existing model and gateway `base_url`. The gateway must support Responses
   and JSON-schema planning outputs; custom investigation also uses function tools.
4. Save the key privately in `llm_gateway_key.txt` beside the TOML file.
5. Use `max_tool_calls = 12` (at least 9) and `max_output_tokens = 800` for planning.

Run `py project.py check` (or `check --config "C:\path\to\overrides.toml"`) to inspect
readiness without reading credential contents, constructing a provider, or making an
API request. The CLI and dashboard use the same settings module. Expand **Live
configuration** to see the loaded model, evidence budget, output cap, and source types.
Ready settings do not establish gateway authentication or network availability.
Live confirmation binds a revision of the loaded settings and credential metadata.
The route and runner check it before loading a key; changed settings require reviewing
the refreshed values and confirming again. This revision is separate from response approval.

Relative key paths resolve beside the TOML file. URLs must be absolute HTTP/HTTPS
without embedded credentials, query parameters, or fragments. TOML values override
the corresponding environment settings, which override built-in defaults. These
include `OPENAI_MODEL`, `OPENAI_BASE_URL`, `OPENAI_API_KEY_FILE`, `MCP_SERVER_URL`,
`TRACE_DIRECTORY`, `MAX_TOOL_CALLS`, `MAX_API_ROUNDS`, and `OPENAI_MAX_OUTPUT_TOKENS`.
An explicitly configured key file takes precedence over `OPENAI_API_KEY`; if the
file is missing, unreadable or empty, loading fails instead of falling back to the
environment key. `OPENAI_API_KEY` is used only when no key file is selected. The
program does not automatically load `.env`; export environment variables yourself.
The templates contain placeholders only, and the key belongs in a private runtime
file or environment variable, never the template.

Terminal live mode requires `YES` before loading credentials. Defaults are 12 MCP
calls, six API rounds for custom investigation, and 800 output tokens per response.
Planning uses at most one API request and caps output at 800 for every transport,
including the CLI. General investigation limits cap at 32 tools, 16 rounds, and
100,000 output tokens; output ceilings below 16 fail before credential loading.
Insufficient private limits are rejected, never increased.

MCP/model requests have 30-second deadlines. SDK retries are disabled and clients
close after success/failure/cancellation. Failed provider attempts count independently
of responses received. Missing or inconsistent token usage is unavailable, not zero.
GPT-4.1/GPT-4o families use temperature zero; other families retain their configured
provider defaults. Determinism comes from the checked rules, not identical model prose.
The proposal uses required fields and rejects extra properties under the
[official Structured Outputs contract](https://developers.openai.com/api/docs/guides/structured-outputs?api-mode=responses);
local validation remains necessary for gateway replies and decision correctness.

The latest development verification used all **10 authorized real API attempts**;
see [foundation review verification](#foundation-review-verification) for exact usage
and outcomes. Its allowance and all older task allowances provide no permission for
later development calls. Normal live runs use the operator's per-run cost confirmation.

## HTTP and stdio

```powershell
py project.py serve --no-browser
py project.py demo mvp-backup --http
py project.py serve --headless
py project.py serve --stdio
```

Use the same Python server implementation for each transport. Headless clients can
investigate and plan but cannot manufacture approval. In-process live CLI proposals
do not create dashboard operator records. For normal approved responses, use the
dashboard served by the same HTTP MCP process.

Each `serve` command above is a separate foreground server mode. Keep it running and
use another terminal for HTTP demo/live clients. The launcher fixes the normal HTTP
listener to `127.0.0.1:8000`. To choose another port, use the project's Python directly:

```powershell
.\.venv\Scripts\python.exe -m mcp_server.server --transport streamable-http --host 127.0.0.1 --port 8001 --path /mcp --no-browser
```

Open `http://127.0.0.1:8001` manually and point a CLI client at it with, for example,
`py project.py demo mvp-backup --http --mcp-url http://127.0.0.1:8001/mcp`.
On macOS/Linux, use `.venv/bin/python` for the direct server/rehearsal commands.
The server module defaults to stdio, so `--transport streamable-http` is required for
these HTTP examples. The named transports expose the same 18 tools.

The test-only `tests/fixtures/approval_http_server.py --port 8001` supplies a clearly
labeled mocked provider and never loads real keys. It rehearses the complete UI and
HTTP response lifecycle; `--fault scope` additionally tests an executor scope defect.
The product never silently falls back to this fixture when the provider fails.

## Live response workflow

Start the normal dashboard with configured gateway settings. Every live scenario
below makes at most one proposal request; approvals, observation, rollback, and undo
make none. Allow time for gateway latency. Use the mocked fixture for rehearsal.

1. **External blocking:** keep `mvp-egress` and Normal operation. Confirm Live API,
   review the nine evidence checks and six alternatives, then approve the exact
   external block. Check the three-sample timeline, unchanged cooling dependency,
   blocked-flow ID, and actual token usage.
2. **Undo:** Request Undo Review, inspect the exact restoration and reopened threat
   access, then separately Approve Undo. Verify restored state before using Reset.
3. **Backup then isolation:** select `mvp-backup`, normal conditions, and confirm a
   new live run. Review and approve its two-step sequence. Backup observations must
   pass while primary connectivity remains; final isolation has its own observations.
   To undo, review the restoration of primary connectivity before provider switchback.
   Reset before switching scenarios.
4. **Recovery:** run `mvp-egress` with Delayed mission-health failure. Approval starts
   the bound failure demonstration. Check that containment fails, automatic rollback
   restores only owned changes, and restoration is verified separately. Backup Failure
   demonstrates isolation being prevented; Rollback Failure requires explicit recovery
   review and Reset.

This flow can fit a 5–10 minute demonstration, depending on gateway latency and how
much evidence you expand. The full catalog also covers selected flows, identity,
endpoint isolation, monitoring, policy conflicts, and unavailable evidence.

The full menu and automated tests cover monitoring, selected-flow restriction,
standalone isolation, original conflict, missing evidence, and all fixed faults.
Avoid interpreting a predicted effect as an observed success or a rollback as containment.

## Baseline and offline CI

```powershell
py project.py test
node --test tests/dashboard_ui.test.cjs
py project.py
```

Python tests cover parsers, strict MCP schemas, all alternatives, versioned evidence,
authority rejection/replay/expiry, state scope, backup sequencing, delayed degradation,
lost replies, cancellation/Reset, rollback and undo failures, audit/trace redaction,
guarded dashboard routes, actual local HTTP workflows with mocked providers, and stdio
discovery/planning. Node tests exercise polling races, request deadlines, duplicate
decisions, undo/fault confirmation, six-candidate rendering, and cross-tab state.
Foundation regressions also cover interchangeable evidence sources, partial backend
writes, restoration failure, repeated resets, protected undo history, trace-save
failure, safe configuration errors and corrected final dashboard evidence.

CI uses the same credential-free checks and all 15 offline cases on Windows/Linux
with Python 3.12/3.14. Hosted results require a separate GitHub run. Tests and fixture
rehearsals cannot prove gateway behavior; current real verification is recorded below.
Node.js is needed for the controller check; it uses Node's built-in test runner and
requires no npm dependencies. The configured CI runner uses Node 24.

## Traces and module layout

Sanitized files under ignored `runtime/traces` identify prompt, model/host, tools,
arguments, evidence, source/state bindings, grounded answer, usage, and validation.
Response traces separately preserve planning status and record approval, decisions,
execution, observations, reconciliation, restoration, and final response status.
Session audit is bounded to 1,000 lifecycle records; proposal/authority records are
bounded to 100 without evicting active recovery evidence. Audit pages report truncation.
Files are evidence, never executable authorization. Raw/rejected model output and
secret-bearing fields are not retained.

If a final planning trace cannot be saved, the checked result and reported usage
remain available in the current session, with an explicit warning and no saved path.
This does not bypass the separate requirement to save the operator decision before
execution. Failure to save that decision prevents dispatch. Export/copy needed
session evidence before Reset or closing the process when a trace-save warning appears.

| Module | Responsibility |
| --- | --- |
| `events.py`, `detector.py`, `json_input.py` | Event parsing, deterministic advisory rules, strict bounded JSON. |
| `simulation.py` | Typed identity/endpoint/provider state, pure effects and observation. |
| `scenario_source.py` | Strict immutable evidence schema, bounded file/memory sources and revision hashing. |
| `planning.py` | Six predictions, policy eligibility and least-disruptive selection. |
| `workflow.py`, `model_output.py` | Independent evidence and bounded proposal validation. |
| `response.py` | Server-owned proposals/approval, serialized controls, staged observations, rollback, undo and audit. |
| `control_backend.py` | Injected control contract and synthetic effects, separate from planning predictions. |
| `mcp_transport.py` | Shared MCP result decoding without importing provider orchestration. |
| `response_agent.py` | Fixed bounded MCP execution/reconciliation/recovery dispatch. |
| `configuration.py` | Shared CLI/dashboard settings, safe readiness and cost-confirmation revisions; no credential loading. |
| `agent.py`, `trace.py` | Optional LLM orchestration, scripted cases, safe trace output. |
| `dashboard.py`, `dashboard.html`, `catalog.py` | Local operator jobs, guarded decisions, state/evidence display and case catalog. |
| `mcp_server/server.py`, `project.py` | One MCP surface/transports and standard-library launcher. |

## Current MVP verification

The foundation review below is the latest verified baseline. Later subsections retain
their original dates, test counts, API usage and narrower scopes as historical records.

### Foundation review verification

The foundation review on **2026-10-10 (HST)** treats all existing working-tree changes
as the baseline and leaves all work uncommitted. It passed **781 Python tests** and
**29 Node controller tests**, plus all **15 scripted cases** in-process and through
the browser's actual local HTTP MCP path. The full suite exercises local HTTP and
stdio, all six alternatives, strict input handling, authority/preconditions, partial
effects, checkpoint failures, recovery/undo, cancellation and Reset. `pip check`
reported no broken requirements. No dependencies or private settings were changed.
After the final CLI trace-warning adjustment, all **165 focused agent/foundation
tests** passed. `git diff --check` found no whitespace errors (Git reported the
checkout's LF-to-CRLF conversion warnings).

The review extracted bounded evidence sources and an injectable synthetic control
backend, removed the prediction/source import cycle, and separated MCP result
decoding from optional model orchestration. Execution effects no longer reuse the
prediction mutation function. Focused regressions check partial backend effects and
failed restoration without claiming success. Long-running rehearsals can retire
obsolete authority safely while preserving current undo/recovery evidence.

Trace-save failures now preserve checked planning results and usage with a warning;
the mandatory decision-audit gate still prevents unsaved execution. CLI credential
and configuration decoding failures produce safe errors. The dashboard replaces
corrected final evidence even when the number of tool/result rows stays unchanged.
The light layout, six alternatives, 18 MCP tools and runtime approval rules remain.

Browser rehearsal uses the explicitly labeled `synthetic-mocked-model` fixture.
Backup/isolation passed both three-sample checkpoints, and separately approved undo
restored primary connectivity before switching monitoring back. The UI showed
restoration and reopened threat access separately from containment. Browser fixture
request/token counts are synthetic and are excluded from paid usage.
An external-block run with delayed mission failure reported failed containment,
followed by separately verified rollback and restored threat access. The browser
reported no warnings/errors. An ignored screenshot of that outcome is saved at
`runtime/foundation-recovery.jpg`.

The user subsequently removed the monetary ceiling and retained a **hard limit of
10 real API attempts**, including failures. That allowance is now **exhausted**:
10 native `gpt-4.1-nano` requests returned accepted proposals on **2026-10-10 (HST)**.
The existing gateway, model, private settings and SDK client were retained. Each
attempt was recorded before dispatch in a task-specific ledger; automatic retries
were disabled and output was capped at 800 tokens. No eleventh request was made.

| Real verification | Observed synthetic outcome | Input / output / total tokens |
| --- | --- | --- |
| External destination | Containment verified; rejected undo preserved containment; a fresh approved undo restored prior state. | 2,527 / 174 / 2,701 |
| Backup then isolation | Backup checkpoint passed before isolation; containment and separately approved undo verified. | 2,584 / 135 / 2,719 |
| Selected flows | Exact flow scope verified; separately approved undo restored prior state. | 2,541 / 134 / 2,675 |
| Compromised identity | Account/session scope and mission safety verified; separately approved undo restored prior state. | 2,556 / 128 / 2,684 |
| Endpoint isolation | Isolation and mission safety verified; separately approved undo restored prior state. | 2,548 / 133 / 2,681 |
| Continue monitoring | Three spaced observations passed; no controls changed or containment approval created. | 2,510 / 116 / 2,626 |
| Mission conflict | No safe action; no executable approval created. | 2,575 / 150 / 2,725 |
| Delayed mission failure | Containment failed; one bounded rollback restored the owned change and verified restoration. | 2,527 / 129 / 2,656 |
| Backup failure | Backup checkpoint failed, isolation never started, and rollback verified restoration. | 2,584 / 135 / 2,719 |
| Rollback failure | Containment and recovery remained failed; explicit Reset subsequently restored the baseline. | 2,527 / 129 / 2,656 |

Reported usage totaled **25,479 input + 1,363 output = 26,842 tokens**. Actual gateway
charges were not estimated. A separate missing-evidence check skipped the model and
used **zero API attempts**. Approval, rejection, execution, rollback, undo and Reset
made no additional model requests. Test operator decisions used the guarded local
dashboard routes with native configuration confirmation; response effects remained
synthetic. Every case reset successfully, and all source fixtures remained unchanged.

Offline validation of the saved results passed: all ten nine-call evidence workflows,
proposal/source/state binding, exact executed scope, spaced checkpoints, distinct undo
authority, backup restoration order, failure outcomes and 14 response traces. Records
remain ignored under `runtime`: `foundation-live-allowance.json`,
`foundation-evidence-validation.json`, `foundation-real-*.json` and sanitized traces.
The temporary verification server was stopped. These calls validate the configured
gateway for this run; they do not establish future availability or real-network safety.
Further real API calls require fresh authorization; earlier task allowances cannot
be borrowed.

Docker, SSH, hosted CI and real network controls were not exercised. All response
verification changed synthetic state only. See [ARCHITECTURE.md](ARCHITECTURE.md) for
the tested extension seams and the additional authority, persistence, telemetry and
recovery work required before any separately authorized real-network integration.

### Project polish verification

The project polish on **2026-10-10 (HST)** passed **759 Python tests**, **28 Node
controller tests**, all 15 in-process demos and all 15 demos over actual local HTTP
MCP. The full suite exercised the actual stdio transport and mocked HTTP
approval/execution/undo workflows. A final 105-test configuration/dashboard/launcher
check passed after the last presentation adjustment.
The final 89-test dashboard/response check also passed after correcting Reset's
unavailable-evidence wording; a valid scenario with missing evidence is no longer
described as having a missing source.

The refactor moves CLI/dashboard defaults, strict TOML parsing, relative key-path
resolution and safe readiness metadata into `configuration.py`, and centralizes case
descriptions in `catalog.py`. `py project.py check` checks readiness without opening
credential contents or constructing a provider. Private settings were preserved; the
verified evidence budget was 10. Cost confirmation now binds the settings revision
and checks it both on admission and immediately before credential loading. Stale or
missing confirmation revisions cannot dispatch a production live request.

The dashboard defaults to external blocking, keeps scripted demos collapsed, shows
four live stages and the observed scenario, links approval to the checked comparison,
and lists exact flow state. Outcome wording is shared across the overview and response
panel. Missing evidence and malformed boolean state remain explicit; missing evidence
skips the proposal. MCP contracts, execution authority and recovery enforcement remain
in their existing independent modules.

Browser rehearsal covered the full scripted batch, cancellation, Reset during backup
execution, no-safe-action, unavailable evidence and unverified recovery. Wide and
390-pixel narrow views were inspected, with no horizontal overflow in the narrow
view or browser warnings/errors. Live workflows used the production settings and
confirmation checks; isolated test operator decisions went through guarded routes.

The fresh **three-attempt allowance is exhausted**. All three native
`gpt-4.1-nano` proposals were accepted after nine checked evidence calls each:

| Live verification | Observed response | Input / output / total tokens |
| --- | --- | --- |
| External destination, normal | Exact external block verified; fresh undo approved and restoration verified. | 2,527 / 128 / 2,655 |
| Backup then isolation, normal | Backup verified with primary connectivity available; isolation separately verified; fresh undo restored connectivity before provider switchback. | 2,584 / 121 / 2,705 |
| External destination, delayed mission failure | Containment failed; automatic rollback restored owned changes and verified restoration. | 2,527 / 128 / 2,655 |

Reported usage totaled **8,015 tokens**. Each run made one API request with an
800-output-token ceiling and retries disabled. Approval, execution, rollback and undo
made no additional model requests. Offline evidence validation passed for source/state
binding, exact scope, spaced observations, backup checkpoints, distinct undo approvals,
restoration order and unchanged source fixtures. Successful restoration after failed
containment remains a failed response with a separate verified recovery outcome.

Sanitized snapshots, traces, `polish-live-allowance.json`,
`polish-evidence-validation.json`, and `polish-dashboard-wide.png` /
`polish-dashboard-narrow.png` remain under ignored `runtime`. Temporary verification
servers were stopped. Dependencies and the existing branch were preserved; no commit,
push or deployment was performed. This verification creates no standing API allowance.

### Earlier MVP review

The follow-up review on **2026-10-10 (HST)** passed **737 Python tests**, **17 Node
controller tests**, all 15 in-process demonstrations, all 15 demonstrations over actual
local HTTP MCP, and the actual stdio regressions. The full Python suite includes seven
temporary HTTP approval/execution/undo workflows with mocked providers. Compilation,
`pip check`, documentation links, and `git diff --check` also passed.

The review made focused fixes without adding dependencies or a workflow framework:

- Every one of the 18 MCP tools now rejects undocumented input fields, with catalog
  schemas checked against dispatch guards over HTTP and stdio.
- Response validation preserves completed checkpoint history, rejects numeric values
  masquerading as booleans, and handles legitimate delayed reconciliation samples.
- Reading completed verification after expiry does not corrupt the verified record or
  prevent a fresh undo review. Unfinished or expired recovery authority remains blocked.
- Malformed provider state produces unavailable evidence. Monitoring requires spaced,
  increasing observation times and records transport failures honestly.
- Pending undo traces describe review preparation separately from execution. Console
  summaries and timelines show scope, passing observations, and reverse restoration
  order. Final returned evidence repairs displayed tool counts if progress delivery fails.

Browser checks covered normal backup/isolation and approved undo, backup failure with
automatic rollback, real endpoint containment/undo, modified-state replanning, and
recovery failure followed by Reset. Layouts at 1440×1000 and 390×844 had no horizontal
overflow or browser console warnings/errors. Existing source fixtures retained their
contents and the version-2 scenario hash remained unchanged. Owned temporary servers
were stopped and the temporary viewport override was reset.

The user authorized **five additional real API attempts** after local checks, separate
from the exhausted implementation allowance below. All five used the existing native
SDK, gateway, and **`gpt-4.1-nano`**, passed nine evidence checks and local proposal
validation, and retained zero SDK retries and the 800-output-token ceiling. An isolated
review server simulated operator decisions through the guarded dashboard route; all
execution, failure injection, and restoration affected synthetic memory only.

| Additional real verification case | Observed synthetic result after validated proposal | Input tokens | Output tokens | Total |
| --- | --- | --- | --- | --- |
| `mvp-egress`, normal | External block verified with three observations; cooling preserved. | 2,527 | 129 | 2,656 |
| `mvp-egress`, replan at modified revision 1 | Continue monitoring with three read-only observations; no new control change. Fresh approved undo then restored the original external flow and reported reopened threat access. | 2,479 | 122 | 2,601 |
| `mvp-isolate`, normal | Endpoint isolated and verified with three observations; independent cooling preserved. Separate approved undo restored connectivity and previous threat access. | 2,548 | 133 | 2,681 |
| `mvp-backup`, backup-failure preset | Backup checkpoint failed; isolation never ran. Automatic rollback restored primary monitoring and verified restoration; containment remained failed. | 2,584 | 142 | 2,726 |
| `mvp-egress`, rollback-failure preset | Mission check failed; rollback reported failure and retained modified state for recovery review. Reset restored all baseline domains. | 2,527 | 128 | 2,655 |
| **Total: five additional requests** | **All proposals accepted; injected failures reported honestly; review allowance exhausted.** | **12,665** | **654** | **13,319** |

Execution, observations, approval requests, failure rollback, and undo made no additional
LLM requests. Saved planning/response evidence was checked again offline. Sanitized
captures, the separate allowance ledger, and screenshots remain under ignored `runtime`,
including `review-real-backup-rollback-wide.png` and `review-real-recovery-failure-narrow.png`.

At that review, the private evidence budget was 8. The review disclosed and used a temporary
12-call override without changing private configuration, model, or credentials. Set
`max_tool_calls` to at least 9 (recommended 12) before normal dashboard live use. Both
five-attempt allowances are exhausted; any further real verification requires fresh
authorization. Dependencies and branch were preserved, with no commit, push, deployment,
hosted CI run, Docker verification, or live SSH exercise.

### Configuration loading follow-up

On **2026-10-10 (HST)**, configuration diagnosis confirmed that the home-folder
overrides and relative credential file were being found. An insufficient private
evidence budget blocked live planning while the dashboard showed a generic warning.
The dashboard now keeps the loaded model visible, reports the exact insufficient
budget, returns that safe reason from the live route, and rereads settings on Reset.
No private settings are rewritten and credentials are not loaded by startup or Reset.

Three focused regression tests reproduced the issues before the fix. Verification
passed **159 relevant Python tests** and **17 dashboard controller tests**. The private
budget changed from 8 to 10 during diagnosis and the final read-only configuration
check passed; at least 9 is required and 12 remains the recommended example/default.
No real API call was made. Restart an already running server once to load the code
change; later settings edits can be picked up with Reset, which also restores the
simulation baseline.

### Dashboard UI verification

On **2026-10-10 (HST)**, the user requested a small light-theme refresh preserving
the existing layout and functionality. The update adds a next-step/current-state
summary, readable exact approval targets, clearer recommendation and outcome emphasis,
consistent spacing/status styles, and distinct undo preparation/restoration labels.
MCP handlers, request payloads, authority enforcement, dependencies, and private
configuration were unchanged by this UI task. Reload the page to receive the HTML update.

Verification passed the full **740 Python tests** and **23 Node controller tests**,
including HTTP/stdio regressions and focused checks for pending decisions, undo phases,
unknown/disconnected evidence, provider rejection, and honest checkpoint/outcome labels.
The final controller suite passed again after the presentation refinements. Actual
browser checks exercised the 15-case batch (107 MCP tools, zero API requests), pending
and expired approval, backup checkpoints, rejected and freshly approved undo,
no-safe-action, and injected recovery failure. Layouts were checked at 1440, 820, 390,
and 320 pixels without horizontal overflow; browser warnings/errors were absent.

The task separately authorized **up to five real API attempts** after local checks.
Three used the existing native **`gpt-4.1-nano`** client and private evidence budget of
10, with no automatic retries and an 800-output-token ceiling. The isolated localhost
server used simulated operator decisions through the guarded dashboard route; controls
remained synthetic. No real firewall, account, endpoint, or monitoring control was touched.

| Real UI check | Observed outcome after accepted proposal | Input | Output | Total |
|---|---|---:|---:|---:|
| `mvp-egress`, normal | Exact external block verified across three samples; rejected undo preserved containment; a fresh approved undo verified restoration. | 2,527 | 129 | 2,656 |
| `mvp-backup`, normal | Backup checkpoint passed before isolation; final containment verified; approved undo restored connectivity before switching back to primary. | 2,584 | 135 | 2,719 |
| `mvp-identity`, delayed mission failure | Only the named account/session were disabled; mission failure stopped verification; automatic rollback restored and verified prior state. | 2,556 | 126 | 2,682 |
| **Total: three requests** | **All proposals accepted; injected failure reported honestly.** | **7,667** | **390** | **8,057** |

Offline assertions revalidated all three planning traces and five response traces,
source/state bindings, exact scope, spaced observations, fresh undo authority, reverse
restoration order, and zero additional response API requests. Sanitized captures,
the separate `ui-live-allowance.json` ledger, and `ui-dashboard-wide.png` /
`ui-dashboard-narrow.png` remain under ignored `runtime`. Both temporary servers were
reset and stopped; fixtures, dependencies, and branch were preserved. Two attempts
were unused in this task and are not standing permission for future development calls.
No commit, push, deployment, hosted CI, Docker, or SSH verification was performed.

### MVP implementation verification (historical)

Verification on **2026-10-10 (HST)** passed **701 Python tests**, **15 Node controller
tests**, all 15 in-process scripted demos, and all 15 demos over actual local HTTP MCP.
The Python suite exercised the production stdio entry point and seven actual temporary
HTTP approval/execution workflows with mocked providers, including selected flows,
identity, isolation, backup checkpoints, failure rollback, and fresh manual undo.
`pip check`, compilation, documentation-link validation, and `git diff --check` passed.

Browser inspection at 1440×1000 and 390×844 covered the complete mocked backup/undo
UI, observed timelines and scope, and mobile wrapping without horizontal overflow.
The actual gateway's monitoring result was also inspected in the browser. Existing
fixtures retained their contents; the new MVP fixture retained its hash throughout
verification. Temporary servers were stopped. Dependencies and the branch were
preserved; no commit, push, or deployment was performed. Hosted CI, Docker, and live
SSH were not exercised.

The fresh five-attempt allowance was fully used with the existing **`gpt-4.1-nano`**
gateway. Every request completed nine checked evidence calls, one real proposal
request, and accepted local validation. SDK retries remained disabled; output was
capped at 800 tokens. No containment decision was submitted during real verification.
The first three cases created pending review; monitoring made three read-only
observations and no control change.

| Real verification case | Checked result | Input tokens | Output tokens | Total |
| --- | --- | --- | --- | --- |
| `mvp-identity` | Disable the suspect account and associated sessions; pending human review. | 2,556 | 128 | 2,684 |
| `mvp-backup` | Backup checkpoint then isolation; pending human review. | 2,584 | 142 | 2,726 |
| `mvp-flows` | Exact selected-flow restriction; pending human review. | 2,541 | 135 | 2,676 |
| `mvp-conflict` | `no_safe_action`; no approval or control change. | 2,575 | 136 | 2,711 |
| `mvp-monitor` | Continue monitoring; three observations, no approval or mutation. | 2,510 | 114 | 2,624 |
| **Total: five requests** | **All accepted; allowance exhausted.** | **12,766** | **655** | **13,421** |

The existing private configuration had `max_tool_calls = 8`. Verification explicitly
used a temporary 12-call evidence budget while preserving that private file, model,
and credentials. Set the private budget to at least 9 (recommended 12) before normal
dashboard live use. No later development API requests are authorized by this record.

Final trace review found that JSON object-key sorting could reorder flow effects.
Effects now use canonical flow sets, while scope and step order remain exact; focused
tests cover saved-JSON replay, proposal registration, and duplicate rejection. All
five saved real responses were revalidated offline against the final implementation,
without additional gateway calls. Sanitized evidence and UI captures remain under
ignored `runtime`, including `mvp-dashboard-wide.jpg`, `mvp-dashboard-narrow.jpg`,
and `mvp-real-monitor-dashboard.jpg`; none is an authorization record.

## Historical review and verification

The records below describe earlier revisions, smaller tool catalogs, older workflow
counts, and task-specific API allowances. They are preserved as historical evidence;
the current scope and behavior are described above. Earlier allowances do not carry
forward to later tasks.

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

- **Live disabled:** check the private model/key file and `max_tool_calls >= 9`
  (recommended 12). Startup and status polling do not read key contents or call the API.
- **Scenario switch refused:** use Request Undo and a fresh approval, or Reset, before
  changing modified controls. Merely selecting a scenario never restores state.
- **No approval:** scripted/offline results, missing evidence, rejected/provider-error
  replies, monitoring, and no-safe-action results cannot authorize containment.
- **Recovery review:** inspect checkpoint/audit evidence. Source/state changes or
  expired authority block unsafe rollback. Reset is the demo's separate baseline action.
- **Disconnected:** ensure the terminal server is running, then reload. Do not repeat
  a timed-out mutation until current state has been reviewed.
- **Port occupied:** stop your own prior server with Ctrl+C or choose another port via
  the explicit Streamable HTTP module command in [HTTP and stdio](#http-and-stdio).
  Use the project environment and update the client's `--mcp-url` to match.
- **Trace-save warning:** returned evidence is still visible for the session. Check
  that `trace_directory` is writable before another run. Saving the operator decision
  before execution remains required.

## Deferred work

Real enterprise/OT controls, physical cooling dynamics, durable authority/state,
multi-operator authentication, and production recovery are not implemented. This
checkout has no Docker Compose, Dockerfile, SSH target or ForceCommand wrapper.
Those earlier designs remain historical context; their constraints in AGENTS.md apply
if a future separately authorized change reintroduces them.
