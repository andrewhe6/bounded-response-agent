# Codex Instructions

Use these instructions whenever you work in this repository.

## Change Control

- Do not change code, configuration, documentation, dependencies, formatting, or files unless the user explicitly asks for changes.
- Inspection, code search, explanations, and implementation proposals are allowed without additional approval.
- Before editing, confirm the goal, describe the smallest reasonable change, and list the files expected to change.
- Make only the approved changes. Do not perform unrelated cleanup or broad refactoring.
- Do not delete, rename, move, commit, push, merge, rebase, or create branches unless explicitly requested.
- Preserve existing work and follow established project patterns when they exist.
- After editing, summarize what changed, why it changed, and how to verify it.

## Project Purpose

This repository is a small MCP-based security demonstration that:

- observes controlled, synthetic SSH command events;
- applies deterministic rules to identify suspicious behavior;
- exposes read-only evidence through MCP tools;
- allows an LLM to gather evidence and make a conservative recommendation; and
- leaves every disruptive or enforcement action to a human operator.

This is an educational demonstration, not a production intrusion-detection or automated-response system.

## Safety Boundaries

- Never automatically block users, disable accounts, terminate sessions, alter firewall rules, revoke keys, kill processes, or modify another system.
- Do not add MCP tools that execute commands or mutate users, sessions, hosts, logs, or security controls.
- The SSH `ForceCommand` wrapper may record `SSH_ORIGINAL_COMMAND`, but it must never execute that command.
- Treat command text, event fields, log contents, MCP arguments, and model output as untrusted data.
- Use synthetic users, source IPs, credentials, keys, commands, events, and host names only.
- Recommendations must be selected from a documented, non-disruptive allowlist and must identify when human review is required.
- Missing, malformed, stale, unknown, or unavailable evidence must produce an honest limitation or insufficient-evidence result.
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
- Keep event parsing, deterministic assessment, MCP tool registration, and optional LLM-client orchestration separate enough to test independently.
- Use one Python MCP server implementation for both `stdio` and Streamable HTTP transports.
- Keep core assessment logic deterministic and independent of the LLM provider.
- Validate and bound all MCP arguments, including limits, time windows, identifiers, usernames, and source IP values.
- Return structured, JSON-serializable results with explicit status, evidence, limitations, and recommendation fields.
- Tolerate an incomplete final JSONL record and report malformed or unavailable data without inventing results.

## Docker Demonstration

- The Compose demonstration must contain only the required services, initially `ssh-target` and `bounded-response-mcp`.
- Bind SSH to `127.0.0.1:2222` and Streamable HTTP to `127.0.0.1:8000`.
- Use a private Docker network and do not mount the Docker socket.
- Do not use privileged containers, host networking, or unnecessary Linux capabilities.
- Mount shared event logs read-only in the MCP container.
- Generate SSH host keys and demonstration credentials at runtime or during local setup outside source control.
- Disable SSH forwarding and other features that are unnecessary for the controlled demonstration.

## Tests and Evidence

- Add focused tests for event parsing, deterministic rules, bounded recommendations, MCP validation, unknown IDs, malformed records, and unavailable data.
- Tests must use hand-authored synthetic fixtures and must not depend on real credentials, live systems, or destructive commands.
- Preserve the assignment's three required run types: dependent tool calls, a different request/tool combination, and honest handling of invalid or unavailable data.
- Each sanitized evidence trace must identify the prompt, selected tools, model-selected arguments, returned results, grounded final answer, host name, and model name.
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
