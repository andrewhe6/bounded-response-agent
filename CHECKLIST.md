# Plan checklist

Progress on the project plan, **revision 11 (2026-11-21)**. This checklist is the
plan of record. It lists only open work: what is finished is summarized under
[Done](#done), and the full task lists of revisions 1–7, with every tick and
evidence link, are in [revision 7's checklist][rev7].

The course deliverable (checkpoint RC), the MVP (section M, `v1.0.0`), the
product (section N, agent pull request #15) and connectable systems (section O,
agent pull request #16, merged 2026-11-19) are built. Section O's release is the
last of revision 7's work: [O. Finish connectable systems](#o-finish-connectable-systems).

Revision 8 added six sections. Each is built on its own branch (D25), in any
order. Revision 9 makes the agent attach to a system the way a device plugs into
USB-C: one event format, one set of agents (Detection, Investigation and
Response) and one policy gate for every system, so that adding a system takes a
connector or an adapter's configuration and a reviewed manifest, and nothing
else. It lands in section Q as tasks [Q8–Q16](#attach-like-usb-c) (D32–D37),
and takes over V4b–V4d. Revision 10 makes the connection as simple as it can be:
attach with one command, let the agent act with one confirmation, approve from
the terminal or the dashboard, and disable, enable or detach an agent (section Q,
tasks [Q17–Q23](#the-simplest-connection), D38–D40). Revision 11 closes the loop
the agent runs once a system is attached: the Mapper maps the system at attach,
Response thinks again when a person rejects its proposal, and Investigation looks
at what every action did (section Q, tasks [Q24–Q28](#one-loop), D41). It adds
two sections: [X](#x-clean-up-the-repository) cleans up the repository and
settles its terms once section Q is finished, and [Y](#y-everyday-use) makes the
agent easier to try and to keep running (D42, D43).

| Section | What it adds | Repositories |
| --- | --- | --- |
| [Q. Attach to any system](#q-attach-to-any-system) | Install the agent like a program, then attach it to a system with one guided command: our own lab systems, other teams' Docker labs and off-the-shelf Compose apps. Then make every system attach the same way: a common event format, Detection, Investigation and Response agents, action requests through one policy gate, an approval queue, a demo sign-in app and a Linux auth-log source. Then the simplest connection: one command to attach, one confirmation to let it act, approvals from the terminal or the dashboard, and disable, enable and detach. Then one loop: the Mapper at attach, a re-think after a rejection and an analysis after every action | both |
| [S. The Mapper](#s-the-mapper) | A third model role that maps a system's services, flows and dependencies, so the comparison weighs each option against the map | agent |
| [T. Attack knowledge](#t-attack-knowledge) | MITRE ATT&CK and D3FEND: detections tagged with techniques, a reference for the model, options ranked by what they counter, lab attacks modeled on them | both |
| [U. Decision history](#u-decision-history) | A record of every decision and its outcome, consulted for the next one, and a replay scorecard | agent |
| [V. More options](#v-more-options) | More containments, container-level controls, the scope of a response, and choices that aren't containment | both |
| [W. Orders platform](#w-orders-platform) | Our own third lab system, attached with section Q's command | both |
| [X. Clean up the repository](#x-clean-up-the-repository) | After section Q: one glossary of the project's terms, used everywhere; docs with one index; dead code and superseded tools removed; one style. Nothing behaves differently | agent |
| [Y. Everyday use](#y-everyday-use) | Try the agent with one command, recipes for well-known apps, why an agent isn't acting, incident reports, a choice of model with a daily budget, and weeks of running | agent |

Section letters P and R are skipped: older commits and records use P0–P7 and
R1–R3 for revision 3's tasks and checkpoints.

**How to update.**

- Each section is built on its own branch per repository, which the people
  working on it create (D25), one commit per task. Before each commit, the
  task's local checks are run and reported (D12): the offline suite with nothing
  deselected, and the lab's `verify.py` in Docker, with `--local` and with
  `--in-process` for any lab change.
- Tick a task's box in the commit that completes it, with an evidence link (a
  pull request, a release or a doc) on its line. A task's top box is ticked when
  its sub-tasks and done-when boxes are; a section's done-when boxes close it.
- "Depends on" names what must merge first. Where it says *if merged*, the task
  also works without it.
- Live model calls need Person A's go-ahead and a cap set before they run, and
  are recorded with their real outcomes under `docs/releases/`.
- A task that would cross one of the [decisions](#decisions) stops and asks.

**People.** Person A is `andrewhe6` (application and runtime lane). Person B is
`rainemendoza` (core and evaluation lane).

**Repositories.**

| Short name | Repository | Contents |
| --- | --- | --- |
| agent | `andrewhe6/bounded-response-agent` | The generic core, the connectors, the contract kit, the dashboard, the manifests and the evaluation |
| bounded-response-docker | `andrewhe6/bounded-response-docker` | The lab systems, one folder each: `warehouse/`, `portal/`, and `orders/` (a skeleton until section W) |

The app folders share no code. Each has its own Compose project, contract,
`CHANGELOG.md` and `<app>-vX.Y.Z` tags, and their host ports never overlap.

## Order of work

1. [O. Finish connectable systems](#o-finish-connectable-systems): the lab
   release, the live checks and the tags.
2. [Q8–Q16](#attach-like-usb-c) (built), [Q17–Q23](#the-simplest-connection)
   and [Q24–Q28](#one-loop) on the branch `attach`, in Q's pull request (#19),
   and then Q's release, `v4.0.0`.
3. [X. Clean up the repository](#x-clean-up-the-repository), on a branch
   `cleanup` from `main` once #19 has merged, before the other sections'
   branches (or they rebase onto it), so that they build on its terms.
4. Then any section, each on its own branch. The links between sections are
   soft: S6 and W7 use Q2's command if it has merged, S3 uses Q4's local pin,
   U1 records T2's tags and Q11's action requests (and Q26's rejection
   reasons), and V3 gives the systems Q3 attaches something to apply. A
   suggested order: T first (the others build on it), then U and S, then V and
   W, which need lab releases. Y builds on X's terms and Q24–Q28's loop.

---

## O. Finish connectable systems

Section O's code merged in agent pull request #16 (squash commit `053760a`,
2026-11-19); its release is what's left. Owner A. O11 (container-level
controls) moves to [V3](#v-more-options), and O13's last box (someone else
connects an app) to [Q's done-when](#q-attach-to-any-system).

- [ ] **O15d, O16a Lab release.** Repo bounded-response-docker. Lab pull request #11 merges once `verify.py` passes in Docker, with `--local` and with `--in-process`, for `portal/` and `warehouse/`; `portal-v1.0.0` and `warehouse-v3.2.0` are tagged and released on its merge commit. Then, in the agent, the vendored fixtures' `SOURCE.json` files name the published tags.
- [ ] **O19 Live checks.** Within 60 model calls (D18), recorded in `docs/releases/v3.md`: the portal's rows, the warehouse's rows through its adapter, two agents side by side, and a restart reconciled.
- [ ] **Tags.** `v3.0.0`, once the record is on `main`. `v2.0.0` was never tagged: tag it on pull request #15's merge commit `06acdc9`.
- **Done when:**
  - [ ] A second Docker system connects with no Python in `integrations/` for it.
  - [ ] Two agents for two systems run side by side from one install.
  - [ ] The offline suite passes with every connector through the conformance suite.
  - [ ] The portal's rows and the warehouse's rows through its adapter pass live within 60 model calls.

---

## Q. Attach to any system

Decisions D26, D27 and D32–D41. Repo agent, and bounded-response-docker for
Q14 and Q15. Connecting a system took six manual steps before section Q
([docs/connect-a-system.md](docs/connect-a-system.md)): serve the contract,
make tokens, check the system, draft the manifest, hand-edit it and pin it by
committing it to this repository, then write the settings and start an agent.
Section Q makes it like installing a program: clear install steps, then one
command that asks where the agent should attach and does the rest (Q1–Q7).
Every attached system observes only until a person has reviewed and pinned its
manifest. Then Q8–Q16 make every system attach the same way, like USB-C (see
[Attach like USB-C](#attach-like-usb-c)), Q17–Q23 make the connection as simple
as it can be, and Q24–Q28 close the loop the agent runs once a system is
attached ([One loop](#one-loop)).

- [ ] **Q1 Install like a program.**
  - [x] **Q1a The `bounded-agent` command.** `pyproject.toml` names the command `bounded-agent`; `bra` stays as an alias until the next major version. *Amended 2026-11-19 (Person A): section Q's release is that major version, `v4.0.0`, so `bra` is dropped; `bra connect` became `bounded-agent draft`.* Evidence: [docs/install.md](docs/install.md), `bounded_agent/cli.py`.
  - [ ] **Q1b A release wheel.** Built locally and attached to the agent's GitHub release, so `pipx install` with the release's wheel URL (or the git URL at a tag) installs the agent on Windows, macOS and Linux. Nothing is published to a registry (D24). A test checks that the wheel carries everything the agent reads at run time: the dashboard's static files, the templates, the contract kit, and the committed manifests and references. *Built, tested (`tests/test_install.py`) and installed with pipx live ([v4.md](docs/releases/v4.md#install-like-a-program-q1)); attaching it to the release waits for the merge.*
  - [x] **Q1c First run.** `bounded-agent setup` creates the private configuration folder outside every repository, takes the model key without echoing it, and runs the setup checker. Run again, it changes nothing that already exists. Evidence: [docs/install.md](docs/install.md#3-first-run), `tests/test_install.py`.
  - [x] **Q1d Install guide.** `docs/install.md`: what to install first (Python 3.14, pipx, Docker Desktop; *since Q7, Docker Desktop alone, and the installer*), then install, upgrade and uninstall, where the private and runtime folders are and how to remove them. Each step shows what success looks like. Evidence: [docs/install.md](docs/install.md).
- [x] **Q2 `bounded-agent attach`.** Depends on Q1a. One guided command that replaces `bra connect`; its steps stay available as subcommands for scripts. Each step can be run again alone, says what to fix when it fails, and sends the system nothing but reads until the manifest is pinned.
  - [x] **Q2a Choose the location.** `bounded-agent attach <location>`: a Compose folder or project name, or an agent-contract read URL on loopback or an internal network. With no argument it lists this computer's Compose projects (a fixed `docker compose ls`, local context only) and asks. Evidence: `bounded_agent/locate.py`, `bounded_agent/compose.py`, `tests/test_attach.py`.
  - [x] **Q2b Identities.** Makes the read and control tokens in the private folder, and writes the Compose override that mounts them into the system as secrets. Never printed. Evidence: `bounded_agent/identities.py`.
  - [x] **Q2c Check.** Runs the system check (today's `bra verify-system`). A system that serves no agent contract is offered Q3's adapter. Evidence: `bounded_agent/attach.py` (`check_step`).
  - [x] **Q2d Draft.** Drafts the manifest and reference from the system's answers (today's `bra connect`), then hands over to Q4's review. Evidence: `bounded_agent/attach.py` (`manifest_step`), `bounded_agent/review.py` (`offer`).
  - [x] **Q2e Run.** Writes the connector table and a runtime folder, picks a free loopback port, starts one agent for the system (D22) on the host or as a container (`deploy/`), and prints the dashboard's link. `bounded-agent list` shows the attached systems, their ports and their pin state. `bounded-agent detach <system>` stops the agent and, after asking, removes its settings, its runtime folder and any override it added, and changes nothing else in the system. Evidence: `bounded_agent/agents.py`, `bounded_agent/detach.py`, `bounded_agent/container.py`.
- [x] **Q3 Adapter from Compose config.** Depends on Q2a. For a system that serves no agent contract: read the project's `docker compose config` (a fixed command, local context only) for its services, health checks, ports and logs; ask the person which logs, health URLs and admin calls the adapter may use; write the template's `adapter.json` and a hardened Compose override that adds the adapter to the system's project without changing the app's own files. With no admin calls the system is observed only, until a person adds some or V3's container-level controls apply. *Built 2026-11-19: a service's own output reaches the adapter through Docker's GELF logging driver on loopback (set in the override), its plain lines matched by reviewed patterns.* Evidence: `bounded_agent/adapter.py`, `tests/test_attach_adapter.py`; live against Gitea 28.3.0 (recorded with Q5).
- [x] **Q4 Review and local pin (D27).** Depends on Q2d.
  - [x] **Q4a Review.** The command walks the draft part by part (wording, detection, comparison, reference, policy), shows its TODO list and what each part lets the agent do, and opens the files in an editor on request. Nothing is pinned until a person confirms every part. Evidence: `bounded_agent/review.py`, `tests/test_review.py`.
  - [x] **Q4b Local lock.** Confirming records the manifest's and reference's digests, the reviewer and the time in a lock in the private folder. Manifests committed to this repository keep `manifests/lock.json`. An unpinned or edited manifest observes only and refuses every grant, as today; `bounded-agent check` and the dashboard's System tab say which lock pins it. Evidence: `integrations/contract/local_lock.py` (entries signed with HMAC-SHA256 under a key `setup` makes), `webapp/static/tabs/system.js`.
  - [x] **Q4c Threats.** T24: a local lock edited outside the review, or a pin without one. T25: an attach that reaches beyond its location (fixed commands, a local Docker context, never the socket or a remote host). Each with a test. Evidence: [docs/threat-model.md](docs/threat-model.md), `tests/test_review.py`.
- [x] **Q5 Resilience runs (from P6.4).** Live, each recorded with its real outcome: the agent killed just before and just after a dispatch (reconciled, never resent); a control's response lost (settled through `/operations/{id}`); the system stopped while the agent runs (a degraded status, no writes, the cursor resumes without loss); the management network cut under a containerized agent (the same). Evidence: [docs/releases/v4.md](docs/releases/v4.md#resilience-runs-q5) (8 of 40 model calls), `tools/resilience.py`.
- [x] **Q7 Simplest install.** *Added 2026-11-19 (Person A), after Q1–Q6, so that someone outside the team can install the agent and attach it to their own lab with as few steps and decisions as possible.*
  - [x] **Q7a One-line installer.** `install/install.ps1` and `install/install.sh`, attached to the release: they install uv if it's missing (pinned, from astral.sh), and uv installs Python 3.14 if needed and this version's wheel, from the release or from a wheel file; then they check for Docker and run `bounded-agent setup`. No administrator rights; Python and pipx are no longer installed first. Evidence: `tests/test_install.py`.
  - [x] **Q7b The model can wait.** `bounded-agent setup` offers OpenAI's API (its URL filled in), another OpenAI-compatible gateway, or no model for now; with none the agent watches, detects and flags but analyzes nothing, `check` warns instead of failing, and setup run again adds one. `attach` runs setup itself on a computer it hasn't prepared. Evidence: `bounded_agent/firstrun.py`, `tests/test_install.py`, `tests/test_attach.py`.
  - [x] **Q7c Attach starts the project.** After printing the `docker compose ... up -d` command with the agent's override, attach asks whether to run it and, on a yes, runs exactly that command on this computer's engine, waits for the contract to answer and goes on (D26, amended below). A script runs it only when its answers say `run_up`. At the end, attach opens the agent's dashboard. Evidence: `bounded_agent/compose.py` (`up`), `bounded_agent/attach.py`, `tests/test_attach.py`.
  - [x] **Q7d Log formats.** The adapter reads a service's output as web access lines (nginx, Apache, gunicorn, uvicorn, Flask, Express: each request an `http_request` event, its status its outcome, no query string kept), as JSON lines (the person names the kind field and the kinds), or by the person's own patterns; no regular expression is needed for the first two. Evidence: `bounded_agent/adapter.py`, `tests/test_attach_adapter.py`.
  - [x] **Q7e A draft to confirm, not to write.** The draft proposes a rule for each event type's refused events and one for a service that reports itself unavailable, has the anomaly detector learn the system's counters, and words each action by its kind and target; the reviewer checks and confirms. A comparison stays the reviewer's to add. Evidence: `bounded_agent/draft.py`, `tests/test_onboarding.py`.
  - [x] **Q7f Docs and live checks.** The README starts with the install and attach; the warehouse demo moves to [docs/demo.md](docs/demo.md); [docs/install.md](docs/install.md) and [docs/connect-a-system.md](docs/connect-a-system.md) follow the new path; the installers run live, on Windows and in a Linux container, and a live attach of an off-the-shelf app uses the new steps, recorded in [docs/releases/v4.md](docs/releases/v4.md#simplest-install-q7) (4 model calls; 12 of 40 for section Q).
  - [x] **Q7g What the live checks fixed.** Six problems, each with a test ([v4.md](docs/releases/v4.md#problems-found), 9–14): a setup stopped half way writes nothing, and a script is never taken for a person; the installers stop the running agents before an upgrade (`bounded-agent stop --all`); the access format leaves out the adapter's own requests, and the watch also settles after three scans with no new flag (`SETTLE_SCANS`, so a system whose routine traffic never stops is analyzed); the adapter listens on the ports it publishes; a manifest with no comparison analyzes through to continued monitoring; attaching again names no file twice.
- [ ] **Q6 Docs and release.** `docs/install.md`; [docs/connect-a-system.md](docs/connect-a-system.md) rewritten around `bounded-agent attach`; the README's quick start; `AGENTS.md`'s safety boundaries (D26's systems) and layout; `CLAUDE.md`'s commands; the threat model; a release with its wheel, recorded in `docs/releases/`. *The docs are done ([v4.md](docs/releases/v4.md) is the record); the `v4.0.0` tag and release with its wheel and Q7's two installers follow Q8–Q16 and the merge (revision 9).*

### Attach like USB-C

*Added 2026-11-20 (Person A), revision 9 (D32–D37).* A device plugs into USB-C
without the computer learning anything new about it; a system should attach to
the agent the same way. Every system's events reach the agent in one format; the
same three agents read them (Detection flags patterns with no model,
Investigation gathers the context and names the affected system and target,
Response compares the options and proposes a plan); and every action they want
becomes one kind of action request, checked by one policy gate before the
system's connector runs it. Adding a system takes a connector, or an adapter's
configuration, and a reviewed manifest; the core stays the same. The first end
to end workflow is a demo sign-in app's failed logins, answered by a temporary
login rate limit; the second source is a Linux authentication log, observed
only. The tasks are built in this order, one commit each.

- [x] **Q8 Detection, Investigation and Response.** The agents are renamed everywhere for the plan's roles (D37): Monitor becomes the Investigation agent (`product/investigation.py`), Decision the Response agent (`product/response.py`), and the watch's rules, thresholds and anomaly detector are the Detection agent (no model call). The modules, classes, state, routes (`/api/investigation`, `/api/response/...`), the model's instructions and its report's `response_review`, the manifests' `instructions` keys (`investigation`, `response`; a manifest written before still loads), the dashboard, the docs and decision 0002 all change; the Mapper keeps its name. No behavior changes. *No stored field or MCP tool was named for them, so nothing is migrated; the committed manifests are pinned again for their reworded instructions. Release records and decisions 0001, 0003 and 0004 keep the names of their time.* Evidence: `tests/test_onboarding.py` (`test_a_manifest_from_before_the_rename_still_loads`), [manifests/lock.json](manifests/lock.json).
- [x] **Q9 Agent contract 1.1.0.** A MINOR, additive release (D32): the contract connector reads 1.0.0 and 1.1.0 systems, and the portal and the warehouse's adapter stay on 1.0.0 and pass unchanged. *Their lab copies stay on 1.0.0; in the tests they run over this repository's kit, which serves 1.1.0, and pass unchanged. The 1.0.0 example answers still validate.* Evidence: [the contract](docs/contracts/agent-contract-v1/README.md), `tests/test_agent_contract.py`, `tests/test_contract_1_1.py`.
  - [x] **Q9a Operations with parameters.** An action may take its target from the evidence instead of naming one: it declares a target type (such as `client` or `account`), the pattern its targets match, and bounded parameters (integers with a minimum and a maximum, or a short list of values). The request names the target and the parameters; the system refuses a target or parameter outside them (`422`) and changes nothing, and `/controls` lists each target an action holds. *A target matches one of two fixed formats (`ip_address`, `identifier`) rather than a pattern the system writes, so the agent never runs a system's regular expression; parameters are bounded integers; the new error is `invalid_parameters`.* Evidence: `contract_kit/system.py` (`TargetedAction`), `tests/test_contract_kit.py`.
  - [x] **Q9b Temporary controls.** An action may declare a longest duration; its request then names `duration_seconds`. The system lifts the control itself when the time is up, even with no agent running, records a `control_changed` event with the reason `expired`, and `/controls` and `/operations/{id}` show `expires_at`. Evidence: `ContractSystem.sweep`, `tests/test_contract_kit.py` (`test_a_temporary_control_ends_by_itself_with_no_agent`).
  - [x] **Q9c Observe-only systems, standard events and a new kind.** A system may declare no actions: the agent observes it only. Standard event types with fixed detail fields (to begin with, `login`: `user`, `address`, `method`), so one rule reads every source that reports them. A `rate_limit` kind. *`method` is optional, so the adapters that already report a login keep working; the kit refuses to record a login out of shape, and attach's JSON-lines format maps a `login` kind to it. A pinned manifest may list no actions.* Evidence: `contract_kit.standard_problem`, `tests/test_contract_1_1.py`, `tests/test_attach_adapter.py`.
  - [x] **Q9d Kit and checks.** `contract_kit` serves 1.1.0 (the schemas, the validator and the helper, with expiry), `bounded-agent verify-system` and the conformance suite check it, and `examples/` has a valid answer for each new shape. The contract's README and [docs/connectors.md](docs/connectors.md) say what changed. Evidence: `docs/contracts/agent-contract-v1/examples/*.targeted.json`, `integrations/contract/conformance.py`.
- [x] **Q10 Event intake and detection.** Evidence: `tests/test_detection_repeats.py`, [design notes](docs/design.md) (repeated events and the standard rules).
  - [x] **Q10a Common event format.** Every connector's events reach the core as one record: event ID, source ID (`<system>/<reporting asset>`), timestamp, event type and details, with the outcome. The warehouse's own connector maps to it too. The agent still only pulls (D19). *The warehouse lab's events already share the contract's fields, so no mapping was needed; the watch makes each the common record (`product/events.py`) and leaves out, and says so, any event not in that shape.*
  - [x] **Q10b Repeated events.** A threshold rule: the events a rule matches, grouped by a detail field and counted within a window (for example, five failed logins from one address in 60 seconds), flagged once per group and window. A standard rule pack for the standard event types (repeated failed logins first), which any manifest includes by name instead of copying it. *`{"standard": "repeated_failed_logins"}` (S1, five in 60 seconds, its threshold reviewable per pack); the S rule IDs are reserved for the standard rules. Counting goes by event ID and time, so a second look counts nothing twice; a reviewed baseline may carry both, and attach's draft proposes S1 for a system that reports sign-ins, noting a single refused one without flagging it.*
  - [x] **Q10c As events arrive.** The scan runs every 2 seconds by default. Scanning, detection and investigation go on while a request waits for approval (Q12). *The 2-second default is in; scanning and detection already went on while a proposal waited, and investigation going on too is Q12's.*
- [x] **Q11 Action requests and one policy gate.** D33 and D34. Evidence: `product/gate.py`, `tests/test_gate.py`, [decision 0002's fifth amendment](docs/decisions/0002-autonomy-policy.md#fifth-amendment-one-policy-gate-and-a-second-kind-revision-9-q11-d33-d34).
  - [x] **Q11a The action request.** Action ID (the contract's operation ID), connector ID (the system), operation, target, parameters, the supporting alert and evidence (flag, event and anomaly IDs and the evidence digest), and, in a plan, its plan ID and step. It is saved before anything is decided, and a retry with the same action ID never makes a second change. *Saved in the agent store's `action_requests` (schema 5) as `requested`, then with the gate's outcome and, once run, `applied` or `failed`; the action ID is the operations journal's ID, so the same request can't be dispatched twice.*
  - [x] **Q11b Declared operations.** Each connector declares the operations it supports, and its credentials reach only those (the system refuses any other). Trusted code checks every request, whoever made it (the model, the operator or the policy), before the connector sees it: the operation is declared and listed in the pinned manifest, the target is eligible and not protected, and the parameters are within the declared bounds and the policy's tighter ones. *A manifest action may be targeted (`target_type`, `target_format`, `target_from`, bounded `parameters`, durations), held to `/capabilities`; the catalog's `target_ok`, the Response agent's checks, the grant checks and the control tool all take its target, and the executor sends its parameters and duration and reads back that target.*
  - [x] **Q11c Four outcomes.** *Automatic*: the request fits the configured limits (D33: for the demo, a rate limit on one eligible test client for at most five minutes). *Approval*: a supported action with greater impact, such as disabling a demo account; the exact request, its impact and its evidence are saved for the reviewer, and the gate runs again before the approved request does. *Denied*: over a hard limit or at a protected target, recorded with the reason. *Recommendation*: an operation no connector supports, saved for a person to review and never sent. *A denied request is recorded, closes its incident and shows on the response card; a recommendation is the same, and the Response agent can make one once it may propose its own options (Q13). Monitoring went on while a request waited already; Q12 lets analyses go on too.*
  - [x] **Q11d Plans and repetition.** The combined impact of a plan's steps (their disruption and their targets) is checked against the policy's limit for automatic plans and its hard limit, and repeated actions are capped per target and window. *The repeat cap counts the requests applied; the plan limits wait for Q13's plans.*
  - [x] **Q11e The policy.** The policy format gains eligible targets, protected targets, parameter bounds and the plan limits, reviewed and pinned, and the code registers `rate_limit` beside `restrict_flow` as eligible for bounded autonomy (D33). Decision 0002 is amended and the digests are pinned again. *The policy's optional `limits`; the sign-in app's policy has the graded limits. Two more changes the queue needs: a contract system's capture stays current when only new events follow it (its own events, health, controls and reference unchanged), and the executor holds to the same rule.*
- [x] **Q12 Approval queue.** D36. A request that needs approval waits in an inbox with its exact request, impact and evidence, and the agent goes on: new events are detected and investigated, and within the limits answered automatically, while it waits. Approving one runs the gate again (policy, target, mode, and current evidence) before its grant; a request expires; observe-only and a change of the reviewed reference clear the inbox, as they clear held grants today (D17). The dashboard shows the inbox, the denials and the recommendations. *A waiting proposal stays on the response card until new activity needs an analysis, then moves to the inbox (at most five; a newer request for the same action and target replaces the older); approving one restores Investigation's state and its capture and goes through the same review. A waiting request is checked against the controls as they bear on its own target, so a limit applied meanwhile to another client leaves it current; a repeat rule remembers every event it fired at, so a capture's comparison computed again before the grant is the same.* Evidence: `webapp/inbox.py`, `webapp/static/inbox.js`, `tests/test_inbox.py`.
- [x] **Q13 The Response agent's options.** D35. Evidence: `product/response.py` (`_own_option`), `webapp/autonomy_wiring.py` (plans, drafts, recommendations), `tests/test_options.py`.
  - [x] **Q13a It always compares.** The listed options (the manifest's actions, its saved options, and each declared operation aimed at a target the evidence names) beside any option Response makes itself, each with its impact and its gate outcome, on the response card. *A targeted action's option comes from the evidence (Q11) and the pinned saved options are shown to Response beside the comparison.*
  - [x] **Q13b Its own option.** Steps of declared operations, each with a target, parameters, timing (now, after an earlier step, or if the activity goes on) and a follow-up; or an operation no connector supports, which becomes a recommendation. Up to four steps, each analyzed again from fresh evidence before it runs, each with its own grant, journaled and verified in order; when a step fails, the steps before it are offered for undo, newest first. *A later step is proposed again by Response from a fresh analysis (`approved_plan` in its input); `after` asks for that analysis at once, `if_continues` only when new flagged activity comes within its time, else the plan ends. A step that fails ends its plan, and its own rollback stays the Executor's as before; undoing earlier verified steps is offered as usual, newest first, after the quiet period.*
  - [x] **Q13c Approval first.** An option Response made runs only with the operator's exact approval the first time, even when each of its steps could run automatically. It is saved as a draft option, approved or not.
  - [x] **Q13d Saved options.** A person reviews a draft option and pins it (Q4's local lock, `options.json` beside the manifest, or the committed lock for this repository's manifests), and from then on it is a listed option whose tiers come from the policy like any other's. *`bounded-agent review` offers the drafts from the system's runtime folder (`options.draft.json`) and pins them as `options.json` in the same signed entry; a committed manifest's `options` digest goes in `manifests/lock.json`.*
- [x] **Q14 Demo sign-in app.** Repo bounded-response-docker, folder `signin/`, branch `attach`. A small web app with synthetic accounts that reports every sign-in as a standard `login` event and serves contract 1.1.0 natively through `contract_kit`. Its operations: `rate_limit_logins` (one client, at most 300 seconds, expired by the app itself) and `disable_account` (one demo account, reversible), with the admin account and the health checker protected and refused; a probe for each. Ambient sign-ins, and an operator CLI that sends repeated failed logins from a test client; read and control identities as Compose secrets; loopback ports no other lab uses; `verify.py` in Docker, with `--local` and with `--in-process`; `signin-v1.0.0`. In the agent: vendored with `SOURCE.json` and run in process by the tests, its manifest, reference and policy reviewed and pinned. *Built on the lab's `attach` branch (lab commit `dab29df`); `verify.py` passes in Docker (with and without the agent's identities), with `--local` and with `--in-process`. Its controls are verified by `/controls` readback rather than probes (each targeted action lists the targets it holds); client addresses are synthetic, named in an `X-Demo-Client` header the app honors only from inside its container. The lab pull request and the `signin-v1.0.0` tag wait for review; the vendored copy's `SOURCE.json` says so. The agent's tests run the vendored app (`tests/signin_system.py`); the system check no longer takes a login's `method` for a secret.* Evidence: `tests/fixtures/signin/`, [manifests/signin/](manifests/signin/), `tests/test_signin_lab.py`.
- [x] **Q15 Linux auth logs.** A second event source: synthetic sample Linux authentication logs (sshd and PAM lines) in the lab repo, replayed by a small service. Q3's adapter gains an `auth` format (failed passwords, invalid users and accepted logins become `login` events); the adapter declares no actions, so the system is observe-only. The same repeated-failed-login rule flags it, and nothing is ever sent to it. *The lab's `authlog/` (lab commit `c1a6c76`): a synthetic host named `bastion` writes sshd lines to its own output, with ambient sign-ins and a burst on request; `verify.py` passes in Docker, with `--local` and with `--in-process`. attach's `auth` format reads sshd's Failed, Invalid user and Accepted lines (PAM's repeat of an attempt is left out, so one attempt is one event); the draft for it holds the standard rule and no action.* Evidence: `bounded_agent/adapter.py` (`auth_log`), `tests/test_authlog.py`.
- [x] **Q16 Verify and document.** Offline (in process) and live, each claim with its evidence: repeated failed logins are detected, investigated, answered with a rate limit applied automatically and verified, and the result is recorded; a higher-impact action waits for approval while new events are still processed (and another client is limited); an unsupported proposal is saved for review; a protected target is denied; a retry with the same action ID changes nothing; a limit expires with the agent stopped; the auth-log source is flagged by the same rule, observe-only. Docs: running the demo ([docs/demo.md](docs/demo.md)), and adding an event source or a response connector ([docs/connect-a-system.md](docs/connect-a-system.md), [docs/connectors.md](docs/connectors.md)); `AGENTS.md`'s boundaries (D33's second kind); the threat model (T34: a target or parameter crafted to reach past the limits; T35: a model-made option or recommendation read as authority; T36: an approval that outlived its evidence in the inbox; T37: log lines crafted to frame a client). Live runs within 60 model calls (D25's note), recorded in [docs/releases/v4.md](docs/releases/v4.md). *Offline, each claim has its test (`tests/test_usbc_demo.py` maps them). Live, within 23 of the 60 calls: the automatic limit, the app's own expiry, a request waiting while the agent goes on, an own option waiting for approval, and the auth log flagged by the same rule, observed only; approving a request live was left to a person (the session's permission check refuses an agent approving in the operator's place), and the model neither recommended an operation nor proposed a protected target in these runs, so those two are shown offline. The live checks found problems 15-20, each fixed with a test.* Evidence: [v4.md](docs/releases/v4.md#attach-like-usb-c-q8-q16), [demo.md](docs/demo.md#test-the-connection), [connect-a-system.md](docs/connect-a-system.md#add-an-event-source-or-a-response-connector), [the threat model](docs/threat-model.md).

### The simplest connection

*Added 2026-11-21 (Person A), revision 10 (D38–D40); these tasks need no Person
B approval (D25's note for revision 10).* After Q8–Q16, attaching the demo
sign-in app still takes a manifest written by hand (attach's draft drops a
targeted control's targeting), a restart for tokens before the agent watches
anything, five or six questions, a review of five confirmations, a dashboard
kept open for analyses to run, and a browser for every approval. These tasks
take each away, so that attaching is one command, letting the agent act is one
confirmation, and every waiting request can be answered from the terminal or a
dashboard. The target, for any system that serves agent contract 1.1.0:

```
bounded-agent attach signin-demo --yes     # watching at once: no question, no token, no restart
bounded-agent review signin                # one confirmation lets it act: tokens mounted, one restart
bounded-agent requests                     # or the dashboard: approve or reject what waits
bounded-agent disable signin | enable signin | detach signin
```

Built in this order, one commit each.

- [ ] **Q17 A complete draft.** Attach's draft takes a targeted control (contract 1.1.0) from `/capabilities` whole: its target type and format, each parameter's bounds with a usual value (the lowest), and a temporary control's longest duration (the system's) and usual one (five minutes, or the longest if shorter). Where its targets come from (`target_from`) is found in the standard events the system reports (`detail.address` for a `client`, `detail.user` for an `account`), and asked only when none fits. The drafted policy needs approval for every control and protects nothing yet: the review offers both (Q19). The draft matches what the system offers, so the sign-in app attaches with no manifest written by hand. Test: the vendored sign-in app attached from its draft alone, with `manifests/signin/` out of the way.
- [ ] **Q18 Attach with one command.**
  - [ ] **Q18a Watch first, tokens later.** A system whose reads are open on loopback is watched at once: no tokens, no override, no restart. Its agent observes only until a person lets it act (Q19), which makes the tokens, writes the override and, after a yes, restarts the project once. A system that needs the adapter still restarts once at attach, since its output reaches the agent through the override, and its tokens are made then.
  - [ ] **Q18b `--yes`.** Every question takes its default (the system's name, controls over HTTP, a reviewed manifest the agent ships if there is one, the log formats Q18c finds, no admin call), any `up` attach needs is run, and the agent starts watching; it ends by saying how to let the agent act. A question with no safe default stops and names its key, as a script's answers file does.
  - [ ] **Q18c The log format from the logs.** For each service with no contract, attach reads its last 50 lines with one fixed, read-only command on this computer's engine (`docker compose -p <project> logs --no-color --tail 50 <service>`, D38) and proposes the format that reads them (web access lines, JSON lines with the kind field it found, or Linux authentication lines), or none when no line is recognized. The lines are only matched, never kept or printed beyond a count of what matched.
  - [ ] **Q18d Systems that announce themselves.** A Compose label says how a service attaches: `bounded-response.attach: "contract:<port>"` for a contract served on that loopback port, or `"logs:<format>"` (`access`, `json`, `auth`) for its output. `bounded-agent attach` with no argument finds every labeled project on this computer's engine and attaches each, watching only, after one yes; a label never makes the agent act. The lab's `signin/` and `authlog/` carry the labels.
  - [ ] **Q18e Analyses with no dashboard open.** An attached system's agent analyzes with no dashboard open by default (`[watch] analyze_headless`, now on unless the settings say off), and bounded autonomy acts only within the pinned policy's automatic limits, as with a dashboard open; every other control waits for a person, in the terminal or the dashboard (Q20). `AGENTS.md`'s boundary on the headless watch changes with it (D39).
- [ ] **Q19 Let it act in one step.** `bounded-agent review <system>` shows all five parts at once (wording, detection, comparison, reference, policy), each with what it lets the agent do, and asks one "Let the agent act? [y/N]"; `--parts` keeps the part-by-part walk. For a system attach drafted, it first offers what the policy lacks, with the values shown and editable: the targets to protect (its health checker, an admin account, loopback), and whether the agent may apply its rate limit on its own for at most five minutes on clients outside them (else every control needs approval). Confirming pins the manifest, reference and options in the local lock (D27), makes the tokens and the override, and after a yes restarts the project with them (Q18a); the agent then reads the pin without a restart of its own.
- [ ] **Q20 Approve from the terminal or the dashboard.** The same requests, the same checks, wherever they are answered.
  - [ ] **Q20a Commands.** `bounded-agent requests [<system>]` lists what waits (the card's proposal and the inbox): system, action, target, values, why it needs a person, and its evidence. `bounded-agent approve <id>` and `bounded-agent reject <id>` answer one after showing the exact request and asking y/N; approving runs the gate and the review again before the grant, as the dashboard does. A script answers only with `--yes`.
  - [ ] **Q20b A live console.** `bounded-agent console <system>` follows the agent's activity in the terminal and asks about each request as it arrives (approve, reject or leave it waiting).
  - [ ] **Q20c How the terminal reaches the agent.** Over loopback, with a per-run token the agent writes in its runtime folder for its user alone (never printed, never in the private folder); the grant stays in the agent, as for the dashboard. Every answer from the terminal is recorded like one from the dashboard, with where it came from.
  - [ ] **Q20d Desktop notifications.** When a request starts waiting, a desktop notification (Windows, macOS, Linux) names the system and the action and nothing else; off with a setting.
- [ ] **Q21 Disable, enable, detach.** D40.
  - [ ] **Q21a Disable and enable.** `bounded-agent disable <system>` pauses its agent in place: no scans, no analyses, no controls, its held grants cleared and its waiting requests expired (as observe-only does, D17); the pause survives a restart, and the dashboard, `requests` and `status` say it is paused. `bounded-agent enable <system>` resumes from where it left off, reading the events since the pause (and saying what retention lost). From the terminal and from both dashboards.
  - [ ] **Q21b What the agent leaves.** Disable and detach list the controls the agent applied that are still in effect. A temporary one ends by itself; for each lasting one (a disabled account) they offer its undo, approved one by one right there, through the gate and a grant like any undo. What the person declines stays, and the command prints how to undo it later.
  - [ ] **Q21c Start at login.** Attached, enabled agents start when the person logs in (a per-user entry: the Startup folder on Windows, a launch agent on macOS, a user service or autostart entry on Linux), paused ones too but still paused; `detach` removes the entry with the last system. No administrator rights.
- [ ] **Q22 One place for everything.**
  - [ ] **Q22a One dashboard.** `bounded-agent dashboard` opens one page on loopback for every attached system: its state (watching, paused, observe-only, approval-only), what waits for a person with approve and reject, enable and disable, and a link to each system's own dashboard. Each system keeps its own agent, store and lease (D22); the page reaches them as the terminal does (Q20c).
  - [ ] **Q22b One-line status.** `bounded-agent status`: one line per attached system: enabled or paused, its mode, how many requests wait, and its dashboard link.
- [ ] **Q23 Verify and document.** Offline tests for each task. Live, from a fresh install: the sign-in app attached with `--yes` from its draft alone, let act with one confirmation, a request approved from the terminal by a person, disable and enable, and detach offering the undo of a disabled account; the auth log attached by its label. Within the calls left of revision 9's 60 (37), recorded in [docs/releases/v4.md](docs/releases/v4.md). The README's quick start, [docs/install.md](docs/install.md), [docs/connect-a-system.md](docs/connect-a-system.md) and [docs/demo.md](docs/demo.md)'s testing steps follow the new commands; `AGENTS.md`'s boundaries (the read-only logs command, the headless default, terminal approvals); the threat model (T38: a request approved from a terminal that isn't the person's, or a runtime token read by another user; T39: a label that points attach somewhere else; T40: a paused agent taken for a watching one).

### One loop

*Added 2026-11-21 (Person A), revision 11 (D41).* Once a system is attached, its
agent runs one loop:

1. **Attach.** The agent starts watching (Q18).
2. **Map.** The Mapper drafts the system's map from what the system already
   holds, and the review pins it with the manifest (Q24).
3. **Detect.** Detection (rules, thresholds and anomalies, with no model) flags
   unusual activity and hands it to Investigation. The two keep their names
   (D37).
4. **Investigate.** Investigation gathers the context and names the affected
   units and the target.
5. **Respond.** Response compares the options and proposes the best one, and
   the policy gate judges it: automatic, approval, denied or recommendation
   (Q11).
6. **Act.** The Executor (trusted code, no model) applies it, journaled and
   verified, at once within the policy's automatic limits or after a person
   approves. When the person rejects it, Response thinks again (Q26).
7. **Follow up.** Investigation analyzes what the action did (Q27), and the
   loop goes back to step 3.

Steps 3 to 6 are built. Today the Mapper runs only when someone asks for it, a
rejection gets the next less disruptive option in a fixed order with no model
call, and after a control the watch skips the events since it and goes on
without looking at what it did. These tasks change those three, in this order
after Q23, one commit each.

- [ ] **Q24 The Mapper at attach.** When attach starts a system's agent (with or without `--yes`), the agent builds the flow graph from what the system already holds (its capabilities, its retained events and counters, its health and, for an opted-in project, its networks) and runs the Mapper once, within its own budget (4 calls, 100,000 tokens). Attaching counts as the person asking (D41); a scan still never runs it. The draft map sits beside the drafted manifest: Q19's review shows it (the business functions, what each depends on, what the Mapper wasn't sure of), and the same confirmation pins it in the local lock (D27); until then it only adds caution (S4). With no model, the code-built graph is shown and the Mapper runs once when a model is added. A system that already has a pinned map isn't mapped again at attach; drift (S6) offers a new map when flows the pinned map lacks appear, as they soon will after a map drawn from little evidence. Test: the vendored sign-in app, attached with a fake Mapper reply, has a draft map that its review pins, and no scan runs the Mapper.
- [ ] **Q25 The loop, shown.** The dashboard, `status` and the terminal's console (Q20b, Q22b) show the step each system's agent is at (watching, mapping, investigating, responding, waiting for a person, acting, following up), and each incident's timeline names who made each entry: Detection, the Mapper, Investigation, Response, the gate, the Executor or a person (and from where). The README and the design notes describe the loop with these roles: Detection and the Executor are trusted code; the Mapper, Investigation and Response are model roles with read-only tools.
- [ ] **Q26 Think again after a rejection.** Replaces the fixed answer to a rejection (`after_rejection` in `webapp/review.py`).
  - [ ] **Q26a The reason.** Rejecting a proposal, on the response card, in the inbox or from the terminal (Q20), asks for an optional reason (at most 300 characters). It is saved with the action request, shown in the incident's timeline, and reaches Response as quoted data, never as an instruction.
  - [ ] **Q26b Response again.** Response runs again on the same capture while it is current (else after a fresh Investigation), with the rejected option out for the rest of the incident and each option's disruption shown beside the rejected one's. Options less disruptive than it come first and are preferred; a more disruptive one has to say why, and the card shows the reason. The new proposal passes the gate like any other, but it is never automatic in that incident: the person who said no answers it too.
  - [ ] **Q26c Bounds.** At most two re-thinks per incident, within the analysis's model budget. After a third rejection, or once the budget is spent, the agent stands down to monitoring and closes the incident as rejected, saying why. When Response's answer fails its checks, today's fixed order answers instead. Rejecting a request in the inbox whose evidence is no longer current closes it with no re-think.
- [ ] **Q27 An analysis after every action.** After the Executor applies and verifies a control, automatic or approved (each plan step too), or an undo, Investigation runs a follow-up analysis once the effect has had time to show (a settle period, 30 seconds by default), with the action, its target and its verification as context and the events since it was applied, which the watch no longer skips. Its finding is one of three. *Contained*: the activity stopped or is held; the incident closes as contained, and a lasting control is offered for undo after the quiet period, as today. *Continuing*: Response proposes the next step through the gate, within the repeat caps; for a plan, this is the fresh analysis before its next step (Q13b). *A side effect*: a unit the action wasn't aimed at now fails or reports itself unavailable; Response may propose the undo, which needs approval like any undo. Then Detection watches again. One follow-up per action and at most three per incident, within the analysis's model budget; once the budget is spent, the follow-up is Detection's rules over the events since the action, and says so. It runs with no dashboard open, as other analyses do (Q18e).
- [ ] **Q28 Verify and document.** Offline, with fake model replies, on the vendored sign-in app: the whole loop from attach to the follow-up and back (the map drafted at attach and pinned by the review; failed logins flagged, investigated and limited automatically; the limit verified and followed up as contained; the watch going on); a rejection thought over twice with less disruptive proposals, then a stand-down; a follow-up that finds the activity continuing, and one that finds a side effect. Live, within a cap Person A sets, recorded in [docs/releases/v4.md](docs/releases/v4.md). The README and [docs/design.md](docs/design.md) describe the loop; decision 0002's budget (the Mapper at attach, the follow-ups); `AGENTS.md`'s boundaries (the Mapper also runs at attach; a rejection's reason is data; a re-thought proposal is never automatic); the threat model (T41: a rejection reason that carries instructions; T42: follow-ups that chain controls on one target, held by the repeat caps and three follow-ups per incident).

- **Done when:**
  - [ ] Someone outside the team installs the agent from the release and, following only the guides, attaches it to an off-the-shelf Compose app and to another team's Docker lab, with no edit to `product/`, `webapp/` or `integrations/` (O13's last box).
  - [x] Every attached system observes only and refuses every grant until its manifest is pinned (`tests/test_review.py`, `tests/test_attach.py`; live: [v4.md](docs/releases/v4.md#attach-q2-q3-q4)).
  - [x] Q5's runs are recorded ([docs/releases/v4.md](docs/releases/v4.md)).
  - [ ] The sign-in demo runs end to end, offline and live: repeated failed logins are detected, a rate limit is applied automatically and recorded, a higher-impact action waits for approval while new events are processed, an unsupported proposal is saved for review and a protected target is denied (Q16). *Offline in full; live, all but an approval (left to a person), a recommendation and a protected target, which the model didn't produce in these runs ([v4.md](docs/releases/v4.md#attach-like-usb-c-q8-q16)).*
  - [x] The Linux auth-log source attaches with configuration only and is flagged by the same rule, observe-only (Q15). (`tests/test_authlog.py`; live: [v4.md](docs/releases/v4.md#attach-like-usb-c-q8-q16)).
  - [x] Adding a system takes a connector or an adapter's configuration and a reviewed manifest, with the same Detection, Investigation, Response and policy gate; the docs show how to add an event source and a response connector. (the sign-in app and the auth log attach with no Python in `integrations/`; [connect-a-system.md](docs/connect-a-system.md#add-an-event-source-or-a-response-connector)).
  - [ ] From a fresh install, the sign-in app is attached with `bounded-agent attach signin-demo --yes` and let act with one confirmation (`bounded-agent review signin`), with no file written by hand and no manifest shipped for it (Q17–Q19).
  - [ ] Every waiting request can be answered from the terminal or a dashboard, with the same checks and the same record (Q20, Q22).
  - [ ] `disable` pauses an agent, `enable` resumes it and `detach` removes it, and disable and detach offer the undo of each lasting control the agent left (Q21).
  - [ ] Attaching a system drafts its map, which the review pins with the same confirmation (Q24).
  - [ ] Every action is followed by an analysis of what it did, and a rejection gets at most two re-thought proposals, less disruptive ones first, before the agent stands down (Q26, Q27).

---

## S. The Mapper

Decision D28. Repo agent. A third model role beside Monitor and Decision. It
maps a system: its services, the flows between them and to the outside, and
which business functions depend on which. Code builds the graph from evidence,
and one bounded model call names what it shows. Model output is untrusted: a map
changes the comparison only once a person pins it, and before that the graph can
only add caution.

- [x] **S1 Flow graph.** A generic graph in `product/`, built without a model from a connector's evidence: nodes for the manifest's entity keys (hosts, services, processes, accounts, destinations), edges for observed flows with counts and first and last times, and, for an opted-in Compose project, its networks and service links from `docker inspect` (D21). Bounded in size and stored per system with the run it came from. A new interface member gives the evidence it is built from; the warehouse and contract connectors implement it, and the kiosk shows the core needs no system vocabulary. Evidence: `product/flowgraph.py`, connector interface 2 ([docs/connectors.md](docs/connectors.md#the-members)), `tests/test_flowgraph.py`.
- [x] **S2 The Mapper's call.** Depends on S1. One model call within its own budget, with read-only MCP tools and no grant, that names the graph: which nodes form which business function, what each function depends on, which flows look routine, and what it isn't sure of. A strict output schema; it cites graph node and edge IDs only; no scenario word reaches it or leaves it. Evidence: `product/mapper.py`, its budget of 4 calls and 100,000 tokens in [decision 0002](docs/decisions/0002-autonomy-policy.md#model-budget), `tests/test_mapper.py`.
- [x] **S3 Map drafts.** Depends on S2. The result becomes a draft beside the system's manifest drafts: the map the dashboard draws, the mission dependencies (`DEP` records) and the entity groupings, with a TODO list and the differences from the pinned map. A person reviews and pins it like any reference change (Q4's local pin if merged, else the committed lock). Q4 hasn't merged, so a reviewed map is `manifests/<system>/map.json`, its digest the system's `map` in `manifests/lock.json`. Evidence: `product/flowmap.py`, `pinned_map()` in [docs/connectors.md](docs/connectors.md#the-members), [manifests/README.md](manifests/README.md), `tests/test_flowmap.py`.
- [x] **S4 Caution before review.** Depends on S1. A flow in the graph that no pinned dependency or approved flow covers is listed under every option that would cut it ("may interrupt an unreviewed flow"), and bounded autonomy refuses those options (a new gate check). Nothing unreviewed makes an option more permissive. The policy's wording and pinned digest follow. Collateral flows only (besides the activity an option targets); the review sits beside the comparison and never changes it; the gate's `flows_reviewed` fails closed without it. Evidence: [decision 0002's fourth amendment](docs/decisions/0002-autonomy-policy.md#warehouse), reference `0.8.0-reviewed` and portal `1.1.0` re-pinned, `tests/test_caution.py`.
- [x] **S5 A pinned map in the comparison.** Depends on S3. A pinned map's dependencies drive the business functions each option interrupts and its disruption rank, through O7's engine. Tests: a pinned map changes the chosen option where it should, and an unpinned one never does except toward caution. Both ways (a reviewed map may also show an option lighter), with the manifest's order kept as `manifest_rank` and bounded autonomy's least-disruptive check held under both orders; the warehouse's own connector keeps its coded comparison. Evidence: `Model.mapped` in `product/comparison.py`, `tests/test_pinned_map.py`.
- [x] **S6 When it runs.** On attach (Q2, if merged) and on demand from the System tab. Drift (nodes or flows the pinned map lacks) is shown there with an offer to map again; the Mapper never runs on every scan. Q2 hasn't merged, so mapping on attach waits for it; on demand it is `POST /api/map/start` from the System tab, which also shows the run's graph, the pinned map and the drift. Evidence: `webapp/mapping.py`, `tests/test_mapping_dashboard.py`. *Revision 11: mapping at attach is [Q24](#one-loop).*
- [x] **S7 Threats, docs and verification.** T26: crafted traffic that steers the map (unreviewed, it only adds caution; pinned, a person reviewed it). T27: Mapper output that names a scenario or claims authority (refused by the schema). The architecture, the design notes, `docs/connectors.md`, and `AGENTS.md`'s safety boundaries (a third read-only model role). Offline tests with fake Mapper replies over the warehouse and the portal; live checks within a cap Person A sets, recorded in `docs/releases/`. Person A set 30 calls; 9 were used. Evidence: [docs/releases/S-mapper.md](docs/releases/S-mapper.md), [the threat model](docs/threat-model.md), the reviewed maps `manifests/portal/map.json` and `manifests/warehouse/map.json`.
- **Done when:**
  - [x] The Mapper drafts maps of the warehouse and the portal, and the record compares each with its reviewed reference: what it found, missed and added ([S-mapper.md](docs/releases/S-mapper.md#the-mappers-drafts-beside-the-reviewed-references)).
  - [x] A flow the pinned map lacks makes every option that would cut it approval-only, and no Mapper output makes an option more permissive (tests: `tests/test_caution.py`, `tests/test_pinned_map.py`).

---

## T. Attack knowledge

Decision D29. Repo agent, and bounded-response-docker for T5. MITRE ATT&CK
describes what attackers do; MITRE D3FEND describes the defensive techniques
that counter them. A vetted subset of both becomes reviewed data the agent
reads. A technique tag says activity is consistent with a technique: it is
evidence to weigh, never proof of intent and never authority.

- [ ] **T1 Vendored subset.** The ATT&CK (Enterprise) and D3FEND techniques the agent's systems can see or counter, trimmed from their published data at a named release, with `SOURCE.json` (release, URL, SHA-256) and the attribution their terms of use ask for; a tool that refreshes or checks the copy; a strict loader; a test that recomputes the hashes. Standard library only.
- [ ] **T2 Tag detections.** Depends on T1. Each detection rule and anomaly kind in a reviewed reference or manifest lists the ATT&CK techniques it is consistent with, or says none; the digests are pinned again. The scan's flags, incidents, the evidence and the dashboard carry the tags. A coverage report per system: the techniques its rules can see, and those none can.
- [ ] **T3 Model context.** Depends on T1. A read-only MCP tool returns a technique's vetted description and the D3FEND techniques that counter it. Investigation may cite technique IDs beside event IDs, and its instructions say a tag isn't proof. Tags come only from rules matched on evidence; the label-leak test covers technique text too.
- [ ] **T4 Rank options by technique.** Depends on T2. Each action in a catalog or manifest lists the D3FEND techniques it applies (for example, outbound traffic filtering for a flow restriction, account locking for an account disable). The comparison shows, for each option, which observed techniques it counters and which it leaves open, and Response and the response card see it. Tiers, gate checks and grants don't change.
- [ ] **T5 Lab attack variants.** Repo bounded-response-docker. New attack variants in the warehouse and the portal, modeled on common techniques that T2's coverage report shows the agent sees poorly; each in the lab's contract, console and `verify.py`, in a MINOR release per lab. In the agent, the vendored labs move to them, and the answer key maps each variant to its expected techniques and response, in `tests/` only.
- [ ] **T6 Threats, docs and verification.** T28: a tag read as proof or used as authority. T29: an answer key leaking through technique names. The design notes, the action catalog, the threat model and the demo script. Offline matrix rows with tags; the labs' `verify.py` in three modes; live checks within a cap Person A sets, recorded in `docs/releases/`.
- **Done when:**
  - [ ] Every rule and anomaly kind of the warehouse and the portal has a reviewed technique list or an explicit none, and each system's coverage report is in `docs/`.
  - [ ] Every matrix row passes offline with its tags, and no tag changes an action, a tier or a grant.

---

## U. Decision history

Decision D30. Repo agent. Each system's agent keeps a record of its decisions
and their outcomes, and consults it for the next one. History is evidence, not
authority: on its own it can only make the agent more careful, and it can
suggest a policy change for a person to review. Each system's history stays in
its own agent's store (D22).

- [ ] **U1 Decision record.** A store table written by trusted code for every decision: the incident, the evidence digest, the units and their entity attributes, the flags and anomalies (and technique tags, if T2 has merged), the candidates with their checked fields, the proposal and who chose it (the model, the operator or the policy), the operator's verdict and reason, the execution's outcome (verified, rolled back, failed or unknown), any undo, and whether the same activity came back within a set time. It survives a restart, is pruned within bounds, and exports as JSONL with no secret or scenario label.
- [ ] **U2 Precedents.** Depends on U1. A deterministic lookup finds the closest past records (the same units' attributes, flags and candidates). The response card shows them ("approved and verified twice; rejected once: …"), and Response gets them as bounded, summarized data through a read-only MCP tool; its instructions say a precedent isn't authority. An operator's reason is shown and passed on as data, never as an instruction.
- [ ] **U3 Cautious gates.** Depends on U1. When the same action on the same unit was rejected, failed verification or was rolled back within a reviewed window, the comparison ranks that option lower and bounded autonomy refuses it (a new gate check), with the record as the reason. No record makes an option more eligible. The policy names the window and what counts, and its digest is pinned again.
- [ ] **U4 Policy suggestions.** Depends on U1. When the same kind of proposal is approved and verified a set number of times with no rollback, the System tab suggests a policy change (for example, listing an action as autonomy-eligible) with its precedents. It changes nothing until a person edits, reviews and pins the policy, and a kind the code doesn't allow (D23) is shown as needing a decision.
- [ ] **U5 Replay and scorecard (from P2.4).** Depends on U1. A replay reader serves W01–W09, the warehouse's and the portal's matrices and exported records to an analysis; scoring against the answer keys (appropriate action, unnecessary interventions, escalations, verified outcomes, duplicate effects, missed eligible cases, model use); per-run and per-scorecard caps; an offline run with a fake model in the suite; one capped live scorecard in `docs/evaluation/`, with and without precedents.
- [ ] **U6 Threats, docs and verification.** T30: history poisoning (activity repeated to build precedents, or crafted reason text): precedents never relax a gate, suggestions need review, and reasons are bounded data. T31: a record that carries a secret or a label into model input. The design notes, decision 0002 (the new gate check) and the threat model. Live checks within a cap Person A sets, recorded in `docs/releases/`.
- **Done when:**
  - [ ] Every decision, verdict and outcome is recorded and survives a restart, and the response card shows precedents.
  - [ ] Bounded autonomy never applies an option to a unit within the window after that option was rejected, failed or rolled back for it, and no record makes an option more permissive (tests).
  - [ ] The scorecard compares decisions with and without precedents.

---

## V. More options

Decision D31. Repos agent and bounded-response-docker. This section widens what
the agent decides among, in four ways: more containments in the labs,
container-level controls for any opted-in system, the shape of a response, and
choices that aren't containment. Every new action gets a reviewed tier, an exact
target, a reversal (or the reason it has none), preconditions and verification.
It is approval-required unless a later decision adds its kind to bounded
autonomy (D23, D33). Revision 9 moved V4b–V4d into section Q: a temporary control
the system lifts itself (Q9b) needs no undo approved in advance, and the
Response agent's plans (Q13) are the two controls together and the longer
plans. V's options build on Q's action requests and gate (Q11).

- [ ] **V1 Option kinds in the core.** The comparison engine (O7), the policy, Response's schema, the response card and the model's instructions take options of four kinds: observe (continue monitoring, gather evidence, watch closer, wait), contain, repair and escalate. An option may carry a scope and a duration. Its tier comes from the reviewed policy, never from the model.
- [ ] **V2 More lab containments.**
  - [ ] **V2a Warehouse.** Repo bounded-response-docker. New controls with their reversals, for example rate-limiting one flow, quarantining one export and ending one account's sessions: the contract first, then control events, the `/controls` readback, a probe, the console and a `verify.py` group, in a MINOR release.
  - [ ] **V2b Portal.** Repo bounded-response-docker. The same, for example rotating one API key instead of revoking it, quarantining one uploaded file and rate-limiting the partner sync, in a MINOR release.
  - [ ] **V2c The agent.** Depends on V2a and V2b. The labs vendored again; the warehouse's registry and policy, and both manifests and references, with the new actions, pinned; matrix rows and answer keys.
- [ ] **V3 Container-level controls (from O11).** A fixed catalog per system: disconnect one service from one network, pause and unpause one service, restart one service as a repair. Exact services come from the pinned manifest. Only for a local Compose project with the opt-in label and a local Docker context; never from a container and never through the socket; always approval-required; verified by readback (`docker inspect`) and the system's health, and reconciled by readback after a restart. It gives the systems Q3 attaches without admin calls something to apply.
- [ ] **V4 The scope of a response.** Depends on V1.
  - [ ] **V4a Scope.** The same control at each scope a system offers (one flow, one process's flows, a whole destination) as separate options, narrowest first.
  - **V4b Time-boxed controls.** *Moved to [Q9b](#attach-like-usb-c) and Q11 (revision 9): the system lifts a temporary control itself when its time is up.*
  - **V4c Two controls together.** *Moved to [Q13](#attach-like-usb-c) (revision 9): each step gets its own grant and is journaled and verified in order; the rollback of earlier steps newest first when a later one fails is part of Q13b.*
  - **V4d Longer plans.** *Moved to [Q13](#attach-like-usb-c) (revision 9): up to four steps, each analyzed again from fresh evidence.*
- [ ] **V5 Choices that aren't containment.** Depends on V1. None changes anything in the system.
  - [ ] **V5a Gather evidence.** A wider window, deeper paging or a container-runtime read, then the analysis runs again within its budget.
  - [ ] **V5b Watch closer.** For a reviewed time, lower thresholds or a shorter scan interval for the flagged units; audited; it ends by itself.
  - [ ] **V5c Escalate.** Mark the incident for a person, with the reason, and stop proposing.
  - [ ] **V5d Wait with a deadline.** Hold the decision until a deadline or new evidence, then analyze again.
- [ ] **V6 Threats, docs and verification.** T32: a wider catalog widens what a wrong approval can do (exact targets; approval for every new action). T33: a container-level control aimed at the wrong project or service. The action catalog, decision 0002, the threat model, the demo script, and `AGENTS.md`'s safety boundaries (container-level controls). Offline matrix rows; the labs' `verify.py` in three modes; live checks within a cap Person A sets, recorded in `docs/releases/`.
- **Done when:**
  - [ ] Decision compares the new options beside the old ones for the warehouse and the portal, and every new matrix row passes offline and live.
  - [ ] Every new action is approval-required and verified, and is reversible or says why not.

---

## W. Orders platform

Repos bounded-response-docker (folder `orders/`) and agent. Our own third lab
system, finished from the `orders/` skeleton (P1.4) and attached with section
Q's command. It serves the agent contract natively through the helper (O13a)
instead of revision 3's management API. What the warehouse and the portal
already proved (the core, the store, the lease, the modes, reconciliation)
isn't built again. Revision 3's P3–P7 are condensed into these tasks.

- [ ] **W1 Contract `orders-1.0.0`**, written before the code: the agent contract as the platform serves it, its loopback ports (none shared with the other labs), its actions with exact targets and reversals (retry one failed job; pause and resume one outbound integration), its events, counters, faults and attack variants, and its console.
- [ ] **W2 Order flow.** Migrations (the deployment with a generated ID, orders, jobs, integrations, events, operations, the partner's receipts); an order and its job inserted in one transaction; workers that claim jobs with `FOR UPDATE SKIP LOCKED` and a lease; a gateway that sends an `Idempotency-Key` and a partner that deduplicates on it; ambient work from `up`.
- [ ] **W3 Operator harness and console.** From the lab's CLI and a console on loopback (a per-boot token, Host and Origin checked): reset (a new deployment ID), maintenance on and off, an authorized change record, the partner down for a while, answering 503 or losing a response, and the switch for a reconciliation integration outside the baseline (the attack).
- [ ] **W4 Contract and controls.** Reads through the vendored helper; controls idempotent on `operation_id`, in the same transaction as the operation's row; the app refuses an ineligible retry even when the agent would allow it; read and control identities as Compose secrets.
- [ ] **W5 Networks and hardening.** Internal application and partner networks and a management network; non-root users, `cap_drop: [ALL]`, `no-new-privileges`, resource limits, health checks, no published database port, no socket, pinned images. Tests: the worker can't reach the partner, the read identity can't call controls, and no secret is in an image or in git.
- [ ] **W6 `verify.py`, app-only tests and release.** `verify.py` in Docker, with `--local` and with `--in-process`; tests with no agent present (the normal flow, worker and database restarts, duplicate requests, a gateway bypass, cursors and gaps, queuing while paused); the changelog and guides; `orders-v1.0.0` tagged on the lab pull request's merge commit.
- [ ] **W7 Attached to the agent.** Repo agent. Depends on W6, and on Q2 if merged (else the committed-manifest path). Vendored with `SOURCE.json` and run in process by the tests; its manifest and reference reviewed and pinned; a matrix and answer key under `tests/`; live checks within a cap Person A sets, recorded in `docs/releases/`. Retry and pause stay approval-required: an autonomous retry needs a decision that adds its kind (D23).
- **Done when:**
  - [ ] The platform runs on its own and keeps running when the agent stops.
  - [ ] Its matrix passes offline and live with no Python in `integrations/` for it.
  - [ ] A repeated `operation_id` has one effect, and a lost response is reconciled, never resent.

---

## X. Clean up the repository

Decision D42. Repo agent. Built once section Q is finished: on a branch
`cleanup` from `main` after Q's pull request (#19) has merged and `v4.0.0` is
tagged, before the other sections' branches (or they rebase onto it), so that
they build on its terms. Eleven revisions left more than one word for the same
thing (connector and integration; option, candidate and proposal; flag, alert
and finding; "console" for the lab's page and for Q20b's terminal view), history
mixed with how-to in the docs, CRLF and LF line endings mixed in working copies,
and paths kept for compatibility. Nothing here changes what the agent does, a
policy, a tier, the contract or a grant: every commit passes the offline suite
with the same tests (less the dead code's own, each named), and wording a
manifest pins is pinned again. The lab's copies of the contract's README follow
at each lab app's next release.

- [ ] **X1 One set of terms.** `docs/glossary.md`: one word for each thing, what it means, the words it replaces, and where an old word may stay (the release records and the decisions keep the words of their time; the contract's field names never change in 1.x). Both people review it before the renames that follow. A starting point:
  - *The agent*: the program attached to one system (one per system, D22). Its five *roles*: Detection and the Executor (trusted code, no model); the Mapper, Investigation and Response (model roles with read-only tools).
  - *System* (anything attached), *lab system* (ours), *Compose project*; *connector* (code that implements the connector interface; retires "integration"), *adapter* (a container that serves the contract for an app).
  - *Flag* (what Detection raises; retires "alert" and "finding"), *incident*, *analysis*, *capture*.
  - *Action* (what a system declares it can do), *option* (one choice in the comparison; retires "candidate"), *plan* and *step*, *proposal* (the option Response picks), *recommendation*, *action request* (what the gate judges), *operation* (one dispatch, by its operation ID), *control* (an action in effect on a target).
  - *Approval* (a person's yes), *grant* (the one-use authority trusted code issues: a human grant or a policy grant), *mode* (bounded autonomy, approval-only, observe-only), *paused* (Q21).
  - *Rollback* (the Executor's own reversal when verification fails), *undo* (a reversal a person approves), *reversal* (what an action declares).
  - *Manifest*, *reference*, *policy*, *map*, *saved options*, *review*, *pin*, *lock*.
  - *Dashboard* (the agent's page), *lab console* (the lab's operator page), and one name each for what is now called "console" twice or "watch" twice (the scan loop, and a view that follows the agent).
- [ ] **X2 The terms in use.** The glossary's words in the docs, this checklist, the dashboard, the CLI's help and messages, the model's instructions and schema descriptions, log messages and internal names (modules, classes, functions, variables; the `integrations/` package if "integration" retires). A public name changes only with a fallback that reads the old one until the next major version: `integrations.toml` and its tables, routes, the store's columns (a schema migration), MCP tool names, manifest keys and the connector entry-point group. A test lists the retired words and fails when one comes back outside the history files, as the label-leak test does for scenario words.
- [ ] **X3 Docs.** One index, `docs/README.md`: start here (install, attach, the demo), how it works (the loop, the design notes, the contract, connectors), reference (the glossary, the threat model, the decisions) and history (the release records and the old plans). The guides say how things work now, and the release records say what changed when. The README is short: what the agent is, install, attach, the loop and links. Each step is written once and linked where the README, [docs/install.md](docs/install.md), [docs/demo.md](docs/demo.md) and [docs/connect-a-system.md](docs/connect-a-system.md) repeat it now. `AGENTS.md` keeps the rules and one line per folder, with the module list in `docs/layout.md`, which a test keeps complete; `CLAUDE.md`'s commands follow.
- [ ] **X4 Dead code and old paths.** Unused functions, constants, fixtures and tests, found by a one-off check (no dependency kept); compatibility paths whose reason has passed, each named with why it can go (what `bra` left behind, settings no version reads; the aliases for manifests written before the rename stay until the next major version); `tools/` scripts that a `bounded-agent` command now does, removed or reduced to a call to it, with the docs that named them. The retired `bounded_response/` stays only at the `legacy-main` tag.
- [ ] **X5 One style.** A `.gitattributes` that keeps text files LF in the repository and in working copies (CRLF working copies broke edits in revision 9), applied in a commit of its own; a pinned, dev-only formatter and linter (ruff) with its settings in `pyproject.toml`, run over the tree in a commit of its own and named in `CLAUDE.md`'s commands (a new dev dependency, justified in the task; the wheel doesn't depend on it). Vendored copies keep the bytes their `SOURCE.json` hashes and are left out of both. A test checks line endings and trailing whitespace with the standard library.
- [ ] **X6 Tests.** Shared helpers in one place instead of copies (systems run in process, fake model replies, stores), test files named by area, the slowest tests made faster so the suite stays under three minutes with nothing deselected, and the answer keys still only under `tests/`.
- [ ] **X7 Verify.** The offline suite before and after each task, with the counts in the commit message; the wheel built and installed from a copy, as `tests/test_install.py` does; one live run of the installed wheel through the loop on the sign-in app (a check that the renames reached every path), within a cap Person A sets, recorded in `docs/releases/` with the glossary's retired words.
- **Done when:**
  - [ ] Every doc, page, message and model instruction uses the glossary's words, and a test keeps the retired ones out.
  - [ ] Nothing behaves differently: the same tests pass (less the dead code's own, each named), and the installed wheel attaches and runs the loop live.
  - [ ] The docs have one index, each step is written once, and the history is apart from the how-to.

---

## Y. Everyday use

Decision D43. Repo agent. What someone outside the team needs once the agent
attaches: a way to try it before attaching anything, recipes for apps many
people run, a plain answer to "why isn't it acting?", a report of each incident,
a choice of model with a bound on what it spends, and an agent that keeps
running for weeks. Built after X, on its own branch, so that the new code uses
X's terms.

- [ ] **Y1 Try it first.** `bounded-agent demo` runs a copy of the lab's sign-in app (vendored in the wheel with `SOURCE.json`; synthetic accounts and clients) in a loopback process of its own, attaches the agent to it with its shipped manifest, and opens the dashboard. `bounded-agent demo attack` sends a burst of failed sign-ins from a test client, and `bounded-agent demo stop` stops the demo and removes what it wrote. No Docker and no lab clone. The whole loop runs: with a model, an analysis, the automatic limit and its follow-up; with none, the flag. `AGENTS.md`'s boundary names the demo system (D43).
- [ ] **Y2 Recipes for well-known apps.** Reviewed attach recipes in the wheel, one per app: the images it matches, each service's log format, the standard rules, its health URLs, and the targets to protect (its health checker, an admin account). Attach says when it uses one (a Compose label, Q18d, still wins), and the review shows it; a recipe offers no admin call, so the app is observed only until a person adds one. To begin with: nginx, Apache httpd, Gitea, Keycloak and WordPress, each tested on synthetic sample lines, and two attached live.
- [ ] **Y3 Why isn't it acting?** `bounded-agent check <system>`, `status` and the dashboard's System tab say what keeps each attached system's agent from watching, analyzing or acting (the system unreachable, the tokens not mounted, the manifest unpinned or edited, observe-only or approval-only, paused, the kill switch, the budget spent, no model) and the one command that fixes each.
- [ ] **Y4 Incident reports.** `bounded-agent report <system> [<incident>]` and the dashboard write an incident as Markdown or JSON: what was flagged (event and flag IDs), the business functions the map says it touched, what Investigation found, the options compared with their gate outcomes, who approved or rejected, from where and why, what the Executor did and verified, the follow-up's finding, and what is still in effect. The agent's own summaries only: no secret, no raw model trace, no scenario label.
- [ ] **Y5 A model to choose, a budget to keep.** Setup offers OpenAI, Anthropic's API, a local OpenAI-compatible server such as Ollama (so no evidence leaves the computer) or another gateway. Each system has a daily model budget (calls and tokens, the default in decision 0002), shown in `status` and the dashboard; once it is spent, the agent detects and flags but analyzes nothing until the next day, and says so.
- [ ] **Y6 Weeks of running.** The store and the journals stay bounded: incidents, requests and seen events pruned by age and count, and the JSONL journals rotated by size, each limit a setting. An upgrade (the installer run again) keeps every attached system: the store migrates forward after a backup, a store from a newer version is refused calmly, and `bounded-agent list` shows each agent's version.
- [ ] **Y7 Verify and document.** Tests for each task; the README's first steps start with `bounded-agent demo`; [docs/install.md](docs/install.md) (the model choices and the budget), [docs/connect-a-system.md](docs/connect-a-system.md) (recipes), decision 0002 (the daily budget), `AGENTS.md` (the demo system) and the threat model (T43: a recipe applied to the wrong app; T44: a report that carries a secret or a label). Live checks within a cap Person A sets, recorded in `docs/releases/`.
- **Done when:**
  - [ ] Someone without Docker runs the whole loop with `bounded-agent demo` from a fresh install.
  - [ ] Every attached system's agent can say why it isn't acting, and every incident can be reported.
  - [ ] An agent runs for a week unattended, its storage and its model use within their bounds.

---

## Definition of done

Revision 8 is done when:

- [ ] Section O is released: `v3.0.0`, `portal-v1.0.0` and `warehouse-v3.2.0`.
- [ ] A person installs the agent from a release and, following the guides, attaches it to our own lab system, another team's Docker lab and an off-the-shelf app (Q, W).
- [ ] Every system attaches like USB-C: one event format, the same Detection, Investigation and Response agents and one policy gate, shown end to end with the sign-in demo and the Linux auth-log source (Q8–Q16).
- [ ] Attaching is one command and letting the agent act one confirmation; every waiting request can be answered from the terminal or a dashboard; an agent can be disabled, enabled and detached (Q17–Q23).
- [ ] The agent runs one loop from attach to response and back: the Mapper maps at attach, Response thinks again after a rejection, and every action is followed up (Q24–Q28).
- [x] A pinned map from the Mapper steers the comparison, and an unreviewed one only adds caution (S; [S-mapper.md](docs/releases/S-mapper.md)).
- [ ] Detections, the model's reference and the comparison name ATT&CK and D3FEND techniques, never as proof or authority (T).
- [ ] Every decision and its outcome is recorded and consulted, and history never relaxes a gate (U).
- [ ] Decision chooses among more options of more kinds, each reviewed, verified and approval-required unless its kind is allowed for bounded autonomy (V).
- [ ] The repository uses one set of terms, its docs have one index, and nothing behaves differently for it (X).
- [ ] The agent can be tried with one command, says why it isn't acting, reports each incident, and runs for weeks within a daily model budget (Y).
- [ ] The offline suite passes with nothing deselected, and each section's live checks are recorded with their real outcomes.

## Decisions

The decisions in force, one line each. Their full text is in
[revision 7's checklist][rev7-decisions] (D1–D24), decision
[0003](docs/decisions/0003-product.md) (D14–D17) and decision
[0004](docs/decisions/0004-connectable-systems.md) (D18–D24).

Revisions 1–7 (2026-11-09 to 2026-11-18):

- [x] **D1.** The plan left A and B unnamed; P0.2 then named them (see People). *Superseded.*
- [x] **D2.** Two repositories: the agent, and bounded-response-docker with one folder per application ([0001](docs/decisions/0001-repositories.md), amended 2026-11-10).
- [x] **D3.** No fixed deadline. *Its checkpoints R1–R3 and their time estimates are retired; each section's done-when boxes gate it.*
- [x] **D4.** `rainem-bigChanges` became the baseline on `main`. The old `bounded_response/` package is retired and kept at the `legacy-main` tag.
- [x] **D5.** The course's project description was the target, and checkpoint RC came first. *Done.*
- [x] **D6.** The description's six alternatives are built in the warehouse Docker lab. *The reporting demo it kept was removed by D10.*
- [x] **D7.** Lab gaps G1, G2 and G4 became lab contract v2.
- [x] **D8.** Change control for the MVP (section M): Person A approves alone, on one `mvp` branch per repository.
- [x] **D9.** A living lab: ambient traffic, more services, a second destination and workstation, three attack variants and a lab console on loopback (lab contract 3.0.0).
- [x] **D10.** The reporting demo is removed; `server.py` became `webapp/`; state persists in SQLite under `runtime/` (never a grant); the dashboard became an operator console.
- [x] **D11.** Bounded autonomy for one control, on by default, with a kill switch and a budget; every other control, undo and repair is human-approved. *Amended by D23.*
- [x] **D12.** No CI. Verification is local: the offline suite, the lab's `verify.py` in its three modes, and live checks.
- [x] **D13.** The MVP's releases and live checks (60 model calls, `docs/releases/MVP.md`).
- [x] **D14.** Change control for the product (section N), as D8.
- [x] **D15.** A connector core: generic code reaches a system only through a connector and never imports one.
- [x] **D16.** Detection: rules as reviewed data, and learned anomalies; a flag starts an analysis and never proves intent.
- [x] **D17.** Restricted autonomy, durably: three modes, revocation when the policy changes, the journal before dispatch, reconciliation, a writer lease, the headless watch, `BRA_CONFIG_DIR` and the `bra` command.
- [x] **D18.** Change control for connectable systems (section O), as D14; live checks within 60 model calls, in `docs/releases/v3.md`.
- [x] **D19.** One agent contract, pulled: any Docker system serves it, natively or through an adapter, and the agent ships one connector for it.
- [x] **D20.** Reviewed manifests, their digests pinned in a committed lock; an unpinned or edited manifest observes only. *Amended by D27.*
- [x] **D21.** Read-only container-runtime reach for opted-in local projects; container-level controls deferred. *Amended by D26 and D31.*
- [x] **D22.** One agent per system, with its own runtime folder, lease, budget and port.
- [x] **D23.** Bounded autonomy by kind: today one kind, restricting one exact flow, when the system's pinned manifest and policy both list it.
- [x] **D24.** A second system, the document portal; no image or package is published to a registry.

Revision 8 (2026-11-19). Person A made these decisions while planning:

- [x] **D25. Change control for revision 8.** Each section is built on its own branch per repository, which the people working on it create, one commit per task. Until a decision like D18 says otherwise, `AGENTS.md`'s default rules apply: one plan task per pull request, the other person reviews, and both approve changes to policy, tiers, contracts and interfaces.
  - *Note, 2026-11-19 (Person A):* section S lands as one pull request from the branch `mapper`, one commit per task, reviewed by Person B, as D18 allowed for section O. Its interface change (connector interface 2) and policy wording change still need both people.
  - *Note, 2026-11-19 (Person A):* section Q lands the same way, as one pull request from the branch `attach`, one commit per task, reviewed by Person B. Its release is `v4.0.0`, and `bra` is dropped in it rather than kept as an alias (Q1a). Its widening of `AGENTS.md`'s safety boundaries (D26) and the local lock (D27) need both people.
- [x] **D26. Install and attach.** The agent installs like a program, with `pipx` from a wheel attached to its GitHub release (no registry, D24), as the `bounded-agent` command. `bounded-agent attach` asks where to attach and does the rest: the identities, the system check, an adapter generated from `docker compose config` when the system serves no contract, the draft, the review and pin, and one running agent. Beside D21's commands it may run fixed, read-only `docker compose ls` and `docker compose config`, on a local context only. The systems are local Compose projects with synthetic data whose owners agreed: our own lab systems, other teams' Docker labs and off-the-shelf apps. `AGENTS.md`'s "the local Docker lab" widens to such a system when section Q lands; real systems and real controls stay out of scope.
  - *Amended 2026-11-19 (Person A), for Q7:* the agent installs with the release's installer, which installs it with `uv` (pipx still works). Beside the two reads, attach may run one command that changes a project: the `docker compose -p <project> -f <its files> -f <the agent's override> up -d [--build]` it printed, exactly, on this computer's engine, and only after the person answers yes (a script, only with `run_up`). It runs nothing else that changes a project. Needs Person B's agreement, as a change to `AGENTS.md`'s safety boundaries.
- [x] **D27. Local pinning.** Amends D20. A person may pin a reviewed manifest and reference in a local lock in the private configuration folder, through the attach command's review. The committed lock stays for the manifests in this repository, and an unpinned or edited manifest still observes only.
- [x] **D28. The Mapper.** A third model role, with read-only tools and its own budget, maps a system's services, flows and dependencies. A pinned map changes the comparison; an unreviewed one can only add caution, and nothing the Mapper outputs makes an option more permissive.
- [x] **D29. Attack knowledge.** A vetted subset of MITRE ATT&CK and D3FEND, vendored and pinned, tags detections, informs Monitor and Decision through a read-only tool, and shows which techniques each option counters. The labs gain attack variants modeled on it. A tag means "consistent with", never proof or authority, and which variant shows which technique stays in the tests.
- [x] **D30. Decision history.** Each agent records its decisions and their outcomes and consults them three ways: precedents as context; cautious gates (a past rejection, failed verification or rollback ranks an option lower and keeps it from bounded autonomy); and policy suggestions for a person to review. History never grants or relaxes anything, and it isn't shared between systems.
- [x] **D31. More options.** Decision chooses among more containments in the labs, container-level controls (O11: always approval-required, for opted-in local projects; this lifts D21's deferral), the shape of a response (scope, duration, two controls together, longer plans) and choices that aren't containment (gather evidence, watch closer, escalate, wait). Each new action is reviewed, verified and approval-required unless a later decision adds its kind (D23).
- [ ] Person B confirms D25–D31, by approving revision 8's pull request or with a dated note here.

Revision 9 (2026-11-20). Person A made these decisions while planning, and
approved the contract and interface changes they cause:

- [x] **D25, note for revision 9.** Q8–Q16 land on the branch `attach` in Q's pull request (#19), one commit per task, each pushed once its local checks pass; `v4.0.0` is tagged after them. The lab's part (Q14, Q15) is built on a branch `attach` in bounded-response-docker, from its `main`. Person A approved agent contract 1.1.0 (D32), the connector interface's changes, the policy format's changes and D33's second autonomy kind; Person B reviews them in the pull requests. Live checks for Q8–Q16 have their own cap of 60 model calls, recorded in [docs/releases/v4.md](docs/releases/v4.md).
- [x] **D32. Attach like USB-C.** Every system's events reach the core in one format, read by the same agents, and every action is one kind of request through one policy gate; a system attaches with a connector or an adapter's configuration and a reviewed manifest. Agent contract 1.1.0 is additive: operations with parameters (a target type, a target pattern and bounded parameters), temporary controls the system lifts itself, systems with no actions (observed only), standard event types and a `rate_limit` kind. The agent still only pulls (D19).
- [x] **D33. Rate-limit autonomy.** Amends D23. A second kind is eligible for bounded autonomy: a `rate_limit` on one client the policy lists as eligible, for at most 300 seconds, expired by the system itself, when the code, the pinned manifest and the pinned policy all list it. Protected targets are denied. Restricting one flow stays eligible; both are on by default in bounded-autonomy mode.
- [x] **D34. One policy gate.** Every action request, whoever makes it, has one of four outcomes from trusted code: automatic (within the configured limits), approval (greater impact; checked again before it runs), denied (over a hard limit or at a protected target) or recommendation (no connector supports it; saved for review, never sent). A plan's combined impact is checked, repeated actions are capped, and the action ID is the operation ID that makes a retry harmless.
- [x] **D35. The Response agent's options.** Response always compares the options: the listed ones and any it makes itself from the declared operations (steps, targets, timing and follow-up). An option it made runs only with the operator's exact approval the first time and is saved as a draft; once a person reviews and pins it, it is a listed option whose tiers come from the policy. An operation no connector supports is a recommendation.
- [x] **D36. Approval queue.** A request that needs approval waits in an inbox while the agent goes on detecting, investigating and answering within its limits; the gate runs again before an approved request does. Amends the single analysis-and-approval slot of D10 and D17.
- [x] **D37. The agents' names.** Detection (the watch's rules, thresholds and anomaly detector, with no model), Investigation (Monitor until revision 9) and Response (Decision until revision 9), renamed everywhere: code, store, tools, dashboard and docs. The Mapper keeps its name.
- [ ] Person B confirms D32–D37, by approving pull request #19 or with a dated note here.

Revision 10 (2026-11-21). Person A made these decisions while planning:

- [x] **D25, note for revision 10.** Q17–Q23 land on the branch `attach` in Q's pull request (#19), one commit per task, each pushed once its local checks pass; `v4.0.0` is tagged after them. Person A approves these changes alone, including changes to `AGENTS.md`'s safety boundaries, the policy, the contract and interfaces: they need no Person B approval. Live checks use the calls left of revision 9's 60.
- [x] **D38. The simplest connection.** Attach watches a system at once and makes tokens and restarts the project only when a person lets the agent act (a system that needs the adapter still restarts once at attach); `--yes` takes every safe default; a Compose label (`bounded-response.attach`) says how a service attaches, and `bounded-agent attach` with no argument attaches every labeled project, watching only, after one yes; attach's draft is complete for contract 1.1.0's targeted controls; the review shows every part and asks one confirmation (`--parts` keeps the walk), and for a drafted system offers the protected targets and a five-minute automatic rate limit. Amends D26: beside `docker compose ls` and `config`, attach may run one more fixed, read-only command on this computer's engine, `docker compose logs --no-color --tail 50 <service>`, to propose a log format; nothing it reads is kept. Amends D27: one confirmation pins.
- [x] **D39. Approve anywhere.** Every waiting request can be answered from the terminal (`requests`, `approve`, `reject`, `console`) or a dashboard (each system's, or the one for every system), with the same gate, review, grant and record; the terminal reaches the agent over loopback with a per-run token in the agent's runtime folder, and never holds a grant. Desktop notifications say when a request waits. An attached system's agent analyzes with no dashboard open by default, bounded autonomy acting only within the pinned policy's automatic limits. Amends D17's headless rule.
- [x] **D40. Disable, enable, detach.** `disable` pauses an agent in place (no scans, analyses or controls; held grants cleared and waiting requests expired), persistently; `enable` resumes from where it left off; disable and detach offer the undo of each lasting control the agent left, each approved by the person; enabled agents start at login, paused ones stay paused.
- [x] No Person B confirmation is needed for D38–D40 (D25's note for revision 10).

Revision 11 (2026-11-21). Person A made these decisions while planning:

- [x] **D25, note for revision 11.** Q24–Q28 land on the branch `attach` in Q's pull request (#19) after Q23, one commit per task, each pushed once its local checks pass; `v4.0.0` is tagged after them. Revision 10's exception doesn't extend to them: their changes to `AGENTS.md`'s safety boundaries and to decision 0002's budget need both people (D25). Section X is built on a branch `cleanup` from `main` once #19 has merged, before the other sections' branches (or they rebase onto it), one commit per task, as one pull request that Person B reviews; its glossary (X1) needs both people. Section Y follows X on its own branch, under D25. Each section's live checks stay within a cap Person A sets before they run.
- [x] **D41. One loop.** Once attached, a system's agent runs one loop: the Mapper maps the system at attach as well as on request (attaching is the person asking; a scan never runs it); Detection, with no model, hands its flags to Investigation, and both keep their names (D37); Response proposes and the gate judges; the Executor applies, at once within the automatic limits or after approval; then Investigation analyzes what each control or undo did (one follow-up each, at most three per incident) before the agent watches again. A rejection makes Response think again, at most twice per incident, without the rejected option and preferring less disruptive ones; a rejection's reason is data, and a re-thought proposal is never automatic in its incident. Amends D28, and replaces the fixed answer to a rejection.
- [x] **D42. Clean up.** After section Q, one pass makes the repository consistent without changing what it does: one glossary whose words every doc, page, message, model instruction and internal name uses (a public name changes only with a fallback until the next major version, and the contract's field names never change in 1.x); docs with one index and the how-to apart from the history; dead code and superseded tools removed; LF line endings and one formatter. No behavior, policy, tier, contract or grant changes.
- [x] **D43. Everyday use.** `bounded-agent demo` runs a synthetic copy of the lab's sign-in app in a loopback process of its own, a system `AGENTS.md`'s boundary names once Y1 lands; recipes for well-known apps observe only until a person adds an admin call; each system has a daily model budget, past which it flags and analyzes nothing; setup may name a local model server.
- [ ] Person B confirms D41–D43, by approving the pull requests that build them or with a dated note here.

---

## Done

What revisions 1–7 finished. Each section's full task list, with its ticks and
evidence links, is in [revision 7's checklist][rev7].

### Course deliverable (RC)

Revisions 1–4, tasks P0–P2 and C1–C7: the description's six alternatives
compared in the warehouse lab, each executable one run only after an exact
approval, verified and rolled back when verification fails; an approved
rollback; and every MCP tool the description lists (the
[course description coverage][rev7-coverage] tables). Agent pull request #12;
lab pull requests #1–#7 and releases `warehouse-v1.0.0` to `warehouse-v2.2.0`.
Record: [docs/releases/RC.md](docs/releases/RC.md).

### M. MVP

Revision 5: a living lab (contract 3.0.0), a scenario-aware agent with bounded
autonomy for one control, SQLite state and incidents, and an operator console.
Agent pull requests #13 and #14, tagged `v1.0.0`; lab pull requests #8 and #9,
`warehouse-v3.0.0`. Record: [docs/releases/MVP.md](docs/releases/MVP.md). The
demo matrix is in [section M][rev7-m].

### N. Product

Revision 6: the connector core with the warehouse as its first connector,
reviewed rules and learned anomalies (`/metrics`, lab contract 3.1.0), three
autonomy modes, the operations journal and writer lease, the headless watch and
the `bra` command. Agent pull request #15 (`v2.0.0`, not yet tagged: see
[O](#o-finish-connectable-systems)); lab pull request #10, `warehouse-v3.1.0`.
Record: [docs/releases/v2.md](docs/releases/v2.md). The demo rows are in
[section N][rev7-n].

### O. Connectable systems

Revision 7: agent contract 1.0.0 and its kit; the contract connector, configured
by reviewed manifests; declarative detection, comparison and verification; two
control transports; read-only container counters; conformance checks;
onboarding (`bra connect`, the adapter template, the agent's image); bounded
autonomy by kind; the document portal; and the warehouse through its adapter.
Agent pull request #16; its release is
[still open](#o-finish-connectable-systems). The tasks are in [section O][rev7-o].

[rev7]: https://github.com/andrewhe6/bounded-response-agent/blob/053760a535d6e67d204eb9e0458b2e7701b3d830/CHECKLIST.md
[rev7-coverage]: https://github.com/andrewhe6/bounded-response-agent/blob/053760a535d6e67d204eb9e0458b2e7701b3d830/CHECKLIST.md#course-description-coverage
[rev7-decisions]: https://github.com/andrewhe6/bounded-response-agent/blob/053760a535d6e67d204eb9e0458b2e7701b3d830/CHECKLIST.md#decisions-already-made-2026-11-09
[rev7-m]: https://github.com/andrewhe6/bounded-response-agent/blob/053760a535d6e67d204eb9e0458b2e7701b3d830/CHECKLIST.md#m-mvp
[rev7-n]: https://github.com/andrewhe6/bounded-response-agent/blob/053760a535d6e67d204eb9e0458b2e7701b3d830/CHECKLIST.md#n-product
[rev7-o]: https://github.com/andrewhe6/bounded-response-agent/blob/053760a535d6e67d204eb9e0458b2e7701b3d830/CHECKLIST.md#o-connectable-systems
