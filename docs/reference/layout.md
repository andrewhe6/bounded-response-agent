# Layout

Every folder and module, in one line each. A test (`tests/repository/test_docs.py`) checks that no module is
missing. Two rules shape the layout:

- **The core knows no system.** `product/` and `webapp/` never import a connector.
- **The front end may.** `bounded_agent/` may import connectors; the core never imports `bounded_agent/`.

## Top level

| Path | What is in it |
| --- | --- |
| `server.py` | Starts the dashboard and the MCP endpoint, on loopback |
| `product/` | The core: agents, Policy Gate, grants, store |
| `webapp/` | The dashboard, its API and the MCP server; `webapp/static/` is the page (ES modules, no build step) |
| `bounded_agent/` | The `bounded-agent` command; `bounded_agent/hub_static/` is the hub's page |
| `integrations/` | The connectors: `contract/` and `warehouse/` |
| `contract_kit/` | The agent contract's schemas and helper, which a Python system vendors |
| `manifests/` | Shipped manifests, references and maps, pinned in `lock.json` |
| `reference/` | The warehouse lab's reference and policy; `reference/attack/`, the vetted subset of ATT&CK and D3FEND |
| `skills/` | The skills (D66): the reviewed instructions the agents that use a model read, pinned by digest |
| `recipes/` | The reviewed attach recipes for well-known apps (USE-4, D76), pinned by digest in `bounded_agent/recipes.py` |
| `templates/adapter/` | The adapter: code, Dockerfile, override and examples |
| `templates/host/` | The host helper for a Linux host without containers (REAL-3): code, its nftables table, its systemd unit, an example |
| `templates/kubernetes/` | The Kubernetes helper for one namespace (REAL-5): code, its service account, Role and Deployment, its image |
| `deploy/` | The container image and its override |
| `install/` | The installers |
| `config/` | Templates of the private settings, and the release's dependency lock (`requirements.lock`) |
| `dev/` | Scripts for a clone |
| `docs/` | These docs, and the agent contract |
| `tests/` | The offline suite |

## `product/`: the core

