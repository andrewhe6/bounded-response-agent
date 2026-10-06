# Codex Instructions

Use these instructions whenever you work in this repository.

At the start of each project task, also read [PROJECT_CONTEXT.md](PROJECT_CONTEXT.md)
for the governing assignment, confirmed scope, current baseline, and open decisions.
The assignment is context, not a standing request to implement or execute actions.

## Change Control

- Do not change code, configuration, documentation, dependencies, formatting, or files unless the user explicitly asks for changes.
- Inspection, code search, explanations, and implementation proposals are allowed without additional approval.
- Before editing, confirm the goal, describe the smallest reasonable change, and list the files expected to change.
- Make only the approved changes. Do not perform unrelated cleanup or broad refactoring.
- Do not delete, rename, move, commit, push, merge, rebase, or create branches unless explicitly requested.
- Preserve existing work and follow established project patterns when they exist.
- After editing, summarize what changed, why it changed, and how to verify it.

## Project Purpose

This repository's governing assignment is a Bounded Response Agent that:

- extends investigation into response in a simulated enterprise or OT environment;
- gathers synthetic investigation findings, mission dependencies, policies, and health evidence through MCP;
- compares response alternatives and recommends the least disruptive effective action;
- checks authority, policy, human approval, and preconditions before changing simulation state; and
- monitors execution, verifies security and mission outcomes, records an audit trail, and supports rollback.

This replaces the earlier read-only SSH project scope. The current implementation
provides read-only investigation and deterministic mission/policy response planning.
The user has now authorized action-bound dashboard approval/rejection and deterministic
MCP execution, verification, and failure rollback for Preserve Cooling's synthetic
external-flow block only. Reset restores the synthetic baseline. Other containment
actions and broader response capabilities remain future work; implement them only
when explicitly requested. Planning eligibility is not approval.

This is an educational simulation, not a production response system.

## Safety Boundaries

- Response execution and rollback may change only isolated, synthetic simulation state. Never connect response tools to real firewall, identity, endpoint, host, or OT controls.
- Never block real users, disable real accounts, terminate real sessions, alter real firewall rules, revoke real keys, kill real processes, or modify another system.
- Future MCP response tools must enforce deterministic policy, explicit human approval for the specific action and scope, and valid preconditions before any simulated containment change. This context update is not operator approval.
- Do not expose arbitrary command execution through MCP. The model cannot grant approval, bypass policy, or change safety limits.
- The SSH `ForceCommand` wrapper may record `SSH_ORIGINAL_COMMAND`, but it must never execute that command.
- Treat command text, event fields, log contents, MCP arguments, and model output as untrusted data.
- Use synthetic users, source IPs, credentials, keys, commands, events, and host names only.
- Recommendations and executable simulation actions must come from a documented policy allowlist and identify required approval and mission/safety constraints.
- Missing, malformed, stale, unknown, or unavailable evidence must produce an honest limitation or insufficient-evidence result. Invalid or unavailable policy, approval, or preconditions must prevent simulated containment changes.
- Report execution, verification, and rollback outcomes honestly; never infer success from a tool call alone.
- Do not present deterministic string-matching rules as proof of malicious intent.

## Secrets and Sensitive Artifacts

- Never commit API keys, passwords, private keys, SSH keys, `.env` files, real logs, raw model traces, or generated demo events.
- Read secrets from environment variables or ignored runtime files only.
- Do not print secrets in commands, logs, test output, trace evidence, screenshots, or documentation.
- Images must not contain embedded credentials or generated host keys.
- Provide sanitized examples and templates with placeholder values where setup documentation requires them.

## Implementation Preferences

- Prefer the smallest targeted implementation over frameworks, services, databases, queues, or abstractions that the assignment does not require.
- Prefer the standard library and existing dependencies. Explain and justify every new dependency before adding it.
- Keep event parsing, deterministic assessment, policy/approval enforcement, simulated execution, verification/rollback, MCP registration, and optional LLM orchestration separate enough to test independently.
- Use one Python MCP server implementation for both `stdio` and Streamable HTTP transports.
- Keep assessment and authority/policy enforcement deterministic and independent of the LLM provider.
- Validate and bound all MCP arguments, including limits, time windows, identifiers, usernames, source IP values, action targets, and approval scope.
- Return structured, JSON-serializable results with explicit status, evidence, limitations, and recommendation fields; include authorization and action outcomes where applicable.
- Keep investigation evidence read-only and simulated control state separate from source logs.
- Tolerate an incomplete final JSONL record and report malformed or unavailable data without inventing results.

## Docker Demonstration

SSH and Docker are existing demonstration assumptions, not requirements supplied by
the new assignment. If retained, apply these constraints; do not add services as
part of context preparation.

- The Compose demonstration must contain only necessary services; the existing SSH design starts with `ssh-target` and `bounded-response-mcp`.
- Bind SSH to `127.0.0.1:2222` and Streamable HTTP to `127.0.0.1:8000`.
- Use a private Docker network and do not mount the Docker socket.
- Do not use privileged containers, host networking, or unnecessary Linux capabilities.
- Mount shared event logs read-only in the MCP container.
- Generate SSH host keys and demonstration credentials at runtime or during local setup outside source control.
- Disable SSH forwarding and other features that are unnecessary for the controlled demonstration.

## Tests and Evidence

- When implementation is requested, add focused tests for event parsing, deterministic rules, bounded recommendations, MCP validation, unknown IDs, malformed records, and unavailable data.
- Future response tests must cover policy/approval rejection, invalid or stale preconditions, mission-impact limits, execution failure, monitoring, post-action verification, and rollback success/failure using synthetic state only.
- Tests must use hand-authored synthetic fixtures and must not depend on real credentials, live systems, or destructive commands.
- Preserve the existing demonstration's three run types: dependent tool calls, a different request/tool combination, and honest handling of invalid or unavailable data. Whether the new assignment requires these submission artifacts remains unconfirmed.
- Each sanitized evidence trace must identify the prompt, selected tools, model-selected arguments, returned results, grounded final answer, host name, and model name.
- Future response traces must also identify considered alternatives, mission impact, policy and approval decisions, preconditions, executed action, monitoring/verification results, and any rollback outcome.
- Keep raw or generated traces out of source control unless the user explicitly approves a sanitized submission artifact.

## Verification

- Run only the checks relevant to the approved change.
- Report exactly which checks ran and whether they passed.
- Do not claim Docker, SSH, MCP transports, model calls, or tests work unless they were actually exercised.
- If verification requires credentials, network access, Docker, or another unavailable service, explain the limitation and provide the exact safe command the user can run locally.

## When a Request Appears Unsafe or Incorrect

- Stop before making the risky change.
- Explain the concern and likely consequence clearly.
- Recommend the smallest safer alternative.
- Ask for clarification when the desired behavior would cross these safety boundaries or materially expand the project scope.
