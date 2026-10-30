# Architecture and extension guide

This is a local educational simulation. All response effects change isolated process
memory; source evidence stays read-only. The interfaces below support testing and
incremental development. They do not authorize or implement real network controls.

## Data and authority flow

```mermaid
flowchart TD
    Source[ScenarioSource: file or memory] --> Schema[Strict schema and source revision]
    Schema --> Planner[Deterministic comparison of six alternatives]
    Planner --> MCP[One MCP server: in-process, HTTP and stdio]
    MCP --> Workflow[Evidence workflow validation]
    Workflow --> Model[Optional bounded model proposal]
    Model --> Validation[Validate proposal against checked comparison]
    Validation --> Review[Exact operator review]
    Review --> Controls[ResponseControls: policy, authority and preconditions]
    Controls --> Backend[SyntheticControlBackend]
    Backend --> State[Isolated synthetic state]
    State --> Observation[Spaced observations and exact scope checks]
    Observation --> Outcome[Verified outcome or bounded failure recovery]
    Outcome --> Trace[Sanitized trace and session audit]
```

The model selects only from the checked, documented alternatives. It cannot supply
arbitrary commands, choose new targets, grant approval, select faults, or bypass
deterministic policy. The dashboard's cost confirmation permits a model request;
its later action-specific decision grants separate simulation authority.

## Module ownership

| Module | Owns | Does not own |
| --- | --- | --- |
| `events.py`, `detector.py`, `json_input.py` | Bounded event parsing and advisory pattern assessment | Response authority or proof of malicious intent |
| `scenario_source.py` | Immutable scenario/policy schema, source adapters, strict loading and revision hashing | Simulation writes or last-good fallback evidence |
| `simulation.py` | Typed synthetic state, pure prediction and observation helpers | Approval, file loading or provider calls |
| `planning.py` | Six predicted alternatives, eligibility and least-disruptive selection | Execution or operator decisions |
| `workflow.py`, `model_output.py` | Evidence consistency and bounded model-output validation | Provider credentials or control effects |
| `response.py` | Locking, state ownership, exact authority, preconditions, sequence, observations, rollback, undo and bounded audit | Model orchestration or real network access |
| `control_backend.py` | Checked synthetic effects and restoration | Approval or claims of verification success |
| `mcp_transport.py` | Decode structured MCP results without importing the model SDK | Business decisions |
| `response_agent.py` | Fixed MCP execution, observation and recovery dispatch | Granting authority or retrying mutations |
| `agent.py`, `trace.py` | Scripted/provider orchestration and sanitized evidence output | Policy exceptions |
| `configuration.py` | Shared CLI/dashboard settings and safe readiness metadata | Credential contents or automatic budget increases |
| `dashboard.py`, `dashboard.html`, `catalog.py` | One local job, guarded operator decisions, case catalog and presentation | Multi-operator authentication or durable control state |
| `mcp_server/server.py`, `project.py` | One MCP implementation across transports and the local launcher | Arbitrary command execution through MCP |

Existing source types remain importable from `planning.py` for compatibility. New
source adapters should import their contracts from `scenario_source.py` directly.

## Evidence source contract

`ScenarioSource.read() -> bytes` returns one synthetic UTF-8 JSON snapshot. The shared
loader enforces the one-MiB limit, rejects malformed/duplicate fields, checks all
scenario and policy values, and computes the source revision on every read.
`FileScenarioSource` performs a bounded file read; `MemoryScenarioSource` supports
hand-authored fixtures and changed-source tests. Neither adapter writes evidence.

`ResponsePlanner` accepts a path or a source. `ResponseControls` accepts the existing
path callback or a source. Both use the same loader. Changing or losing the source
invalidates earlier authority instead of silently reusing a cached snapshot. Adapters
must raise `OSError` or `ValueError` when evidence cannot be obtained, and must bound
their own I/O before returning. Validation checks bounded identifier formats and
references, and permits documentation-range destination IPs only. Identifier syntax
cannot establish that a name is synthetic; operators must provide synthetic data.

