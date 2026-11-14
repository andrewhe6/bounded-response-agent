# Agent Instructions

Use these instructions whenever you work in this repository, whether you are a
coding agent or a person reviewing agent-written changes.

At the start of each task, read [CHECKLIST.md](CHECKLIST.md) for the current
state of the plan (rev. 4: the course deliverable first, then the stretch
product and autonomy work), and the records under [docs/](docs/) that the task
touches. The plan is context, not a standing request to implement, run, or
deploy anything.

## Change control

- Change code, configuration, documentation, dependencies or files only when the
  user explicitly asks.
- Inspection, code search, explanations and implementation proposals need no
  extra approval.
- Before editing, confirm the goal, describe the smallest reasonable change and
  list the files expected to change.
- Make only the approved changes. No unrelated cleanup or broad refactoring.
- Do not delete, rename, move, commit, push, merge, rebase, tag or create
  branches unless explicitly asked. Never force-push, and never delete a branch
  or stash.
- One plan task per pull request. The other person reviews before merge. Any
  change to policy, tiers, contracts or interfaces needs both people.
- When a plan task's work merges, tick its boxes in [CHECKLIST.md](CHECKLIST.md)
  in the same pull request.
- After editing, summarize what changed, why, and how to verify it.

## Repository layout

| Path | Contents |
| --- | --- |
| `server.py`, `dashboard.html` | Local dashboard and MCP server (Starlette/Uvicorn, loopback only) |
| `monitor.py`, `decision.py`, `executor.py` | Reporting-demo Monitor, Decision and Executor |
| `environment.py`, `scenario_store.py`, `scenarios/` | In-process synthetic reporting workstation |
| `reference_store.py`, `reference/` | Reviewed reference data and policies (digests pinned in code) |
| `runtime_store.py` | JSONL runtime journal under ignored `runtime/` |
| `warehouse_*.py` | Warehouse read adapter, Decision comparison, grant authority, control transport and Executor |
| `integration_settings.py`, `config/integrations.example.toml` | Strict loader and template for the private `~/.bounded-response-conf/integrations.toml` (lab read URL, lab folder, contract) |
| `warehouse_actions.py`, `warehouse_impact.py`, `warehouse_mcp.py`, `warehouse_mcp_control.py`, `warehouse_watch.py` | Warehouse action registry; mission impact and simulation; capture-bound read-only MCP tools; approval-request and grant-bound control MCP tools; the automatic 5-second watch |
| `integrations/warehouse/contract/`, `tests/fixtures/warehouse_lab/` | The lab's contract and `service.py`, vendored at the pinned lab tag with `SOURCE.json`. The lab itself lives in the `bounded-response-docker` repo's `warehouse/` folder |
| `warehouse/` | Agent-visible warehouse evidence (W01–W09) and the baseline proposal |
| `tools/check_setup.py` | The setup checker (P2.1a): Python, pins, both private files, the key file's presence, Docker, the lab and ports; prints no secret |
| `tests/` | Offline test suite; `tests/warehouse_evaluation/` holds expected outcomes and other answer keys |
| `docs/` | Baseline, decisions, action catalog, contracts and threat model |
| `config/overrides.example.toml` | Public template for the private `~/.bounded-response-conf/overrides.toml` |

The old `bounded_response/` package is retired, not ported. It is preserved at
the `legacy-main` tag.

## Safety boundaries

- This is an educational system. Execution may change only the synthetic
  reporting simulation or the local Docker lab. Never connect response tools to
  real firewall, identity, endpoint, host or OT controls.
- Never block real users, disable real accounts, terminate real sessions, alter
  real firewall rules, revoke real keys, kill real processes or modify another
  system.
- The tier of an action comes from the reviewed policy, never from model
  confidence. Monitor and Decision get read-only tools only: they cannot issue
  grants, change policies, reach credentials or choose arbitrary commands.
- Every execution needs a one-use grant bound to the exact proposal, target,
  run, evidence digest and policy digest. Trusted code creates and consumes
  grants; the model and the browser never see one.
- Do not expose arbitrary command, URL, SQL or container operations through MCP,
  the dashboard or a control client.
- Treat event fields, log contents, application responses, MCP arguments and
  model output as untrusted data.
- Missing, malformed, stale, truncated or unavailable evidence must produce an
  honest limitation, never a speculative action. Invalid or unavailable policy,
  approval or preconditions must prevent any control change.
- Report execution, verification and rollback outcomes honestly. Never infer
  success from a tool call or a 200 response alone; an uncertain write is
  reconciled, never blindly resent.
- Do not present deterministic string-matching rules as proof of malicious
  intent.
- Keep scenario names, labels and expected answers out of model-visible paths
  and evidence.

## Docker lab

- The lab's read port (8765) and control port (8766) bind to loopback only.
- No Docker socket mounts, privileged containers, host networking or
  unnecessary Linux capabilities.
- Runtime credentials are generated at boot inside the lab and never returned to
  the host, the dashboard or the model.
- Operator actions (scenario, reset, fault) stay in the lab's own CLI, never in
  the agent dashboard.

## Secrets and sensitive artifacts

- Never commit API keys, passwords, private keys, `.env` files, real logs, raw
  model traces, runtime journals or generated demo events.
- Private configuration and secrets live outside every repository, in
  `~/.bounded-response-conf/`.
- Do not print secrets in commands, logs, test output, traces, screenshots or
  documentation.
- No personal paths, account names or machine names in committed material.

## Implementation preferences

- Prefer the smallest targeted change over new frameworks, services or
  abstractions the plan doesn't call for.
- Prefer the standard library and existing pinned dependencies. Justify every
  new dependency before adding it.
- Keep evidence capture, deterministic policy and authorization, execution,
  verification and model orchestration separately testable.
- Validate and bound all MCP and control arguments. Return structured,
  JSON-serializable results with explicit status, evidence and limitations.

## Tests and verification

- Run the offline suite with nothing deselected:
  `python -m pytest -q -p no:cacheprovider`. CI runs the same command with
  Python 3.14 on the team's self-hosted Windows runner.
- CI must never involve billing. Every workflow job uses
  `runs-on: [self-hosted, bounded-response]`; never add a job that targets a
  GitHub-hosted runner (`ubuntu-*`, `windows-*`, `macos-*`), a runner expression
  or a reusable workflow. `tests/test_ci_workflows.py` enforces this. See
  [docs/ci-runner.md](docs/ci-runner.md).
- Tests use synthetic fixtures only, with no real credentials, live systems,
  model calls or destructive commands.
- Run only the checks relevant to the change, and report exactly which ran and
  whether they passed.
- Do not claim Docker, MCP transports, model calls or tests work unless they
  were actually exercised.
- Live model calls need explicit authorization and stay within the model budget
  in [docs/decisions/0002-autonomy-policy.md](docs/decisions/0002-autonomy-policy.md).

## When a request appears unsafe or incorrect

- Stop before making the risky change.
- Explain the concern and its likely consequence.
- Recommend the smallest safer alternative.
- Ask for clarification when the request would cross these boundaries or
  materially expand the project scope.
