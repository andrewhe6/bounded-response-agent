# Agent Instructions

Use these instructions whenever you work in this repository, whether you are a
coding agent or a person reviewing agent-written changes.

At the start of each task, read [CHECKLIST.md](CHECKLIST.md) for the current
state of the plan (rev. 12: the course deliverable, the MVP, the product and
connectable systems are built; section O's release and sections Q–Y are the
open work, each on its own branch; section Q's Q8–Q28 make every system attach
the same way and run one loop, built in the order its "Building Q17–Q28" gives,
and section X cleans up the repository once Q is finished), and the records under
[docs/](docs/) that the task touches. The plan is context, not a standing
request to implement, run, or deploy anything.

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
- Exceptions for the MVP ([CHECKLIST.md](CHECKLIST.md) section M, decision D8),
  the product (section N, decision D14) and connectable systems (section O,
  decision D18): Person A approves alone, policy, tier, contract, manifest and
  interface changes included. Each lands on one branch per repository (`mvp`,
  `product`, then `connect`), one commit per task, and one pull request per
  repository. The same holds for section Q's simplest connection and its loop
  (Q17–Q28, revisions 10–12, D25's notes for them), on the branch `attach`:
  Person A approves alone, safety boundary and contract changes included.
- When a plan task's work merges, tick its boxes in [CHECKLIST.md](CHECKLIST.md)
  in the same pull request.
- After editing, summarize what changed, why, and how to verify it.

## Repository layout

| Path | Contents |
| --- | --- |
| `server.py`, `webapp/`, `webapp/static/` | Local dashboard and MCP server (Starlette/Uvicorn, loopback only): `server.py` starts it, `webapp/` holds one module per stage (analysis, review, execution, restore, watch wiring, autonomy, mapping, overview, routes, and the approval queue's inbox, Q12) over shared state, and `webapp/static/` is the agent dashboard: ES modules with no build step and no external resource, under a `script-src 'self'` CSP. The page knows no system: it draws the map the connector gives it, and its System tab shows the connector, the watch, detection and the operations journal |
| `product/` | The generic core. `integration.py`: the connector interface (D15) every connector implements. `registry.py`: builds the connector the settings name (built in, registered, or an installed plugin's entry point, built for this interface), and finds its setup hooks, so nothing else in the core imports one. `grants.py`: the one-use grant authority, over a connector's grant checks. `approvals.py`: the approval request and the control desk. `gate.py`: the one policy gate every action request passes (Q11, D34: automatic, approval, denied or recommendation). `events.py`: the common event format every connector's events reach detection in (Q10). `comparison.py`: the checked comparison's shape, and the declarative engine that computes it from reviewed data (units, effects, the mission, business functions, covering changes; O7). `detection/predicates.py`: the predicate library over an event and a baseline that a manifest's checks and the engine combine (O6). `watch.py`: the automatic watch's model-free loop, over the connector's scan, rules and echo. `flowgraph.py`: the flow graph built without a model from a connector's evidence, per run and bounded (S1). `mapper.py`: the Mapper, a third bounded model role with read-only tools that names the graph (S2). `flowmap.py`: map drafts, the reviewed map and its validation, caution before review, and drift (S3, S4, S6). `detection/rules.py`: the generic evaluator of reviewed detection rules (D16). `detection/anomaly.py`: the anomaly detector over a connector's counters (learned rates and reviewed limits; D16). `timeutil.py`: timestamps. `investigation.py` and `response.py`: Investigation and Response, one bounded model call each over a capture, guided by the capture's analysis profile. `autonomy.py`: the operator's three modes and bounded autonomy's pure gate (D11, D17). `operations.py`: the operations journal, the writer lease (D17) named for its system, and the system lock that keeps a second agent for the same system out (O2b). `agent_store.py`: the SQLite agent store in the agent's runtime folder (`BRA_RUNTIME_DIR`, else the ignored `runtime/`), bound to one connector (settings, watch cursor, controls, model and autonomy ledgers, incidents, learned counter rates, operations, the writer lease; never a grant). `incidents.py`: incidents and their timelines. `reference_store.py`: the reviewed reference reader: the envelope every reference shares and the records the core reads (policies, rules, limits, dependencies); a connector checks its own. `runtime_store.py`: the JSONL runtime journal under ignored `runtime/`. `integration_settings.py`: the strict loader for the private `integrations.toml`: which connector its one connector table names, and the core's `[watch]` and `[detection]` (template: `config/integrations.example.toml`). `localhost.py`: loopback ports and fixed local commands for the setup checker and the launcher. `paths.py`: the private configuration folder (`BRA_CONFIG_DIR` or `~/.bounded-response-conf`), the runtime folder (`BRA_RUNTIME_DIR` or `runtime/`) and the shared folder of system locks. |
| `integrations/warehouse/` | The warehouse lab connector: `connector.py` (the interface, over the modules beside it), `settings.py` and `setup.py` (its `[warehouse]` table, and its setup hooks: the lab's setup checks and launcher, standard library only), `reference.py` (its reviewed reference's own records), `labels.py` (what the dashboard calls its actions, rules and functions), `deps.py` (what it builds its parts from, for tests), `adapter.py` (read adapter), `actions.py` (action registry), `impact.py` (mission impact and simulation), `flows.py` (its flows for the flow graph), `response.py` (Response's checked comparison), `profile.py` (what Investigation and Response need to know about the lab), `rules.py` (the detection rules' checks, computed fields and default pack), `metrics.py` (which of the lab's counters the anomaly detector judges, and how it names them), `grant.py` (the grant checks and the pinned policy digest), `control.py` (control transport), `executor.py` (Executor), `operations.py` (the read-only lookup that reconciles an operation a stopped server left), `read_tools.py` (capture-bound read-only MCP tools), `control_tools.py` (approval-request and grant-bound control MCP tools), `topology.py` (the dashboard's map of the lab: its parts, paths, overlays and preview) and `watch.py` (the watch's scanner, review rules, echo and wording) |
| `integrations/contract/` | The contract connector (decisions D19, D20): any system that serves the agent contract, configured by its reviewed manifest. `settings.py` (the `[contract]` table), `manifest.py` (the manifest's format and its lock), `client.py` (reads checked against the contract and the run; controls), `scan.py` (the watch's scan and wording), `evidence.py` (one consistent capture; Investigation's view), `tools.py` (capture-bound MCP tools), `catalog.py` (the registry the manifest gives), `detection.py` (the manifest's checks, computed fields and counters), `flows.py` (the manifest's units and counters as flows, and an opted-in project's networks), `executor.py` (one control, verified, rolled back once; the grant checks), `runtime.py` (read-only Docker counters of an opted-in local project), `docker_local.py` (only this computer's engine, never from a container), `conformance.py` (the system check), `local_lock.py` (the local lock a person's review signs, D27: read and checked here, written by `bounded_agent/review.py`), `connector.py`, `setup.py` |
| `manifests/` | The reviewed manifests and references of contract systems, `<system>/manifest.json` beside its reference and, once reviewed, its map (`map.json`, section S), pinned in `lock.json`; a test recomputes every digest, and an unpinned manifest observes only. A system `bounded-agent attach` connected keeps its manifest in its folder of the private configuration instead, pinned by the local lock (D27) |
| `contract_kit/` | The agent contract 1.2.0 (`docs/contracts/agent-contract-v1/`, decisions D19, D32 and D44): a copy of its JSON Schemas, kept identical by a test, and the strict validator for the subset they use (`validate.py`); the helper a Python system serves the contract with (`system.py`: its actions, probes, events, counters, identities and idempotent operations; `listener.py`: loopback HTTP with a Host check). Standard library only. A system vendors it with `SOURCE.json` (`dev/vendor_kit.py`) |
| `templates/adapter/` | The adapter container template (O13b): a config-driven adapter that serves the agent contract for an app from its logs (a file, or a service's own output through Docker's GELF driver, with reviewed line patterns), health URLs and fixed admin calls; `bounded-agent attach` generates one from a project's config (Q3); its Dockerfile and hardened Compose override; a starter manifest and reference |
| `deploy/` | The agent's own image and the Compose override that attaches it to one system's network (O13d): built locally, never pushed, no socket, dashboard on loopback; `bounded-agent attach --container` writes the same from an installed agent (Q2e) |
| `install/` | The one-line installers attached to each release (Q7): `install.ps1` for Windows, `install.sh` for macOS and Linux. They install uv if it's missing (pinned), and uv installs Python 3.14 and this version's wheel (run from a clone with no wheel named, the clone, built by uv into a temporary folder); then `bounded-agent setup`, which on a first install offers to attach a running Compose project. An upgrade starts again the agents it stopped. No administrator rights |
| `reference/` | The reviewed warehouse reference and policy (digest pinned in code) |
| `integrations/warehouse/contract/`, `tests/fixtures/warehouse_lab/` | The lab's contract and its `service.py`, `components.py` and `traffic.py`, vendored at the pinned lab tag with `SOURCE.json`; `tests/support/lab_fixture.py` runs them in process. The lab itself lives in the `bounded-response-docker` repo's `warehouse/` folder |
| `tests/fixtures/portal/` | The document portal's `portal.py`, `worker.py` and `net.py`, vendored from the lab with `SOURCE.json`; `tests/support/portal_fixture.py` runs them in process behind the contract connector and `manifests/portal/`. The portal itself lives in the `bounded-response-docker` repo's `portal/` folder |
| `tests/fixtures/signin/` | The lab's demo sign-in app's `signin.py`, vendored with `SOURCE.json`; `tests/support/signin_system.py` runs it in process behind the contract connector and `manifests/signin/`. The app itself lives in the `bounded-response-docker` repo's `signin/` folder, beside the synthetic SSH host `authlog/` (no control: observed through attach's adapter) |
| `tests/fixtures/warehouse_adapter/` | The lab's agent-contract adapter (lab 3.2.0), vendored with `SOURCE.json` from the lab commit of the lab fixture; `tests/support/warehouse_adapter_fixture.py` runs it in process over the lab fixture, behind the contract connector and `manifests/warehouse/` |
| `warehouse/` | Agent-visible warehouse evidence (W01–W09) and the baseline proposal |
| `bounded_agent/` | The `bounded-agent` program (decision D26; `pyproject.toml`; `bra` until v4.0.0). `cli.py`: the command. `firstrun.py`: `setup` (the private folder, the model settings and key, never printed, the local lock's key; Q1c; OpenAI, another gateway or no model for now, Q7). `attach.py`: the guided `attach` (Q2; setup first on an unprepared computer, Q7) and its steps, each also a command: `locate.py` (a Compose project, its folder or a loopback contract URL; the contract by one `GET /ready` per loopback port), `compose.py` (the two fixed, read-only Docker reads, summarized without the project's environment, and the printed `up` with the agent's override, run only after a yes, Q7), `identities.py` (the agent's tokens and their override), `draft.py` (a draft manifest from the system's answers, O13c, with starter rules, counters and wording, Q7), `adapter.py` (Q3: an adapter from the project's config, the services' output through Docker's GELF driver, read as web access lines, JSON lines or the person's patterns), `review.py` (Q4: the five-part review that pins in the local lock), `agents.py` (one agent per system in the background: `start`, `stop`), `detach.py` (`list`, `detach`), `container.py` (`--container`: the agent on the system's network), `systems.py` (an attached system's folder and record, `systems/<system>/` in the private folder). `check_setup.py`: the setup checker (P2.1a: Python, pins, the configuration folder (outside every repository), both private files, the key file's presence, the configured connector, the agent store and the system's port, then the connector's own checks; prints no secret). `verify_system.py`: the system check (O12a, read-only). `vendoring.py`: the kit's vendoring. `ask.py`, `private.py`: questions or an answers file; private folders and files. It may import connectors; `product/` and `webapp/` never import it |
| `dev/check_setup.py`, `dev/demo.py`, `dev/vendor_kit.py`, `dev/resilience.py` | In a clone: the setup checker's script (`bounded_agent/check_setup.py`). The launcher (M5): `setup`, `up`, `down`, `status` for the system and the dashboard together, the system through its connector's launcher; it never sends an operator action to the system. The kit vendoring tool copies `contract_kit` into a system's folder with `SOURCE.json`, or checks a copy. The resilience harness (Q5): an attached system's agent with one fault at its first control (a crash before or after the dispatch, or a lost answer), for live runs only; the shipped code has no fault hook |
| `tests/` | Offline test suite; `tests/warehouse_evaluation/` and `tests/portal_evaluation/` hold expected outcomes and other answer keys; `tests/support/fake_connector.py` is a synthetic kiosk connector that runs the core with no warehouse code |
| `docs/` | Baseline, decisions, action catalog, contracts and threat model |
| `config/overrides.example.toml` | Public template for the private `~/.bounded-response-conf/overrides.toml` |

The old `bounded_response/` package is retired, not ported. It is preserved at
the `legacy-main` tag.

## Safety boundaries

- This is an educational system. Execution may change only the synthetic
  reporting simulation, the local Docker lab, or another local Docker Compose
  project with synthetic data whose owner agreed, attached with
  `bounded-agent attach` (decision D26): our own lab systems, other teams'
  Docker labs and off-the-shelf apps. Never connect response tools to real
  firewall, identity, endpoint, host or OT controls, or to a real system.
- Never block real users, disable real accounts, terminate real sessions, alter
  real firewall rules, revoke real keys, kill real processes or modify another
  system.
- The tier of an action comes from the reviewed policy, never from model
  confidence. Investigation, Response and the Mapper get read-only tools only: they
  cannot issue grants, change policies, reach credentials or choose arbitrary
  commands.
- The Mapper (decision D28) names a flow graph that code built. Its output is
  untrusted: a draft map never counts, a flow no reviewed baseline or pinned map
  covers only adds caution (bounded autonomy refuses an option that may cut
  one), and a map changes the comparison only once a person reviews and pins
  it. It runs only when the operator asks, never on a scan, within its own
  model budget. Attaching a system counts as asking (decision D41): attach
  asks for one mapping, or the agent's next start with a model runs it.
- Every waiting request can be answered from the dashboard, the terminal or
  the hub (`bounded-agent dashboard`) with the same gate, review, grant and
  record (decision D39). The terminal and the hub reach an agent on loopback
  with a per-run local API token in its runtime folder, for this user alone,
  and name themselves; they never hold a grant. `disable` pauses an agent in
  place (D40): no scan, analysis or control, every grant refused. An attached
  system's agent may start at login from one per-user entry, only when the
  person said yes, with no administrator rights.
- When the operator rejects a proposal, Response may think again (decision
  D41): at most twice per incident, without the rejected options. The
  operator's reason reaches it only as data in its input, never in its
  instructions; trusted code refuses a pick that repeats a rejected option or
  that is no less disruptive without saying why, and a re-thought proposal
  passes the policy gate like any other.
- Every execution needs a one-use grant bound to the exact proposal, target,
  run, evidence digest and policy digest. Trusted code creates and consumes
  grants; the model and the browser never see one.
- Bounded autonomy (decision D11) is the only execution without a per-action
  approval. It applies only to an action of a kind the code allows (D23, D33:
  restricting one exact flow, and a rate limit on one target that the system
  lifts itself) that both the code registry (`AUTONOMY_ELIGIBLE`) and the
  reviewed policy list as eligible: today the warehouse's
  `restrict_network_flow`, the portal's helper restriction and the sign-in
  app's `rate_limit_logins`. Every action request first passes one policy gate
  (`product/gate.py`, D34): automatic only within the policy's limits (for a
  rate limit, one client in its test range for at most five minutes), denied at
  a protected target or past a hard limit, and a recommendation, never sent,
  for an operation no connector declares. Bounded autonomy then runs only
  inside an analysis, after every deterministic gate check passes and its
  budget is reserved, with a policy grant that has a human grant's bindings;
  the kill switch is checked again immediately before dispatch. Every other
  control, every undo and every repair needs the operator's exact approval.
- The operator's mode (decision D17) is bounded autonomy, approval-only or
  observe-only. In observe-only the grant authority refuses every grant, human
  or policy, at issue and again at consume. A switch to a mode that lets the
  agent do less applies at once; one that lets it do more applies only once it
  is recorded. When the reviewed reference changes under pending authority, or
  the operator switches to observe-only, held grants are cleared, the approval
  request expires and the proposal no longer applies, with the reason shown.
- Every control, undo and repair is written to the operations journal before
  anything is sent, and each write is marked dispatched, under the writer
  lease, immediately before it goes. An operation a stopped server left
  unsettled is reconciled through the connector's read-only lookup and never
  sent again; until it is, nothing new is dispatched. One instance holds the
  lease and writes; any other, or one without a working store, observes only.
  Each system gets its own agent (decision D22): the lease is named for the
  system, a system lock keeps a second agent for the same system on this
  computer out whatever its runtime folder, and a runtime folder serves one
  connector's agent.
- The watch scans whenever the server runs. A model analysis starts with no
  dashboard open only when `[watch] analyze_headless` is on, which
  `bounded-agent attach` sets for every system it attaches (decision D39;
  settings written by hand keep it off). Bounded autonomy then acts with no one
  watching, only within the pinned policy's automatic limits, and every other
  control waits for a person; approval-only prevents even that.
- Generic code (`product/`, `webapp/`) never imports a connector: it reaches a
  system only through `product/integration.py`'s interface, and
  `tests/repository/test_product_boundary.py` fails otherwise. Whatever knows one system
  (its routes, rules, wording, controls) belongs in that system's connector.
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
  intent. The same holds for an anomaly in a system's counters (a learned rate
  exceeded, a reviewed limit crossed): it asks for an analysis and is evidence
  to weigh, never authority and never proof of intent.
- Keep scenario names, labels and expected answers out of model-visible paths
  and evidence.

## Docker lab

- The lab's read port (8765), control port (8766) and console (8767) bind to
  loopback only, and so do its agent-contract adapter (8769, lab 3.2.0) and the
  document portal's reads (8775), controls (8776, with provisioned identities
  only) and console (8777), and the demo sign-in app's contract (8780) and web
  app (8782).
