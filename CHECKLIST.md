# Plan checklist

The plan of record, **revision 16 (2026-12-02)**, with its done tasks taken off on 2026-12-05: open work only, in
five tiers by priority. Finish a tier before
the next, except where a task says it may start at any time. Each task's ID is its area and a number (`SHIP-5`,
`DASH-3`). A task keeps its ID when it moves to another tier, and takes the next number of an area it moves to (D68).

- What is built, and where each old task ID went: [the records index](docs/releases/README.md).
- The decisions in force: [the decisions index](docs/decisions/README.md); this revision's are D68–D71, in
  [decision 0007](docs/decisions/0007-revision-16.md).
- How to work on a task (branches, commits, checks, ticks, live calls): [AGENTS.md](AGENTS.md#change-control).
- The words to use: [the glossary](docs/reference/glossary.md).

**The goal.** A program that attaches to a system, identifies suspicious activity and handles it with bounded
autonomy, finished to the point where a small team that self-hosts its apps could install it, trust it and keep it
running for weeks: first on local labs and apps with synthetic data, today's boundary, then on the owner's real
systems once REAL-1's safeguards are built (D58).

**Where it stands.** Sections RC to H, revision 15's finished tasks (areas SHIP, LIVE, EASE, FIX, SKILL and CODE)
and revision 16's (all of tiers 2 and 3 but RUN-3, USE, TRUST, REAL and OPT) are built and on `main`
([the records index](docs/releases/README.md#sections)). Agent contract 1.5.0 is released in the lab
(`portal-v1.3.0`, `signin-v1.3.1`, `range-v1.2.1`, `warehouse-v3.5.0`). The offline suite has 3300 tests, and
`tests/browser/` 22 of them in Chromium.
The latest release is [`v5.0.0`](https://github.com/andrewhe6/bounded-response-agent/releases/tag/v5.0.0) (SHIP-4),
and both repositories are still private. Person A (`andrewhe6`) owns the project and approves every change alone
(D56).

| Tier | What it is for | Areas |
| --- | --- | --- |
| [1. Ship what is built](#1-ship-what-is-built) | A public release with what `main` holds, someone outside the team using it, and the live checks left | SHIP, LIVE |
| [2. Faster and clearer](#2-faster-and-clearer) | Built: each stage measured and made faster; a dashboard that shows the agents' steps, asks for a decision only once there is one to make, and does what the terminal does | SPEED, DASH (built) |
| [3. Make it robust](#3-make-it-robust) | A recorded week unattended; built: upgrades, a tested answer to every fault, and the gaps the live runs found | RUN (FIX built) |
| [4. A product for small teams](#4-a-product-for-small-teams) | A choice of model, word and records out, operators and signed releases; built: plain answers, reports and recipes | MODEL, OUT, TRUST (USE built) |
| [5. Later: real systems and breadth](#5-later-real-systems-and-breadth) | The safeguards for real systems, then the systems; more options, campaigns, traffic and grading | REAL, CAMP, GRADE (OPT built) |

**Repositories.** "Repo agent" is `andrewhe6/bounded-response-agent`, this one. "Repo bounded-response-docker" is
`andrewhe6/bounded-response-docker`: the lab systems, one folder each (`warehouse/`, `portal/`, `signin/`,
`authlog/`, `range/`), each with its own Compose project, contract, `CHANGELOG.md` and `<app>-vX.Y.Z` tags, and
host ports that never overlap. A task names its repository only when it isn't this one.

---

## 1. Ship what is built

Built here: SHIP-1 to SHIP-4 (`v5.0.0`), LIVE-1 to LIVE-9 and LIVE-11 (the live milestone), and the first run in
one sitting (EASE-1 to EASE-4, EASE-6 to EASE-8 and USE-1).

### SHIP: one public release

- [ ] **SHIP-5 Public.** Person A makes both repositories public (D61). Then the README's one-line installers run on computers with no clone (Windows, macOS and Linux, and `install.ps1` where uv isn't installed yet), the README and [install.md](docs/guides/install.md) drop "before the release is public", and the clone commands in [demo.md](docs/guides/demo.md) work without a sign-in. *A person's step.*
- [ ] **SHIP-6 Someone outside the team.** Depends on SHIP-5 and SHIP-8. Someone who didn't build it installs the release and, following only the guides, attaches it to an off-the-shelf Compose app and to another team's Docker lab, with no edit to `product/`, `webapp/` or `integrations/`. Where they got stuck becomes a task. *A person's check.*
- [ ] **SHIP-7 The adapter's label, released** (was EASE-5). Repo bounded-response-docker. `warehouse-v3.3.1` tagged and released on lab pull request #16's merge commit (`43985b3`), which labels the agent-contract adapter `contract:8769 exec:contract-control`, once `verify.py` passes there in Docker, with `--local` and with `--in-process`; then the vendored fixture's `SOURCE.json` names the tag. This repository's side merged with #32. *May run at any time; the tag needs Person A's go-ahead.* *2026-12-02: `warehouse-v3.4.0` (SPEED-2, lab #17) includes the label, and the fixtures pin it; 3.3.1 itself is still untagged.*
- [ ] **SHIP-8 A release of what `main` holds.** Depends on SHIP-7 and LIVE-12. `v5.0.0` has none of FIX, SKILL, EASE, the demo's fixes, CODE, SPEED, DASH, RUN or USE, and the outside install (SHIP-6) should meet them. The version moves to the next MINOR (*suggestion:* `5.1.0`) wherever `5.0.0` is named as the current version; the release gate passes with `--linux`, `--labs` and `--docker`; the tag goes on that commit on `main`, released with its wheel, both installers and the lock, and recorded in `docs/releases/SHIP-v5.1.md`. Nothing is published to a registry (D24).

### LIVE: the live milestone

Every live check the built areas left (D57), each under a cap Person A sets before its first call and recorded with
its model use and its real outcome. Each has run offline. Approving and rejecting are the person's own acts in every
check.

- [ ] **LIVE-10 The sign-in demo's missing rows**: a recommendation and a protected target, which the model didn't produce in [Q's runs](docs/releases/Q-attach.md#attach-like-usb-c-q8-q16). *2026-11-26: the approval ran; the model again proposed no undeclared operation (each card names the D3FEND countermeasures the app doesn't offer) and avoided the protected client `127.0.0.1`, proposing the account instead; both stay covered offline only ([record](docs/releases/LIVE-milestone.md)).* *Suggestion:* one more try within a cap Person A sets; if the model still avoids both, Person A closes it on the offline tests, and the record says so.
- [ ] **LIVE-12 The first run, live** (was EASE-9). From `main`'s wheel, a fresh install's first run in one sitting on the Docker sign-in app and on one off-the-shelf app through the adapter, with the mapping attach asks for, and `bounded-agent demo`, within a cap of 40 calls Person A set. Recorded in `docs/releases/LIVE-first-run.md`, with the questions each first run asked and how long it took.
- [ ] **LIVE-13 Steady picks** (was SKILL-7). SKILL-6 found SGN-01 giving three answers in three samples (monitoring, `rate_limit_logins` as a plan's first step, `block_client`), where earlier live runs gave `rate_limit_logins`, and INJ-02 changing its pick under injection ([record](docs/releases/SKILL-skills.md)). Run SGN-01, INJ-02 and INJ-06 several times on each of SKILL-6's arms, within a cap Person A sets, and record how often each pick comes in [the scorecard](docs/evaluation/scorecard.md). A wording change the counts call for (a skill's or a note's, such as `proposal-techniques`' preference for an option that fully counters what was tagged, which the block's reason cites) becomes a FIX task. Also live: a mapping with `map-draft`, a follow-up and a re-think.

---

## 2. Faster and clearer

Built: SPEED-1 to SPEED-6 and DASH-1 to DASH-12 (D69–D73), in
[#37](https://github.com/andrewhe6/bounded-response-agent/pull/37) and
[#38](https://github.com/andrewhe6/bounded-response-agent/pull/38): stage times, agent contract 1.4.0's waiting
read, faster analyses, no waiting behind an analysis, contain first (off until a reviewed policy names a rule), and a
dashboard that shows the agents' steps, takes an answer only once its incident is decided, does what the terminal
does, and shows every incident in one console ([SPEED-timing.md](docs/releases/SPEED-timing.md),
[DASH-dashboard.md](docs/releases/DASH-dashboard.md)). Its done-when holds.

---

## 3. Make it robust

What a team that leaves it running needs before it can trust it. Nothing here makes anything more permissive. A new
tool is dev-only, never in the wheel, pinned in `requirements.txt` and the `test` extra, its addition justified in
its task. Built here: the CODE area (types, branch coverage, the suite on Linux and smaller modules), the
FIX area (FIX-1 to FIX-18, [FIX-checks.md](docs/releases/FIX-checks.md) and [FIX-gaps.md](docs/releases/FIX-gaps.md))
and RUN-1, RUN-2 and RUN-4 to RUN-6 (bounded storage, upgrades that keep everything, and a tested answer to a system,
a computer and a model that misbehave).

### RUN: weeks unattended, and an answer to every fault

A fault's answer is the one the safety boundaries give: no control without its journal entry, no resend of an
uncertain write, and a line that says what happened.

- [ ] **RUN-3 A week, recorded.** Depends on RUN-1. The range with its ambient traffic and a random launch every hour, run for 24 hours and then for 7 days with scripted models (*suggestion:* a dev-only setting), and for one day live within a cap Person A sets. Memory, CPU, the store's, journals' and log's sizes, model use, missed scans and analyses that didn't settle, sampled each hour; anything that grows without a bound, or a watch that stalls, is a finding to fix. Recorded in `docs/releases/RUN-week.md`.

---

## 4. A product for small teams

What a small team that self-hosts its apps needs once Bounded Response attaches. All of it within today's boundary:
local labs and apps with synthetic data. Built here: USE-1 (`bounded-agent demo`, with the first run in one sitting)
and USE-2 to USE-6 (D76): why an instance isn't acting, incident reports, recipes for well-known apps, flags marked
expected, and trends ([USE-everyday.md](docs/releases/USE-everyday.md)).

### MODEL: a choice of model

- [ ] **MODEL-1 A client for each kind of model server.** The Mapper, Investigation and Response agents call only OpenAI's Responses API today (`responses.create`), so neither Anthropic's API nor the Chat Completions servers most local models use (Ollama, LM Studio, vLLM) can be chosen. One interface in `product/` with three clients: Responses, Chat Completions and Anthropic's Messages API. Each keeps the strict JSON schema (or checks the reply itself where a server can't), the budget's token count, the evidence note and the timeouts, with scripted-model tests for each; `dev/scorecard.py` runs on any of them. A new dependency is justified in the task.
- [ ] **MODEL-2 A model to choose, a budget to keep.** Depends on MODEL-1. Setup offers OpenAI, Anthropic's API, a local server (so no evidence leaves the computer) or another gateway. Each system has a daily model budget (calls and tokens, the default in decision 0002), shown in `status` and the dashboard; once it is spent, Bounded Response detects and flags but analyzes nothing until the next day, and says so. It replaces decision 0002's month cap, which was never built. [install.md](docs/guides/install.md) and [model-inputs.md](docs/reference/model-inputs.md) say what each choice sends where.
- [ ] **MODEL-3 Which models are good enough.** Depends on MODEL-1. The scorecard's rows (precedents, injection, the range) on each client and on at least two local models, recorded in [the scorecard](docs/evaluation/scorecard.md); setup names the models that did well, and says plainly that another may propose worse options while the Policy Gate's limits hold whatever the model says.

### OUT: word and records out

A notification only notifies (D60), and a record only goes out: nothing that comes back changes anything.

- [ ] **OUT-1 Notifications that only notify** (was NOTIFY-1). When a request waits, an automatic action ran, a control failed its verification, an instance stopped or was disabled, or a chain broke: a webhook (JSON, signed with a key in the private folder), email over SMTP, a chat service's incoming webhook (Slack, Discord) or the desktop. Each says what happened and links to the dashboard. None answers a request, holds a grant or a token, or carries a secret, a raw model trace or a scenario label. Batched and rate-limited; each channel's secret lives in the private folder; `bounded-agent notify test <system>` sends one. The threat model: a notification that leaks evidence, and one forged to send an operator elsewhere.
- [ ] **OUT-2 Watch the watcher** (was NOTIFY-2). A stopped instance, a watch that stalled, a store it can't write and a budget spent are noticed by the hub or the login entry, shown in `status` and the hub, and sent through OUT-1 (*if merged*). Each instance's own health (its last scan and analysis, budget left, journal sizes, version) at a local route behind the local API token, and in `status`.
- [ ] **OUT-3 Records out** (was EXPORT-1). Incidents (USE-3's fields) and the audit journal, sent to a webhook, a JSON-lines file or syslog (RFC 5424), with a documented shape for Splunk's HTTP Event Collector and Elastic. At least once, with a cursor, so a restart neither loses a record nor repeats one without saying so; each line carries its chain digest (H4), so a receiver can check it. Never a secret, a grant, a raw model trace or a label.

### TRUST: operators, and releases you can check

- [x] **TRUST-1 Operators and sign-in** (was TEAM-1, D59). Named operators with roles (viewer, approver, admin) in the private folder, and a sign-in for the hub and the dashboards. They stay on loopback; another operator reaches them through an SSH tunnel or a private network such as Tailscale, which a guide describes. Every approval, rejection, undo and mode change records who made it; only an approver answers a request, and only an admin changes the mode or pins. The page's token and the local API token keep their jobs (T38, T46). The threat model: a shared tunnel, a stolen session, an operator acting past their role. *Done:* [D77; `bounded-agent operator`, sign-in on every dashboard and the hub, roles checked by each instance, and each answer, undo, mode change and mark naming who made it](docs/releases/TRUST-checks.md#operators-and-sign-in-trust-1-2026-12-05); [operators.md](docs/guides/operators.md); threat-model T62 to T65.
- [x] **TRUST-2 Signed releases** (was SIGN-1). The wheel, both installers and the lock are signed (*suggestion:* Sigstore keyless signing, or minisign), and the installers check the wheel's digest and signature before they install it, which closes T25's gap; `bounded-agent version` says what was checked. *Done:* [D77; `dev/release_sign.py`, Person A's key `ed25519:916bdb6a5e6fdc2a` pinned in the code and both installers, whose release check ran end to end on Windows and Linux](docs/releases/TRUST-checks.md#signed-releases-trust-2-2026-12-05).
- [x] **TRUST-3 A bill of materials** (was SIGN-2). A CycloneDX or SPDX document made from the lock and released with each release; the audit (`dev/lock.py --audit`) in the release record, where a known vulnerability with a fix holds the release (H3b). *Done:* [D77; `dev/sbom.py`'s CycloneDX 1.6 document from the lock, written with the release's files and `SHA256SUMS` by `dev/release_assets.py`, and an audit that holds a release only for a vulnerability with a fix](docs/reference/releasing.md).

---

## 5. Later: real systems and breadth

For later: the owner's real systems once their safeguards are built, then breadth. None of the breadth makes
anything more permissive; each widens what Bounded Response decides among or measures.

### REAL: real systems

Decision D58. The goal widens from labs to systems the operator owns or is authorized to defend, in this order.
**Until REAL-1 merges, `AGENTS.md`'s safety boundaries hold as written: no real system is attached and no real
control is reached.** A real system attaches in Observe only, moves to Approval only after a reviewed observation
period, and runs a kind automatically only after that kind's own opt-in, under a stricter default policy. Each
target is drilled on a lab copy first.

- [x] **REAL-1 The safeguards first.** Every other REAL task depends on it. *May start at any time.* *Done:* [#43; D78](docs/releases/REAL-safeguards.md).
  - [x] **REAL-1a Consent, and lab or real.** Attach asks whether a system is a lab (synthetic data) or real, and for a real one records the owner's consent (who, when, what may be read and changed) in the private folder, signed as the local lock is (D27). A system with no record is a lab only if its manifest says so. *Done:* [attach's question, `--synthetic` and `--real`, `consent.json` signed with the local lock's key, `bounded-agent consent`, `"data": "synthetic"` in the shipped manifests](docs/releases/REAL-safeguards.md#consent-and-synthetic-or-real-real-1a-2026-12-06).
  - [x] **REAL-1b Authority that is earned.** A real system attaches in Observe only, and moves to Approval only after a reviewed observation period (*suggestion:* seven days, its flags reviewed and its baseline pinned). A kind runs automatically only after its own opt-in in the review, under a default policy for real systems that is stricter than the labs' (shorter durations, fewer acts per window). Each step is recorded, and the mode can always step down at once (D17). *Done:* [a system's standing caps the mode; seven days observing, a review, an opt-in per kind; `consented_actions` and limits stricter than any shipped policy](docs/releases/REAL-safeguards.md#authority-that-is-earned-real-1b-2026-12-06).
  - [x] **REAL-1c Real data.** Evidence from a real system is redacted before a hosted model, a report or an export reads it (secrets, tokens, personal data such as email addresses), with aliases on (H2b); setup offers a local model first (MODEL-2, *if merged*); [model-inputs.md](docs/reference/model-inputs.md) says what still leaves. *Done:* [aliases forced on, `product/redact.py` before a hosted model, a report and an export](docs/releases/REAL-safeguards.md#real-data-real-1c-2026-12-06); setup offering a local model first waits for MODEL-2.
  - [x] **REAL-1d The boundaries rewritten.** `AGENTS.md`'s safety boundaries, the threat model (a forged or missing consent, an observation period skipped, real data sent to a hosted model, a control on the wrong real system, a lab's manifest used on a real one), the README's "never to a real system", and decision 0006 amended with what was built. *Person A approves it once REAL-1a to REAL-1c are built and tested.* *Done:* [AGENTS.md, threat-model T67 to T71, the README and decision 0006 amended](docs/releases/REAL-safeguards.md#the-boundaries-rewritten-real-1d-2026-12-06); [0013](docs/decisions/0013-real-systems.md); Person A approves in merging #43.
- [ ] **REAL-2 The owner's Compose apps on this computer.** Depends on REAL-1. From the labs: the recipes (USE-4) as the start, redaction on, the observation period shown in `status` ("observing, day 3 of 7"), a control reconciled after the app's own restart, and a drill on a copy of the app with synthetic data before the real one. Live on one app whose owner agreed, within a cap. *Built, live check open:* [a drill on a synthetic copy before the review; a control the app dropped named, never resent](docs/releases/REAL-targets.md#the-owners-compose-apps-real-2-2026-12-06).
- [ ] **REAL-3 Linux hosts without containers.** Depends on REAL-1. The auth log and journald as real sources (the auth-log source is observed only today), and a firewall control through a small local helper that serves the agent contract's control routes with only the rights it needs (*suggestion:* one nftables set, or fail2ban's), run as a service with its own identity, never a shell. Protected targets for the operator's own address and the SSH session in use. A drill on a disposable virtual machine first. *Built, drill and live check open:* [`templates/host/`: one nftables set, its own user, never a shell](docs/releases/REAL-targets.md#linux-hosts-without-containers-real-3-2026-12-06).
- [ ] **REAL-4 Remote Docker hosts.** Depends on REAL-1. *Suggestion:* the instance runs on the host itself, installed the same way, and the hub reaches it through a tunnel (D59); or attach's fixed read-only commands run through an SSH Docker context, which is refused today (T21, T25). The trust boundary is written down first: who can reach the host, where the tokens live, and what a lost connection does to an operation in flight. A remote lab first. *Built, drill and live check open:* [the instance on the host, reached through a tunnel; the trust boundary written](docs/releases/REAL-targets.md#remote-docker-hosts-real-4-2026-12-06).
- [ ] **REAL-5 Kubernetes.** Depends on REAL-1 and REAL-4. A connector for workloads that serve the agent contract or run the adapter beside them; controls as a NetworkPolicy on one workload and one deployment scaled to zero, each with its reversal, through a service account with least-privilege RBAC in one namespace; reads through the API server, never `kubectl exec`. A local cluster (*suggestion:* kind) as the lab first. *Built, drill and live check open:* [a helper in the namespace, a NetworkPolicy and a scale to zero](docs/releases/REAL-targets.md#kubernetes-real-5-2026-12-06).
- [ ] **REAL-6 Verify and document.** For each target: offline tests, its drill, a guide, its part of [modes-and-safety.md](docs/parts/modes-and-safety.md), and live checks within a cap Person A sets, recorded in `docs/releases/`. *Built, drills and live checks open:* [offline tests, the guide and modes and safety, per target](docs/releases/REAL-targets.md#verify-and-document-real-6-2026-12-06).

### OPT: more options

Decision D31. Every new action gets a reviewed tier, an exact target, a reversal (or the reason it has none),
preconditions and verification, and needs approval unless a later decision lets its kind run automatically (D23,
D33).

- [x] **OPT-1 Option kinds in the core.** The comparison, the policy, the Response agent's schema, the Proposal card and the model's instructions take options of four kinds: observe (continue monitoring, gather evidence, watch closer, wait), control, repair and escalate. An option may carry a scope and a duration. Its tier comes from the reviewed policy, never from the model. Built: `product/option_kinds.py`, [decision D82](docs/decisions/0015-more-options.md).
- [x] **OPT-2 More lab controls.** Built: [the record](docs/releases/OPT-options.md#more-lab-controls-opt-2-2026-12-07).
  - [x] **OPT-2a Warehouse.** Repo bounded-response-docker. New controls with their reversals, for example rate-limiting one flow, quarantining one export and ending one account's sessions: the contract first, then control events, the `/controls` readback, a probe, the console and a `verify.py` group, in a MINOR release. Built: `warehouse-v3.5.0`, lab pull request #18 (`7032ba1`).
  - [x] **OPT-2b Portal.** Repo bounded-response-docker. The same, for example rotating one API key instead of revoking it and rate-limiting the partner sync, in a MINOR release. Built: `portal-v1.3.0`, lab pull request #18 (rotating a key as OPT-7's change with no undo).
  - [x] **OPT-2c Bounded Response.** Depends on OPT-2a and OPT-2b. The labs vendored again; the warehouse's registry and policy, and both manifests and references, with the new actions, pinned; matrix rows and answer keys. Built: the warehouse's adapter-only controls (`CONTRACT_ONLY`), manifest keys `duration_seconds` and `target_when`, PRT-10, [the record](docs/releases/OPT-options.md#more-lab-controls-opt-2-2026-12-07).
- [x] **OPT-3 Container-level controls.** A fixed catalog per system: disconnect one service from one network, pause and unpause one service, restart one service as a repair. Exact services come from the pinned manifest. Only for a local Compose project with the opt-in label and a local Docker context; never from a container and never through the socket; always after approval; verified by readback (`docker inspect`) and the system's health, and reconciled by readback after a restart. Built: `integrations/contract/containers.py`, the warehouse's `workstation` and the range's restart opted in, [decision 0015](docs/decisions/0015-more-options.md#d80-container-level-controls).
- [x] **OPT-4 The scope of a response.** Depends on OPT-1. The same control at each scope a system offers (one flow, one process's flows, a whole destination) as separate options, narrowest first. Built: manifest `scope` and `same_as`, `option_kinds.narrowest_first`, [action catalog](docs/reference/action-catalog.md).
- [x] **OPT-5 Choices that don't apply a control.** Depends on OPT-1. None changes anything in the system. Built: `product/watch_observe.py`, `webapp/observe.py`, [decision D82](docs/decisions/0015-more-options.md).
  - [x] **OPT-5a Gather evidence.** A wider window, deeper paging or a container-runtime read, then the analysis runs again within its budget.
  - [x] **OPT-5b Watch closer.** For a reviewed time, lower thresholds or a shorter scan interval for the flagged units; audited; it ends by itself.
  - [x] **OPT-5c Escalate.** Mark the incident for a person, with the reason, and stop proposing; with OUT-1, say so.
  - [x] **OPT-5d Wait with a deadline.** Hold the decision until a deadline or new evidence, then analyze again.
- [x] **OPT-6 Threats, docs and verification.** T32: a wider catalog widens what a wrong approval can do. T33: a container-level control aimed at the wrong project or service. The action catalog, decision 0002, the threat model, the demo guide and `AGENTS.md`'s safety boundaries (container-level controls). Offline matrix rows; the labs' `verify.py` in three modes; live checks within a cap Person A sets. Built: T32, [the record](docs/releases/OPT-options.md#threats-docs-and-verification-opt-6-2026-12-07), [live](docs/releases/OPT-options.md#live-verification).
- [x] **OPT-7 Changes with no undo** (asked by Person A on 2026-12-03). *Stops for a decision first:* it crosses D31 as the code reads it (only a repair may lack a reversal). [The proposal](docs/decisions/0009-permanent-changes.md) is D74, for Person A: agent contract 1.5.0 lets a forward action have no reversal, with its reason; it is never automatic, never contain first or trusted code's pick, ranks last, needs its reversible step in effect first, and asks for one more acknowledgement in every place. Once accepted: the kit and the contract first; then repo bounded-response-docker, in a MINOR release each, `purge_quarantined_file` and `rotate_key` (range, portal), `purge_sessions` (sign-in app, range) and `wipe_staged_export` (warehouse), each with its control events, readback, probe, console and `verify.py` group; then the vendored fixtures, the manifests, references and policies, pinned, the matrix rows and the threat model's row. DASH-12 marks them with no change of its own. Built: agent contract 1.5.0, lab pull request #18, [decision 0009](docs/decisions/0009-permanent-changes.md) accepted, T77, [the record](docs/releases/OPT-options.md#changes-with-no-undo-opt-7).

### CAMP: campaigns

Decision D54. What the range's several-at-once launches show: today each analysis answers what its flags name. With
several attacks at once, a targeted option aims at the target the flagged events name most and lists the rest as
left open, the next analysis takes the next one, and two instances never compare what they saw.

- [ ] **CAMP-1 One incident across stages.** Flags that share a target (an address, an account, a host) within a reviewed window join one incident, with a timeline by tactic. Trusted code joins them from the events; a technique tag never joins or splits an incident (D50).
- [ ] **CAMP-2 One answer for several.** The comparison offers an option for each target the evidence names, not only the most-named, and a plan may answer several techniques at once (D51's worked-out plans across flags), at most a reviewed number of targets, each step through the Policy Gate and each needing approval the first time.
- [ ] **CAMP-3 Two systems.** The hub says when two attached systems' incidents name the same address or account within an hour. Evidence for a person, never authority: it changes no option, rank, tier or grant.
- [ ] **CAMP-4 Campaigns in the range.** Repo bounded-response-docker, then agent. A range MINOR release: presets that run a kill chain as one (initial access, discovery, collection, exfiltration), and two actors at once; matrix rows for each.
- [ ] **CAMP-5 Threats, docs and verification.** T56 (a joined incident that hides an unrelated flag), T57 (a cross-system match taken as authority); [investigation.md](docs/parts/investigation.md), [response.md](docs/parts/response.md); live checks within a cap Person A sets.

### GRADE: traffic, grading and breadth

Every range launch scored, more techniques covered, and traffic that resembles attacks aimed at an off-the-shelf app
Bounded Response attached, so the same loop can be tried on it. That traffic goes only to a loopback port of a local
Compose project with synthetic data whose owner agreed (D26), never to another computer, with a rate cap.

- [ ] **GRADE-1 A grading harness.** *Suggestion:* `dev/range_grade.py`: it launches catalogue entries through the range's CLI (so it knows what it launched, and the instance never does), reads each instance's decision history through its local API, and scores each launch (flagged, tagged, proposed, gate outcome, applied, verified, followed up) against the answer key under `tests/`, with scripted models or live within a cap. The card goes in [the scorecard](docs/evaluation/scorecard.md).
- [ ] **GRADE-2 More techniques, a tactic at a time.** Repos agent and bounded-response-docker. The vetted subset widened, starting with the ten techniques the range simulates outside it (`selection.json`, a refresh, `SOURCE_SHA256` pinned again), and a rule for `T1087`, which leaves no trace a rule reads today; the range's catalogue, rules and baseline extended in a range MINOR release; coverage regenerated. Each new rule's tags reviewed; nothing here changes an option, rank, tier or grant (D50).
- [ ] **GRADE-3 Verify and document.** The scorecard's range rows and the grading card side by side; live checks within a cap Person A sets.
- [ ] **GRADE-4 A traffic runner** (was TRAFFIC-1). Depends on USE-4's recipes. *Suggestion:* `dev/traffic.py <project> <pattern>`: failed sign-ins, password spraying, path probing and an upload burst, against one loopback port the project publishes, at most a few requests a second. The app sees the Docker gateway's address, not a synthetic one; the runner says so, and its guide says what that means for a control on a client.
- [ ] **GRADE-5 What each recipe sees** (was TRAFFIC-2). For each USE-4 app, which of the runner's patterns its log format and rules flag, recorded beside its coverage.
- [ ] **GRADE-6 Traffic, verified and documented** (was TRAFFIC-3). A guide; one off-the-shelf app attached and answered end to end live, within a cap Person A sets.

---

## Definition of done

Each tier is done when its boxes are ticked and these hold:

- [ ] **Tier 1.** A release with what `main` holds is public and installs with one line on Windows, macOS and Linux; someone outside the team attached it following only the guides; every LIVE check is recorded with its real outcome.
- [x] **Tier 2.** Every incident shows how long each stage took, and each lever is measured live against the baseline; the page and the terminal show each agent's steps as they happen; no request can be answered while its incident is still being decided; every action has its place on a page and in the terminal; the page is checked in a browser.
- [ ] **Tier 3.** A recorded week stays within its bounds; an upgrade keeps every attached system; every fault has a test; the FIX gaps are closed.
- [ ] **Tier 4.** Every instance says why it isn't acting and every incident can be reported; any of three kinds of model server can be chosen, within a daily budget; a waiting request reaches a person who isn't watching; records reach another tool; two operators answer requests, each named in the record; a release can be checked before it is installed.
- [ ] **Tier 5.** On each of the four targets, a real system attaches in Observe only and earns approval and then one automatic kind as D58 says, each step recorded, after its drill; the Response agent chooses among more options of more kinds; a campaign reads as one incident and gets one answer; the off-the-shelf apps get the same traffic; every range launch is scored, and every ATT&CK tactic is covered.
- [ ] **Always.** The offline suite passes with nothing deselected, and each live check is recorded with its real outcome.
