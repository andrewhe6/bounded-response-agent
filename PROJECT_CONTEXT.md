# Project Context: Bounded Response Agent

## Status and authority

The governing assignment is the user's “(3) Bounded Response Agent”: extend investigation
into approved response in a synthetic enterprise/OT environment while preserving
mission and safety constraints. Read this with [AGENTS.md](AGENTS.md).

The latest verified baseline is the foundation review: **781 Python tests**, **29
controller tests**, 15 scripted cases, and **10 accepted native proposals totaling
26,842 tokens**. Its real API allowance is exhausted. See
[foundation review verification](GUIDE.md#foundation-review-verification). The dated
milestones below preserve earlier authorization and verification history.

The user explicitly requested implementation of the complete simulated MVP plan,
superseding the earlier external-block-only milestone. Authorized development covers
all six alternatives, 18 MCP tools, staged observations, failure rollback, separately
approved manual undo, the dashboard, fixtures/tests, and current documentation.
Implementation authorization is not runtime operator approval.

For the earlier MVP implementation, the user granted **up to five real API attempts** for
verification, only after code review and robust offline checks. Failures count and
automatic retries remain disabled. Historical allowances are separate and cannot
be borrowed. Current verification usage/results are in [GUIDE.md](GUIDE.md#current-mvp-verification).
The implementation used all five attempts: five accepted `gpt-4.1-nano` proposals and
13,421 reported tokens, with no control execution during that verification. Its historical
baseline was 701 Python tests and 15 controller tests.

The user then requested a review, concrete fixes and small modularity improvements,
with **up to five additional real API attempts**, emphasizing consistent rollback and a
detailed, readable console. This separate review used five accepted proposals and
13,319 reported tokens. An isolated review server exercised external blocking,
modified-state monitoring, endpoint containment/undo, backup-failure rollback, and
recovery failure/Reset with simulated operator decisions on the guarded dashboard
route. All controls remained synthetic. Both allowances are exhausted.

The follow-up review baseline passed **737 Python tests**, **17 controller tests**, all
15 demos on both in-process and actual HTTP MCP, and actual stdio regressions. Saved
evidence was validated offline and temporary servers were stopped. At that review the private evidence
budget was 8; verification used a disclosed temporary 12-call override. Normal live
use requires at least 9 (recommended 12), without silently changing private limits.

The configuration-loading follow-up fixed misleading budget warnings and settings
reload on Reset. It passed 159 relevant Python tests and 17 controller tests without
real API calls. The final read-only check found a sufficient private budget of 10;
the private files were not rewritten. See GUIDE for restart/reload instructions.

The dashboard UI follow-up preserves the two-column layout and restrained light theme,
emphasizing current state, the next operator action, and distinct containment/recovery
outcomes. It changes presentation and focused controller coverage only; MCP handlers,
approval rules, dependencies, and private settings remain unchanged. That milestone's
baseline passed **740 Python tests** and **23 controller tests**. Browser verification
covered the full scripted catalog and wide/narrow approval, checkpoint, undo, and
recovery screens. The fresh five-attempt UI allowance used **three accepted proposals**
and **8,057 reported tokens**, exercising external containment/undo, backup/isolation/undo,
and identity failure rollback with simulated operator decisions and synthetic controls.
Two attempts remained unused for this task; they are not future API permission.
See [dashboard UI verification](GUIDE.md#dashboard-ui-verification) for evidence.

The earlier polish request authorized broader refactoring where it improves
maintainability, with functionality, modularity, flow and user experience prioritized.
The primary path is external blocking, then backup/isolation and recovery. Preserve
the light theme, expandable scripted menu, simulation warning and human approval.
That polish task's **three-attempt real API allowance is exhausted**: three accepted
proposals and **8,015 reported tokens**. Verification covered external containment/undo,
backup/isolation/undo and delayed-failure rollback, using synthetic operator decisions
and controls. That baseline passed **759 Python tests**, **28 controller tests**,
all 15 demos in-process and over actual HTTP, and actual stdio regressions. See
[project polish verification](GUIDE.md#project-polish-verification). Failures count,
retries remain disabled, and earlier unused allowances cannot be borrowed.
Configuration parsing/readiness is shared across CLI and dashboard. Cost confirmation
must match the loaded settings before credential loading; this grants no response authority.

The current foundation review authorizes improvements throughout the existing project,
including targeted module splits, explicit evidence/control interfaces with synthetic
implementations only, and local guarded operator-decision rehearsal. All present
working-tree changes are the baseline; leave everything uncommitted. Preserve the
light UI and 5–10 minute demo flow, prioritizing external blocking, backup/isolation,
recovery and undo while reviewing every alternative. Existing dependencies, gateway
and model settings remain unchanged.

The user removed the monetary ceiling and retained a **hard limit of 10 real API
attempts**, failures included and automatic retries disabled. This allowance is now
**exhausted**: ten accepted `gpt-4.1-nano` proposals and **26,842 reported tokens**.
Native gateway verification covered all six alternatives, no-safe-action refusal,
delayed mission failure, backup failure and rollback failure. All five containment
alternatives also passed separately approved undo; a missing-evidence case made zero
model requests. Guarded local dashboard routes handled simulated operator decisions.
Source fixtures were unchanged, every case reset successfully, and the temporary
server was stopped. No additional permission for future API calls is implied.
Offline checks passed **781 Python tests**, **29 controller tests**, and all 15 demos
in-process and over local HTTP MCP. Browser rehearsal used an explicitly mocked
provider; the subsequent native verification used real proposals and synthetic
controls. Saved live evidence also passed offline validation. See
[foundation review verification](GUIDE.md#foundation-review-verification) for actual
usage, coverage and limitations. Earlier permissions cannot be borrowed.

Keep existing dependencies and the current branch. Do not commit, push, deploy,
introduce Docker/SSH requirements, durable storage, or multiple-operator authentication.
Only isolated synthetic state may change. No tool connects to real network, identity,
endpoint, host, or OT controls. Saved traces are sanitized and ignored.

## Confirmed MVP decisions

- Live proposals are the normal demo path, after deterministic MCP evidence and local
  validation. Failed/rejected proposals preserve comparison and cannot enable execution.
- One local dashboard operator, one active simulation/job across tabs, session-only
  authority/state, saved sanitized evidence, and a functional workflow suitable for a
  5–10 minute demonstration.
- Five-minute pending review, then a fresh five-minute execution/recovery window.
- Three synthetic observations at approximately 0, 2, and 4 seconds per checkpoint;
  repeated reads do not advance state or create observations. Tests inject a clock.
- Mission safety is cooling-monitoring availability and telemetry freshness at the
  declared replay time. Physical cooling temperatures/dynamics are outside scope.
- Explicit identity/session associations; disablement invalidates only the named
  account's modeled sessions. Unrelated identities and dependencies remain intact.
- One approval covers backup transition, its mission checkpoint, then isolation and
  final containment verification. Backup transition alone is never containment.
- Fixed visible fault presets: delayed mission-health failure, backup failure, and
  rollback failure. Select them before a run; the proposal binds them.
- Automatic failure rollback restores owned changes in reverse order and verifies
  restoration. Changed source/state or expired authority stops unsafe recovery.
- Manual undo needs a fresh exact restoration proposal and human decision, shows
  reopened threat access, verifies restoration, and never recursively attempts recovery.
- Reset waits for active cleanup, invalidates authority, restores every synthetic state
  domain, and preserves traces. Explicit Reset is required before switching a modified
  scenario; scenario selection cannot silently replace state.

## Six alternatives and selection

| Order | Alternative | Synthetic behavior |
| --- | --- | --- |
| 1 | Continue monitoring | No mutation; observe declared mission/security conditions. |
| 2 | Block external destination | Block only the declared external threat flow. |
| 3 | Restrict selected flows | Block an explicitly bounded set while preserving dependencies. |
| 4 | Disable account | Disable the named identity and invalidate associated sessions. |
| 5 | Isolate workstation | Remove the named endpoint's modeled connectivity. |
| 6 | Transition to backup, then isolate | Establish and verify backup monitoring before isolation. |

Choose the first candidate that is permitted, effective, and mission-safe. Every
candidate publishes scope, ordered steps, predictions, eligibility, evidence limitations,
and rejection reasons. Unknown evidence cannot make a candidate eligible. Known
unavailable capabilities differ from missing evidence. Eligibility never grants approval.

The original seven scripted demonstrations retain their purposes. The original
cooling conflict remains a refusal. Separate explicit MVP cases supply identity,
independent monitoring, and backup evidence. Version-1 inputs retain original
capabilities/restrictions; version 2 adds strict bounded identity/provider evidence.

## Planning and proposal workflow

**Context → policy → six individual impacts → simulation → one LLM proposal → local
validation** requires nine evidence calls. Defaults/examples set a 12-call budget;
the fixed planning chain still makes nine calls. Insufficient
private limits fail clearly without being changed. Every stage binds scenario, source
hash, snapshot version, state revision, replay time, and evidence references.
Replanning uses observed synthetic state. Validation independently checks flow,
identity/session, provider, intermediate mission, and final containment effects.

The model proposes only an enumerated alternative. The server supplies exact targets
and ordered steps. Retain the 800-output-token dashboard ceiling, 30-second request
deadlines, zero automatic retries, visible attempt/token accounting, and separate
unverified explanation text. Missing evidence skips the model; bad replies cannot
create executable authority. The original investigation tools remain bounded/read-only.

## MCP catalog and runtime authority

| Tools | Contract |
| --- | --- |
| Six investigation tools | Existing bounded event/query/advisory contracts. |
| `get_response_context(scenario_id)` | Declared findings/dependencies/identity/provider evidence and current synthetic snapshot/observation. |
| `get_response_policy`, `analyze_mission_impact`, `simulate_response` | Six-candidate planning with consistent bindings. |
| `request_operator_approval(proposal_id)` | Resolve a server-registered validated proposal; create/return review or recorded decisions, never grant approval. |
| `block_network_flow(approval_id)` | Bound external block or selected-flow restriction. |
| `disable_account(approval_id)` | Bound synthetic identity/session disablement. |
| `isolate_endpoint(approval_id)` | Approved next isolation step. |
| `transition_to_backup(approval_id)` | Approved provider transition before isolation. |
| `verify_system_state(action_id)` | Applicable intermediate or final observed checkpoint. |
| `rollback_action(action_id, approval_id=None)` | Original failure authority or fresh matching manual undo approval. |
| `get_response_audit(approval_id, after_sequence=0, limit=50)` | Bounded sanitized lifecycle evidence and pagination/truncation metadata. |

There are 18 tools. One server implements in-process, HTTP, and stdio transports.
Typed strict inputs reject extra fields. Control inputs cannot supply targets, policy,
operator identities, approval assertions, arbitrary commands, or faults. Headless
clients receive an honest denial without an applicable dashboard approval.

Trusted orchestration registers proposals; MCP requests review; human decisions stay
on the guarded dashboard route. Approval binds run/scenario/source/policy/snapshot/
state, scope, steps, effects, monitoring, before-state, recovery and fault preset.
Persist the decision before execution. Each mutation revalidates policy, evidence,
authority, current state, and next step. Duplicate calls return recorded outcomes.
New runs revoke unused authority; Reset/evidence/state changes invalidate it.

Final success requires actual observed containment, healthy/fresh monitoring, and exact
authorized scope across the window. Intermediate backup success remains distinct.
One lost verification reply permits one read-only reconciliation of the same action,
with no mutation replay. Delayed replies use their actual validated observation count
and cannot rewrite already completed checkpoint evidence. Persistent uncertainty and
malformed evidence cannot be success. Read-only access to completed verification after
expiry does not renew authority; fresh approval is still required for manual undo.
Rollback/undo verify restoration and report failure/recovery review honestly. Undo
restores primary connectivity/dependencies before switching monitoring back.

## Repository architecture and dashboard

Parsing, pure predictions, workflow/model validation, authority, controls, observation,
orchestration, traces, and display remain separate testable modules using existing
dependencies. `simulation.py` adds state helpers; no generic workflow framework is
introduced. `examples/mvp_scenarios.json` is the strict version-2 default; the unchanged
version-1 source remains supported.
`configuration.py` shares strict settings parsing/readiness across CLI and dashboard,
without loading keys. `catalog.py` holds the presentation catalog. Cost confirmation
checks settings revisions; approval remains separately bound to the validated response.
`scenario_source.py` owns strict source validation and bounded file/memory adapters;
`control_backend.py` separates synthetic effects from predictions while `response.py`
retains authority, locking and observation. `mcp_transport.py` shares result decoding
without pulling model orchestration into the deterministic response dispatcher.
[ARCHITECTURE.md](ARCHITECTURE.md) documents their contracts and future integration gaps.

The dashboard retains HST logging, expandable evidence, token visibility, request
deadlines, and duplicate-click protection. It adds the complete catalog/fault menu,
six-row predictions/reasons, action-specific review and sequence, observed state,
checkpoint/restoration timeline, and Request Undo followed by Approve Undo.
Live LLM defaults to external blocking, with an expandable scripted menu, a four-stage
strip, explicit observed scenario, comparison review link and exact flow-state IDs.
Console summaries show eligibility, action scope, passing observations, restoration
order, and omitted-entry counts; full returned evidence stays expandable. Final tool
counts come from returned traces even if a progress observer misses events.
Normal execution requires an accepted live proposal; the labeled test fixture alone
uses a mocked provider for rehearsal. Provider failure never selects an executable mock.

README covers setup/running; GUIDE covers contracts, configuration, tests, the live response
walkthrough, limitations and verification; COMMANDS provides the command reference.
ARCHITECTURE explains module ownership, adapter contracts and extension prerequisites.
CI runs Python/Node tests and all offline cases without credentials. Local HTTP/stdio
tests use owned temporary processes and mocked providers. Hosted CI is verified only
after an actual GitHub run. Earlier Docker/SSH designs are historical context;
this checkout includes no container or SSH target setup.

## Historical verification and development

The following earlier records retain their original dates/counts and smaller scopes.
Statements about “current” behavior or API permission inside these records refer to
their earlier revision. The MVP scope and task-specific authorization above govern now.

### Earlier authority and stabilization records

- Source: the user's project description, "(3) Bounded Response Agent," and scope confirmation on 2026-10-05.
- This is a compact assignment reference for future prompts in this repository. Read it alongside [AGENTS.md](AGENTS.md).
- The user confirmed that this assignment replaces the older SSH/read-only project scope. Future response actions may change synthetic simulation state only, after required checks and human authorization.
- The user subsequently authorized the read-only planning milestone: three planning tools, focused maintenance fixes, synthetic tests, and offline demonstrations. Further approval/execution capabilities still require an explicit request. Neither documentation nor planning results grant operational approval.
- Requirements below describe the intended project, not completed features. Implementation choices remain open unless identified as existing repository constraints.
- Current milestone (2026-10-06): the user explicitly requested **Approve / Reject** for live Preserve Cooling proposals, superseding the earlier read-only scope for this narrow feature. They chose deterministic MCP handlers, synthetic external blocking only, immediate execution/verification after approval, authorized rollback on failure, baseline restoration on Reset, and five-minute approval validity. No broader containment tools or additional LLM agents were requested.
- Current-task verification uses mocked provider replies only. No fresh live API permission was granted for this milestone; ask before any real gateway verification. Historical unused allowances are not available to this task.
- Stabilization baseline (2026-10-06): the user requested fixes for three reproduced issues, regression coverage, a local versioned baseline on `andrew-dev`, and offline CI. The fixes cover bounded read-only reconciliation after a lost verification reply, capped event diagnostics with complete counts, and honest response-trace status separate from planning completion. This request does not expand containment scope or authorize new live API requests. The normal server remains stopped.
- Baseline verification passed **592 Python tests**, **10 Node controller tests**, seven offline in-process demos, and dependency consistency checks. The suite exercised actual stdio and two temporary Streamable HTTP operator workflows with mocked providers. Fixtures stayed unchanged; zero new real API calls were made. Windows/Python 3.14 was verified locally; hosted CI's Windows/Linux and Python 3.12/3.14 matrix remains unverified until GitHub runs it.
- For the earlier dashboard review, the user authorized up to five real API requests after review/offline checks. **Four were used**, with four accepted decision records and **4,867 reported tokens**. One remained unused within that review; this is not standing permission for later tasks. Failed requests count. Historical unused allowances must not be borrowed. The earlier assignment-alignment task separately consumed all five of its requests.
- The demonstration is for a classroom and should take about 5–10 minutes. Preserve the checked MCP decision when the API fails/rejects output, show API counts/tokens/proposal/validation prominently, and group both consoles by phase using `- [section] -` headers.

### Earlier dashboard verification

`py project.py serve` opens the local browser dashboard automatically at
`http://127.0.0.1:8000`; MCP stays at `/mcp`. Controls are on the left, console output
on the right, with wider-screen content up to 1,800 pixels. The user selected seven
demo buttons, Run All, and the automated suite. Run All stops at the first failed
demo; honest expected limitations remain completed cases. Logs appear in the terminal
and GUI. Status, tool progress, results, token counts, and expandable arguments/results
are shown. LLM wording is separately labeled unverified.
Accepted LLM proposals are shown separately after matching the deterministic decision.
Live results explicitly label accepted, rejected, unavailable, and skipped requests;
safe failure details expand without exposing raw provider errors. Checked MCP decisions
remain visible when model validation fails. Console impact calls identify the compared
action, and HST phase headers add spacing in the browser. Reset restores useful empty
state instructions. Ten-second browser request deadlines and fresh status reads after
button requests prevent stuck polling and stale-read duplicate clicks. Reconnection
clears connection errors without hiding unrelated run-start errors.
Every demo/live scenario has a descriptive name and expected-flow text from one
display catalog. Progress, each result, model wording, traces, and tool evidence are
expandable. Facts are labeled and explanations use paragraphs. GUI/terminal logs
use HST; displayed ISO evidence times are converted to Pacific/Honolulu. Source
timestamps and trace records stay unchanged.

Live mode selects one of the three planning scenarios, requires confirmation per
run, completes the five checks, then permits at most one API request capped at 800
output tokens (or the smaller private limit). Startup/status do not call the LLM.
One run is allowed across all tabs. Closing a tab leaves the server running; Ctrl+C
stops it. `--no-browser` suppresses opening, `--headless` serves only HTTP MCP, and
stdio remains headless. No new dependencies were added. Three response MCP tools now
operate only on isolated synthetic memory after action-bound operator approval:
`block_network_flow`, `verify_system_state`, and `rollback_action`. They are excluded
from the LLM's nine-tool allowlist; no MCP tool can grant approval.
The user also requested **Reset System**: cancel the active job, wait for client/test
process cleanup, restore synthetic network baseline, and clear displayed results, counters, and logs. It preserves the
server, configuration, saved traces, and fixtures. No new run or duplicate reset may
start during cleanup. Reset cannot refund tokens or replenish the development API budget.

The development API allowance applies only to Codex verification, not a permanent
GUI quota. Review and offline tests must precede real calls. README prioritizes setup
and running; GUIDE retains scenario details, the assignment-alignment table, and
historical verification records.

The approved-response milestone passed **572 Python synthetic/mock tests** and
**10 optional Node browser-controller tests**. In-process and actual local HTTP
checks covered exact-scope execution, observed verification, fault recovery,
operator guards, expiry, changed source/state, duplicate clicks, and baseline Reset.
All seven existing offline demos passed. Browser verification used a clearly labeled
mocked provider; Codex initiated zero real gateway verification calls. Docker/live SSH were not exercised.

The earlier dashboard review passed **482 Python synthetic/mock tests** and **8 optional
Node browser-controller tests** (no npm packages). Every demo button, Run All (23 MCP
calls), the final GUI suite, active-test reset, confirmation cancellation, missing-evidence
live mode (zero requests), expansion/HST, and wide/narrow layout were exercised. Mocked
API failure/mismatch/incomplete replies retained real MCP decisions without another
request. Both fixtures stayed unchanged. Four real requests validated both egress and
conflict before and after a prompt clarification; decision fields passed in every run.
The initial conflict wording confused effectiveness and approval. Instructions now
use candidate booleans/rejection reasons and distinguish approval from eligibility;
wording remains unverified and the GUI points to the grounded explanation.

The earlier assignment-alignment review passed **477 synthetic/mock tests**, all seven cases through
in-process and HTTP MCP, and actual stdio discovery/complete planning checks.
Live verification used five requests and **5,771 total tokens**. The first two egress
proposals agreed. A conflict proposal then disagreed on status/recommendation/approval
and was safely rejected while preserving `no_safe_action`. After tightening the
schema, the conflict and final GUI egress checks passed. The GUI missing-mission case
made zero requests. Both source fixtures stayed unchanged; Docker/SSH were not exercised.
That earlier five-request allowance is exhausted.

Planning input now omits the selected outcome. The schema binds source identity,
fixes the no-action flag, and restricts proposals to eligible actions (or only
`no_safe_action` when none qualify). Where several actions are eligible, the model
may choose among them; local validation still enforces the least disruptive choice
and approval flags. Accepted proposals and unverified prose are distinct records.

Investigation responses now share completion/refusal/shape validation with planning.
Requests are sequential, duplicate call IDs are rejected, and event evidence must
match the requested ID. Final summaries derive from MCP facts/advisory results rather
than model prose. Provider failures preserve partial evidence and known counters;
`requests_attempted` includes failures independently of responses received. GPT-4.1
and GPT-4o families use temperature zero; other models retain sampling defaults.
SDK retries remain disabled, requests have an outer 30-second deadline, and clients
close after success/failure/cancellation. Output ceilings below the API minimum of
16 tokens fail before credential loading. Low temperature is not a guarantee of
identical wording or model tool choices; deterministic rules/local checks provide
the decision guarantee within this simplified synthetic model.

Workflow output validation rejects unknown fields and contradictory predictions.
Strict JSON rejects overflow, non-finite values, and excessive nesting. Dashboard
token/body validation and final counters do not depend on progress callbacks.


### Earlier planning development records

These records describe earlier revisions; current behavior, scope, verification,
and the exhausted API allowance are summarized above.

One explicitly approved live `cooling-egress` check completed with the configured
`gpt-4.1-nano` gateway: two API rounds, four read-only calls, and 3,342 total tokens.
The model recommended external blocking with human approval using policy and three
individual impact results. A second explicitly approved run also used two API
responses and four calls (3,604 tokens), skipping `simulate_response` again.
Source files remained unchanged. Both one-run approvals have been consumed.

The user then requested a robust integrated flow. The default live command and
three planning demos now enforce all five MCP stages outside model tool selection.
All outputs must agree on source revision, snapshot, replay time, and references;
simulation candidates and selection must match validated impact/approval results.
Only after validation does live mode request one JSON model explanation, without
tools; decision fields must match the validated comparison. Displayed planning
conclusions come from MCP results; model prose is labeled unverified in the trace.
Unavailable/inconsistent results stop the workflow. Known insufficient evidence
skips the LLM. Custom investigation prompts retain bounded model tool selection,
with a full-chain completion check if planning tools were used. No new real API
verification is permitted without fresh user authorization.

Local verification of the integrated flow passed 318 synthetic/mock tests and all
seven demos through both in-process MCP and Streamable HTTP. Fourteen saved traces
exercised all nine tools and six complete planning workflows with zero API tokens.
Both source fixtures retained their hashes, documentation links/anchors validated,
the configured live command cancelled with `NO` before any API request, and the
temporary HTTP server was stopped. Docker, SSH, and stdio were not exercised here.

A third explicitly approved live test completed all five MCP checks and one
`gpt-4.1-nano` request (992 input + 217 output tokens). The model reply was rejected
as `model_output_invalid`; the old trace omitted both raw reply and specific cause,
so the historical field/format mismatch cannot be recovered. Fixtures were unchanged.
That one-run permission is consumed. The user then explicitly requested diagnosis
and a robust fix. `bounded_response/model_output.py` now supplies a strict Responses
JSON schema bound to the validated decision, a dedicated explanation prompt, and
safe diagnostics for malformed/mismatched/incomplete/refused replies. Local checks
remain authoritative. Known field names/error categories are retained; raw rejected
output, unknown keys, actual mismatched values, and provider error bodies are excluded.
Gateway JSON-schema support still requires approved live verification. No retries,
weaker-format fallbacks, model change, or new dependencies were introduced.
The fix passed 371 synthetic/mock tests, including six tests through the installed
OpenAI SDK with an in-memory HTTP transport, and all seven public offline demos.
Both source fixture hashes stayed unchanged. No new external LLM/API calls were
made during diagnosis or implementation; live retesting requires fresh permission.

This milestone compares monitoring, external blocking, and isolation. The remaining
three alternatives and the approved-execution workflow are deferred. Simulation never
mutates source/control state or claims current telemetry, human approval, or observed
containment. Preserve the original investigation logic and demonstration scenarios.

The earlier SSH/Docker demonstration is optional for this assignment. If retained,
follow AGENTS.md's container and SSH constraints. Existing dependent-call,
alternate-tool, and unavailable-evidence demonstrations remain repository expectations;
 their status under the new grading rubric is unconfirmed.