- No Docker socket mounts, privileged containers, host networking or
  unnecessary Linux capabilities.
- Runtime credentials are generated at boot inside the lab and never returned to
  the host, the dashboard or the model. The adapter's scoped identity reaches
  `/control` and three verification steps only. Operator-provisioned agent
  tokens (the portal's `compose.identities.yaml`) live in a folder outside every
  repository and are never printed.
- Operator actions (scenarios, attacks, traffic, reset, fault) stay in the lab's
  own CLI and console, never in the agent dashboard. The console is served by
  the lab for operators only: the agent never reads, links to or proxies it. It
  checks Host and Origin, needs a per-boot token and loads no external
  resources.
- `bounded-agent attach` (D26) runs only the fixed, read-only `docker compose
  ls`, `docker compose config` and, to propose a log format, `docker compose
  logs --no-color --tail 50 <service>` (D38); setup's offer to attach, on a
  first install, runs only `docker compose ls`. They run on this computer's
  engine, never from a container, and attach keeps only a project's services, loopback ports,
  health checks, networks and labels, never its environment, and of the logs
  only a count of the lines a format reads. A Compose label
  (`bounded-response.attach`) says only how a service attaches: it never adds
  an action, autonomy or a pin, and one that names anything but a loopback
  port the service publishes or a log format is ignored. It writes only in the
  agent's private and runtime folders, never in the attached project. It
  prints the `docker compose ... up -d` that starts the project with the
  agent's override and runs exactly that command only after the person
  answers yes (D26 as amended for Q7; a script only with `run_up`); it runs no
  other command that changes a project. The adapter it generates and the
  agent's container are read-only, non-root, without capabilities or a Docker
  socket, with their ports on loopback.

## Secrets and sensitive artifacts

- Never commit API keys, passwords, private keys, `.env` files, real logs, raw
  model traces, runtime journals or generated demo events.
- Private configuration and secrets live outside every repository, in
  `~/.bounded-response-conf/` or the folder `BRA_CONFIG_DIR` names; the setup
  checker fails when that folder is inside a git repository. An attached
  system's tokens and the app's admin token live in its folder there
  (`systems/<system>/secrets/`), and the local lock's key (`lock.key`) beside
  the lock it signs (D27).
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

- Run the offline suite with nothing deselected, with Python 3.14:
  `python -m pytest -q -p no:cacheprovider`.
- There is no CI (decision D12): every GitHub Actions run failed on the
  account's billing. Never add a workflow or a local action;
  `tests/repository/test_ci_workflows.py` fails if `.github/workflows/` or
  `.github/actions/` holds a file. Verification is local: this suite, the lab's
  `verify.py` in Docker, with `--local` and with `--in-process`, and live
  checks. Run the ones a change touches before every commit, and report which
  ran.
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