## Control backend contract

`ControlBackend.apply(state, scope, tool)` applies one already-authorized step in
place. `restore(state, before)` restores the checked synthetic before-state in place.
`ResponseControls` serializes these calls and remains responsible for policy, exact
scope, state/source revisions, before/after evidence, and runtime approval. There is
no MCP argument or runtime configuration that selects an arbitrary backend.

The only implementation is `SyntheticControlBackend`. Its effects are implemented
separately from planning predictions so that a faulty effect can disagree with the
prediction and fail verification. A backend return alone never means success.
Observation still reads the same in-memory simulation; it is not independent physical
telemetry. Tests inject partial-write and restore failures through this interface.

On failure, a backend must leave any partial synthetic writes visible in the supplied
state. The controller records those effects and checks whether its existing authority
can recover them. Hiding changes or replacing the controller's state object would
break ownership and recovery. Failed restoration stays a recovery failure; the
dispatcher does not retry mutations or recursively attempt recovery.

## Lifecycle and evidence

Pending review lasts five minutes. Approval starts a fresh five-minute execution and
failure-recovery window bound to the exact sequence and current evidence. Backup
transition must pass three spaced observations before isolation. Final containment
requires security, mission health, freshness and scope checks, not just a tool reply.

Failure rollback uses only matching, unexpired authority for the original sequence's
owned changes. Manual undo after verified containment requires a new approval, shows
reopened threat access, and verifies restoration separately. Reset restores every
synthetic domain and revokes unused authority; it is not a production recovery path.

Session audit retains up to 1,000 entries and reports truncation. Proposal/approval
history is bounded to 100 records. When capacity is needed, obsolete terminal history
and related undo records can be retired together. Pending/approved authority and
current recovery/undo evidence are protected. Retired IDs fail closed as unknown;
retirement is audited, and saved traces are preserved. Restarting loses session state.

A failed final trace save preserves the checked result and reported usage in the
current session with an explicit warning. Saving the operator decision before
execution remains mandatory: failure there prevents dispatch. Corrected final tool
evidence replaces earlier dashboard rows even if the row count did not change.

## Before any real network integration

Keep today's simulation usable as the contract test environment. Real-network work
requires a separately approved scope and staged design; swapping the synthetic
backend alone is insufficient. At minimum, that future design must establish:

1. Read-only, authenticated evidence acquisition with provenance, bounded requests,
   freshness rules and explicit unavailable/unknown states.
2. Independent observed device/service state, separate from commanded or predicted
   state, with asynchronous completion and ambiguous-outcome handling.
3. Durable operation and approval records, authenticated operators, least-privilege
   credentials, idempotency, concurrency control and crash recovery.
4. Resource-specific preconditions, exact ownership and compensation rules that never
   overwrite another operator's changes; recovery may require another decision.
5. A staged test environment, rate/time/cost limits, an operator stop procedure and
   mission-specific evidence for each rollout stage.

No real firewall, identity, endpoint, host or OT connector is present. Docker/SSH setup
files and target services are absent from this checkout. Earlier Docker/SSH designs
are historical context, with constraints preserved in AGENTS.md for any separately
authorized reintroduction.

## Verification entry points

Run `py project.py test` and `node --test tests/dashboard_ui.test.cjs`. Focused adapter,
partial-failure, history-capacity and trace-failure regressions are in
`tests/test_foundation.py`. Existing response/MVP/HTTP tests cover authority, expiry,
scope, checkpoints, cancellation, rollback and undo. All tests use synthetic fixtures
and mocked providers. `py project.py demo all` exercises the 15 scripted cases.

See [GUIDE.md](GUIDE.md#foundation-review-verification) for observed results and the
distinction between mocked browser rehearsal and real provider verification.