| Module | What it does |
| --- | --- |
| `integration.py` | The connector interface |
| `registry.py` | Builds the connector the settings name |
| `integration_settings.py` | Loads `integrations.toml` strictly |
| `paths.py` | The private folder, the runtime folder and the system locks' folder |
| `product/notifications.py` | Private SMTP settings, TLS transport and fixed test messages; no approval authority |
| `product/email_worker.py` | Durable decision emails and UTC daily, weekly and monthly summaries |
| `bounded_agent/notify.py` | The terminal and hub's shared SMTP test command |
| `localhost.py` | Loopback ports and fixed local commands |
| `events.py` | The common event format |
| `watch.py` | The watch: every few seconds, a scan and then what comes of it |
| `watch_state.py` | The watch's timings and words, and the state its parts share, with what survives a restart |
| `watch_scan.py` | The watch's scan: one read, the new events flagged by the rules and the anomalies, the run they belong to |
| `watch_settle.py` | The watch's settling: a follow-up, a restore, a join, a wait, or an automatic analysis |
| `watch_retries.py` | The watch's tries again: flags kept after a model that couldn't be reached, until they leave the window |
| `watch_activity.py` | The watch's activity line, log and status, the incidents' timeline, and the business rate |
| `watch_observe.py` | The choices that change nothing, as the watch keeps them: gather evidence, watch closer, a wait, an escalation (OPT-5) |
| `watch_ledger.py` | The call ledger: the last hour's model calls, which bound what the watch starts |
| `detection/rules.py` | Evaluates reviewed detection rules |
| `detection/predicates.py` | The predicates that checks and comparisons combine |
| `detection/anomaly.py` | The anomaly detector |
| `incidents.py` | Incidents and their timelines |
| `flowgraph.py` | The flow graph |
| `flowmap.py` | Drafts, the pinned map, caution and drift |
| `mapper.py` | The Mapper agent |
| `investigation.py` | The Investigation agent's run and tools, and the model settings every agent reads |
| `investigation_report.py` | The Investigation agent's report: its schema, and the check of every citation in it |
| `model_calls.py` | A model call's bounds: timeouts and sizes, an analysis's budget, errors worth another try, a reply's JSON |
| `decision_history.py` | The decision history: its records, precedents, cautions and policy suggestions |
| `replay.py` | A kept capture through Investigation and Response again |
| `precedents.py` | The Response agent's read-only tool over one comparison's precedents |
| `carried.py` | What is carried over from earlier in a run: answered units, approved changes |
| `comparison.py` | The comparison, and the engine that computes it from a manifest: its validation and the comparison itself |
| `comparison_state.py` | What the engine's parts read: predicates over a control state, event matches, the model's validated data |
| `comparison_units.py` | The engine's units: what the events and the baseline make of suspicious activity, and what each action stops |
| `comparison_predictions.py` | The engine's predictions: the state each action would leave, and the functions it would interrupt |
| `techniques.py` | The vetted subset of ATT&CK and D3FEND, read strictly: tags, countermeasures, coverage |
| `skills.py` | The skills, read strictly, and the ones each model call reads |
| `technique_tool.py` | The read-only MCP tool over one vetted technique |
| `countermeasures.py` | Beside the comparison: what each option counters, the plans trusted code works out, and what is missing |
| `response.py` | The Response agent: its run, its model calls and its tools |
| `response_shape.py` | What a Response agent's reply may hold, and its schema |
| `response_options.py` | The options trusted code writes itself: its own pick (D46), monitoring, and each option's words |
| `option_kinds.py` | Each option's kind (observe, control, repair, escalate) and the core's own options, offered as the policy lists them (OPT-1) |
| `response_rethink.py` | A re-think after a rejection: what it is shown, and the picks trusted code refuses |
| `response_check.py` | The check of a reply: its fields, citations, and an own option's steps |
| `gate.py` | The Policy Gate |
| `autonomy.py` | The modes and the automatic checks |
| `contain.py` | Contain first (D73): the record trusted code holds when a reviewed rule's flag contains first, before any model |
| `approvals.py` | Approval requests, and the control desk |
| `grants.py` | One-use grants |
| `operations.py` | The operations journal, the writer lease and the system lock |
| `agent_store.py` | The SQLite store: its connection and migrations, settings, decisions, captures, requests, graphs and incidents |
| `store_rows.py` | The store's tables (their migrations) and how a row's values are written and read |
| `store_operations.py` | In the store: the writer lease, the operations journal, and what the watch keeps across a restart |
| `store_chain.py` | In the store: the decision history's chain, its sealed head and its check |
| `runtime_store.py` | The JSONL journals, rotated by size (RUN-1) |
| `chain.py` | The hash chains over the journals and the decision history, and their seals; a journal's rotation |
| `storage.py` | What the runtime folder keeps and how much; `agent.log`'s rotation (RUN-1) |
| `aliases.py` | Aliases for client addresses, account names and document names, in what a model reads |
| `consent.py` | Synthetic or real, the owner's consent and the steps a real system earns: its standing, which caps the mode, the stricter policy it uses, and what a model reads of it (REAL-1, D78) |
| `redact.py` | Secrets, tokens and email addresses replaced in what a hosted model, a report or an export reads of a real system (REAL-1c) |
| `reference_store.py` | Reads a reviewed reference |
| `expected.py` | Flags marked expected, and the baseline additions they suggest (USE-5) |
| `trends.py` | The trends over days, from each day's counts (USE-6) |
| `operators.py` | Operators, their roles (viewer, approver, admin) and their sessions; who a request acts for, which every record it writes names (TRUST-1, D77) |
| `report.py` | An incident's report, as JSON or Markdown, from Bounded Response's own records (USE-3) |
| `readiness.py` | What keeps an instance from watching, analyzing or acting, and the one command that fixes each (USE-2) |
| `policy_draft.py` | The policy editor's draft: what can change, the code's limits, the difference (DASH-8) |
| `steps.py` | The agents' steps in words, from what trusted code records (DASH-2, D70) |
| `timing.py` | Stage times: each incident's spans, what they add up to, and their words (SPEED-1) |
| `timeutil.py` | Timestamps |
| `notify.py` | Notifications that only notify (FINAL-03, D60): the `[notify]` table, what a notification says, batched, rate-limited and sent by webhook (signed), email or the desktop |
| `records_out.py` | Records out (FINAL-06): the `[forward]` table, the audit journal's lines and closed incidents' reports with their chain, each destination's cursor, and the webhook (JSON lines, Splunk, Elastic), file and syslog shapes |

