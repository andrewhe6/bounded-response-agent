# Project Context: Bounded Response Agent

## Status and authority

- Source: the user's project description, "(3) Bounded Response Agent," and scope confirmation on 2026-10-05.
- This is a compact assignment reference for future prompts in this repository. Read it alongside [AGENTS.md](AGENTS.md).
- The user confirmed that this assignment replaces the older SSH/read-only project scope. Future response actions may change synthetic simulation state only, after required checks and human authorization.
- Current authorization: flesh out and save context only. Do not implement capabilities, change runtime behavior, or execute responses until explicitly requested. This documentation approval is not operational approval.
- Requirements below describe the intended project, not completed features. Implementation choices remain open unless identified as existing repository constraints.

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
acceptable impact thresholds must be defined before implementation; no scoring
formula or thresholds were supplied.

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

Detailed approval binding, expiration, revocation, repeat-request behavior, timeout
handling, and rollback authorization are design decisions still to resolve. Policies
and approval checks must be enforced deterministically outside LLM judgment. Missing,
stale, malformed, unknown, or unavailable evidence must be visible as a limitation;
invalid policy, approval, or preconditions must prevent containment state changes.
Simulation predictions and observed verification results must remain distinguishable.

No arbitrary command execution, real enforcement, invented evidence, model-generated
authorization, or unsupported claims of successful containment/restoration are allowed.
Repository secrets, untrusted-input, trace-sanitization, and change-control rules in
AGENTS.md continue to apply.

## Existing repository baseline

Inspected when saving this context; no runtime verification was performed:

- `bounded_response/events.py`: read-only synthetic JSONL event queries and validation.
- `bounded_response/detector.py`: deterministic command assessment and advisory recommendations.
- `bounded_response/agent.py`: bounded LLM-client orchestration and scripted offline scenarios.
- `bounded_response/trace.py`: sanitized trace output.
- `mcp_server/server.py`: six read-only investigation/assessment/recommendation tools; a shared Python server for `stdio` and Streamable HTTP.
- `tests/`: synthetic tests for event queries, assessment, MCP tools, and agent behavior.
- `COMMANDS.md`: existing setup and demonstration commands; it has not been rewritten for the new assignment.

The current prototype does not implement the response workflow described above.
Its existing read-only restrictions in code and tests are baseline behavior to
revisit only under an explicit implementation request. Preserve useful investigation
logic rather than assuming a rewrite is needed.

The earlier SSH/Docker demonstration is optional for this assignment. If retained,
follow AGENTS.md's container and SSH constraints. Existing dependent-call,
alternate-tool, and unavailable-evidence demonstrations remain repository expectations;
their status under the new grading rubric is unconfirmed.

## Questions to resolve before the relevant implementation

- What are the grading rubric, deliverables, required demonstration cases, and deadline? None were provided with this description.
- What minimal simulation representation and persistence are needed, and which existing components should be extended? Do not assume real infrastructure or additional services.
- How are mission dependencies, cooling-monitoring availability, containment effectiveness, acceptable disruption, and backup readiness represented and measured?
- Who may approve which actions, through what interface, with what scope, expiration, revocation, and audit requirements?
- What are action preconditions, monitoring intervals/timeouts, retry or duplicate-call rules, and success/failure criteria?
- When is rollback required, how is it authorized, what state can be restored, and what happens if execution or restoration is partial or unverifiable?
- Which representative tools and response alternatives are required for the first demonstration, and what model/provider and transport constraints apply beyond the existing repository preferences?

These are deferred design questions, not permission to build. Resolve only those
needed for the next explicitly requested change and keep implementation minimal.
