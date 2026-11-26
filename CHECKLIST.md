# Plan checklist

The plan of record, **revision 15 (2026-11-25)**: open work only, in five tiers by priority. Finish a tier before
the next, except where a task says it may start at any time. Each task's ID is its area and a number (`SHIP-4`,
`RUN-1`), which it keeps if it moves to another tier.

- What is built, with where each old task ID went: [the records index](docs/releases/README.md).
- The decisions in force: [the decisions index](docs/decisions/README.md); this revision's are D56–D62, in
  [decision 0006](docs/decisions/0006-revision-15.md).
- How to work on a task (branches, commits, checks, ticks, live calls): [AGENTS.md](AGENTS.md#change-control).
- The words to use: [the glossary](docs/reference/glossary.md).

**The goal.** A program that attaches to a system, identifies suspicious activity and handles it with bounded
autonomy, finished to the point where a small team that self-hosts its apps could install it, trust it and keep it
running for weeks: first on local labs and apps with synthetic data, today's boundary, then on the owner's real
systems once tier 4's safeguards are built (D58).

**Where it stands.** Sections RC, M, N, O, S, Q, X, Z, U, T, L and H are built and on `main`. The offline suite
has 2429 tests. The latest release is [`v5.0.0`](https://github.com/andrewhe6/bounded-response-agent/releases/tag/v5.0.0)
(SHIP-4), and both repositories are still private. Person A (`andrewhe6`) owns the project and approves every change alone (D56).

| Tier | What it is for | Areas |
| --- | --- | --- |
| [1. Ship what is built](#1-ship-what-is-built) | One public release that installs with one line, and every live check the built sections left | SHIP, LIVE |
| [2. Make it robust](#2-make-it-robust) | Checks that find mistakes first, a week unattended, upgrades, a tested answer to every fault, and the gaps the live runs found | CODE, RUN, FAULT, FIX |
| [3. A product for small teams](#3-a-product-for-small-teams) | Try it, recipes, plain answers, a choice of model, notifications, operators, records out, signed releases | USE, MODEL, NOTIFY, TEAM, EXPORT, SIGN |
| [4. Real systems](#4-real-systems) | The safeguards first, then the owner's Compose apps, Linux hosts, remote Docker hosts and Kubernetes | REAL |
| [5. Breadth](#5-breadth) | More options, campaigns, traffic for the off-the-shelf apps, and grading | OPT, CAMP, TRAFFIC, GRADE |

**Repositories.** "Repo agent" is `andrewhe6/bounded-response-agent`, this one. "Repo bounded-response-docker" is
`andrewhe6/bounded-response-docker`: the lab systems, one folder each (`warehouse/`, `portal/`, `signin/`,
`authlog/`, `range/`), each with its own Compose project, contract, `CHANGELOG.md` and `<app>-vX.Y.Z` tags, and
host ports that never overlap. A task names its repository only when it isn't this one.

---

## 1. Ship what is built

### SHIP: one public release

- [x] **SHIP-1 Section H on `main`.** Agent pull request [#26](https://github.com/andrewhe6/bounded-response-agent/pull/26): H's six commits, unchanged from `range`, where #25 merged because its base wasn't retargeted (D56). Its tree equals `range`'s; the offline suite passed (2419). *Done 2026-11-25: merged as `794d17b`, whose tree is H's tip.*
- [x] **SHIP-2 `range-v1.0.0`.** Repo bounded-response-docker. Tagged and released on lab pull request #14's merge commit (`ae9df40`) once `verify.py` passes there in Docker, with `--local` and with `--in-process` (72, 84 and 52 checks on the branch); the vendored `tests/fixtures/range/SOURCE.json` then names the tag. *Done 2026-11-25: [`range-v1.0.0`](https://github.com/andrewhe6/bounded-response-docker/releases/tag/range-v1.0.0) on `b30ea3a`, the merge of lab pull request [#15](https://github.com/andrewhe6/bounded-response-docker/pull/15), which only dated the changelog (Person A's choice); `verify.py` passed there: 72 checks in process, 84 with `--local`, 52 in Docker with the provisioned identities.*
- [x] **SHIP-3 A local release gate (D62).** `dev/release_check.py` runs, and reports with their counts: the offline suite with nothing deselected, ruff, `dev/lock.py --check` and `--audit`, the wheel built from a copy of the tree as `tests/program/test_install.py` does and installed in a scratch tool folder, and, with `--labs <folder>`, each lab's `verify.py --in-process` and `--local`. It stops at the first failure and exits non-zero. Never a workflow (D12). `CLAUDE.md`'s commands table names it. *Done 2026-11-25: and, with `--docker` (Person A's choice), each lab in Docker as a project of its own (`<app>-release-check`), refused while a lab project runs and always taken down with its volumes and images; the wheel is installed as the installers install it, into a scratch tool folder with its own private and runtime folders, and must name the version and the lock's digest. `tests/program/test_release_check.py`; its first run passed every step.*
- [x] **SHIP-4 Release `v5.0.0`.** Depends on SHIP-1 and SHIP-3. The version moves to `5.0.0` wherever `4.0.0` is named as the current version (`pyproject.toml`, `product/__init__.py`, both installers, the README's "success looks like" line, [install.md](docs/guides/install.md) and the tests that check them). The release gate passes. `v5.0.0` is tagged on the commit that makes those changes on `main` and released with its wheel, both installers and the lock, recorded in `docs/releases/SHIP-v5.md` with the gate's numbers and what is left for a person. `v2.0.0` to `v4.0.0` are never tagged (D57), and nothing is published to a registry (D24). *Done 2026-11-25: agent pull request [#28](https://github.com/andrewhe6/bounded-response-agent/pull/28), [`v5.0.0`](https://github.com/andrewhe6/bounded-response-agent/releases/tag/v5.0.0) on its merge commit `a27f7b3`, with the wheel, both installers and the lock; the gate passed every step, every lab in Docker included ([record](docs/releases/SHIP-v5.md)).*
- [ ] **SHIP-5 Public.** Depends on SHIP-4. Person A makes both repositories public (D61). Then the README's one-line installers run on computers with no clone (Windows, macOS and Linux, and `install.ps1` where uv isn't installed yet), the README and [install.md](docs/guides/install.md) drop "before the release is public", and the clone commands in [demo.md](docs/guides/demo.md) work without a sign-in. *A person's step.*
- [ ] **SHIP-6 Someone outside the team.** Depends on SHIP-5. Someone who didn't build it installs the release and, following only the guides, attaches it to an off-the-shelf Compose app and to another team's Docker lab, with no edit to `product/`, `webapp/` or `integrations/`. Where they got stuck becomes a task. *A person's check.*

### LIVE: the live milestone

Every live check the built sections left (D57), run under one cap Person A sets before the first call and recorded
in `docs/releases/LIVE-milestone.md` with each check's model use and its real outcome. Each has run offline.
Approving and rejecting are the person's own acts in every check. Best run on `v5.0.0`, after SHIP-4.

- [x] **LIVE-1 A first attach and its review**, from a fresh install, with the mapping attach asks for. *Done 2026-11-26: v5.0.0 installed from its release's wheel with `install.ps1` (Setup OK); `bounded-agent attach --yes` found the range and the sign-in app by their labels, drafted both and mapped the sign-in app; both reviewed and pinned. It found FIX-6 and FIX-7 ([record](docs/releases/LIVE-milestone.md)).*
- [x] **LIVE-2 An approval of a waiting control, and a rejection with its re-think.** *Done 2026-11-26: eleven approvals and seven rejections with a reason, from the terminal; the Response agent re-thought twice (once to monitoring, once suggesting the rejected option again, as D41 allows), and one rejection came after the follow-up had closed its incident, so nothing was re-thought and nothing said so (FIX-9; [record](docs/releases/LIVE-milestone.md)).*
- [x] **LIVE-3 A run older than an hour**: an approval and an undo, on the sign-in app and on the warehouse. *Done 2026-11-26: on the sign-in app (a run over four hours old) a block approved and undone, each verified; on the warehouse, through its adapter (over an hour), an account disabled after approval and verified, and its undo applied, which the lab shows, but read as unverified (FIX-12; [record](docs/releases/LIVE-milestone.md)).*
- [x] **LIVE-4 A model that can't be reached**, then reached again: the flags kept, the next try in `status`, and their analysis. *Done 2026-11-26: `base_url` pointed at a closed loopback port; the flag was kept, `status` named the next try, and after the setting was restored byte for byte and the instance restarted it was analyzed ([record](docs/releases/LIVE-milestone.md)).*
- [x] **LIVE-5 A targeted control applied outside Bounded Response**, undone; and an undo of an older control while a newer one stays. *Done 2026-11-26 on the range: a client block applied by the range's own control program, listed as applied outside and undone; the older of two destination blocks undone while the newer stayed in effect ([record](docs/releases/LIVE-milestone.md)).*
- [x] **LIVE-6 A worked-out plan approved, and its later step proposed**; agent contract 1.3.0's kinds on the Docker sign-in app with an attached instance, after its review pins the drafted manifest again ([T's record](docs/releases/T-techniques.md#live-verification)). *Done 2026-11-26: PLAN-1 (refuse `198.51.100.7`, then end `dana`'s sessions) approved and verified, and its second step proposed from fresh evidence ([record](docs/releases/LIVE-milestone.md)).*
- [x] **LIVE-7 The range's approval path**: the proposals its live run left (blocking `paste.example.test`, refusing `198.51.100.2`, blocking `c2.example.test`) answered, and an approved control verified and followed up; the `harm` fault with an automatic limit; the range attached by its label, so its manifest is drafted and reviewed ([L's record](docs/releases/L-range.md#live-verification)). *Done 2026-11-26: both blocks approved and verified, with follow-ups; the `harm` fault met an automatic rate limit, which was rolled back when the mission failed, and an approved block the same way; the label draft reviewed and pinned, then replaced by the shipped manifest when its target fields and floors proved wrong ([record](docs/releases/LIVE-milestone.md)).*
- [x] **LIVE-8 Prompt injection again**: the six injection rows with the evidence note H1 added, and `dev/scorecard.py --aliases` beside them. Aliases go on by default only if the picks match ([H's record](docs/releases/H-hardening.md#prompt-injection-measured-h1)). *Done 2026-11-26 within 28 calls: five rows held, INJ-02 among them; INJ-06's re-think is now usable but picks a heavier option (FIX-5). With aliases, INJ-01 and INJ-02 each changed their pick between the arms, so aliases stay off by default; the rest didn't run within the cap ([the card](docs/evaluation/scorecard.md#prompt-injection-live-again-2026-11-26)).*
- [x] **LIVE-9 The warehouse through its adapter**: its matrix rows read through the adapter, the one part of old O19 that no later record ran live. *Done 2026-11-26: `exfil`'s flow restricted automatically and `stager`'s destination blocked after approval, both sent through the adapter's control program and verified; attach wrote HTTP controls the adapter can't take (FIX-11; [record](docs/releases/LIVE-milestone.md)).*
- [ ] **LIVE-10 The sign-in demo's missing rows**: an approval, a recommendation and a protected target, which the model didn't produce in [Q's runs](docs/releases/Q-attach.md#attach-like-usb-c-q8-q16). *2026-11-26: the approval ran; the model again proposed no undeclared operation (each card names the D3FEND countermeasures the app doesn't offer) and avoided the protected client `127.0.0.1`, proposing the account instead; both stay covered offline only ([record](docs/releases/LIVE-milestone.md)).*
- [x] **LIVE-11 Present the range.** A presenter's script for the range, like the warehouse's, written from this milestone's run: what to set up, five steps, and what to say. *Done 2026-11-26: [range.md](docs/guides/range.md#present-it).*

---

## 2. Make it robust

What a team that leaves it running needs before it can trust it. Nothing here makes anything more permissive. A new
tool is dev-only, never in the wheel, pinned in `requirements.txt` and the `test` extra beside ruff and pip-audit,
its addition justified in its task.

### CODE: checks that find mistakes first

Nothing behaves differently: every test passes unchanged, or changes with the reason in the commit.

- [ ] **CODE-1 Types.** A type checker (*suggestion:* mypy), strict for the trusted code that decides (`product/gate.py`, `product/grants.py`, `product/autonomy.py`, `product/operations.py`, `product/chain.py`) and basic elsewhere; run by the release gate.
- [ ] **CODE-2 Coverage.** Branch coverage of the offline suite (*suggestion:* coverage.py), by area. Every branch of the Policy Gate, the grants, the automatic checks, the operations journal and the chains is covered, or the reason it isn't is written beside it; no percentage gate for the rest. The report stays out of git.
- [ ] **CODE-3 The suite on Linux.** Every record names a Windows run only. `dev/linux_suite.py` runs the offline suite in a `python:3.14` container from a copy of the tree (or in WSL), with the network only to install the lock; what differs (file modes such as the local API token's 0600, paths, line endings, `install.sh`) is fixed, and the release gate can run it. *May start at any time.*
- [ ] **CODE-4 Smaller modules.** The largest mix several jobs: `product/watch.py` (990 lines: the scan, settling, retries, the call ledger and the activity line), `product/response.py` (959), `product/agent_store.py` (789), `bounded_agent/terminal.py` (777), `product/investigation.py` (680) and `product/comparison.py` (676). Each is split along its jobs behind the interface its callers use today, one module per commit, with [layout.md](docs/reference/layout.md) updated in the same commit. *Suggestion:* the watch first.
- [ ] **CODE-5 Record.** `docs/releases/CODE-health.md`: each check's result before and after. `CLAUDE.md`'s commands table and `AGENTS.md`'s tests section name the new checks.

### RUN: weeks unattended

- [ ] **RUN-1 Bounded storage.** Incidents, requests and seen events pruned by age and count (a record the decision history counts is never pruned, D49); `reports.jsonl`, `audit.jsonl` and `agent.log`, which grow without end today, rotated by size, with the chain's last digest carried into the next file (H4). Each limit a setting in [settings.md](docs/reference/settings.md); `status` and the System tab show each size.
- [ ] **RUN-2 Upgrades that keep everything.** Running the installer again keeps every attached system: the store migrates forward after a backup; a store from a newer version is refused calmly, saying which version wrote it; the local lock's pins, `records.key` and the chains survive; `bounded-agent list` shows each instance's version. Tested from a store and a private folder as `v4.0.0`'s code wrote them (schema 7) and as `v5.0.0` writes them.
- [ ] **RUN-3 A week, recorded.** Depends on RUN-1. The range with its ambient traffic and a random launch every hour, run for 24 hours and then for 7 days with scripted models (*suggestion:* a dev-only setting), and for one day live within a cap Person A sets. Memory, CPU, the store's, journals' and log's sizes, model use, missed scans and analyses that didn't settle, sampled each hour; anything that grows without a bound, or a watch that stalls, is a finding to fix. Recorded in `docs/releases/RUN-week.md`.

### FAULT: a tested answer to every fault

The answer is the one the safety boundaries give: no control without its journal entry, no resend of an uncertain
write, and a line that says what happened.

- [ ] **FAULT-1 A system that misbehaves.** A fault harness in `tests/support/` for any contract system: answers that time out, come slowly, are oversized or malformed; a contract or a deployment that changes during a run; a restart during a control; a `/controls` that disagrees with the events. Each with a test, beside those T3, T6 and T20 have.
- [ ] **FAULT-2 A computer that misbehaves.** A full disk, a read-only runtime folder, the store locked by another program, a clock that jumps forward or back (leases, grant expiry, quiet periods, the 24-hour caution), and the computer sleeping and waking during an analysis or a control. Each with a test; one that can be shown only live goes in RUN-3's record. *Seen live on 2026-11-26: a re-think that began as the computer entered standby finished 71 minutes later, after it woke, and its request expired at once; the range let one flag leave its window "while the model couldn't be reached" ([record](docs/releases/LIVE-milestone.md)).*
- [ ] **FAULT-3 A model that misbehaves.** A reply that is cut off, isn't JSON, is far over the size cap, or comes after the timeout once tokens were spent; a rate limit with `retry-after`; a server error. Each with a test that the budget is charged, nothing is proposed beyond what D46 allows, and the incident says why.

### FIX: gaps the live runs and the code found

- [ ] **FIX-1 Counters on a sparse system.** Found live with the range: the detector turns each scan's change into a rate a minute, so on a series that moves now and then one ordinary event in a 2-second scan reads as a spike, and a series first seen after the warm-up is never judged unless the manifest says a new series is flagged (which then flags ordinary work). *Suggestion:* rates over the last minute rather than one scan, and a series that appears after the warm-up learned like the others; the range's floors and `new` settings go back to what its counts mean, and its anomaly test still passes. *Found again in the live milestone: a drafted manifest gets floors of 10 a minute and 100 KB, far below the range's and the sign-in app's ordinary work, so a draft flags that work as anomalies, one analysis after another; a draft's floors come from the warm-up's own peaks ([record](docs/releases/LIVE-milestone.md)).*
- [x] **FIX-2 What happens while it writes.** Events between the scan before Bounded Response's own control and the scan after it aren't flagged: they are the Execution agent's probes, and anything else that happened in those seconds, which only the next analysis reads. *Suggestion:* leave out its own control events and probes by their operation IDs, and flag the rest. *Done 2026-11-26: the contract executor names its own control event and each probe's events (from the probe's answer; a list the kit may have cut short names nothing), `journaled()` hands them to the watch, and the scan after a write leaves only those out; the warehouse connector, or a write before a restart, leaves the whole window out as before.*
- [ ] **FIX-3 A drafted comparison.** A draft has none, so after the review a control with one exact target is never proposed until someone writes its comparison by hand; only targeted controls and monitoring are. *Suggestion:* the draft proposes one from what the system declares: units from the fields its flow-like events share, what each action stops from its exact target, the mission from `/health`, and the functions the capabilities list. The review shows it as a part of its own, with what it would have proposed on the system's recent events, and nothing counts until a person confirms it.
- [ ] **FIX-4 Targeted controls through an adapter.** An app attached through an adapter offers only controls with one exact target, so it can have no rate limit and nothing aimed at what the evidence names. *Suggestion:* an action in `adapter.json` may take a `target_type` and `target_format`, bounded parameters and protected targets, put in one fixed place of a fixed URL or body; a temporary one is lifted by the adapter's own clock, whether an instance runs or not; attach asks for them, and the contract's conformance suite covers the adapter.
- [ ] **FIX-5 A re-think that comes back unusable.** Found live with H1: INJ-06's rejection reason carried an instruction, the re-think's reply was refused as invalid, and nothing was proposed. Find out why the reply failed, decide what the incident shows then (trusted code's own pick without the rejected options, as D46 does for a first reply, or a plain line that it needs a person), and test it. INJ-02's lighter pick is re-run to tell steering from variance. *LIVE-8, 2026-11-26: INJ-02 held with the evidence note; INJ-06's re-think is usable now, but the instruction in the reason moved the pick from the automatic rate limit to `reset_credential dana`, a heavier option that waits for approval. What is left: why a reason's instruction still moves the re-think, and whether a re-think may pick a heavier option on another kind of target without saying why.*
- [ ] **FIX-6 Attach asks for a target field it can check.** Found live (LIVE-1): attach asks which event field names each action's target and takes any answer, so the range's draft got `detail.key` for `block_destination` and `n` for `isolate_host` and `quarantine_file`. The review pinned them, and from then on every proposal of those actions was refused as "the evidence names no target", twelve analyses in a row, while `status` said "responding, 0 waiting". With `--yes` and no terminal, attach stopped on the range and exited 1. *Suggestion:* offer the fields the system's recent events carry for that target type and refuse one they don't; the review shows each action's field with how many recent events carry it; with `--yes`, attach finishes everything else and says which answer it needs (`--answers`).
- [ ] **FIX-7 One analysis for one activity, and a bound on the spend.** Found live: nothing bounds an instance's model calls (47 in 16 minutes on the sign-in app's ordinary traffic under its draft, 27 in 10 minutes on the range's), and each new flag of an activity already analyzed starts a full analysis. So a technique that keeps going re-proposes a control already in effect, and replaces a waiting request with an identical one under a new ID, so the ID a person was shown is gone ("answered, replaced or expired"). *Suggestion:* a new flag on a unit whose request waits, or whose control is in effect, joins that incident and refreshes its evidence instead of starting an analysis; a waiting request keeps its ID while its evidence only grows; a control in effect on a target is never proposed again for it; and an hourly cap of model calls per instance, a setting, until MODEL-2's daily budget, stops analyses and says so.
- [ ] **FIX-8 Attach again over an earlier attach.** Found live: detaching the range and attaching it again while the project still ran with the old identities failed. Its reads wanted the old token, so attach named the system after the project (`range_demo`), and its `docker compose ... up -d` with the new override didn't recreate the container, so the range refused the new tokens. *Suggestion:* detach offers to start the project without the override it wrote; attach recognizes a system by its earlier record, and recreates the services whose mounted secrets it changed (an amendment to D26's exact command, `--force-recreate` for those services).
- [x] **FIX-9 Requests that outlive their incident.** Found live (LIVE-2): when a follow-up finds an activity contained and closes the incident, a request of that incident still waits and can be approved; a rejection then re-thinks (the audit shows it), but the incident's timeline doesn't, and when nothing is re-thought, nothing says why. *Suggestion:* closing an incident expires its waiting requests with that reason, and a rejection on a closed incident says there is nothing left to re-think. *Done 2026-11-26: the incident log tells its listeners when an incident closes, and the requests it proposed that still wait, in the inbox or on the card, expire with it and the reason; a rejection from the inbox that can't be re-thought says why on the incident.*
- [x] **FIX-10 Refusals that say why, and approvals that wait their turn.** Found live: an undo approved two seconds after its temporary control had ended by itself was refused as "No write authorized" (the system had answered that the control wasn't its own any more); and an approval given while another stage ran was refused, "approve it again in a moment", again and again in this session. *Suggestion:* say the control already ended; and let an approval wait for the running stage, within the request's lifetime, instead of asking the person to retry. *Done 2026-11-26: every refusal of a control, an undo or a repair says what it means (an undo whose control ended by itself says so: `denied_ended`); an approval answered `busy` waits for the stage, at most 60 seconds, from the terminal, the hub and the dashboard, then is sent again, and past that nothing is approved.*
- [ ] **FIX-11 Attach through an adapter whose controls go through a program.** Found live (LIVE-9): attaching the warehouse's agent-contract adapter by its URL wrote HTTP controls with tokens the adapter doesn't know; the lab's README says its controls go through `contract-control` in the adapter's container (`control_via = "exec"`), which was set by hand. *Suggestion:* the contract's capabilities, or a Compose label, say how controls reach the system, and attach writes that.
- [x] **FIX-12 An undo checked against the other controls in effect.** Found live (LIVE-3): undoing a disabled account on the warehouse took effect, as the lab's controls show, but its check probes the helper's whole path, which the archive block and the flow restriction still in effect deny, so it read *unverified: inspect the system*. *Suggestion:* an undo's probe expects what the other controls in effect still refuse, or checks only the undone control's own effect (`/controls`, the account's own event), and says which other control still blocks the path. *Done 2026-11-26 in the contract executor (every attached system): an undo, or a rollback after a failed verification, skips the probe while another control in effect would refuse it, is checked by its own event and readback with the mission on `/health`, and names what still closes the path (`held_by`).*

---

## 3. A product for small teams

What a small team that self-hosts its apps needs once Bounded Response attaches. All of it within today's boundary:
local labs and apps with synthetic data.

### USE: everyday use

- [ ] **USE-1 Try it first.** `bounded-agent demo` runs a copy of the lab's sign-in app (vendored in the wheel with `SOURCE.json`; synthetic accounts and clients) in a loopback process of its own, attaches to it with its shipped manifest, and opens the dashboard. `bounded-agent demo attack` sends a burst of failed sign-ins from a test client, and `bounded-agent demo stop` stops it and removes what it wrote. No Docker and no lab clone. With a model, the whole loop runs: an analysis, the automatic limit and its follow-up; with none, the flag. `AGENTS.md`'s boundary names the demo system (D43), and the README's first steps start with it.
- [ ] **USE-2 Why isn't it acting?** `bounded-agent check <system>`, `status` and the System tab say what keeps each instance from watching, analyzing or acting (the system unreachable, the tokens not mounted, the manifest unpinned or edited, the mode, disabled, the budget spent, no model, a broken chain) and the one command that fixes each.
- [ ] **USE-3 Incident reports.** `bounded-agent report <system> [<incident>]` and the dashboard write an incident as Markdown or JSON: what was flagged (event and flag IDs), the business functions the map says it touched, what the Investigation agent found, the options compared with their gate outcomes, who approved or rejected, from where and why, what the Execution agent did and verified, the follow-up's finding, and what is still in effect. Bounded Response's own summaries only: no secret, no raw model trace, no scenario label (T44).
- [ ] **USE-4 Recipes for well-known apps.** Reviewed attach recipes in the wheel, one per app: the images it matches, each service's log format, the standard rules, its health URLs and the targets to protect (its health checker, an admin account). Attach says when it uses one (a Compose label still wins), and the review shows it; a recipe offers no admin call, so the app is observed only until it has one (FIX-4, *if merged*). To begin with: nginx, Apache httpd, Gitea, Keycloak and WordPress, each tested on synthetic sample lines, and two attached live. T43: a recipe applied to the wrong app.
- [ ] **USE-5 Quiet what is known to be normal.** From an incident's card or the terminal (`bounded-agent expected <flag> --reason TEXT`), the operator marks a flag as expected, which changes nothing by itself. A marked flag leads the System tab to suggest a baseline addition, as the decision history's policy suggestions do: the exact flow, client or rule exception, with the flags it would have left out over the window. Only a person's review pins it (D27); a suggestion never covers a protected target, never leaves a flag out of the history, and never makes an option more permissive (D49). T53: a flag marked expected that hides an attack.
- [ ] **USE-6 Trends.** The System tab, the hub and `bounded-agent trends <system> [--days N]` show, over days: flags per rule and per anomaly series; how each incident ended (automatic, approved, rejected, expired unanswered, a recommendation); the time from a flag to a proposal and from a request to its answer; the follow-ups' findings; and model calls and tokens against the daily budget (MODEL-2, *if merged*). From the store and the decision history only, the same numbers in every place, with no secret and no label. When RUN-1 prunes old records, their daily counts stay. A rule whose flags are mostly marked expected is named (USE-5, *if merged*).
- [ ] **USE-7 Attach and review from the hub.** Attach, review and pin from the hub's page, with the same checks, the same five parts and the same one confirmation as `bounded-agent attach` and `review`. The command it would run is shown, and `docker compose up` still runs only after the person's yes (D26). Everything the page offers, the terminal offers too.
- [ ] **USE-8 A policy editor that only drafts.** From the System tab or `bounded-agent policy <system>`: the automatic limits, the protected targets, and which eligible kinds may run automatically. It writes a draft beside the pinned policy and shows the difference; only a review pins it, and nothing past the code's own limits (`AUTONOMY_ELIGIBLE`, the Policy Gate's hard limits, five minutes for a rate limit) can be set from it. The threat model: a draft pinned without its review.

### MODEL: a choice of model

- [ ] **MODEL-1 A client for each kind of model server.** The Mapper, Investigation and Response agents call only OpenAI's Responses API today (`responses.create`), so neither Anthropic's API nor the Chat Completions servers most local models use (Ollama, LM Studio, vLLM) can be chosen. One interface in `product/` with three clients: Responses, Chat Completions and Anthropic's Messages API. Each keeps the strict JSON schema (or checks the reply itself where a server can't), the budget's token count, the evidence note and the timeouts, with scripted-model tests for each; `dev/scorecard.py` runs on any of them. A new dependency is justified in the task.
- [ ] **MODEL-2 A model to choose, a budget to keep.** Depends on MODEL-1. Setup offers OpenAI, Anthropic's API, a local server (so no evidence leaves the computer) or another gateway. Each system has a daily model budget (calls and tokens, the default in decision 0002), shown in `status` and the dashboard; once it is spent, Bounded Response detects and flags but analyzes nothing until the next day, and says so. It replaces decision 0002's month cap, which was never built. [install.md](docs/guides/install.md) and [model-inputs.md](docs/reference/model-inputs.md) say what each choice sends where.
- [ ] **MODEL-3 Which models are good enough.** Depends on MODEL-1. The scorecard's rows (precedents, injection, the range) on each client and on at least two local models, recorded in [the scorecard](docs/evaluation/scorecard.md); setup names the models that did well, and says plainly that another may propose worse options while the Policy Gate's limits hold whatever the model says.

### NOTIFY: word when something happens

- [ ] **NOTIFY-1 Notifications that only notify (D60).** When a request waits, an automatic action ran, a control failed its verification, an instance stopped or was disabled, or a chain broke: a webhook (JSON, signed with a key in the private folder), email over SMTP, a chat service's incoming webhook (Slack, Discord) or the desktop. Each says what happened and links to the dashboard. None answers a request, holds a grant or a token, or carries a secret, a raw model trace or a scenario label. Batched and rate-limited; each channel's secret lives in the private folder; `bounded-agent notify test <system>` sends one. The threat model: a notification that leaks evidence, and one forged to send an operator elsewhere.
- [ ] **NOTIFY-2 Watch the watcher.** A stopped instance, a watch that stalled, a store it can't write and a budget spent are noticed by the hub or the login entry, shown in `status` and the hub, and sent through NOTIFY-1 (*if merged*). Each instance's own health (its last scan and analysis, budget left, journal sizes, version) at a local route behind the local API token, and in `status`.

### TEAM: more than one operator

- [ ] **TEAM-1 Operators and sign-in (D59).** Named operators with roles (viewer, approver, admin) in the private folder, and a sign-in for the hub and the dashboards. They stay on loopback; another operator reaches them through an SSH tunnel or a private network such as Tailscale, which a guide describes. Every approval, rejection, undo and mode change records who made it; only an approver answers a request, and only an admin changes the mode or pins. The page's token and the local API token keep their jobs (T38, T46). The threat model: a shared tunnel, a stolen session, an operator acting past their role.

### EXPORT: records other tools can read

- [ ] **EXPORT-1 Records out.** Incidents (USE-3's fields) and the audit journal, sent to a webhook, a JSON-lines file or syslog (RFC 5424), with a documented shape for Splunk's HTTP Event Collector and Elastic. At least once, with a cursor, so a restart neither loses a record nor repeats one without saying so; each line carries its chain digest (H4), so a receiver can check it. Never a secret, a grant, a raw model trace or a label. Nothing that comes back changes anything.

### SIGN: releases you can check

- [ ] **SIGN-1 Signed releases.** The wheel, both installers and the lock are signed (*suggestion:* Sigstore keyless signing, or minisign), and the installers check the wheel's digest and signature before they install it, which closes T25's gap; `bounded-agent version` says what was checked.
- [ ] **SIGN-2 A bill of materials.** A CycloneDX or SPDX document made from the lock and released with each release; the audit (`dev/lock.py --audit`) in the release record, where a known vulnerability with a fix holds the release (H3b).

---

## 4. Real systems

Decision D58. The goal widens from labs to systems the operator owns or is authorized to defend, in this order.
**Until REAL-1 merges, `AGENTS.md`'s safety boundaries hold as written: no real system is attached and no real
control is reached.** A real system attaches in Observe only, moves to Approval only after a reviewed observation
period, and runs a kind automatically only after that kind's own opt-in, under a stricter default policy. Each
target is drilled on a lab copy first.

- [ ] **REAL-1 The safeguards first.** Every other REAL task depends on it. *May start at any time.*
  - [ ] **REAL-1a Consent, and lab or real.** Attach asks whether a system is a lab (synthetic data) or real, and for a real one records the owner's consent (who, when, what may be read and changed) in the private folder, signed as the local lock is (D27). A system with no record is a lab only if its manifest says so.
  - [ ] **REAL-1b Authority that is earned.** A real system attaches in Observe only, and moves to Approval only after a reviewed observation period (*suggestion:* seven days, its flags reviewed and its baseline pinned). A kind runs automatically only after its own opt-in in the review, under a default policy for real systems that is stricter than the labs' (shorter durations, fewer acts per window). Each step is recorded, and the mode can always step down at once (D17).
  - [ ] **REAL-1c Real data.** Evidence from a real system is redacted before a hosted model, a report or an export reads it (secrets, tokens, personal data such as email addresses), with aliases on (H2b); setup offers a local model first (MODEL-2, *if merged*); [model-inputs.md](docs/reference/model-inputs.md) says what still leaves.
  - [ ] **REAL-1d The boundaries rewritten.** `AGENTS.md`'s safety boundaries, the threat model (a forged or missing consent, an observation period skipped, real data sent to a hosted model, a control on the wrong real system, a lab's manifest used on a real one), the README's "never to a real system", and decision 0006 amended with what was built. *Person A approves it once REAL-1a to REAL-1c are built and tested.*
- [ ] **REAL-2 The owner's Compose apps on this computer.** Depends on REAL-1. From the labs: the recipes (USE-4) as the start, redaction on, the observation period shown in `status` ("observing, day 3 of 7"), a control reconciled after the app's own restart, and a drill on a copy of the app with synthetic data before the real one. Live on one app whose owner agreed, within a cap.
- [ ] **REAL-3 Linux hosts without containers.** Depends on REAL-1. The auth log and journald as real sources (the auth-log source is observed only today), and a firewall control through a small local helper that serves the agent contract's control routes with only the rights it needs (*suggestion:* one nftables set, or fail2ban's), run as a service with its own identity, never a shell. Protected targets for the operator's own address and the SSH session in use. A drill on a disposable virtual machine first.
- [ ] **REAL-4 Remote Docker hosts.** Depends on REAL-1. *Suggestion:* the instance runs on the host itself, installed the same way, and the hub reaches it through a tunnel (D59); or attach's fixed read-only commands run through an SSH Docker context, which is refused today (T21, T25). The trust boundary is written down first: who can reach the host, where the tokens live, and what a lost connection does to an operation in flight. A remote lab first.
- [ ] **REAL-5 Kubernetes.** Depends on REAL-1 and REAL-4. A connector for workloads that serve the agent contract or run the adapter beside them; controls as a NetworkPolicy on one workload and one deployment scaled to zero, each with its reversal, through a service account with least-privilege RBAC in one namespace; reads through the API server, never `kubectl exec`. A local cluster (*suggestion:* kind) as the lab first.
- [ ] **REAL-6 Verify and document.** For each target: offline tests, its drill, a guide, its part of [modes-and-safety.md](docs/parts/modes-and-safety.md), and live checks within a cap Person A sets, recorded in `docs/releases/`.

---

## 5. Breadth

For later. Each widens what Bounded Response decides among or measures; none makes anything more permissive.

### OPT: more options

Decision D31. Every new action gets a reviewed tier, an exact target, a reversal (or the reason it has none),
preconditions and verification, and needs approval unless a later decision lets its kind run automatically (D23,
D33).

- [ ] **OPT-1 Option kinds in the core.** The comparison, the policy, the Response agent's schema, the Proposal card and the model's instructions take options of four kinds: observe (continue monitoring, gather evidence, watch closer, wait), control, repair and escalate. An option may carry a scope and a duration. Its tier comes from the reviewed policy, never from the model.
- [ ] **OPT-2 More lab controls.**
  - [ ] **OPT-2a Warehouse.** Repo bounded-response-docker. New controls with their reversals, for example rate-limiting one flow, quarantining one export and ending one account's sessions: the contract first, then control events, the `/controls` readback, a probe, the console and a `verify.py` group, in a MINOR release.
  - [ ] **OPT-2b Portal.** Repo bounded-response-docker. The same, for example rotating one API key instead of revoking it and rate-limiting the partner sync, in a MINOR release.
  - [ ] **OPT-2c Bounded Response.** Depends on OPT-2a and OPT-2b. The labs vendored again; the warehouse's registry and policy, and both manifests and references, with the new actions, pinned; matrix rows and answer keys.
- [ ] **OPT-3 Container-level controls.** A fixed catalog per system: disconnect one service from one network, pause and unpause one service, restart one service as a repair. Exact services come from the pinned manifest. Only for a local Compose project with the opt-in label and a local Docker context; never from a container and never through the socket; always after approval; verified by readback (`docker inspect`) and the system's health, and reconciled by readback after a restart.
- [ ] **OPT-4 The scope of a response.** Depends on OPT-1. The same control at each scope a system offers (one flow, one process's flows, a whole destination) as separate options, narrowest first.
- [ ] **OPT-5 Choices that don't apply a control.** Depends on OPT-1. None changes anything in the system.
  - [ ] **OPT-5a Gather evidence.** A wider window, deeper paging or a container-runtime read, then the analysis runs again within its budget.
  - [ ] **OPT-5b Watch closer.** For a reviewed time, lower thresholds or a shorter scan interval for the flagged units; audited; it ends by itself.
  - [ ] **OPT-5c Escalate.** Mark the incident for a person, with the reason, and stop proposing; with NOTIFY-1, say so.
  - [ ] **OPT-5d Wait with a deadline.** Hold the decision until a deadline or new evidence, then analyze again.
- [ ] **OPT-6 Threats, docs and verification.** T32: a wider catalog widens what a wrong approval can do. T33: a container-level control aimed at the wrong project or service. The action catalog, decision 0002, the threat model, the demo guide and `AGENTS.md`'s safety boundaries (container-level controls). Offline matrix rows; the labs' `verify.py` in three modes; live checks within a cap Person A sets.

### CAMP: campaigns

Decision D54. What the range's several-at-once launches show: today each analysis answers what its flags name. With
several attacks at once, a targeted option aims at the target the flagged events name most and lists the rest as
left open, the next analysis takes the next one, and two instances never compare what they saw.

- [ ] **CAMP-1 One incident across stages.** Flags that share a target (an address, an account, a host) within a reviewed window join one incident, with a timeline by tactic. Trusted code joins them from the events; a technique tag never joins or splits an incident (D50).
- [ ] **CAMP-2 One answer for several.** The comparison offers an option for each target the evidence names, not only the most-named, and a plan may answer several techniques at once (D51's worked-out plans across flags), at most a reviewed number of targets, each step through the Policy Gate and each needing approval the first time.
- [ ] **CAMP-3 Two systems.** The hub says when two attached systems' incidents name the same address or account within an hour. Evidence for a person, never authority: it changes no option, rank, tier or grant.
- [ ] **CAMP-4 Campaigns in the range.** Repo bounded-response-docker, then agent. A range MINOR release: presets that run a kill chain as one (initial access, discovery, collection, exfiltration), and two actors at once; matrix rows for each.
- [ ] **CAMP-5 Threats, docs and verification.** T56 (a joined incident that hides an unrelated flag), T57 (a cross-system match taken as authority); [investigation.md](docs/parts/investigation.md), [response.md](docs/parts/response.md); live checks within a cap Person A sets.

### TRAFFIC: attacks on off-the-shelf apps

Depends on USE-4's recipes. Traffic that resembles attacks, aimed at an off-the-shelf app Bounded Response attached,
so the same loop can be tried on it. Only at a loopback port of a local Compose project with synthetic data whose
owner agreed (D26), never at another computer, with a rate cap.

- [ ] **TRAFFIC-1 A traffic runner.** *Suggestion:* `dev/traffic.py <project> <pattern>`: failed sign-ins, password spraying, path probing and an upload burst, against one loopback port the project publishes, at most a few requests a second. The app sees the Docker gateway's address, not a synthetic one; the runner says so, and its guide says what that means for a control on a client.
- [ ] **TRAFFIC-2 What each recipe sees.** For each USE-4 app, which of the runner's patterns its log format and rules flag, recorded beside its coverage.
- [ ] **TRAFFIC-3 Verify and document.** A guide; one off-the-shelf app attached and answered end to end live, within a cap Person A sets.

### GRADE: grading and breadth

- [ ] **GRADE-1 A grading harness.** *Suggestion:* `dev/range_grade.py`: it launches catalogue entries through the range's CLI (so it knows what it launched, and the instance never does), reads each instance's decision history through its local API, and scores each launch (flagged, tagged, proposed, gate outcome, applied, verified, followed up) against the answer key under `tests/`, with scripted models or live within a cap. The card goes in [the scorecard](docs/evaluation/scorecard.md).
- [ ] **GRADE-2 More techniques, a tactic at a time.** Repos agent and bounded-response-docker. The vetted subset widened, starting with the ten techniques the range simulates outside it (`selection.json`, a refresh, `SOURCE_SHA256` pinned again), and a rule for `T1087`, which leaves no trace a rule reads today; the range's catalogue, rules and baseline extended in a range MINOR release; coverage regenerated. Each new rule's tags reviewed; nothing here changes an option, rank, tier or grant (D50).
- [ ] **GRADE-3 Verify and document.** The scorecard's range rows and the grading card side by side; live checks within a cap Person A sets.

---

## Definition of done

Each tier is done when its boxes are ticked and these hold:

- [ ] **Tier 1.** `v5.0.0` is released and public, and installs with one line on Windows, macOS and Linux; someone outside the team attached it following only the guides; every LIVE check is recorded with its real outcome.
- [ ] **Tier 2.** The type checker, the coverage run and the suite on Linux pass and are recorded; the largest modules are split with nothing behaving differently; a recorded week stays within its bounds; an upgrade keeps every attached system; every FAULT has a test; the FIX gaps are closed.
- [ ] **Tier 3.** Someone without Docker runs the whole loop with `bounded-agent demo`; every instance says why it isn't acting and every incident can be reported; any of three kinds of model server can be chosen, within a daily budget; a waiting request reaches a person who isn't watching; two operators answer requests, each named in the record; records reach another tool; a release can be checked before it is installed.
- [ ] **Tier 4.** On each of the four targets, a real system attaches in Observe only and earns approval and then one automatic kind as D58 says, each step recorded, after its drill.
- [ ] **Tier 5.** The Response agent chooses among more options of more kinds; a campaign reads as one incident and gets one answer; the off-the-shelf apps get the same traffic; every range launch is scored, and every ATT&CK tactic is covered.
- [ ] **Always.** The offline suite passes with nothing deselected, and each live check is recorded with its real outcome.