## `webapp/`: the dashboard and its API

| Module | What it does |
| --- | --- |
| `routes.py` | Authentication, the page, the routes |
| `state.py` | What the server holds for the page |
| `signin.py` | Sign-in for a dashboard and the hub: the sign-in page, sessions in a cookie for its port, and who a request acts for, with their role (TRUST-1) |
| `deps.py` | What the app reaches outside itself, replaceable in tests |
| `analysis.py` | Runs an analysis |
| `review.py` | Approve, reject, choose another option, re-think |
| `inbox.py` | The inbox |
| `answers.py` | Answers taken at once (DASH-11): one given while a step runs runs as soon as it ends; a request the system moved on from is read again |
| `autonomy_wiring.py` | The mode, the automatic checks and the policy grant |
| `contain.py` | Contain first (D73): a named rule's flag answered at once with trusted code's pick, under the automatic checks |
| `side.py` | Analyses side by side (SPEED-4): separate activity, flagged while an analysis runs, analyzed beside it in an incident of its own |
| `execution.py` | Runs an approved control |
| `restore.py` | Undo and repair |
| `follow_up.py` | Follow-ups |
| `mapping.py` | Mapping on request and at attach |
| `pause.py` | Disable and enable; what is still in effect |
| `watch_wiring.py` | What the watch may read and ask for |
| `history.py` | The decision history's records, and its read routes |
| `overview.py` | The page's read routes; an incident's report (USE-3) |
| `observe.py` | The choices that change nothing, started on the pick or the operator's choice, and ended by a person (OPT-5) |
| `everyday.py` | Flags marked expected and the baseline additions they suggest (USE-5); each day's counts and the trends (USE-6) |
| `permanence.py` | Which changes have no undo, and which undo the system no longer allows, for the page to mark (DASH-12) |
| `notify.py` | The instance's notifications (FINAL-03): what each stage tells a person who isn't watching, the records' chains checked by the watch, and `/api/notify` |
| `records_out.py` | Records out (FINAL-06): a round before a scan, built on the loop and sent on a thread |
| `health.py` | The instance's own health (FINAL-04): `/api/health`, and a thread that notifies a stalled watch, a store that can't be written and a spent day's budget once each |
| `mcp_tools.py` | The MCP server |

## `bounded_agent/`: the command

