# Project Context: Bounded Response Agent

## Status and authority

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

## Confirmed dashboard behavior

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

## Assignment objective and required controls

Extend an investigation capability into an agent that proposes and executes approved
containment actions in a simulated enterprise or operational technology (OT)
environment. The engineering focus is the transition from producing information to
changing the environment while preserving mission and safety requirements.

Required controls: explicit authority boundaries, policy checks, human approval,
precondition validation, execution monitoring, post-action verification, and rollback.

The agent must recommend the **least disruptive effective action** and obtain the
required authorization before execution. Containing a threat is insufficient if the
response creates unacceptable mission or safety consequences. Effectiveness and
acceptable impact thresholds must be defined for each milestone. The initial planning
demo requires cooling monitoring to remain available, accepts evidence within ten
minutes of its explicit replay time, and prefers monitoring, external blocking, then
isolation among permitted effective candidates. These are educational defaults, not
production safety thresholds supplied by the assignment.

## Representative scenario and alternatives

An SOC Investigation Agent determines that an engineering workstation may be
compromised. Isolating it could stop lateral movement but interrupt monitoring of a
shipboard cooling system. The response agent must use investigation findings,
mission dependencies, policy, and health evidence to compare alternatives:

1. Continue monitoring.
2. Block the external destination.
3. Restrict selected network flows.
4. Revoke the suspected credentials.
5. Isolate the workstation.
6. Transition the affected function to a backup system.

Do not assume a predetermined winner. Account for the security benefit, impact on
cooling-system monitoring, availability of alternatives, uncertainty, required
authority, and ability to recover. The workstation, cooling function, credentials,
network destinations, telemetry, and backup system must all be synthetic.

## MCP capabilities described by the assignment

MCP servers expose investigation findings, mission-dependency models, response
policies, firewall and identity controls, endpoint-isolation functions, system-health
telemetry, simulation/impact analysis, approval/audit services, and rollback.

Representative tool names and their intended roles:

| Tool | Role in the simulated response workflow |
| --- | --- |
| `get_response_policy` | Retrieve permitted actions, authority requirements, and constraints. |
| `analyze_mission_impact` | Assess dependencies and potential mission/safety consequences. |
| `simulate_response` | Predict a candidate action's effectiveness and disruption before execution. |
| `request_operator_approval` | Request and record a real human decision about a specific simulated action; requesting approval does not grant it. |
| `block_network_flow` | Apply an approved, scoped change to synthetic network-control state. |
| `isolate_endpoint` | Apply approved isolation to a synthetic endpoint. |
| `disable_account` | Apply an approved change to synthetic identity state. |
| `verify_system_state` | Check post-action security effects and mission/system health. |
| `rollback_action` | Restore simulated state within the rollback authority and verify the outcome. |

These are representative capabilities, not a finalized tool catalog, schemas, server
topology, or a requirement to implement every name. Audit and investigation access
are required capabilities even where no new tool name is specified. Tool names must
never imply access to actual enterprise, Docker-host, or OT controls.

## Workflow and planning safeguards

The required controls imply a workflow to design and test:

1. Gather investigation findings, policy, mission dependencies, and current health evidence.
2. Compare alternatives using impact analysis and simulation; recommend an effective action within mission/safety limits and explain uncertainty.
3. Obtain the required human authorization for the proposed action, target, and scope. Model output or an approval request is never evidence of approval.
4. Revalidate authority, policy, approval, and preconditions immediately before a simulated state change.
5. Execute only the authorized simulated action, monitor progress and mission health, and record outcomes.
6. Verify both the intended containment result and mission/safety conditions. Report failures or uncertainty honestly.
7. When required and authorized, roll back and verify restoration; record rollback failure and the need for human intervention.

For the current external-block workflow, approval binds the run, action, asset, flow,
destination, source hash, policy, and state revision. Pending review and approved
execution each have a five-minute window. Changed evidence/policy/state, a new run,
or Reset invalidates unused authority. Approval is single-use and includes restoring
the owned pre-action flow map on execution/verification failure, subject to unchanged
source/version and unexpired authority. Policies
and approval checks must be enforced deterministically outside LLM judgment. Missing,
stale, malformed, unknown, or unavailable evidence must be visible as a limitation;
invalid policy, approval, or preconditions must prevent containment state changes.
Simulation predictions and observed verification results must remain distinguishable.

No arbitrary command execution, real enforcement, invented evidence, model-generated
authorization, or unsupported claims of successful containment/restoration are allowed.
Repository secrets, untrusted-input, trace-sanitization, and change-control rules in
AGENTS.md continue to apply.

## Existing repository baseline

The initial read-only planning milestone extends the original investigation baseline:

- `bounded_response/events.py`: read-only synthetic JSONL event queries and validation.
- `bounded_response/detector.py`: deterministic command assessment and advisory recommendations.
- `bounded_response/agent.py`: bounded LLM-client orchestration and scripted offline scenarios.
- `bounded_response/trace.py`: sanitized trace output.
- `bounded_response/planning.py`: immutable synthetic snapshots, validated source loading, pure impact prediction, and deterministic response selection.
- `bounded_response/workflow.py`: mandatory policy → three individual impacts → simulation stages, strict output checks, snapshot binding, and recommendation/approval consistency.
- `bounded_response/model_output.py`: eligible-only proposal schemas, shared response checks, deterministic proposal validation, and safe failure diagnostics.
- `mcp_server/server.py`: nine investigation/planning tools plus three approved simulation tools; a shared Python server for `stdio` and Streamable HTTP. Control inputs accept only strict 32-character identifiers and reject extra fields.
- `bounded_response/response.py`: process-local operator records, atomic synthetic flow state, execution preconditions, post-action verification, scoped rollback, and session audit.
- `bounded_response/response_agent.py`: fixed MCP containment → verification → failure rollback dispatch, without any LLM calls.
- `examples/response_scenarios.json`: hand-authored egress, lateral-threat, and unavailable-mission scenarios at an explicit historical reference time.
- `tests/`: synthetic tests for event queries, assessment, response planning, MCP schemas, and agent behavior.
- `README.md`: short setup and running instructions; `COMMANDS.md`: command reference; `GUIDE.md`: case explanations, tool contracts, configuration, tests, review, and remaining requirements.
- `bounded_response/json_input.py`: shared rejection of ambiguous/non-finite JSON and excessive nesting for sources and model arguments.
- `project.py`: standard-library launcher for setup, case listing, demos, focused/full tests, HTTP/stdio serving, and the configured live LLM path. Default demo/live commands use the same MCP server in-process; HTTP remains explicit.
- `.github/workflows/ci.yml`: credential-free Python/Node tests and seven offline demos on Windows/Linux with Python 3.12/3.14; action revisions are pinned. Actual HTTP and stdio regression tests own and clean up temporary servers. Hosted CI is separate from local verification and only runs after a GitHub push or dispatch.

The agent dispatches only its explicit nine-tool allowlist. Activity results default
to 50 and cap at 100 with match/truncation metadata. Traces preserve numeric usage
counters while redacting secret-bearing fields. New offline demos explain returned
MCP predictions and identify their scripted controller; they do not claim LLM selection.
The launcher reuses `.venv`, handles test temporary directories, and runs all seven
scripted cases with `py project.py`. The activity case completes demonstration coverage
of all nine tools. MCP inputs use strict bounded schemas. Event reads are capped at
8 MiB, individual records at 64K characters, and JSON nesting at 32 levels. The agent
rejects extra arguments and handles MCP failures/timeouts without inventing evidence.
Source diagnostics retain at most 50 samples plus an omission summary; every
source-reading investigation tool carries total/count/truncation metadata while
continuing to validate later records. The response controller rechecks an unavailable
verification reply once using the same action ID and full validation; mutation is
never retried. Saved response traces describe response status and final outcome,
preserving prior planning status and explanation in explicitly named fields.
Live mode discovers the existing private override file
or accepts `--config`; it retains interactive cost confirmation. The user requires
code review and explicit permission before any real LLM verification by Codex.
Model requests have a 30-second timeout and no automatic retries; clients close on
success and failure. Invalid live limits are rejected before credential loading.
The newer explicit request permits only the external-block approval workflow above.
The remaining alternatives, richer mission telemetry, persistent approvals, and
multi-operator roles remain deferred. Decision traces are saved before dispatch and
after the outcome under ignored runtime/traces; source fixtures stay read-only.
If the decision trace cannot be saved, execution is blocked. Success requires actual
synthetic threat containment, cooling availability, and exact flow scope verification.

### Historical development records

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

## Questions to resolve before the relevant implementation

- What are the grading rubric, deliverables, required demonstration cases, and deadline? None were provided with this description.
- What persistence and state representation are needed for future execution? Planning currently uses validated JSON and immutable records; do not assume real infrastructure or additional services.
- How should the initial flow-dependency/availability model expand to selected flow restrictions, credential effects, richer mission metrics, and backup readiness?
- How should the current single local operator and five-minute external-block approval expand to additional actions or operator roles?
- What preconditions, longer-running monitoring, and outcome criteria are needed beyond the current immediate external-block simulation?
- How should the current authorized failure rollback and restoration checks expand to other kinds of simulation state or process-crash recovery?
- What model/provider and additional transport or submission constraints apply beyond the existing repository preferences and scripted planning demonstration?

These are deferred design questions, not permission to build. Resolve only those
needed for the next explicitly requested change and keep implementation minimal.
