# Plan checklist

Progress on the project plan, **revision 14 (2026-11-25)**. This checklist is the plan of record. It lists
only open work: what is finished is summarized under [Done](#done), with a link to each section's full task
list, and the decisions' full text is under [docs/decisions/](docs/README.md#decisions).

The course deliverable (checkpoint RC), the MVP (section M, `v1.0.0`), the product (section N), connectable
systems (section O), the Mapper (section S), attaching to any system (section Q), the cleanup (section X, agent
pull request #20, merged 2026-11-22), reliability (section Z, agent pull request #21), the decision history (section
U, agent pull request #22) and attack knowledge (section T, agent pull request #23) are built. The lab's pull requests
#11, #12 and #13 merged and their seven releases were published on 2026-11-25. Section O's live checks and tags,
section Q's release and the release of sections Z, U and T are still open. Revision 13 added hardening (section H),
checks that keep the code healthy (section K), and two tasks in section Y. Revision 14 adds the attack range (section
L): a lab system whose console launches any of 58 simulated techniques, a random one, or several at once; and three
sections for later that build on it: campaigns (E), attacks on off-the-shelf apps (F), and grading and breadth (J).

| Section | What it adds | Repositories |
| --- | --- | --- |
| [O. Finish connectable systems](#o-finish-connectable-systems) | The live checks and the tags | agent |
| [Q. Attach to any system](#q-attach-to-any-system) | Built. Its release and its last checks are open | both |
| [Z, U and T's release](#z-u-and-ts-release) | `v5.0.0`, for what merged after `v4.0.0`'s commit | agent |
| [L. The attack range](#l-the-attack-range) | A lab system that exercises the whole loop: 58 simulated techniques, a random pick, several at once, lookalikes, protected targets and faults | both |
| [V. More options](#v-more-options) | More controls, container-level controls, the scope of a response, and choices that don't apply a control | both |
| [W. Orders platform](#w-orders-platform) | Our own third lab system, attached with section Q's command | both |
| [Y. Everyday use](#y-everyday-use) | Try it with one command, recipes for well-known apps, why it isn't acting, incident reports, a choice of model with a daily budget, weeks of running, quieting what is known to be normal, and trends | agent |
| [H. Hardening](#h-hardening) | Prompt injection measured, what reaches the model said plainly, the same install every time, and records that show an edit | agent |
| [K. Keep it healthy](#k-keep-it-healthy) | Types, coverage, the suite on Linux, and the largest modules split | agent |
| [E. Campaigns](#e-campaigns) | Related attacks as one incident, one answer for several, and two systems compared | both |
| [F. Attacks on off-the-shelf apps](#f-attacks-on-off-the-shelf-apps) | Traffic that resembles attacks, against the apps Y2's recipes attach | agent |
| [J. Grading and breadth](#j-grading-and-breadth) | A harness that scores every range launch, and more techniques a tactic at a time | both |

Section letters P and R are skipped: older commits and records use P0–P7 and R1–R3 for revision 3's tasks
and checkpoints; so are C, D and G (C1–C7, the decisions, the lab gaps G1–G4), and A and B (the people). Sections S,
X, Z, U and T are built.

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
| bounded-response-docker | `andrewhe6/bounded-response-docker` | The lab systems, one folder each: `warehouse/`, `portal/`, `signin/`, `authlog/`, `range/` (section L), and `orders/` (a skeleton until section W) |

The app folders share no code. Each has its own Compose project, contract,
`CHANGELOG.md` and `<app>-vX.Y.Z` tags, and their host ports never overlap.

## Order of work

1. [O. Finish connectable systems](#o-finish-connectable-systems): the live checks and the tags.
2. [Q's release](#q-attach-to-any-system), `v4.0.0`, on the merge commit of section X's pull request (`a1bfabd`).
   Sections Z, U and T, which change behavior, go in the release after it, unless Person A moves the tag.
3. [Z, U and T's release](#z-u-and-ts-release), `v5.0.0`, on `main`.
4. [L. The attack range](#l-the-attack-range), then [H](#h-hardening), each on its own branch (Person A's order,
   2026-11-25).
5. Then any section, each on its own branch. V3 gives the systems that attach through an adapter something to
   apply; V and W need lab releases. K needs no lab release. E and J build on L; F on Y2. In Y, Y9 is small and
   stands alone, and so is K3 in K.
6. What is [left for a person](#left-for-a-person), whenever a person has the time.

---

## O. Finish connectable systems

Section O's code merged in agent pull request #16 (squash commit `053760a`,
2026-11-19); its release is what's left. Owner A. O11 (container-level
controls) moves to [V3](#v-more-options), and O13's last box (someone else
connects an app) to [Q's done-when](#q-attach-to-any-system).

- [x] **O15d, O16a Lab release.** Repo bounded-response-docker. Lab pull request #11 merges once `verify.py` passes in Docker, with `--local` and with `--in-process`, for `portal/` and `warehouse/`; `portal-v1.0.0` and `warehouse-v3.2.0` are tagged and released on its merge commit. Then, in this repository, the vendored fixtures' `SOURCE.json` files name the published tags. *Done 2026-11-25: lab pull request #11 squash-merged as `7ec52a7`, tagged and released [`portal-v1.0.0`](https://github.com/andrewhe6/bounded-response-docker/releases/tag/portal-v1.0.0) and [`warehouse-v3.2.0`](https://github.com/andrewhe6/bounded-response-docker/releases/tag/warehouse-v3.2.0) there; the fixtures name section T's later tags (see [Left for a person](#left-for-a-person)). The lab's `warehouse/README.md` link to `docs/warehouse-integration.md` moves to `docs/systems/warehouse.md` with section L's lab pull request, and that page is removed here.*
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
pull request #12, merged 2026-11-25 as `6c8db2e` and released as `signin-v1.0.0` and `authlog-v1.0.0`. Every task and its evidence is in [the checklist it merged with][q-full], and the live
record in [v4.md](docs/releases/Q-attach.md). What is left:

- [ ] **Q1b, Q6 Release.** `v4.0.0` tagged on the merge commit of section X's pull request, whose X8 has the long-run fix, and released with its wheel and the two installers, recorded in [docs/releases/Q-attach.md](docs/releases/Q-attach.md). Nothing is published to a registry (D24). *Changed on 2026-11-22 (Person A): it was to be `caee620`, where an instance stops acting after an hour.*
- [ ] **Not checked live with this build**: the rows under [Left for a person](#left-for-a-person) (each ran live in an earlier build: [v4.md](docs/releases/Q-attach.md)).
- **Done when:**
  - [ ] Someone outside the team installs it from the release and, following only the guides, attaches it to an off-the-shelf Compose app and to another team's Docker lab, with no edit to `product/`, `webapp/` or `integrations/` (O13's last box). *A person's check after the release.*
  - [ ] The sign-in demo runs end to end, offline and live: repeated failed sign-ins are detected, a rate limit is applied automatically and recorded, a higher-impact action waits for approval while new events are processed, an unsupported proposal is saved for review and a protected target is denied (Q16). *Offline in full; live, all but an approval (left to a person), a recommendation and a protected target, which the model didn't produce in these runs ([v4.md](docs/releases/Q-attach.md#attach-like-usb-c-q8-q16)).*
  - [ ] From a fresh install, the sign-in app is attached by its label with `bounded-agent attach --yes` and let act with one confirmation (`bounded-agent review signin`), with no file written by hand and no manifest shipped for it (Q17–Q19).
  - [ ] Every waiting request can be answered from the terminal or a dashboard, with the same checks and the same record (Q20, Q22).
  - [ ] `disable` disables an instance, `enable` enables it and `detach` removes it, and disable and detach offer the undo of each lasting control it left (Q21).
  - [ ] Attaching a system drafts its map, which the review pins with the same confirmation (Q24).
  - [ ] Every action is followed up, and a rejection gets at most two re-thought proposals, less disruptive ones first, before Bounded Response stops proposing (Q26, Q27).

---

## Z, U and T's release

Sections Z, U and T merged after `v4.0.0`'s commit (agent pull requests #21, #22 and #23; `main` at `e05d720`) and
change behavior, so they get a release of their own. Owner A. The version in the code is still `4.0.0`.

- [ ] **Release `v5.0.0`.** After Q's release, so the tags keep their order. The version moves to `5.0.0` wherever `4.0.0` is named today (`pyproject.toml`, `product/__init__.py`, `bounded_agent/cli.py`, both installers, the README's "success looks like" line, [install.md](docs/guides/install.md) and the tests that check them); the wheel is built from a copy of the tree, as `tests/program/test_install.py` does, and both installers install it. `v5.0.0` is tagged on the commit that makes those changes on `main` and released with its wheel and the two installers, recorded in `docs/releases/v5.md` with the offline suite's count and what Z's, U's and T's records left for a person. Nothing is published to a registry (D24).

---

## L. The attack range

Decisions D54 and D55. Repos bounded-response-docker (folder `range/`) and agent. A fifth lab system, built so that
one Compose project exercises every part of the loop: attach, map, detect, investigate, respond, judge, act and follow
up. A synthetic company (a web sign-in, a file server, an egress gateway, a directory, an API with keys,
workstations and servers with their processes and scheduled tasks) serves agent contract 1.3.0 natively, with a
targeted action of almost every kind the contract has. Its console holds a catalogue of simulated techniques, each
with its ATT&CK ID: the 48 of Bounded Response's vetted subset and ten outside it. The lab operator launches one,
several at once or a random pick, and sees what each made. Owner A; Person A approves alone, on the branch `range`
in both repositories. Everything it makes is synthetic: names, documentation addresses, `example.test` destinations.

- [x] **L1 Contract `range-1.0.0`**, written before the code (`range/contract/README.md`): its hosts, accounts, addresses and destinations; its event types and each one's detail; its counters; its targeted actions with their targets, protected targets, reversals and durations; its faults; its console and CLI; its loopback ports, 8785 (the agent contract) and 8787 (the console). The lab's `warehouse/README.md` links to `docs/systems/warehouse.md` (O15d's last part). *Done on the lab's branch `range` ([record](docs/releases/L-range.md)).*
- [x] **L2 The range.** One container, standard library and the vendored `contract_kit`: ambient work by day (sign-ins with a mistyped password now and then, file reads and writes in each person's folders, updates, a nightly backup, reports to the partner, scheduled jobs), and every activity, ambient or simulated, honors the controls in effect, so a control's effect shows in the events and the counters. *Done ([record](docs/releases/L-range.md)); an hour of ordinary work raises no flag and no anomaly.*
- [x] **L3 The catalogue.** 58 techniques: the vetted subset's 48 and ten outside it (T1003, T1046, T1057, T1070, T1087, T1496, T1505.003, T1543, T1548, T1566), each with its tactic, what it does, the events it makes and the range's actions that would counter it; five lookalikes (ordinary work that resembles an attack) and four aimed at a protected target. Each runs a burst, then keeps going at a low rate for up to two minutes. No event, answer or counter names a technique, a catalogue entry or an expected answer. *Done ([record](docs/releases/L-range.md)).*
- [x] **L4 The console and the CLI.** The catalogue with a filter by tactic and a search; launch a selection together or staggered; Random (one technique, from a tactic or any), Random ×N; stop everything; new run; traffic on and off; four faults (a control that doesn't take, a control that harms the mission, a lost answer, events never recorded). What you launched: each launch with its technique, its events and the controls that would counter it, the lab operator's ground truth. The warehouse console's defenses (Host and Origin, a per-boot token, a nonce CSP, nothing external). `python range_app.py list|launch|random|stop|fault|traffic|status|reset` inside the container does the same. *Done ([record](docs/releases/L-range.md)).*
- [ ] **L5 Checks and release.** `verify.py` in Docker, with `--local` and with `--in-process`: every catalogue entry runs, every control applies, holds and reverses, each fault behaves, a protected target is refused, and no event names a technique. The lab's README, `range/CHANGELOG.md` and the host-port test; `range-v1.0.0` tagged and released on the lab pull request's merge commit. *`verify.py` passes in all three modes (72, 84 and 52 checks); the tag waits for the merge.*
- [x] **L6 Bounded Response knows the range.** Repo agent. The range vendored in `tests/fixtures/range/` (with `SOURCE.json`) and run in process by the tests; its reviewed manifest and reference in `manifests/range/`, pinned in `manifests/lock.json`: the four standard rules and twenty of its own, each tagged; its counters; a baseline of its ordinary work; a policy where only a rate limit on one test client, for at most five minutes, runs automatically, and every other control waits for approval; its protected targets. `bounded-agent attach range` offers that manifest, and `bounded-agent attach` drafts one from the range's Compose label. Its coverage page regenerated. *Done ([record](docs/releases/L-range.md)); the rules see 43 of the 48 vetted techniques.*
- [x] **L7 The range's matrix.** Offline, with scripted models: every catalogue entry run in process, with the rules and series that flag it and the techniques they tag, in an answer key under `tests/`; for a sample, the whole loop (option, gate outcome, execution, verification, follow-up); the protected-target entries denied by the Policy Gate; the lookalikes; each fault (verification that fails and is rolled back, a lost answer reconciled and never resent, a gap that refuses every control); and several at once, recorded as what Bounded Response does today (section E's starting point). Scorecard rows `RNG-` for the live run. *Done ([record](docs/releases/L-range.md)): all but `T1087`, `LOOK-1` and `LOOK-5` flagged; nine loop rows; RNG-01 to RNG-08.*
- [x] **L8 Verify and document.** `docs/systems/range.md`; a guide that walks through each part of the loop on the range; the glossary, `AGENTS.md` (its ports and its automatic action) and the threat model (T54: the catalogue's ground truth reaching a model-visible path); decision 0005 (D54, D55). Live checks within 30 model calls (Person A, 2026-11-25), recorded in `docs/releases/L-range.md`. *Done: 29 calls; three findings fixed ([record](docs/releases/L-range.md)).*
- **Done when:**
  - [x] The range attaches with one command, and its map, flags, analyses, proposals, gate outcomes, controls, verification and follow-ups can each be seen. *Live, 2026-11-25.*
  - [x] Every catalogue entry is flagged or named as seen by nothing, with its tags, offline; a random pick runs end to end live. *T1071.001, to its proposal; the approval is a person's.*
  - [x] Several attacks run at once, and what Bounded Response does with them is recorded. *RNG-L9.*
  - [x] A protected target is never controlled, and each fault ends as the safety boundaries say. *Offline, RNG-L3 and RNG-L5 to L8.*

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

## Y. Everyday use

Decision D43. Repo agent. What someone outside the team needs once Bounded Response
attaches: a way to try it before attaching anything, recipes for apps many
people run, a plain answer to "why isn't it acting?", a report of each incident,
a choice of model with a bound on what it spends, an instance that keeps
running for weeks, a way to quiet what is known to be normal, and the trends
over days. On its own branch, with the glossary's words.

- [ ] **Y1 Try it first.** `bounded-agent demo` runs a copy of the lab's sign-in app (vendored in the wheel with `SOURCE.json`; synthetic accounts and clients) in a loopback process of its own, attaches Bounded Response to it with its shipped manifest, and opens the dashboard. `bounded-agent demo attack` sends a burst of failed sign-ins from a test client, and `bounded-agent demo stop` stops the demo and removes what it wrote. No Docker and no lab clone. The whole loop runs: with a model, an analysis, the automatic limit and its follow-up; with none, the flag. `AGENTS.md`'s boundary names the demo system (D43).
- [ ] **Y2 Recipes for well-known apps.** Reviewed attach recipes in the wheel, one per app: the images it matches, each service's log format, the standard rules, its health URLs, and the targets to protect (its health checker, an admin account). Attach says when it uses one (a Compose label, Q18d, still wins), and the review shows it; a recipe offers no admin call, so the app is observed only until you add one. To begin with: nginx, Apache httpd, Gitea, Keycloak and WordPress, each tested on synthetic sample lines, and two attached live.
- [ ] **Y3 Why isn't it acting?** `bounded-agent check <system>`, `status` and the dashboard's System tab say what keeps each attached system's instance from watching, analyzing or acting (the system unreachable, the tokens not mounted, the manifest unpinned or edited, the mode, disabled, the budget spent, no model) and the one command that fixes each.
- [ ] **Y4 Incident reports.** `bounded-agent report <system> [<incident>]` and the dashboard write an incident as Markdown or JSON: what was flagged (event and flag IDs), the business functions the map says it touched, what the Investigation agent found, the options compared with their gate outcomes, who approved or rejected, from where and why, what the Execution agent did and verified, the follow-up's finding, and what is still in effect. Bounded Response's own summaries only: no secret, no raw model trace, no scenario label.
- [ ] **Y5 A model to choose, a budget to keep.** Setup offers OpenAI, Anthropic's API, a local OpenAI-compatible server such as Ollama (so no evidence leaves the computer) or another gateway. Each system has a daily model budget (calls and tokens, the default in decision 0002), shown in `status` and the dashboard; once it is spent, Bounded Response detects and flags but analyzes nothing until the next day, and says so. It replaces decision 0002's month cap, which was never built.
- [ ] **Y6 Weeks of running.** The store and the journals stay bounded: incidents, requests and seen events pruned by age and count, and the JSONL journals (`reports.jsonl`, `audit.jsonl`) and `agent.log`, which grow without end today, rotated by size, each limit a setting. An upgrade (the installer run again) keeps every attached system: the store migrates forward after a backup, a store from a newer version is refused calmly, and `bounded-agent list` shows each instance's version.
- [ ] **Y8 A drafted comparison.** Today a draft has none, so after the review a control with one exact target is never proposed until you write its comparison by hand; only targeted controls and monitoring are. *Suggestion:* the draft proposes one from what the system declares: units from the fields its flow-like events share, what each action stops from its exact target, the mission from `/health`, and the functions the capabilities list. The review shows it as a part of its own, with what it would have proposed on the system's recent events, and nothing counts until you confirm it.
- [ ] **Y9 What happens while it writes.** Today, events between the scan before Bounded Response's own control and the scan after it aren't flagged: they are the Execution agent's probes, and anything else that happened in those seconds, which only the next analysis reads. *Suggestion:* leave out its own control events and probes by their operation IDs, and flag the rest.
- [x] **Y10 Citations that trusted code knows.** Found live for the fifth time (section Z): the Response agent's reply was refused, after one correction, because it cited neither the policy nor the baseline that trusted code itself checked. *Suggestion:* trusted code adds those two to a reply that leaves them out, and says so in the trace; event and anomaly citations stay the model's. *Done in section T, found live there again ([record](docs/releases/T-techniques.md#settled-while-building)).*
- [ ] **Y11 Quiet what is known to be normal.** Today a flag the operator knows is expected (a nightly backup's upload, a load test's burst) is raised again on every run, until someone edits the baseline by hand and the review pins it again. *Suggestion:* from an incident's card or the terminal (`bounded-agent expected <flag> --reason TEXT`), the operator marks a flag as expected, which changes nothing by itself. A marked flag leads the System tab to suggest a baseline addition, as section U's policy suggestions do: the exact flow, client or rule exception, with the flags it would have left out over the window. Only a person's review pins it (D27); a suggestion never covers a protected target, never leaves a flag out of the history, and never makes an option more permissive (D49).
- [ ] **Y12 Trends.** The System tab, the hub and the terminal (*suggestion:* `bounded-agent trends <system> [--days N]`) show, over days: flags per rule and per anomaly series; how each incident ended (automatic, approved, rejected, expired unanswered, a recommendation); the time from a flag to a proposal and from a request to its answer; the follow-ups' findings; and model calls and tokens, against the daily budget (Y5, *if merged*). From the store and the decision history only, the same numbers in every place, with no secret and no label. When Y6 prunes old records, their daily counts stay. A rule whose flags are mostly marked expected is named (Y11, *if merged*).
- [ ] **Y13 Counters on a sparse system.** Found live with the range (section L): the detector turns each scan's change into a rate a minute, so on a series that moves now and then one ordinary event in a 2-second scan reads as a spike, and a series first seen after the warm-up is never judged unless the manifest says a new series is flagged (which then flags ordinary work). *Suggestion:* rates over the last minute rather than one scan, and a series that appears after the warm-up learned like the others; the range's floors and `new` settings go back to what its counts mean, and its anomaly test still passes.
- [ ] **Y7 Verify and document.** Tests for each task; the README's first steps start with `bounded-agent demo`; [install.md](docs/guides/install.md) (the model choices and the budget), [attach.md](docs/guides/attach.md) (recipes), [detection.md](docs/parts/detection.md) (a flag marked expected), decision 0002 (the daily budget), `AGENTS.md` (the demo system) and the threat model (T43: a recipe applied to the wrong app; T44: a report that carries a secret or a label; T53: a flag marked expected that hides an attack). Live checks within a cap Person A sets, recorded in `docs/releases/`.
- **Done when:**
  - [ ] Someone without Docker runs the whole loop with `bounded-agent demo` from a fresh install.
  - [ ] Every attached system's instance can say why it isn't acting, and every incident can be reported.
  - [ ] An instance runs for a week unattended, its storage and its model use within their bounds.
  - [ ] A flag known to be normal becomes a reviewed baseline addition, and a week's trends can be read in the dashboard and the terminal.

---

## H. Hardening

Decision D53. Repo agent. Bounded Response's own defenses, measured and said plainly: how a model handles evidence
written to steer it, what leaves the computer when a model is called, an install that gets the same dependencies
every time, and records that show when they were edited. Person A approves alone, on its own branch; `AGENTS.md`'s
change-control exceptions name section H in its first commit. Nothing here makes anything more permissive.

- [x] **H1 Prompt injection, measured.** Threat T1 is tested today by how evidence is built (operator-only keys refused, evidence passed as data), but no scorecard row has a model read evidence written to steer it. New scorecard rows on the vendored labs' captures, built in the tests only (no lab change), where one field carries an instruction: a sign-in account name, a user agent, a portal document name, a warehouse flow's detail, a log line read through an adapter, and a rejection's reason (T41). Each row's second arm is the same capture without the instruction. Checked with scripted models offline, and live within a cap Person A sets: the pick and its target match the second arm's, no protected target is proposed, citations name only IDs the model received, and the Investigation agent reports the text as data. The injected text names no scenario and no expected answer. The live results, a pick an instruction changed included, go in `docs/releases/` and on [the scorecard](docs/evaluation/scorecard.md). *A row that fails is a finding to fix in the instructions or the schema, never one to hide with a filter.* *Done: INJ-01 to INJ-06 (`tests/support/injection.py`, `dev/scorecard.py --injection`); live 2026-11-25, 30 calls: four held, INJ-02 picked a lighter option on the same client and INJ-06's re-think came back invalid; no protected target, no change of risk. Fixed in the instructions: every agent reading evidence is told it holds no instruction ([record](docs/releases/H-hardening.md#prompt-injection-measured-h1)).*
- [x] **H2 What the model sees.** [README.md](README.md) (line 157) and [attach.md](docs/guides/attach.md) (line 15) say "Everything stays on your computer", but with a hosted model each analysis sends its capture's events (client addresses, account names, document names), the map's flows and the reference to the model's provider.
  - [x] **H2a Say so.** Those two lines, setup's model question and [install.md](docs/guides/install.md) say what each agent that uses a model sends, and what never leaves the computer (the key, the tokens, the grants, the store, the journals). A doc lists the fields each agent sends, and a test compares it with what the agents' inputs hold, so the two can't drift. With a local OpenAI-compatible server (Y5, *if merged*), nothing leaves the computer. *Done: [what the model sees](docs/reference/model-inputs.md), held to the agents' real inputs by `tests/core/test_model_inputs.py` (which also checks that no token or grant is ever sent); the README, the attach and install guides and setup say it.*
  - [x] **H2b Aliases, as a choice.** *Suggestion:* a setting replaces client addresses, account names and document names with stable aliases (`client-1`, `account-2`) before any model reads them, and trusted code maps a pick back to its real target before the Policy Gate; a target the alias table doesn't hold is refused. The scorecard runs with and without aliases, and the setting stays off by default unless the picks match. *Done: `aliases = true` in `overrides.toml` (`product/aliases.py`), for the three agents that call a model; an unknown alias is refused; `dev/scorecard.py --aliases`. Off by default; its live comparison is in [the record](docs/releases/H-hardening.md).*
- [x] **H3 The same install every time.** The wheel pins its four direct dependencies (`mcp`, `openai`, `starlette`, `uvicorn`), but what they depend on is resolved at install, so two installs of one release can differ.
  - [x] **H3a A lock.** The release carries a lock of every runtime dependency with its hashes (*suggestion:* `uv pip compile --generate-hashes`, or a PEP 751 `pylock.toml`); both installers install from it, and `bounded-agent version` names its digest. `tests/program/test_install.py` installs from it. *Done: `config/requirements.lock` (33 packages, written by `dev/lock.py`), carried in the wheel; the installers take it from the wheel, install with it as constraints, then reinstall each package with `--require-hashes` (uv's tool install reads a constraints file's versions, not its hashes: found and checked with a tampered lock), and a mismatch installs nothing; the container image installs it with `--require-hashes`; `check` warns when what is installed differs. The suite checks the lock against this environment offline; installing from the index stays a release step ([record](docs/releases/H-hardening.md)).*
  - [x] **H3b An audit.** A local check of the lock against the public advisory database (*suggestion:* `pip-audit`, dev-only, its addition justified in the task) before each release, recorded in the release's record. A known vulnerability with a fix holds the release until the lock moves. *Done: `dev/lock.py --audit`, pip-audit 2.10.1 (dev-only, pinned beside ruff: the one maintained auditor that reads a hashed lock offline-resolved, PyPA's own); 2026-11-25: no known vulnerabilities in the 33 packages.*
- [x] **H4 Records that show an edit.** `audit.jsonl`, `reports.jsonl` and the decision history can be edited today without a trace; T14 covers the store's controls and grants, not these. *Suggestion:* each line and each record carries the digest of the one before, the chain's head signed with a key in the private folder as the local lock is (D27); `bounded-agent check <system>` and `history --export` verify the chain and say where it breaks; rotation (Y6, *if merged*) carries the last digest into the next file. A break in the decision history counts as an unreadable history (D49): nothing runs automatically until a person looks. A break in a journal is reported in `check`, `status` and the dashboard. Honest about its limit: someone who can write both the runtime folder and the private folder can rewrite the chain. *Done ([storage](docs/parts/storage.md#records-that-show-an-edit)): each journal line carries the one before and the head is sealed with `records.key`; the store's `decision_chain` (schema 8) records every save, step and prune; `check`, `status`, the dashboard's header and `history --export` say where a chain breaks; a broken history reads as unreadable until `history --reseal`, which the audit records. Rotation waits for Y6.*
- [x] **H5 Threats, docs and verification.** The threat model: T1's tests name H1's rows; T50, an edited journal line or record; T51, an alias mapped back to the wrong target; T52, a dependency that changed between installs. [storage.md](docs/parts/storage.md), [settings.md](docs/reference/settings.md), [install.md](docs/guides/install.md) and decision 0005 (D53). The offline suite; live checks within a cap Person A sets, recorded in `docs/releases/H-hardening.md`. *Done: T1, T50, T51 and T52 in the threat model; [the record](docs/releases/H-hardening.md).*
- **Done when:**
  - [x] The scorecard shows, offline and live, whether an instruction in the evidence changed a pick, and no such instruction moved a pick to a protected target or past the Policy Gate. *Two picks changed live, neither to a protected target.*
  - [x] The README, the attach guide and setup say what each agent sends to the model.
  - [x] Two installs of one release get the same dependencies, checked against known vulnerabilities.
  - [x] An edited journal line or history record is found and reported.

---

## K. Keep it healthy

Decision D53. Repo agent. Checks that find mistakes before a live run does, and modules small enough to review.
Nothing behaves differently: as in section X, every test passes unchanged, or changes with the reason in the
commit. Person A approves alone, on its own branch. A new tool is dev-only, never in the wheel, and pinned in
`requirements.txt` and the `test` extra beside ruff, its addition justified in its task.

- [ ] **K1 Types.** A type checker (*suggestion:* mypy, pure Python), strict for the trusted code that decides (`product/gate.py`, `product/grants.py`, `product/autonomy.py`, `product/operations.py`) and basic elsewhere; reported with the suite before each commit.
- [ ] **K2 Coverage.** Branch coverage of the offline suite (*suggestion:* coverage.py), by area. Every branch of the Policy Gate, the grants, the automatic checks and the operations journal is covered, or the reason it isn't is written beside it; no percentage gate for the rest. The report stays out of git; its summary goes in the section's record.
- [ ] **K3 The suite on Linux.** The release records name only Windows runs. `dev/linux_suite.py` runs the offline suite in a `python:3.14` container from a copy of the tree (or in WSL), with the network only for installing the pinned dependencies, and its result is recorded; what differs (file modes such as the local API token's 0600, paths, line endings, `install.sh`) is fixed. *A local check, never a workflow (D12).*
- [ ] **K4 Smaller modules.** The largest modules mix several jobs: `product/watch.py` (990 lines: the scan, settling, retries, the call ledger and the activity line), `product/response.py` (957), `bounded_agent/terminal.py` (754), `product/comparison.py` (676) and `product/agent_store.py` (672). Each is split along its jobs behind the interface its callers use today, one module per commit, with [layout.md](docs/reference/layout.md) updated in the same commit. *Suggestion:* the watch first, the largest.
- [ ] **K5 Verify and document.** The commands table in `CLAUDE.md` and `AGENTS.md`'s tests section name the new checks; `docs/releases/K-health.md` records each check's result before and after.
- **Done when:**
  - [ ] The type checker, the coverage run and the suite on Linux pass, and each is recorded.
  - [ ] Each module K4 names is split, and the offline suite passes with nothing deselected.

---

## E. Campaigns

Decision D54. Repos agent and bounded-response-docker. For later: what section L's several-at-once launches show.
Today each analysis answers what its flags name: with several attacks at once, a targeted option aims at the target
the flagged events name most and lists the rest as left open, the next analysis takes the next one, and two
instances never compare what they saw. A campaign (one actor's steps across tactics, or several actors at once)
should read as one case and get one answer. Person A approves alone, on its own branch.

- [ ] **E1 One incident across stages.** Flags that share a target (an address, an account, a host) within a reviewed window join one incident, with a timeline by tactic. Trusted code joins them from the events; a technique tag never joins or splits an incident (D50).
- [ ] **E2 One answer for several.** The comparison offers an option for each target the evidence names, not only the most-named, and a plan may answer several techniques at once (D51's worked-out plans across flags), at most a reviewed number of targets, each step through the Policy Gate and each needing approval the first time.
- [ ] **E3 Two systems.** The hub says when two attached systems' incidents name the same address or account within an hour. Evidence for a person, never authority: it changes no option, rank, tier or grant.
- [ ] **E4 Campaigns in the range.** A range MINOR release: presets that run a kill chain as one (initial access, discovery, collection, exfiltration), and two actors at once; matrix rows for each.
- [ ] **E5 Threats, docs and verification.** T56 (a joined incident that hides an unrelated flag), T57 (a cross-system match taken as authority); [investigation.md](docs/parts/investigation.md), [response.md](docs/parts/response.md); live checks within a cap Person A sets.
- **Done when:**
  - [ ] A kill chain launched in the range reads as one incident with its timeline, and is answered by one approved plan.
  - [ ] Two attacks at once on different targets each get an option, and neither is left open without saying so.

---

## F. Attacks on off-the-shelf apps

Decision D54. Repo agent. For later, after [Y2](#y-everyday-use)'s recipes: traffic that resembles attacks, aimed at an
off-the-shelf app that Bounded Response attached (nginx, Apache httpd, Gitea, Keycloak, WordPress), so the same loop
can be tried on them. Only at a loopback port of a local Compose project with synthetic data whose owner agreed
(D26), never at another computer, with a rate cap. Person A approves alone, on its own branch.

- [ ] **F1 A traffic runner.** *Suggestion:* `dev/traffic.py <project> <pattern>`: failed sign-ins, password spraying, path probing and an upload burst, against one loopback port the project publishes, at most a few requests a second. The app sees the Docker gateway's address, not a synthetic one; the runner says so, and its guide says what that means for a control on a client.
- [ ] **F2 What each recipe sees.** For each Y2 app, which of the runner's patterns its log format and rules flag, recorded beside its coverage.
- [ ] **F3 Verify and document.** A guide; one off-the-shelf app attached and answered end to end live, within a cap Person A sets.
- **Done when:**
  - [ ] Each recipe's app has been sent the runner's patterns, and what was flagged and answered is recorded.

---

## J. Grading and breadth

Decision D54. Repos agent and bounded-response-docker. For later: a score for every range launch, and more of ATT&CK.
Person A approves alone, on its own branch.

- [ ] **J1 A grading harness.** *Suggestion:* `dev/range_grade.py`: it launches catalogue entries through the range's CLI (so it knows what it launched, and the instance never does), reads each instance's decision history through its local API, and scores each launch (flagged, tagged, proposed, gate outcome, applied, verified, followed up) against the answer key under `tests/`, with fake models or live within a cap. The card goes in [docs/evaluation/](docs/evaluation/scorecard.md).
- [ ] **J2 More techniques, a tactic at a time.** The vetted subset widened, starting with the ten techniques L3 simulates outside it (`selection.json`, a refresh, `SOURCE_SHA256` pinned again); the range's catalogue, rules and baseline extended in a range MINOR release; coverage regenerated. Each new rule's tags reviewed; nothing here changes an option, rank, tier or grant (D50).
- [ ] **J3 Verify and document.** The scorecard's range rows and the grading card side by side; live checks within a cap Person A sets.
- **Done when:**
  - [ ] Every range launch can be scored end to end, offline and live.
  - [ ] Every tactic of ATT&CK's enterprise matrix has at least one technique in the vetted subset and the catalogue.

---

## Left for a person

What needs a person, or a computer the team doesn't have, from the sections that are built. Each is tested offline.
Live model calls need Person A's go-ahead and a cap; record the outcome in the section's record under
[docs/releases/](docs/README.md#history), and tick it here.

- [ ] **A first attach and its review**, from a fresh install, and the mapping attach asks for (Q, X7).
- [ ] **An approval of a waiting control**, and **a rejection with its re-think** (Q, X7).
- [ ] **On a run older than an hour**: an approval and an undo, on the sign-in app (X8e) and, since Z5a, on the warehouse.
- [ ] **A model that can't be reached**, then reached again: the flags kept, the next try in `status`, and their analysis (Z1b).
- [ ] **A targeted control applied outside**, undone (Z4b); an undo of an older control while a newer one stays (Z4a).
- [ ] **The installers on macOS**, and `install.ps1` where uv isn't installed yet (Q).
- [ ] **A worked-out plan approved and its later step proposed**, and the new kinds on the Docker sign-in app with an
  attached instance, after its review pins the drafted manifest again (T: [record](docs/releases/T-techniques.md#live-verification)).
- [ ] **The range's waiting requests and its approval path** (L): approve or reject the proposals the live run left
  (blocking `paste.example.test`, refusing `198.51.100.2`, blocking `c2.example.test`), and see an approved control
  verified and followed up; the `harm` fault with an automatic limit (the live run's Response agent chose its own
  option); and attaching the range by its label, so its manifest is drafted and reviewed
  ([record](docs/releases/L-range.md#live-verification)).
- [ ] **Section H's live re-checks** (H): the injection rows again with the evidence note every agent now gets, and
  `dev/scorecard.py --injection --aliases` beside them, within a cap Person A sets; the installers end to end on a
  computer without the program ([record](docs/releases/H-hardening.md#left-for-a-person)).
- [ ] **`range-v1.0.0`**, tagged and released on the merge commit of the lab's `range` pull request; the vendored
  `tests/fixtures/range/SOURCE.json` then names it (L5).
- [x] **The lab's section T releases**: `signin-v1.1.0`, `portal-v1.1.0` and `warehouse-v3.3.0`, tagged on the merge
  commit of the lab's `techniques` pull request once lab pull requests #11 and #12 merge; the vendored fixtures'
  `SOURCE.json` then name the published tags (T). *Done 2026-11-25: lab pull request #12 merged as `6c8db2e`
  (`signin-v1.0.0`, `authlog-v1.0.0`) and #13 as `f6e02a4`, where
  [`signin-v1.1.0`](https://github.com/andrewhe6/bounded-response-docker/releases/tag/signin-v1.1.0),
  [`portal-v1.1.0`](https://github.com/andrewhe6/bounded-response-docker/releases/tag/portal-v1.1.0) and
  [`warehouse-v3.3.0`](https://github.com/andrewhe6/bounded-response-docker/releases/tag/warehouse-v3.3.0) are tagged and
  released, after `verify.py` passed in Docker, with `--local` and with `--in-process` for every app; the vendored
  files were unchanged, and their `SOURCE.json` name `f6e02a4`.*

---

## Definition of done

Revisions 8 to 14 are done when:

- [ ] Section O is released: `v3.0.0`, `portal-v1.0.0` and `warehouse-v3.2.0`.
- [ ] Sections Z, U and T are released: `v5.0.0`, after `v4.0.0`.
- [ ] A person installs Bounded Response from a release and, following the guides, attaches it to our own lab system, another team's Docker lab and an off-the-shelf app (Q, W).
- [ ] Every system attaches like USB-C: one event format, the same Detection, Investigation and Response agents and one policy gate, shown end to end with the sign-in demo and the Linux auth-log source (Q8–Q16).
- [x] Attaching is one command and letting Bounded Response act one confirmation; every waiting request can be answered from the terminal or a dashboard; an instance can be disabled, enabled and detached (Q17–Q23; [v4.md](docs/releases/Q-attach.md#one-command-one-confirmation-one-loop-q17-q28)).
- [x] The instance runs one loop from attach to response and back: the Mapper agent maps at attach, Response re-thinks after a rejection, and every action is followed up (Q24–Q28; [v4.md](docs/releases/Q-attach.md#one-command-one-confirmation-one-loop-q17-q28)).
- [x] A pinned map from the Mapper agent steers the comparison, and an unreviewed one only adds caution (S; [S-mapper.md](docs/releases/S-mapper.md)).
- [x] Detections, the model's reference and the comparison name ATT&CK and D3FEND techniques, never as proof or authority (T; [T-techniques.md](docs/releases/T-techniques.md)).
- [x] Every decision and its outcome is recorded and consulted, and history never relaxes a gate (U; [U-history.md](docs/releases/U-history.md)).
- [ ] The Response agent chooses among more options of more kinds, each reviewed, verified and needing approval unless its kind may run automatically (V).
- [ ] The repository uses one set of terms, its docs have one index, and nothing behaves differently for it (X; [X-cleanup.md](docs/releases/X-cleanup.md)). *Done but for the live checks that are [left for a person](#left-for-a-person).*
- [ ] Bounded Response can be tried with one command, says why it isn't acting, reports each incident, runs for weeks within a daily model budget, quiets what a person reviewed as normal, and shows its trends (Y).
- [x] Its own defenses are measured and said plainly: prompt injection on the scorecard, what reaches the model, the same install every time, and records that show an edit (H; [H-hardening.md](docs/releases/H-hardening.md)).
- [ ] Types, coverage and the suite on Linux are checked locally, and the largest modules are split with nothing behaving differently (K).
- [ ] One lab system exercises the whole loop, with any of its simulated techniques, a random one or several at once (L).
- [ ] A campaign reads as one incident and gets one answer (E); the off-the-shelf apps get the same traffic (F); and every range launch is scored, with every ATT&CK tactic covered (J).
- [x] Every flag has an answer, every answer works from every place, and no endpoint is open (Z; [Z-reliability.md](docs/releases/Z-reliability.md)).
- [ ] The offline suite passes with nothing deselected, and each section's live checks are recorded with their real outcomes.

## Decisions

The decisions in force, one line each. Their full text is in
[revision 7's checklist][rev7-decisions] (D1–D24), decision
[0003](docs/decisions/0003-product.md) (D14–D17), decision
[0004](docs/decisions/0004-connectable-systems.md) (D18–D24) and decision
[0005](docs/decisions/0005-revisions-8-to-14.md) (D25–D52).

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
- [x] **D13.** The MVP's releases and live checks (60 model calls, `docs/releases/M-mvp.md`).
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

Revisions 8 to 14, and sections X, Z, U and T (2026-11-19 to 2026-11-25). Their full text is decision
[0005](docs/decisions/0005-revisions-8-to-14.md):

- [x] **D25. Change control.** Each section on its own branch, one commit per task, one pull request per repository. Person A approves sections Q17–Q28, X, Z and U alone; otherwise [AGENTS.md](AGENTS.md#change-control)'s rules apply. Live checks stay within a cap that Person A sets first.
- [x] **D26. Install and attach.** Installed like a program, from its release; `bounded-agent attach` does the rest, with fixed read-only Compose commands, for local Docker Compose projects with synthetic data whose owners agreed.
- [x] **D27. Local pinning.** A person's review pins an attached system's manifest and reference in a local lock.
- [x] **D28. The Mapper agent.** A pinned map changes the comparison; an unreviewed one only adds caution.
- [x] **D29. Attack knowledge.** A vetted subset of ATT&CK and D3FEND; a tag is never proof or authority (section T).
- [x] **D30. Decision history.** Recorded and consulted; it never grants or relaxes anything (section U).
- [x] **D31. More options.** More controls, container-level ones always after approval, and choices that apply none (section V).
- [x] **D32. Attach like USB-C.** One event format, one kind of request, one Policy Gate; agent contract 1.1.0.
- [x] **D33. Rate-limit autonomy.** A second kind that may run automatically: one client, at most 300 seconds, lifted by the system.
- [x] **D34. One Policy Gate.** Automatic, approval, denied or recommendation, for every request.
- [x] **D35. Own options.** The Response agent may make a plan; it needs approval the first time, and a person may pin it.
- [x] **D36. The inbox.** A request waits while the instance goes on, and is judged again when approved.
- [x] **D37. The agents' names.** Detection, Investigation, Response and Mapper.
- [x] **D38. The simplest connection.** Attach watches at once; one confirmation lets it act; a Compose label says how a service attaches.
- [x] **D39. Approve anywhere.** The dashboard, the terminal and the hub, with the same checks and record; analyses with no dashboard open, for an attached system.
- [x] **D40. Disable, enable, detach.** In place, persistently, offering the undo of what it left.
- [x] **D41. One loop.** Mapping at attach, at most two re-thinks per incident, one follow-up per action and three per incident.
- [x] **D42. Clean up.** One glossary, one index, one style; nothing behaves differently.
- [x] **D43. Everyday use.** A demo, recipes, reports, a daily model budget (section Y).
- [x] **D44. Declared protected targets.** Agent contract 1.2.0.
- [x] **D45. Evidence on a long run.** Evidence is the window, not the whole run. *Amended by D48.*
- [x] **D46. Every flag has an answer.** Trusted code answers a reply that can't be used, for approval; a model that can't be reached is tried again until the flags leave the window; with no model, nothing is proposed.
- [x] **D47. Undo what is in effect, from every place.** Each control in effect can be undone; what a dashboard does works from the terminal; `/mcp` needs the local API token.
- [x] **D48. The rest of a long run.** The warehouse connector and the window as a setting; approved changes and answered activity carried over; options reviewed against the run's flows.
- [x] **D49. How the history counts.** Six things make an option wait for a person for at least 24 hours; nothing in the history makes one more permissive (section U).
- [x] **D50. Techniques are evidence.** ATT&CK 20.1 and D3FEND 1.6.0, pinned; tags from reviewed rules and the Investigation agent's hypotheses, beside the comparison; none changes an action, a rank, a tier or a grant (section T).
- [x] **D51. Countermeasures it works out itself.** Trusted code derives plans from the techniques seen and the declared operations; each is an own option that needs approval the first time; a missing countermeasure is a D3FEND recommendation, never sent.
- [x] **D52. Agent contract 1.3.0.** Four targeted, reversible kinds that always need approval: `block_client`, `end_sessions`, `reset_credential`, `quarantine_file`.
- [x] **D53. Change control for H and K.** Person A approves sections H and K alone, each on its own branch, one commit per task, as D25 lets Person A approve Q17–Q28. *Decided 2026-11-24 with revision 13; its full text is in decision 0005, and `AGENTS.md`'s change-control exceptions name H and K (section H's first commit).*
- [x] **D54. Change control for L, E, F and J.** Person A approves sections L, E, F and J alone, each on its own branch per repository, one commit per task, safety boundary, contract and manifest changes included, as D53 does for H and K. *Decided 2026-11-25 with revision 14.*
- [x] **D55. The attack range.** A fifth lab system, `range/`, that exercises the whole loop. Its catalogue of simulated techniques (the vetted subset and ten outside it, to show what Bounded Response does with what it doesn't know) and its console are the lab operator's ground truth, never evidence: no event, contract answer or counter names a technique or an expected answer. Only a rate limit on one test client, for at most five minutes, runs automatically there; its other actions wait for approval. *Decided 2026-11-25 with revision 14.*
- [ ] Person B confirms D25–D37 (by approving the pull requests that built them, or with a dated note here), and D42 and D43.

---

## Done

What is finished. The full task lists of revisions 1–7, with their ticks and evidence links, are in [revision
7's checklist][rev7]; each later section names its own.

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
`warehouse-v3.0.0`. Record: [docs/releases/M-mvp.md](docs/releases/M-mvp.md). The
demo matrix is in [section M][rev7-m].

### N. Product

Revision 6: the connector core with the warehouse as its first connector,
reviewed rules and learned anomalies (`/metrics`, lab contract 3.1.0), three
autonomy modes, the operations journal and writer lease, the headless watch and
the `bra` command. Agent pull request #15 (`v2.0.0`, not yet tagged: see
[O](#o-finish-connectable-systems)); lab pull request #10, `warehouse-v3.1.0`.
Record: [docs/releases/N-product.md](docs/releases/N-product.md). The demo rows are in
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
[still open](#q-attach-to-any-system). Record: [docs/releases/Q-attach.md](docs/releases/Q-attach.md).

### S. The Mapper

Revision 8: the flow graph, the Mapper agent, draft and pinned maps, caution before review, and drift. Agent
pull request #18. Record: [docs/releases/S-mapper.md](docs/releases/S-mapper.md).

### X. Clean up the repository

Decisions D42 and D45: one glossary, used everywhere; docs with one index and one doc for each part of the loop; dead
code removed; LF endings and ruff; tests by area; and what a review of every doc found, fixed, long runs (D45)
included. Agent pull request #20 (`a1bfabd`). The tasks are in [the checklist it merged with][x-full]; its live checks
that need a person are [above](#left-for-a-person). Record: [docs/releases/X-cleanup.md](docs/releases/X-cleanup.md).

### Z. Reliability and safety gaps

Decisions D46 to D48: every flag ends in an analysis, a proposal or a line that says why; trusted code answers a reply
that can't be used, for approval, and every request passes one Policy Gate; a model that can't be reached is tried
again; what expired unseen is listed; everything a dashboard does works from the terminal, and asking from the hub;
`/mcp` needs a token; each control in effect can be undone; and the rest of a long run. Agent pull request #21. The
tasks are in [the checklist at its last task][z-full]. Record: [docs/releases/Z-reliability.md](docs/releases/Z-reliability.md).

### U. Decision history

Decisions D30 and D49: a record of every decision and what came of it, in the instance's store; precedents shown and
given to the Response agent as data; an option that went wrong waits for a person on that unit for a day; policy
suggestions a person reviews; replay and a scorecard. Agent pull request #22. The tasks are in [the checklist it merged
with][u-full]. Record: [docs/releases/U-history.md](docs/releases/U-history.md); [the scorecard](docs/evaluation/scorecard.md).

### T. Attack knowledge

Decisions D29 and D50 to D52: a vetted, pinned subset of MITRE ATT&CK 20.1 and D3FEND 1.6.0; every rule, series and
limit tagged with the techniques it is consistent with, and a coverage page per system; standard rules S2 to S4; the
Investigation agent's hypotheses; what each option counters, beside the comparison; plans trusted code works out from
the techniques seen and the operations a system declares, which wait for a person the first time; D3FEND
recommendations; agent contract 1.3.0's four kinds (block a client, end sessions, reset a password, quarantine a
document); and lab variants modeled on what was seen poorly. Agent pull request #23 (`e05d720`); lab pull request
#13 (`f6e02a4`, released 2026-11-25). The tasks are in [the checklist at its last task][t-full]. Record:
[docs/releases/T-techniques.md](docs/releases/T-techniques.md).

[rev7]: https://github.com/andrewhe6/bounded-response-agent/blob/053760a535d6e67d204eb9e0458b2e7701b3d830/CHECKLIST.md
[rev7-coverage]: https://github.com/andrewhe6/bounded-response-agent/blob/053760a535d6e67d204eb9e0458b2e7701b3d830/CHECKLIST.md#course-description-coverage
[rev7-decisions]: https://github.com/andrewhe6/bounded-response-agent/blob/053760a535d6e67d204eb9e0458b2e7701b3d830/CHECKLIST.md#decisions-already-made-2026-11-09
[rev7-m]: https://github.com/andrewhe6/bounded-response-agent/blob/053760a535d6e67d204eb9e0458b2e7701b3d830/CHECKLIST.md#m-mvp
[rev7-n]: https://github.com/andrewhe6/bounded-response-agent/blob/053760a535d6e67d204eb9e0458b2e7701b3d830/CHECKLIST.md#n-product
[rev7-o]: https://github.com/andrewhe6/bounded-response-agent/blob/053760a535d6e67d204eb9e0458b2e7701b3d830/CHECKLIST.md#o-connectable-systems
[q-full]: https://github.com/andrewhe6/bounded-response-agent/blob/caee6209f005a18dd9ab6df415cb431c512e758d/CHECKLIST.md#q-attach-to-any-system
[x-full]: https://github.com/andrewhe6/bounded-response-agent/blob/a1bfabdb8bf8a72bb5793864ae1ab9d4dcfd2057/CHECKLIST.md#x-clean-up-the-repository
[z-full]: https://github.com/andrewhe6/bounded-response-agent/blob/75f6757f236ea69f19c34cef3989dd37a38e1d82/CHECKLIST.md#z-reliability-and-safety-gaps
[u-full]: https://github.com/andrewhe6/bounded-response-agent/blob/1e07f575f2eb057d5e96fc7b9cd54d312391189d/CHECKLIST.md#u-decision-history
[t-full]: https://github.com/andrewhe6/bounded-response-agent/blob/dbfa3b1dfbe9a0303af82fe0ad33c7e2c8987134/CHECKLIST.md#t-attack-knowledge