| Module | What it does |
| --- | --- |
| `cli.py`, `__main__.py` | The command and its options |
| `firstrun.py` | `setup` |
| `demo.py` | `demo`: the lab's sign-in app on loopback, attached with its shipped manifest |
| `bounded_agent/demo_app/signin.py` | The lab's sign-in app, vendored with its `SOURCE.json` (never edited: its bytes are pinned) |
| `check_setup.py` | `check` |
| `attach.py` | `attach` |
| `locate.py` | Finds a project or a contract |
| `compose.py` | The Docker commands attach may run |
| `adapter.py` | Writes an adapter from a project's configuration |
| `identities.py` | Makes a system's tokens |
| `draft.py` | `draft`: a manifest from a system's answers |
| `draft_comparison.py` | The draft's comparison, from what the system declares and its recent events; the review adds it once confirmed (FIX-3) |
| `review.py` | `review`: pins and lets Bounded Response act |
| `verify_system.py` | `verify-system` |
| `recipes.py` | The reviewed recipes for well-known apps: their pins, matching an image, how the adapter reads the app, what the draft gets (USE-4) |
| `why.py` | What keeps an attached system's instance from acting, for `check`, `status` and the hub, running or not (USE-2) |
| `agents.py` | Instances in the background; an instance whose last run ended without a clean stop, said once (FINAL-04) |
| `autostart.py` | Starting when you log in |
| `history.py` | `history`: a system's decisions, and their export |
| `detach.py` | `list` and `detach` |
| `container.py` | An instance in a container |
| `pausing.py` | `disable` and `enable` |
| `terminal.py` | `requests`, `approve`, `reject`, `undo`, `follow`, `status` |
| `terminal_client.py` | Reaches one instance on loopback with its local API token |
| `terminal_views.py` | `incidents`, `evidence`, `audit`, `usage`, `suggestions`, `map --show`, `requests --details` (D71) |
| `terminal_requests.py` | What waits in an instance, an answer sent and its real outcome, and an undo asked for |
| `hub.py` | `dashboard`: the hub, which looks at every attached system's instance each minute (FINAL-04) |
| `systems.py` | An attached system's folder and record |
| `private.py` | Private files and folders |
| `ask.py` | Questions, or an answers file |
| `vendoring.py` | Copies and checks the contract kit |
| `lockfile.py` | The release's dependency lock: its entries, its digest, and what is installed differently |
| `operator_command.py` | `bounded-agent operator`: the list of operators and their roles, written from the terminal only (TRUST-1) |
| `consent_command.py` | `bounded-agent consent`, and attach's question: synthetic or real, the owner's consent, and each step a real system earns, signed in the private folder (REAL-1) |
| `release_key.py` | The release key's public half, pinned (TRUST-2), and what the installer checked, for `version` |

## `integrations/contract/`: the contract connector

| Module | What it does |
| --- | --- |
| `connector.py` | The interface, over the modules below |
| `settings.py`, `setup.py` | The `[contract]` table and the setup hooks |
| `manifest.py`, `local_lock.py` | Manifests, and what pins them |
| `client.py` | Reads and controls, checked against the contract |
| `scan.py` | The scan |
| `evidence.py` | One capture |
| `tools.py` | The MCP tools |
| `catalog.py` | The actions the manifest lists |
| `detection.py` | The manifest's checks, computed fields and counters |
| `flows.py` | Its flows for the flow graph |
| `executor.py` | One control, verified; the grant checks |
| `runtime.py`, `docker_local.py` | Read-only container counters, on this computer's Docker only |
| `containers.py` | Container-level controls on one opted-in service (D80), on this computer's Docker only |
| `conformance.py` | The system check |

## `integrations/warehouse/`: the warehouse connector

| Module | What it does |
| --- | --- |
| `connector.py` | The interface, over the modules below |
| `settings.py`, `setup.py` | The `[warehouse]` table and the setup hooks |
| `adapter.py` | Strict reads of the lab |
| `watch.py` | The scan, the echo and the watch's words |
| `rules.py`, `metrics.py` | The rules' checks and default pack; the counters to judge |
| `flows.py` | Its flows for the flow graph |
| `reference.py`, `labels.py` | The reference's record checks; the dashboard's words |
| `actions.py`, `impact.py` | The actions; mission impact and simulation |
| `response.py`, `profile.py` | The comparison; what the agents need to know about the lab |
| `grant.py` | Grant checks and the pinned policy digest |
| `control.py`, `executor.py` | The control transport; one control, verified |
| `operations.py` | The read-only lookup of an unsettled operation |
| `read_tools.py`, `control_tools.py` | The MCP tools |
| `topology.py` | The dashboard's map of the lab |
| `deps.py` | What it builds its parts from, replaceable in tests |
| `contract/` | The lab's contract, vendored |

## `contract_kit/`, `templates/`, `dev/`

