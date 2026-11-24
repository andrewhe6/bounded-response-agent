# Plan checklist

Progress on the project plan, **revision 12 (2026-11-21)**. This checklist is the plan of record. It lists
only open work: what is finished is summarized under [Done](#done). The full task lists of revisions 1–7 are
in [revision 7's checklist][rev7], and those of sections Q and S in [the checklist that section Q merged
with][q-full].

The course deliverable (checkpoint RC), the MVP (section M, `v1.0.0`), the product (section N), connectable
systems (section O), the Mapper (section S, agent pull request #18) and attaching to any system (section Q,
agent pull request #19, merged 2026-11-22) are built. Section O's and section Q's releases are still open.
Section X cleans up the repository; the other sections build on its words.

| Section | What it adds | Repositories |
| --- | --- | --- |
| [O. Finish connectable systems](#o-finish-connectable-systems) | The lab release, the live checks and the tags | both |
| [Q. Attach to any system](#q-attach-to-any-system) | Built. Its release and its last checks are open | both |
| [T. Attack knowledge](#t-attack-knowledge) | MITRE ATT&CK and D3FEND: detections tagged with techniques, a reference for the model, options ranked by what they counter, lab attacks modeled on them | both |
| [U. Decision history](#u-decision-history) | A record of every decision and its outcome, consulted for the next one, and a replay scorecard | agent |
| [V. More options](#v-more-options) | More controls, container-level controls, the scope of a response, and choices that don't apply a control | both |
| [W. Orders platform](#w-orders-platform) | Our own third lab system, attached with section Q's command | both |
| [X. Clean up the repository](#x-clean-up-the-repository) | One glossary of the project's words, used everywhere; docs with one index; dead code removed; one style. Nothing behaves differently | agent |
| [Y. Everyday use](#y-everyday-use) | Try it with one command, recipes for well-known apps, why it isn't acting, incident reports, a choice of model with a daily budget, and weeks of running | agent |
| [Z. Reliability and safety gaps](#z-reliability-and-safety-gaps) | What a review of every doc against the code found missing: a flag with no answer, reach that differs by place, the MCP endpoint's token, undo, and the rest of a long run | both |

Section letters P and R are skipped: older commits and records use P0–P7 and R1–R3 for revision 3's tasks
and checkpoints. Section S is built.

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
| agent | `andrewhe6/bounded-response-agent` | The core, the connectors, the contract kit, the dashboard, the manifests and the evaluation |
| bounded-response-docker | `andrewhe6/bounded-response-docker` | The lab systems, one folder each: `warehouse/`, `portal/`, `signin/`, `authlog/`, and `orders/` (a skeleton until section W) |

The app folders share no code. Each has its own Compose project, contract,
`CHANGELOG.md` and `<app>-vX.Y.Z` tags, and their host ports never overlap.

## Order of work

1. [O. Finish connectable systems](#o-finish-connectable-systems): the lab release, the live checks and the
   tags.
2. [X. Clean up the repository](#x-clean-up-the-repository), on the branch `cleanup` from `main`, before the
   other sections' branches (or they rebase onto it), so that they build on its words and its fixes.
3. [Q's release](#q-attach-to-any-system), `v4.0.0`, on the merge commit of section X's pull request.
4. Then any section, each on its own branch. The links between sections are soft: U1 records T2's tags, and
   V3 gives the systems that attach through an adapter something to apply. A suggested order: T first (the
   others build on it), then U, then V and W, which need lab releases. Y builds on X's words. Z's tasks stand
   alone: Z1 and Z3 first.

---

## O. Finish connectable systems

Section O's code merged in agent pull request #16 (squash commit `053760a`,
2026-11-19); its release is what's left. Owner A. O11 (container-level
controls) moves to [V3](#v-more-options), and O13's last box (someone else
connects an app) to [Q's done-when](#q-attach-to-any-system).

- [ ] **O15d, O16a Lab release.** Repo bounded-response-docker. Lab pull request #11 merges once `verify.py` passes in Docker, with `--local` and with `--in-process`, for `portal/` and `warehouse/`; `portal-v1.0.0` and `warehouse-v3.2.0` are tagged and released on its merge commit. Then, in this repository, the vendored fixtures' `SOURCE.json` files name the published tags. *Until then the demo guides, which name `warehouse-v3.2.0`, `portal/`, `signin/` and `authlog/`, work only from the lab's branches. The lab's `warehouse/README.md` line 49 then links to `docs/systems/warehouse.md`, and `docs/warehouse-integration.md` is removed here.*
- [ ] **O19 Live checks.** Within 60 model calls (D18), recorded in `docs/releases/v3.md`: the portal's rows, the warehouse's rows through its adapter, two agents side by side, and a restart reconciled.
- [ ] **Tags.** `v3.0.0`, once the record is on `main`. `v2.0.0` was never tagged: tag it on pull request #15's merge commit `06acdc9`.
- **Done when:**
  - [ ] A second Docker system connects with no Python in `integrations/` for it.
  - [ ] Two agents for two systems run side by side from one install.
  - [ ] The offline suite passes with every connector through the conformance suite.
  - [ ] The portal's rows and the warehouse's rows through its adapter pass live within 60 model calls.

---

## Q. Attach to any system

Decisions D26, D27, D32–D41 and D44. Built: agent pull request #19, squash commit `caee620`, 2026-11-22; lab
pull request #12. Every task and its evidence is in [the checklist it merged with][q-full], and the live
record in [v4.md](docs/releases/v4.md). What is left:

- [ ] **Q1b, Q6 Release.** `v4.0.0` tagged on the merge commit of section X's pull request, whose X8 has the long-run fix, and released with its wheel and the two installers, recorded in [docs/releases/v4.md](docs/releases/v4.md). Nothing is published to a registry (D24). *Changed on 2026-11-22 (Person A): it was to be `caee620`, where an instance stops acting after an hour.*
- [ ] **Not checked live with this build.** A first attach and its review, a mapping, an approval, a rejection with its re-think and an undo (each is tested offline, and each ran live in an earlier build: [v4.md](docs/releases/v4.md)); the installers on macOS; `install.ps1` where uv isn't installed yet.
- **Done when:**
  - [ ] Someone outside the team installs it from the release and, following only the guides, attaches it to an off-the-shelf Compose app and to another team's Docker lab, with no edit to `product/`, `webapp/` or `integrations/` (O13's last box). *A person's check after the release.*
  - [ ] The sign-in demo runs end to end, offline and live: repeated failed sign-ins are detected, a rate limit is applied automatically and recorded, a higher-impact action waits for approval while new events are processed, an unsupported proposal is saved for review and a protected target is denied (Q16). *Offline in full; live, all but an approval (left to a person), a recommendation and a protected target, which the model didn't produce in these runs ([v4.md](docs/releases/v4.md#attach-like-usb-c-q8-q16)).*
  - [ ] From a fresh install, the sign-in app is attached by its label with `bounded-agent attach --yes` and let act with one confirmation (`bounded-agent review signin`), with no file written by hand and no manifest shipped for it (Q17–Q19).
  - [ ] Every waiting request can be answered from the terminal or a dashboard, with the same checks and the same record (Q20, Q22).
  - [ ] `disable` disables an instance, `enable` enables it and `detach` removes it, and disable and detach offer the undo of each lasting control it left (Q21).
  - [ ] Attaching a system drafts its map, which the review pins with the same confirmation (Q24).
  - [ ] Every action is followed up, and a rejection gets at most two re-thought proposals, less disruptive ones first, before Bounded Response stops proposing (Q26, Q27).

---

## T. Attack knowledge

Decision D29. Repo agent, and bounded-response-docker for T5. MITRE ATT&CK
describes what attackers do; MITRE D3FEND describes the defensive techniques
that counter them. A vetted subset of both becomes reviewed data Bounded Response
reads. A technique tag says activity is consistent with a technique: it is
evidence to weigh, never proof of intent and never authority.

- [ ] **T1 Vendored subset.** The ATT&CK (Enterprise) and D3FEND techniques Bounded Response's systems can see or counter, trimmed from their published data at a named release, with `SOURCE.json` (release, URL, SHA-256) and the attribution their terms of use ask for; a tool that refreshes or checks the copy; a strict loader; a test that recomputes the hashes. Standard library only.
- [ ] **T2 Tag detections.** Depends on T1. Each detection rule and anomaly kind in a reviewed reference or manifest lists the ATT&CK techniques it is consistent with, or says none; the digests are pinned again. The scan's flags, incidents, the evidence and the dashboard carry the tags. A coverage report per system: the techniques its rules can see, and those none can.
- [ ] **T3 Model context.** Depends on T1. A read-only MCP tool returns a technique's vetted description and the D3FEND techniques that counter it. Investigation may cite technique IDs beside event IDs, and its instructions say a tag isn't proof. Tags come only from rules matched on evidence; the label-leak test covers technique text too.
- [ ] **T4 Rank options by technique.** Depends on T2. Each action in a catalog or manifest lists the D3FEND techniques it applies (for example, outbound traffic filtering for a flow restriction, account locking for an account disable). The comparison shows, for each option, which observed techniques it counters and which it leaves open, and the Response agent and the Proposal card see it. Tiers, gate checks and grants don't change.
- [ ] **T5 Lab attack variants.** Repo bounded-response-docker. New attack variants in the warehouse and the portal, modeled on common techniques that T2's coverage report shows Bounded Response sees poorly; each in the lab's contract, console and `verify.py`, in a MINOR release per lab. In Bounded Response, the vendored labs move to them, and the answer key maps each variant to its expected techniques and response, in `tests/` only.
- [ ] **T7 More standard rules.** Repo agent, with T2's tags if it has merged. Today one standard rule exists (S1, repeated failed sign-ins from one address), and an adapter's `http_request` events have none. *Suggestion:* S2, a sign-in that succeeds after repeated failures of the same account or address, which nothing flags today; S3, one account tried from many addresses, which S1 can't see because it counts by address; S4, one client's repeated refused requests (`http_request`, denied). Attach's draft includes each one its system's events can feed, the review shows them, and the portal's and sign-in app's matrices gain rows.
- [ ] **T6 Threats, docs and verification.** T28: a tag read as proof or used as authority. T29: an answer key leaking through technique names. The part docs, the action catalog, the threat model and the demo script. Offline matrix rows with tags; the labs' `verify.py` in three modes; live checks within a cap Person A sets, recorded in `docs/releases/`.
- **Done when:**
  - [ ] Every rule and anomaly kind of the warehouse and the portal has a reviewed technique list or an explicit none, and each system's coverage report is in `docs/`.
  - [ ] Every matrix row passes offline with its tags, and no tag changes an action, a tier or a grant.

---

## U. Decision history

Decision D30. Repo agent. Each system's instance keeps a record of its decisions
and their outcomes, and consults it for the next one. History is evidence, not
authority: on its own it can only make Bounded Response more careful, and it can
suggest a policy change for a person to review. Each system's history stays in
its own instance's store (D22).

- [ ] **U1 Decision record.** A store table written by trusted code for every decision: the incident, the evidence digest, the units and their entity attributes, the flags and anomalies (and technique tags, if T2 has merged), the options with their checked fields, the proposal and who chose it (the model, the operator or the policy), the operator's verdict and reason, the execution's outcome (verified, rolled back, failed or unknown), any undo, and whether the same activity came back within a set time. It survives a restart, is pruned within bounds, and exports as JSONL with no secret or scenario label.
- [ ] **U2 Precedents.** Depends on U1. A deterministic lookup finds the closest past records (the same units' attributes, flags and options). The Proposal card shows them ("approved and verified twice; rejected once: …"), and Response gets them as bounded, summarized data through a read-only MCP tool; its instructions say a precedent isn't authority. An operator's reason is shown and passed on as data, never as an instruction.
- [ ] **U3 Cautious gates.** Depends on U1. When the same action on the same unit was rejected, failed verification or was rolled back within a reviewed window, the comparison ranks that option lower and it never runs automatically (a new check), with the record as the reason. No record makes an option more eligible. The policy names the window and what counts, and its digest is pinned again.
- [ ] **U4 Policy suggestions.** Depends on U1. When the same kind of proposal is approved and verified a set number of times with no rollback, the System tab suggests a policy change (for example, listing an action as eligible to run automatically) with its precedents. It changes nothing until a person edits, reviews and pins the policy, and a kind the code doesn't allow (D23) is shown as needing a decision.
- [ ] **U5 Replay and scorecard (from P2.4).** Depends on U1. A replay reader serves W01–W09, the warehouse's and the portal's matrices and exported records to an analysis; scoring against the answer keys (appropriate action, unnecessary interventions, escalations, verified outcomes, duplicate effects, missed eligible cases, model use); per-run and per-scorecard caps; an offline run with a fake model in the suite; one capped live scorecard in `docs/evaluation/`, with and without precedents.
- [ ] **U6 Threats, docs and verification.** T30: history poisoning (activity repeated to build precedents, or crafted reason text): precedents never relax a gate, suggestions need review, and reasons are bounded data. T31: a record that carries a secret or a label into model input. The part docs, decision 0002 (the new gate check) and the threat model. Live checks within a cap Person A sets, recorded in `docs/releases/`.
- **Done when:**
  - [ ] Every decision, verdict and outcome is recorded and survives a restart, and the Proposal card shows precedents.
  - [ ] No option runs automatically on a unit within the window after that option was rejected, failed or rolled back for it, and no record makes an option more permissive (tests).
  - [ ] The scorecard compares decisions with and without precedents.

---

## V. More options

Decision D31. Repos agent and bounded-response-docker. This section widens what
Bounded Response decides among, in four ways: more controls in the labs,
container-level controls for any opted-in system, the shape of a response, and
choices that don't apply a control. Every new action gets a reviewed tier, an exact
target, a reversal (or the reason it has none), preconditions and verification.
It needs approval unless a later decision lets its kind run
automatically (D23, D33). V's options build on section Q's action requests and Policy Gate, its
temporary controls and its plans.

- [ ] **V1 Option kinds in the core.** The comparison engine (O7), the policy, Response's schema, the Proposal card and the model's instructions take options of four kinds: observe (continue monitoring, gather evidence, watch closer, wait), control, repair and escalate. An option may carry a scope and a duration. Its tier comes from the reviewed policy, never from the model.
- [ ] **V2 More lab controls.**
  - [ ] **V2a Warehouse.** Repo bounded-response-docker. New controls with their reversals, for example rate-limiting one flow, quarantining one export and ending one account's sessions: the contract first, then control events, the `/controls` readback, a probe, the console and a `verify.py` group, in a MINOR release.
  - [ ] **V2b Portal.** Repo bounded-response-docker. The same, for example rotating one API key instead of revoking it, quarantining one uploaded file and rate-limiting the partner sync, in a MINOR release.
  - [ ] **V2c Bounded Response.** Depends on V2a and V2b. The labs vendored again; the warehouse's registry and policy, and both manifests and references, with the new actions, pinned; matrix rows and answer keys.
- [ ] **V3 Container-level controls (from O11).** A fixed catalog per system: disconnect one service from one network, pause and unpause one service, restart one service as a repair. Exact services come from the pinned manifest. Only for a local Compose project with the opt-in label and a local Docker context; never from a container and never through the socket; always after approval; verified by readback (`docker inspect`) and the system's health, and reconciled by readback after a restart. It gives the systems Q3 attaches without admin calls something to apply.
- [ ] **V4 The scope of a response.** Depends on V1.
  - [ ] **V4a Scope.** The same control at each scope a system offers (one flow, one process's flows, a whole destination) as separate options, narrowest first.
- [ ] **V5 Choices that don't apply a control.** Depends on V1. None changes anything in the system.
  - [ ] **V5a Gather evidence.** A wider window, deeper paging or a container-runtime read, then the analysis runs again within its budget.
  - [ ] **V5b Watch closer.** For a reviewed time, lower thresholds or a shorter scan interval for the flagged units; audited; it ends by itself.
  - [ ] **V5c Escalate.** Mark the incident for a person, with the reason, and stop proposing.
  - [ ] **V5d Wait with a deadline.** Hold the decision until a deadline or new evidence, then analyze again.
- [ ] **V7 Targeted controls through an adapter.** Repo agent. Today an app attached through an adapter offers only controls with one exact target, so it can have no rate limit and nothing aimed at what the evidence names. *Suggestion:* an action in `adapter.json` may take a `target_type` and `target_format`, bounded parameters and protected targets, put in one fixed place of a fixed URL or body; a temporary one is lifted by the adapter's own clock, whether an instance runs or not; attach asks for them, and the contract's conformance suite covers the adapter.
- [ ] **V6 Threats, docs and verification.** T32: a wider catalog widens what a wrong approval can do (exact targets; approval for every new action). T33: a container-level control aimed at the wrong project or service. The action catalog, decision 0002, the threat model, the demo script, and `AGENTS.md`'s safety boundaries (container-level controls). Offline matrix rows; the labs' `verify.py` in three modes; live checks within a cap Person A sets, recorded in `docs/releases/`.
- **Done when:**
  - [ ] The comparison shows the new options beside the old ones for the warehouse and the portal, and every new matrix row passes offline and live.
  - [ ] Every new action needs approval and is verified, and is reversible or says why not.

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
- [ ] **W4 Contract and controls.** Reads through the vendored helper; controls idempotent on `operation_id`, in the same transaction as the operation's row; the app refuses an ineligible retry even when Bounded Response would allow it; read and control identities as Compose secrets.
- [ ] **W5 Networks and hardening.** Internal application and partner networks and a management network; non-root users, `cap_drop: [ALL]`, `no-new-privileges`, resource limits, health checks, no published database port, no socket, pinned images. Tests: the worker can't reach the partner, the read identity can't call controls, and no secret is in an image or in git.
- [ ] **W6 `verify.py`, app-only tests and release.** `verify.py` in Docker, with `--local` and with `--in-process`; tests with no instance present (the normal flow, worker and database restarts, duplicate requests, a gateway bypass, cursors and gaps, queuing while paused); the changelog and guides; `orders-v1.0.0` tagged on the lab pull request's merge commit.
- [ ] **W7 Attached to Bounded Response.** Repo agent. Depends on W6. Vendored with `SOURCE.json` and run in process by the tests; its manifest and reference reviewed and pinned; a matrix and answer key under `tests/`; live checks within a cap Person A sets, recorded in `docs/releases/`. Retry and pause need approval: an automatic retry needs a decision that adds its kind (D23).
- **Done when:**
  - [ ] The platform runs on its own and keeps running when the instance stops.
  - [ ] Its matrix passes offline and live with no Python in `integrations/` for it.
  - [ ] A repeated `operation_id` has one effect, and a lost response is reconciled, never resent.

---

## X. Clean up the repository

Decision D42. Repo agent, branch `cleanup`, from `main` after section Q merged; agent pull request #20. X1 to X7
change nothing that Bounded Response does, no policy, tier, contract or grant: every commit passes the offline
suite with the same tests, and data a digest pins is pinned again when its wording changes. X8 fixes the bugs
that they and a review of every doc found, and does change behavior (decision D45). Person A chose the words, the
scope and the fixes on 2026-11-22, and approves the glossary and this section alone. The lab's copies of the
contract's README follow at each lab app's next release.

- [x] **X1 One set of terms.** [docs/reference/glossary.md](docs/reference/glossary.md): one word for each thing, what it means, the names that stay, and the words that retire. *The program is Bounded Response, each attached system has an instance, and an agent is one of five parts (Mapper, Detection, Investigation, Response, Execution). The Policy Gate is a check.*
- [x] **X2 The terms in use.** In the docs, this checklist's open sections, the command's help and messages, the dashboard, the hub, the installers, the model's instructions and schema descriptions, log lines, and comments. *No internal or public name changed: JSON keys, stored values, routes, files, modules and settings keep theirs. The shipped manifests, references and the warehouse policy were reworded and pinned again, with no rule, limit or tier changed.* Evidence: `tests/repository/test_terms.py`, [manifests/lock.json](manifests/lock.json).
- [x] **X3 Docs.** One index, [docs/README.md](docs/README.md): guides, one doc for each part of the loop, reference and systems. `design.md` became the part docs; the baseline, `WAREHOUSE_CHANGES.md` and the interface draft, superseded, were deleted (they are in git at `caee620`). [AGENTS.md](AGENTS.md) keeps the rules, and [docs/reference/layout.md](docs/reference/layout.md) lists every module. Evidence: `tests/repository/test_docs.py` (links, layout, commands, settings and routes).
- [x] **X4 Dead code and old paths.** Unused constants, imports and functions, and the names that were re-exported for tests only. The clone's scripts moved from `tools/` to `dev/`. *Kept: the fallback that reads manifests written before revision 9, until the next major version, and `AgentStore.in_memory` and `registry.unregister`, which tests need.*
- [x] **X5 One style.** LF line endings everywhere (`.gitattributes`), and ruff 0.17.6 as a development-only linter (`pyproject.toml`). *No formatter and no style test, by Person A's choice.*
- [x] **X6 Tests.** Folders by area, and every shared helper in `tests/support/`. The suite takes about 90 seconds.
- [ ] **X7 Verify.** The offline suite before and after each task, with the counts in the commit messages; the wheel built and installed from a copy of the tree; and one live run of the installed wheel through the loop on the sign-in app, within 25 model calls, recorded in [docs/releases/X-cleanup.md](docs/releases/X-cleanup.md). *Offline done. Live, 11 of 25 calls: the upgrade, the loop from a flag to a contained follow-up with an automatic limit, a request that waited while the loop went on, and disable and enable. Left for a person: a first attach and review, a mapping, an approval, a rejection with its re-think, and an undo.*
- [ ] **X8 Fix what was found.** The findings are in [X-cleanup.md](docs/releases/X-cleanup.md#found-and-fixed); gaps in functionality are in the sections they fit and in [Z](#z-reliability-and-safety-gaps).
  - [x] **X8a Long runs (D45).** On a run older than 60 minutes, or longer than the events its system keeps, nothing could be analyzed, approved, run automatically or undone. Events that only left the log are no longer a gap; automatic actions need the whole window, part of one needs approval and says so, and an undo works once its control's event has left the log. Contract systems only. Evidence: `tests/contract/test_long_runs.py`, [long runs](docs/parts/investigation.md#on-a-long-run).
  - [x] **X8b Small fixes.** `requests` and `approve` with a disabled instance; the retired keys of `overrides.toml`; *all options* on the Proposal card; `check`'s wording; a drafted label's period; `follow` into a file; a refused step that names the possible targets.
  - [x] **X8c The policy's sentence.** `POL-WH-RESPONSE` no longer says that an operator is always watching; pinned again, wording only (0002, eighth amendment).
  - [x] **X8d Docs.** Every doc read against the code: `response.md`, the attach guide, the agent contract's `dropped_events` and `warehouse.md` corrected; a page for the lab's old link; section Z.
  - [ ] **X8e Live.** The fixes on the sign-in app, recorded in [X-cleanup.md](docs/releases/X-cleanup.md#the-fixes-x8e). *Done: analyses on a run older than an hour and longer than its log, an automatic limit and its follow-up, and what waits saying why. 26 calls in all, one over the cap of 25, which Person A then raised to 30. Found and fixed: a lapsed request's record. Left for a person: an approval and an undo on a long run.*
- **Done when:**
  - [x] Every doc, page, message and model instruction uses the glossary's words, and a test keeps the retired ones out.
  - [ ] Nothing behaves differently for X1 to X7: the same tests pass (less the dead code's own, each named), and the installed wheel attaches and runs the loop live.
  - [x] The docs have one index, each step is written once, and the history is apart from the how-to.

---

## Y. Everyday use

Decision D43. Repo agent. What someone outside the team needs once Bounded Response
attaches: a way to try it before attaching anything, recipes for apps many
people run, a plain answer to "why isn't it acting?", a report of each incident,
a choice of model with a bound on what it spends, and an instance that keeps
running for weeks. Built after X, on its own branch, so that the new code uses
X's words.

- [ ] **Y1 Try it first.** `bounded-agent demo` runs a copy of the lab's sign-in app (vendored in the wheel with `SOURCE.json`; synthetic accounts and clients) in a loopback process of its own, attaches Bounded Response to it with its shipped manifest, and opens the dashboard. `bounded-agent demo attack` sends a burst of failed sign-ins from a test client, and `bounded-agent demo stop` stops the demo and removes what it wrote. No Docker and no lab clone. The whole loop runs: with a model, an analysis, the automatic limit and its follow-up; with none, the flag. `AGENTS.md`'s boundary names the demo system (D43).
- [ ] **Y2 Recipes for well-known apps.** Reviewed attach recipes in the wheel, one per app: the images it matches, each service's log format, the standard rules, its health URLs, and the targets to protect (its health checker, an admin account). Attach says when it uses one (a Compose label, Q18d, still wins), and the review shows it; a recipe offers no admin call, so the app is observed only until you add one. To begin with: nginx, Apache httpd, Gitea, Keycloak and WordPress, each tested on synthetic sample lines, and two attached live.
- [ ] **Y3 Why isn't it acting?** `bounded-agent check <system>`, `status` and the dashboard's System tab say what keeps each attached system's instance from watching, analyzing or acting (the system unreachable, the tokens not mounted, the manifest unpinned or edited, the mode, disabled, the budget spent, no model) and the one command that fixes each.
- [ ] **Y4 Incident reports.** `bounded-agent report <system> [<incident>]` and the dashboard write an incident as Markdown or JSON: what was flagged (event and flag IDs), the business functions the map says it touched, what the Investigation agent found, the options compared with their gate outcomes, who approved or rejected, from where and why, what the Execution agent did and verified, the follow-up's finding, and what is still in effect. Bounded Response's own summaries only: no secret, no raw model trace, no scenario label.
- [ ] **Y5 A model to choose, a budget to keep.** Setup offers OpenAI, Anthropic's API, a local OpenAI-compatible server such as Ollama (so no evidence leaves the computer) or another gateway. Each system has a daily model budget (calls and tokens, the default in decision 0002), shown in `status` and the dashboard; once it is spent, Bounded Response detects and flags but analyzes nothing until the next day, and says so. It replaces decision 0002's month cap, which was never built.
- [ ] **Y6 Weeks of running.** The store and the journals stay bounded: incidents, requests and seen events pruned by age and count, and the JSONL journals (`reports.jsonl`, `audit.jsonl`) and `agent.log`, which grow without end today, rotated by size, each limit a setting. An upgrade (the installer run again) keeps every attached system: the store migrates forward after a backup, a store from a newer version is refused calmly, and `bounded-agent list` shows each instance's version.
- [ ] **Y8 A drafted comparison.** Today a draft has none, so after the review a control with one exact target is never proposed until you write its comparison by hand; only targeted controls and monitoring are. *Suggestion:* the draft proposes one from what the system declares: units from the fields its flow-like events share, what each action stops from its exact target, the mission from `/health`, and the functions the capabilities list. The review shows it as a part of its own, with what it would have proposed on the system's recent events, and nothing counts until you confirm it.
- [ ] **Y7 Verify and document.** Tests for each task; the README's first steps start with `bounded-agent demo`; [install.md](docs/guides/install.md) (the model choices and the budget), [attach.md](docs/guides/attach.md) (recipes), decision 0002 (the daily budget), `AGENTS.md` (the demo system) and the threat model (T43: a recipe applied to the wrong app; T44: a report that carries a secret or a label). Live checks within a cap Person A sets, recorded in `docs/releases/`.
- **Done when:**
  - [ ] Someone without Docker runs the whole loop with `bounded-agent demo` from a fresh install.
  - [ ] Every attached system's instance can say why it isn't acting, and every incident can be reported.
  - [ ] An instance runs for a week unattended, its storage and its model use within their bounds.

---

## Z. Reliability and safety gaps

Found on 2026-11-22 by reviewing every doc against the code (section X). These are gaps in functionality, not
bugs: the program does what its docs say. Each says what happens today, and suggests a change; D25's rules
hold, and a suggestion marked *decision first* widens what may run or changes a policy, so it needs one before
it is built. Gaps that fit a section are there instead: T7 (standard rules), V7 (an adapter's targeted
controls), Y5 and Y6 (budget and storage), Y8 (a drafted comparison).

- [x] **Z1 No flag without an answer.** Repo agent.
  - [x] **Z1a A refused pick.** When trusted code refused the Response agent's pick (seen live four times: a step at a target the evidence doesn't name, options left uncompared, records left uncited), or its reply was invalid, nothing was proposed. Trusted code now proposes the least disruptive eligible option that stops the activity, or the part of it that one can, marked as its own, through the Policy Gate and always for approval. *Found with it: the option an operator chose, and the fixed order after a rejection, skipped the Policy Gate and kept the replaced option's values and operation ID; both are judged now, with their own, and an approval on the card runs the gate again.* Evidence: `tests/webapp/test_fixed_order.py`, [response](docs/parts/response.md#when-the-reply-cant-be-used).
  - [x] **Z1b A model that is down.** A failed analysis was tried once more after 30 seconds, and then the flag waited for new activity. A model that can't be reached now keeps the flags and is tried again after a growing pause (30 seconds to 15 minutes) until they leave the evidence window; one that answers badly is tried once more; then a line says so. `status`, the hub and the dashboard show the next try. A follow-up that fails gives back the flags it covered. *The daily budget (Y5) isn't built, so the window bounds the tries.* Evidence: `tests/webapp/test_model_down.py`, [when an analysis fails](docs/parts/investigation.md#when-an-analysis-fails).
  - [x] **Z1c No model at all.** *Declined (D46, Person A): an instance without a model, or whose model can't be reached, proposes nothing.* It says why, and when it tries again (Z1b).
  - [x] **Z1d A request that expired unseen.** A request expired after 15 minutes with a log line, and an undo never did. Both are now listed on the dashboard, in `requests` and on the hub, and counted in `status`, until a person dismisses them (audited), at most 24 hours; the list survives a restart. The dashboard's and the hub's titles count what waits. *Dismissing replaces "since you last looked": the pages poll, so they look all the time.* Evidence: `tests/webapp/test_expired.py`.
- [x] **Z2 The same from every place.** Repo agent. The mode, choosing another option, *Analyze now* and mapping again worked only on one system's dashboard, and so did the watch switch, learning the rates again, and asking for a repair or the undo of a control applied outside. `bounded-agent mode`, `choose`, `analyze`, `map`, `watch`, `relearn` and `undo <system>` now do each, and the hub switches the mode, chooses, analyzes, maps and asks for an undo: over the same routes, with the same checks and record, and where it came from (a mode that allows more, and a watch switched off, apply only once recorded). Evidence: `tests/program/test_parity.py`, [commands](docs/reference/commands.md#steer-an-instance).
- [x] **Z3 A token for the MCP endpoint.** Repo agent. `/mcp`, on each instance's port, answered any local program without the token that every `/api/` route needs: it could read captures and the audit journal, and record approval requests. It now needs the loopback Host, a same-origin Origin and the instance's local API token; the page's token doesn't open it. Evidence: `tests/webapp/test_mcp_endpoint.py`, T46 in the [threat model](docs/reference/threat-model.md).
- [x] **Z4 Undo.** Repo agent. Evidence: `tests/webapp/test_undo.py`, [undo and repair](docs/parts/execution.md#undo-and-repair).
  - [x] **Z4a Any control in effect.** Only the newest lasting control's undo was offered, and the ones before it waited for it. Each is now listed, newest first, and proposed by itself once, one at a time; one that a later control or the mission needs is refused, when it is proposed and again before the write. *A later control that stops everything the older one stops also comes first: the older undo could not be verified under it. Two controls of one targeted action are told apart by their targets.*
  - [x] **Z4b A targeted control applied outside.** It was listed as outside and couldn't be undone here. Its undo is now offered from each target `/controls` lists, with that target's own event, for approval.
  - [x] **Z4c A temporary control early.** It could only run out. A person can now ask to lift it, whoever applied it; Bounded Response never proposes that itself. *Added by Person A.*
- [x] **Z5 The rest of a long run (D45, D48).**
  - [x] **Z5a The warehouse connector.** It needed the whole run, so after an hour or 1,024 events every control waited for a new run. It has D45's rule now. *An undo still needs its control's event in the lab's log, because the lab's `/controls` doesn't name it. Found with it, for both connectors: an event dated before the window but recorded inside it was left out of the window unnoticed; the window is incomplete then.* Evidence: `tests/warehouse/test_warehouse_long_runs.py`.
  - [x] **Z5b The window as a setting.** It was 60 minutes for every system. `[watch] window_minutes`, 5 to 60, so that a busy system whose log holds less than an hour can act automatically on a window its log covers; the Proposal card, `status` and the hub name a shorter one. *Found with it: an analysis asked for over fewer minutes could act by itself on them; one shorter than the window set never does now.* Evidence: `tests/contract/test_window.py`.
  - [x] **Z5c Approved changes.** Where a manifest describes them (the warehouse's, through its adapter), nothing ran automatically on a run older than the window. The watch keeps the run's approved changes and its counts of requests and receipts across scans and restarts, so that an older one still covers its activity, within its bound by the run's whole count; without every event of the run seen, as before. Evidence: `tests/contract/test_carried.py`, T47.
  - [x] **Z5d The flow review.** It saw the capture's flows; the watch's own graph holds the run's. Each option is reviewed against both, so that a flow seen hours ago adds caution. Evidence: `tests/core/test_caution.py`.
  - [x] **Z5e Event IDs.** The shipped manifests took six digits, so after 999,999 events no citation was valid. They take the contract's six to twelve now, pinned again ([manifests/lock.json](manifests/lock.json)).
  - [x] **Z5f Activity already answered.** Found live: once its limit ran out, and for the rest of the hour, a client that was found contained still counted as observed suspicious activity, so the next client's limit "would not stop every observed suspicious flow" and waited for approval. Trusted code leaves out, for every option, a unit whose flagged events all came before a verified control that stopped it, when its follow-up found it contained and nothing has flagged it since (D48). Evidence: `tests/contract/test_carried.py`, [already answered](docs/parts/response.md#activity-already-answered).
- [x] **Z6 Verify and document.** Tests for each task; the part docs, commands, API, threat model (T46, T47) and decision 0002 (its ninth and tenth amendments, and its budget's fifth); the warehouse lab's `verify.py` in three modes; live on the sign-in app, 15 of 15 calls, recorded in [Z-reliability.md](docs/releases/Z-reliability.md). *Found and fixed in review: a follow-up's contained finding dropped what was flagged elsewhere, and a follow-up without evidence counted as contained.*
- **Done when:**
  - [x] Every flag ends in an analysis, a proposal, or a line that says why there is none and when it is tried again.
  - [x] Everything a person can do on one dashboard works from the terminal, with the same checks and record.
  - [x] No endpoint of an instance answers evidence or an audit entry without a token.

---

## Definition of done

Revision 8 is done when:

- [ ] Section O is released: `v3.0.0`, `portal-v1.0.0` and `warehouse-v3.2.0`.
- [ ] A person installs Bounded Response from a release and, following the guides, attaches it to our own lab system, another team's Docker lab and an off-the-shelf app (Q, W).
- [ ] Every system attaches like USB-C: one event format, the same Detection, Investigation and Response agents and one policy gate, shown end to end with the sign-in demo and the Linux auth-log source (Q8–Q16).
- [x] Attaching is one command and letting Bounded Response act one confirmation; every waiting request can be answered from the terminal or a dashboard; an instance can be disabled, enabled and detached (Q17–Q23; [v4.md](docs/releases/v4.md#one-command-one-confirmation-one-loop-q17-q28)).
- [x] The instance runs one loop from attach to response and back: the Mapper agent maps at attach, Response re-thinks after a rejection, and every action is followed up (Q24–Q28; [v4.md](docs/releases/v4.md#one-command-one-confirmation-one-loop-q17-q28)).
- [x] A pinned map from the Mapper agent steers the comparison, and an unreviewed one only adds caution (S; [S-mapper.md](docs/releases/S-mapper.md)).
- [ ] Detections, the model's reference and the comparison name ATT&CK and D3FEND techniques, never as proof or authority (T).
- [ ] Every decision and its outcome is recorded and consulted, and history never relaxes a gate (U).
- [ ] The Response agent chooses among more options of more kinds, each reviewed, verified and needing approval unless its kind may run automatically (V).
- [ ] The repository uses one set of terms, its docs have one index, and nothing behaves differently for it (X).
- [ ] Bounded Response can be tried with one command, says why it isn't acting, reports each incident, and runs for weeks within a daily model budget (Y).
- [x] Every flag has an answer, every answer works from every place, and no endpoint is open (Z; [Z-reliability.md](docs/releases/Z-reliability.md)).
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
- [x] **D39. Approve anywhere.** Every waiting request can be answered from the terminal (`requests`, `approve`, `reject`, `follow`) or a dashboard (each system's, or the one for every system), with the same gate, review, grant and record; the terminal reaches the agent over loopback with a per-run token in the agent's runtime folder, and never holds a grant. *(Revision 12: `follow` replaces `console`, and there are no desktop notifications.)* An attached system's agent analyzes with no dashboard open by default, bounded autonomy acting only within the pinned policy's automatic limits. Amends D17's headless rule.
- [x] **D40. Disable, enable, detach.** `disable` pauses an agent in place (no scans, analyses or controls; held grants cleared and waiting requests expired), persistently; `enable` resumes from where it left off; disable and detach offer the undo of each lasting control the agent left, each approved by the person; enabled agents start at login, paused ones stay paused *(revision 12: when the person said yes at attach, the default)*.
- [x] No Person B confirmation is needed for D38–D40 (D25's note for revision 10).

Revision 11 (2026-11-21). Person A made these decisions while planning:

- [x] **D25, note for revision 11.** Q24–Q28 land on the branch `attach` in Q's pull request (#19) after Q23, one commit per task, each pushed once its local checks pass; `v4.0.0` is tagged after them. Revision 10's exception doesn't extend to them: their changes to `AGENTS.md`'s safety boundaries and to decision 0002's budget need both people (D25). *Replaced by D25's note for revision 12: Person A approves them alone.* Section X is built on a branch `cleanup` from `main` once #19 has merged, before the other sections' branches (or they rebase onto it), one commit per task, as one pull request that Person B reviews; its glossary (X1) needs both people. Section Y follows X on its own branch, under D25. Each section's live checks stay within a cap Person A sets before they run.
- [x] **D41. One loop.** Once attached, a system's agent runs one loop: the Mapper maps the system at attach as well as on request (attaching is the person asking; a scan never runs it); Detection, with no model, hands its flags to Investigation, and both keep their names (D37); Response proposes and the gate judges; the Executor applies, at once within the automatic limits or after approval; then Investigation analyzes what each control or undo did (one follow-up each, at most three per incident) before the agent watches again. A rejection makes Response think again, at most twice per incident, without the rejected option and preferring less disruptive ones; a rejection's reason is data, and a re-thought proposal is judged by the gate like any other *(amended in revision 12; it was never automatic in its incident)*. Amends D28, and replaces the fixed answer to a rejection.
- [x] **D42. Clean up.** After section Q, one pass makes the repository consistent without changing what it does: one glossary whose words every doc, page, message, model instruction and internal name uses (a public name changes only with a fallback until the next major version, and the contract's field names never change in 1.x); docs with one index and the how-to apart from the history; dead code and superseded tools removed; LF line endings and one formatter. No behavior, policy, tier, contract or grant changes.
- [x] **D43. Everyday use.** `bounded-agent demo` runs a synthetic copy of the lab's sign-in app in a loopback process of its own, a system `AGENTS.md`'s boundary names once Y1 lands; recipes for well-known apps observe only until a person adds an admin call; each system has a daily model budget, past which it flags and analyzes nothing; setup may name a local model server.
- [ ] Person B confirms D42 and D43, by approving the pull requests that build them or with a dated note here. *D41 needs no confirmation since revision 12.*

Revision 12 (2026-11-21). Person A made these decisions while making section
Q's open tasks specific:

- [x] **D25, note for revision 12.** Q17–Q28 stay on the branch `attach` in pull request #19, with their lab changes in lab pull request #12, and `v4.0.0` is tagged after them. Person A approves all of them alone, Q24–Q28 included (replacing revision 11's note on them), and agent contract 1.2.0 (D44). One agent builds them in the order under [Building Q17–Q28][q-full], pushing each task's commit once its checks pass, and stops for every step that needs a person. Their live checks are one session with a new cap of 60 model calls, recorded in [docs/releases/v4.md](docs/releases/v4.md).
- [x] **D44. Declared protected targets.** Agent contract 1.2.0, MINOR and additive: a targeted action may list the targets the system always refuses (`protected_targets`), so attach's draft protects them without a person typing them. The draft adds loopback for address targets, and the review shows them for the person to confirm or add to.
- [x] **Amendments.** D38: after the pin, the review restarts the system's agent once instead of the agent noticing the pin by itself. D39: no desktop notifications (Q20d dropped), and the terminal's live view is `bounded-agent follow`, since "console" is the lab's. D40: attach asks whether to start the agent at login, yes by default. D41: a re-thought proposal is judged by the gate like any other, so one within the automatic limits runs on its own.
- [x] No Person B confirmation is needed for revision 12's decisions (D25's note for revision 12).
- [x] **Settled while building Q17–Q28** (2026-11-21, Person A). Q's done-when attaches the sign-in app by its label (`attach --yes`, which drafts), and Q18b keeps a shipped manifest for an attach by name. Q18a watches first only a system whose manifest attach drafts. A labeled adapter system is named after its one labeled service (`bastion`). Q26c's cap counts re-thinks, so the no-model fixed order keeps its steps, and an inbox request is re-thought only when Response can run. Q27c's side-effect undo is proposed by trusted code, with no model call, and waits for approval. A manifest with no comparison model has its standard `login` events as flows, for the Mapper. `BRA_LOGIN_HOME` names the home whose login items the agent writes.

Section X (2026-11-22). Person A made these choices before it was built:

- [x] **D25, note for section X.** Section X is built on the branch `cleanup` from `main`, one commit per task, each pushed once the offline suite passes. Person A approves it alone, the glossary and the reworded, pinned-again policies included; it needs no Person B confirmation. Its live check is capped at 25 model calls, recorded in [docs/releases/X-cleanup.md](docs/releases/X-cleanup.md).
- [x] **D25, note for X8 and section Z.** X8's fixes land on the branch `cleanup` in section X's pull request, one commit per task. Person A approves them alone, D45's safety change, the reworded policy and `AGENTS.md` included. Their live check uses the calls left of section X's 25 *(raised to 30 on 2026-11-22; 26 used)*.
- [x] **D45. Evidence on a long run.** A system that speaks the agent contract holds only its newest events, so evidence is the capture's window (the last 60 minutes), not the whole run. Events that only left the log are no gap; a missing, changed or unrecorded event prevents any control. An automatic action needs the whole window, and the whole run where the manifest describes approved changes; on part of a window a control needs approval, and its request says so. An undo whose control event left the log needs the system to name that event as the control's last change. The warehouse connector still needs the whole run. No action, limit, target or tier changes ([0002](docs/decisions/0002-autonomy-policy.md), seventh amendment).

Section Z (2026-11-23). Person A made these choices before it was built:

- [x] **D25, note for section Z.** Section Z is built on the branch `reliability` from `main`, one commit per task, each pushed once the offline suite passes, as one pull request. Person A approves it alone, its safety boundary, policy and manifest changes included; it needs no Person B confirmation. Its live check is capped at 15 model calls, recorded in `docs/releases/`.
- [x] **D46. Every flag has an answer.** When the Response agent's reply is refused or invalid, or its budget is spent, trusted code's fixed order proposes the least disruptive eligible option that stops the activity or, when none stops all of it, the least disruptive one that stops part of it, saying what it leaves open; it is marked as chosen by trusted code, passes the Policy Gate and always needs approval. A model that can't be reached is tried again after 30 seconds, then 1, 2, 4, 8 and 15 minutes, until the flagged events leave the window; one that answers badly is tried once more, as before. With no model, nothing is proposed (Z1c declined): a line says why. A request that expired unseen is listed until it is dismissed, at most 24 hours. Amends 0002's "retried once, never in a loop".
- [x] **D47. Undo what is in effect.** Each lasting control that Bounded Response applied, newest first, has its undo offered, and proposed once by itself, one at a time; one that a later control or the mission requires is refused, at the proposal and again before the write. A targeted control applied outside is offered for undo target by target, and a temporary control may be lifted early, only when a person asks. Every undo still needs an exact approval. `/mcp` answers only with the local API token, and everything a person can do on one dashboard works from the terminal, and answering and asking from the hub, with the same checks and record.
- [x] **D48. The rest of a long run.** Amends D45. The warehouse connector judges the window as the contract connector does. `[watch] window_minutes` (5 to 60, default 60) sets the window. The watch keeps a run's approved changes and its counts of requests and receipts, so an older change still covers its activity; without every event of the run seen, nothing changes from D45. Options are reviewed against the capture's flows and the run's. Trusted code leaves out of the comparison the flagged events of a unit that all came before a verified control that stopped it, when its follow-up found it contained and nothing has flagged it since; what it leaves out is frozen into the capture, bound by its digest, and shown.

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

### Q. Attach to any system

Revisions 8 to 12: install like a program; attach with one command, to a system that serves the agent
contract or through an adapter; review and a local lock; agent contract 1.1.0 and 1.2.0; one event format,
the Detection, Investigation and Response agents, the Policy Gate and the inbox; own options and plans; the
sign-in app and the SSH host; answers from the terminal and the hub; disable and enable; the Mapper at attach,
re-thinks and follow-ups. Agent pull request #19 (`caee620`); lab pull request #12. Its release is
[still open](#q-attach-to-any-system). Record: [docs/releases/v4.md](docs/releases/v4.md).

### S. The Mapper

Revision 8: the flow graph, the Mapper agent, draft and pinned maps, caution before review, and drift. Agent
pull request #18. Record: [docs/releases/S-mapper.md](docs/releases/S-mapper.md).

[rev7]: https://github.com/andrewhe6/bounded-response-agent/blob/053760a535d6e67d204eb9e0458b2e7701b3d830/CHECKLIST.md
[rev7-coverage]: https://github.com/andrewhe6/bounded-response-agent/blob/053760a535d6e67d204eb9e0458b2e7701b3d830/CHECKLIST.md#course-description-coverage
[rev7-decisions]: https://github.com/andrewhe6/bounded-response-agent/blob/053760a535d6e67d204eb9e0458b2e7701b3d830/CHECKLIST.md#decisions-already-made-2026-11-09
[rev7-m]: https://github.com/andrewhe6/bounded-response-agent/blob/053760a535d6e67d204eb9e0458b2e7701b3d830/CHECKLIST.md#m-mvp
[rev7-n]: https://github.com/andrewhe6/bounded-response-agent/blob/053760a535d6e67d204eb9e0458b2e7701b3d830/CHECKLIST.md#n-product
[rev7-o]: https://github.com/andrewhe6/bounded-response-agent/blob/053760a535d6e67d204eb9e0458b2e7701b3d830/CHECKLIST.md#o-connectable-systems
[q-full]: https://github.com/andrewhe6/bounded-response-agent/blob/caee6209f005a18dd9ab6df415cb431c512e758d/CHECKLIST.md#q-attach-to-any-system