| Module | What it does |
| --- | --- |
| `contract_kit/system.py` | Serves the contract from a Python system |
| `contract_kit/listener.py` | Loopback HTTP with a Host check |
| `contract_kit/exec_control.py` | The control program for `control_via = "exec"` |
| `contract_kit/validate.py` | The strict validator of the schemas |
| `templates/adapter/adapter.py` | The adapter container |
| `templates/host/host_helper.py` | The host helper: sshd's sign-ins as events, and one nftables set as its one control (REAL-3) |
| `templates/kubernetes/k8s_helper.py` | The Kubernetes helper: a namespace's events through the API server, and a NetworkPolicy and a scale to zero as its controls (REAL-5) |
| `dev/demo.py` | Starts and stops the warehouse lab and an instance |
| `dev/check_setup.py` | The setup check, before an install |
| `dev/vendor_kit.py` | Copies or checks the contract kit |
| `dev/scorecard.py` | The scorecard: each row's decision with and without precedents, scored |
| `dev/attack_knowledge.py` | Checks the vetted subset of ATT&CK and D3FEND, or trims it again from the releases |
| `dev/skills.py` | Checks the skills' digests, or writes them and the pin after a reviewed edit |
| `dev/coverage.py` | Writes each shipped system's technique coverage to `docs/systems/coverage.md` (not the suite's: that is `dev/branch_coverage.py`) |
| `dev/lock.py` | Writes the dependency lock, checks it offline, and audits it against known vulnerabilities: one with a fix holds a release (D77) |
| `dev/sbom.py` | The bill of materials: a CycloneDX 1.6 document from the lock alone (TRUST-3) |
| `dev/release_assets.py` | A release's files from one commit: the wheel, both installers, the lock, the bill of materials and `SHA256SUMS` (TRUST-3), signed with `--sign` (TRUST-2) |
| `dev/release_sign.py` | The release key (TRUST-2, D77): makes it, pins its public half and the installers' release check, signs a release's `SHA256SUMS` and checks one |
| `dev/linux_suite.py` | The offline suite on Linux, in a throwaway `python:3.14` container, with no network and as an ordinary user (CODE-3) |
| `dev/branch_coverage.py` | The suite's branch coverage by area, and every branch of the trusted code that decides run or explained (CODE-2) |
| `dev/release_check.py` | The release gate (D62): the suite and its coverage (CODE-2), ruff, the types (CODE-1), the lock, its bill of materials, its audit, the wheel installed in a scratch folder, and each lab's checks |
| `dev/resilience.py` | An instance with one fault, for live runs |
| `dev/timing.py` | Each stage's time on the vendored labs in process, with scripted or live models (SPEED-1) |
| `dev/preview.py` | The dashboard over the vendored warehouse lab in process, with scripted agents and a lab console of its own, for working on the page (DASH-12) |
| `dev/night.py` | A night unattended, recorded: the range in process with its ordinary work and a random launch every hour, behind the real dashboard app and a store on disk, with scripted agents, sampled every ten minutes into an hourly table (FINAL-09) |

## `tests/`

| Folder | What it tests |
| --- | --- |
| `tests/core/` | `product/` |
| `tests/webapp/` | The dashboard and its API |
| `tests/contract/` | The agent contract, the kit and the contract connector |
| `tests/warehouse/` | The warehouse connector and its matrix |
| `tests/program/` | The `bounded-agent` command, the installers and the wheel |
| `tests/systems/` | The portal, the sign-in app, the SSH host and the whole loop |
| `tests/repository/` | Rules of the repository: words, docs, layout, the core's boundary, the type checker's configuration |
| `tests/support/` | Shared helpers: systems run in process, fake model replies, dashboards |
| `tests/js/` | The dashboard's pure functions, with Node when it is installed |
| `tests/browser/` | The dashboard and the hub in Chromium, with Playwright when it is installed (DASH-1) |
| `tests/fixtures/` | Vendored lab code and test manifests, pinned by `SOURCE.json` or a lock |
| `tests/warehouse_evidence/` | The recorded warehouse evidence (W01 to W09) that tests and replays read, under neutral labels, kept apart from the answer keys |
| `tests/warehouse_evaluation/`, `tests/portal_evaluation/`, `tests/signin_evaluation/`, `tests/range_evaluation/` | Answer keys, which nothing a model sees may read |
