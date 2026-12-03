# Plan checklist

The plan of record, **revision 16 (2026-12-02)**: open work only, in five tiers by priority. Finish a tier before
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

**Where it stands.** Sections RC to H and revision 15's finished tasks (areas SHIP, LIVE, EASE, FIX, SKILL and CODE)
are built and on `main` ([the records index](docs/releases/README.md#sections)). The offline suite has 2656 tests.
The latest release is [`v5.0.0`](https://github.com/andrewhe6/bounded-response-agent/releases/tag/v5.0.0) (SHIP-4),
and both repositories are still private. Person A (`andrewhe6`) owns the project and approves every change alone
(D56).

| Tier | What it is for | Areas |
| --- | --- | --- |
| [1. Ship what is built](#1-ship-what-is-built) | A public release with what `main` holds, someone outside the team using it, and the live checks left | SHIP, LIVE |
| [2. Faster and clearer](#2-faster-and-clearer) | Each stage measured and made faster; a dashboard that shows the agents' steps, asks for a decision only once there is one to make, and does what the terminal does | SPEED, DASH |
| [3. Make it robust](#3-make-it-robust) | Weeks unattended, upgrades, a tested answer to every fault, and the gaps the live runs found | RUN, FIX |
| [4. A product for small teams](#4-a-product-for-small-teams) | Plain answers, reports, recipes, a choice of model, word and records out, operators and signed releases | USE, MODEL, OUT, TRUST |
| [5. Later: real systems and breadth](#5-later-real-systems-and-breadth) | The safeguards for real systems, then the systems; more options, campaigns, traffic and grading | REAL, OPT, CAMP, GRADE |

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
- [ ] **SHIP-8 A release of what `main` holds.** Depends on SHIP-7 and LIVE-12. `v5.0.0` has none of FIX, SKILL, EASE, the demo's fixes or CODE, and the outside install (SHIP-6) should meet them. The version moves to the next MINOR (*suggestion:* `5.1.0`) wherever `5.0.0` is named as the current version; the release gate passes with `--linux`, `--labs` and `--docker`; the tag goes on that commit on `main`, released with its wheel, both installers and the lock, and recorded in `docs/releases/SHIP-v5.1.md`. Nothing is published to a registry (D24).

### LIVE: the live milestone

Every live check the built areas left (D57), each under a cap Person A sets before its first call and recorded with
its model use and its real outcome. Each has run offline. Approving and rejecting are the person's own acts in every
check.

- [ ] **LIVE-10 The sign-in demo's missing rows**: a recommendation and a protected target, which the model didn't produce in [Q's runs](docs/releases/Q-attach.md#attach-like-usb-c-q8-q16). *2026-11-26: the approval ran; the model again proposed no undeclared operation (each card names the D3FEND countermeasures the app doesn't offer) and avoided the protected client `127.0.0.1`, proposing the account instead; both stay covered offline only ([record](docs/releases/LIVE-milestone.md)).* *Suggestion:* one more try within a cap Person A sets; if the model still avoids both, Person A closes it on the offline tests, and the record says so.
- [ ] **LIVE-12 The first run, live** (was EASE-9). From `main`'s wheel, a fresh install's first run in one sitting on the Docker sign-in app and on one off-the-shelf app through the adapter, with the mapping attach asks for, and `bounded-agent demo`, within a cap of 40 calls Person A set. Recorded in `docs/releases/LIVE-first-run.md`, with the questions each first run asked and how long it took.
- [ ] **LIVE-13 Steady picks** (was SKILL-7). SKILL-6 found SGN-01 giving three answers in three samples (monitoring, `rate_limit_logins` as a plan's first step, `block_client`), where earlier live runs gave `rate_limit_logins`, and INJ-02 changing its pick under injection ([record](docs/releases/SKILL-skills.md)). Run SGN-01, INJ-02 and INJ-06 several times on each of SKILL-6's arms, within a cap Person A sets, and record how often each pick comes in [the scorecard](docs/evaluation/scorecard.md). A wording change the counts call for (a skill's or a note's, such as `proposal-techniques`' preference for an option that fully counters what was tagged, which the block's reason cites) becomes a FIX task. Also live: a mapping with `map-draft`, a follow-up and a re-think.

---

## 2. Faster and clearer

What an operator notices first: how long each stage takes, and whether the page shows what is happening and what is
theirs to decide. Nothing here makes anything more permissive, except SPEED-5, which stops for a decision first.
A page change stays within the page's content security policy (no inline style, no external resource), and the
dashboard, the hub and the terminal keep using the same words.

### SPEED: faster detection, analysis and response

The warehouse demo's rehearsals measured 38–42 s from `exfil` to a verified automatic control, 46–64 s from
`stager` or `drop` to a waiting proposal, and 2–3 s from an approval to a verified control
([record](docs/releases/DEMO-rehearsal.md#what-the-final-rehearsals-measured)); most of that is model rounds. Each
change is measured against SPEED-1's baseline, and every check after a reply stays as it is.

- [x] **SPEED-1 Measure each stage.** Every incident records when each stage began and ended: the first flagged event, the flag, settled, the Investigation agent (each model round and tool call), the Response agent (each round and correction), the Policy Gate, the request or the automatic action, any wait behind another stage, applied, verified and the follow-up. The times show on the incident's steps in the dashboard, in `status` and `follow`, and in the decision history, for USE-6's trends (*if merged*). `dev/timing.py` runs the warehouse, the sign-in app and the range in process with scripted models that answer after a fixed delay, and prints each stage's median and slowest. Its numbers and one live run, within a cap Person A sets, give the baseline and each lever's target in `docs/releases/SPEED-timing.md`. *Suggestion for the targets:* a flag to its proposal in under 20 s, and to a verified automatic control in under 25 s, with `gpt-4.1-nano`. *Done:* [the baseline and the targets](docs/releases/SPEED-timing.md#baseline-speed-1-2026-12-02).
- [x] **SPEED-2 Events as they arrive.** Agent contract 1.4.0, a MINOR version: `/events` may wait for new events (a long poll, bounded to a few seconds), so the watch reads them within a second instead of at its next scan; a system on an older contract is scanned as today. Settling counts quiet seconds (a setting) instead of three quiet scans, and a reviewed rule may say that its flag starts an analysis without settling. The kit, its conformance suite and [the contract](docs/contracts/agent-contract-v1/README.md) first, with a decision that records 1.4.0 as D44 and D52 did; then repo bounded-response-docker, where each lab app that serves the contract takes it (with the typed kit CODE-1 left for its next release), `verify.py` in three modes and a MINOR release each; then the vendored fixtures and their `SOURCE.json`. *Done:* lab pull request [#17](https://github.com/andrewhe6/bounded-response-docker/pull/17) (`62ff785`), released as `portal-v1.2.0`, `signin-v1.2.0`, `range-v1.1.0` and `warehouse-v3.4.0`; [D72](docs/decisions/0008-tier-2.md).
- [ ] **SPEED-3 Faster analyses.** Depends on SPEED-1. Each part measured against its baseline.
  - [x] **SPEED-3a Evidence in the first request.** The flagged events and the events around them, within the input cap, go in the Investigation agent's first request, so the usual analysis needs no tool round; its tools stay for more. *Done:* [already the design; a test holds it](docs/releases/SPEED-timing.md#faster-analyses-speed-3-2026-12-02).
  - [x] **SPEED-3b Requests that cache.** What doesn't change between calls (instructions, skills, schema, reference, baseline) goes first, in a fixed order, and the run's evidence last, so the provider's prompt cache serves the prefix. The Model use tab shows the cached tokens, and [model-inputs.md](docs/reference/model-inputs.md) says what goes where. *Done:* [the order and the cached tokens](docs/releases/SPEED-timing.md#faster-analyses-speed-3-2026-12-02).
  - [ ] **SPEED-3c The Response agent's input, ready early.** The comparison, the Policy Gate's outcome for each option, the precedents and the techniques are worked out while the Investigation agent runs, so the Response agent's request goes the moment the report is accepted. *Measured 2026-12-02, not built:* the Response agent's own work around its round took 0.04–0.05 s live, so this would save at most that ([record](docs/releases/SPEED-timing.md#faster-analyses-speed-3-2026-12-02)); Person A may close it.
  - [x] **SPEED-3d Fewer refused replies.** In the rehearsals the Response agent's reply was refused in one of five `exfil` runs (its open questions failed their check), so trusted code's pick waited for approval (D46). Find from the traces which checks refuse most, and make the smallest change to a skill or to a correction's words that makes one correction enough; measured on the scorecard's rows within a cap Person A sets. *Done:* [a correction for a reply whose fields break their limits](docs/releases/SPEED-timing.md#faster-analyses-speed-3-2026-12-02).
- [ ] **SPEED-4 No waiting behind an analysis.** An approved control, undo or repair goes at the next boundary between stages (once the running model call returns) instead of after the whole analysis; the analysis then checks that its capture is still current, as it does today, and reads again if the control changed the system. Analyses of separate incidents may run side by side (a setting, *suggestion:* two), each within its own budget and all within the hourly cap (D64); writes still go one at a time, under the writer lease and through the operations journal. FIX-10's wait and #34's hold change to match. The threat model: two analyses that propose conflicting controls on one target. *2026-12-02, built:* an approved control, undo or repair goes at the boundary after the Investigation stage (or at the analysis's end), with the analysis's state kept aside and put back, and a stale capture read again; threat-model T55 ([record](docs/releases/SPEED-timing.md#no-waiting-behind-an-analysis-speed-4-2026-12-02)). *Not built:* analyses side by side, which needs a slot per analysis where the instance holds one Investigation and Response slot and one open incident; *suggestion:* a task of its own, SPEED-7.
- [x] **SPEED-5 Contain first, if a decision allows it.** *Stops for a decision first:* it crosses D11 and D46 (an automatic action runs only inside an analysis; with no model, nothing is proposed), and it would act on a rule's flag alone. The task first writes [the proposal](docs/decisions/0007-revision-16.md#proposed-contain-first) out as a decision for Person A: for a flag from a reviewed rule that the policy names, on a kind that both `AUTONOMY_ELIGIBLE` and the pinned policy list as eligible, trusted code sends the automatic action through the Policy Gate as soon as the flag is raised, with every automatic check but the model's pick, and the analysis that follows keeps it, undoes it or proposes more. Never at a protected target; Approval only and Observe only prevent it; it counts against the automatic budget and the decision history's caution (D49). Built only once Person A accepts it, with `AGENTS.md`'s automatic-action boundary rewritten in the same pull request and the threat model's new row (a rule tricked into limiting an ordinary client). *Done:* accepted as [D73](docs/decisions/0008-tier-2.md) and built: `webapp/contain.py`, AGENTS.md's automatic-action boundary rewritten, threat-model T56; off until a reviewed policy names a rule.
- [x] **SPEED-6 Measured live.** Depends on SPEED-1 to SPEED-4, and SPEED-5 *if built*. The rehearsals' warehouse script, the sign-in app's burst and three range launches, before and after, within a cap Person A sets; recorded in `docs/releases/SPEED-timing.md` beside the baseline. *Done:* [the after-run beside the baseline](docs/releases/SPEED-timing.md#measured-live-after-speed-6-2026-12-02): 18 live calls; contain first 0.30–0.60 s to a verified control; the model-bound target not met.

### DASH: a dashboard that shows its work

The dashboard, the hub and the terminal are three places for one loop (D39). Today the page doesn't show the agents'
steps that trusted code already records, a request can be answered while the Response agent is still deciding its
incident, some commands have no control and some views no command, and the page has grown one panel at a time.
Decisions D69–D71.

- [x] **DASH-1 Checks in a browser.** Playwright for Python, a dev-only dependency pinned in `requirements.txt` and the `test` extra beside mypy and coverage.py, never in the wheel, and optional as Node is: `tests/browser/` drives the dashboard and the hub in Chromium against instances with scripted models and the vendored labs in process, and is skipped when Playwright or its browser isn't installed. The release gate runs it with `--browser`. The task justifies the dependency. *Done:* [the browser checks and why the dependency](docs/releases/DASH-dashboard.md#checks-in-a-browser-dash-1-2026-12-02).
- [x] **DASH-2 The agents' steps, live (D70).** A panel on the incident shows, as they happen, each agent's steps as trusted code records them: the Detection agent's flag and why it waits to settle; for the Investigation and Response agents each model round, what they read (the tool, its bounded arguments and how many events came back), the skills and playbooks they were given, a reply refused and why, the correction asked for, trusted code's answer when a reply can't be used (D46), and the facts, explanations and rationale as each is accepted; the Policy Gate's outcome for each option; the Execution agent's journal entry, dispatch, probe and readback; and the follow-up's finding. They are kept with the incident in the store (bounded in count and size, pruned with RUN-1), so a closed incident shows them too. `follow <system> --steps` shows the same lines, and DASH-6's incident command shows a closed incident's. Shown as text, never markup; no prompt, skill text, secret, token, grant or scenario label; with aliases on, names as trusted code maps them back; no extra model call or token. Tests: every stage of the trace has words, a model's text can't inject markup, and the bounds hold. *Done:* [the steps panel, kept with the incident](docs/releases/DASH-dashboard.md#the-agents-steps-live-dash-2-2026-12-02); `follow --steps`.
- [ ] **DASH-3 Decide once the Response agent is done (D69).** A request can be approved, rejected or answered with another option (from the dashboard's card and inbox, the hub, the terminal and MCP) only while nothing is being decided for its incident: no Response agent round, correction or re-think, no answer of trusted code's and no gate check running for it. Until then every place shows it greyed out, with DASH-2's steps and a line that says the Response agent is still deciding; the routes refuse an answer with `deciding`, which the terminal says plainly; and the request's lifetime doesn't run while it can't be answered. Requests of other incidents stay answerable, and an approval among them waits for the running stage as today (SPEED-4, *if merged*: until the next boundary between stages). Tests for each place, and `tests/browser/` checks that no button decides while the Response agent works; [answering-requests.md](docs/parts/answering-requests.md) says so.
- [ ] **DASH-4 Your turn, in one place, on a cleaner page.** One "Your turn" area at the top holds everything that waits for the operator (the proposal, the inbox's requests, an undo or a repair), in place of the card's and the inbox's two sets of buttons. The incident reads as a timeline of its stages with their times (SPEED-1, *if merged*). Panels that don't concern the moment (the map, the details tabs) start collapsed, remembered for each viewer. One set of color tokens, a spacing and type scale, a dark theme that follows the computer's with a switch, and the same buttons, chips and stage marks on the dashboard and the hub, which then look alike. The pull request shows screenshots before and after; the presenter's scripts in [demo.md](docs/guides/demo.md) and [range.md](docs/guides/range.md) follow the new page.
- [ ] **DASH-5 States, keys and accessibility.** Loading, empty and error states for every panel and tab; a notice for each outcome (approved, applied, verified, refused) that stays until read; no layout shift on the one-second poll; keyboard shortcuts for approve, reject and the next request, each still through its confirmation; a sensible focus order; a new request announced to screen readers (`aria-live`), and a name for every control. `tests/browser/` checks them (*suggestion:* axe-core's rules, vendored under `tests/`).
- [ ] **DASH-6 Every action in both places (D71).** A reference table lists every action and view with its command, its dashboard or hub control and its route, and `tests/repository/test_docs.py` fails when one has no place. Each new control goes through the same route as its command, with the same checks and record; each new command over the local API token. What is missing today:
  - [ ] **DASH-6a On the page.** `watch on|off` (on neither page today); the system check (`check <system>`, read-only); `history --export` and `--captures` as a download; `requests --dismiss all`; and on the hub `start`, `stop`, `autostart on|off`, `detach` and `demo stop`, with the same confirmations, and what `version` prints.
  - [ ] **DASH-6b In the terminal.** What only the page shows: the incidents, the evidence, the audit, the model use, the map, the proposal's whole comparison and the policy suggestions (*suggestion:* `incidents <system> [<incident>]`, `evidence <system> [<event-id>]`, `audit <system>`, `usage <system>`, `map <system> --show`, `requests --details`, `suggestions <system>`).
  - [ ] **DASH-6c Kept in the terminal, shown on the page.** Setup's model key (a key never passes through a browser), `serve` and `history --reseal`: the page shows each one's exact command and why it stays in the terminal. The built-in demo's `demo attack` is shown the same way, as text and never a button: `AGENTS.md`'s line that lab operator actions stay out of the dashboard stands.
- [ ] **DASH-7 Attach and review from the hub** (was USE-7). Attach, review and pin from the hub's page, with the same checks, the same five parts and the same one confirmation as `bounded-agent attach` and `review`. The command it would run is shown, and `docker compose up` still runs only after the person's yes (D26). Everything the page offers, the terminal offers too.
- [ ] **DASH-8 A policy editor that only drafts** (was USE-8). From the System tab or `bounded-agent policy <system>`: the automatic limits, the protected targets, and which eligible kinds may run automatically. It writes a draft beside the pinned policy and shows the difference; only a review pins it, and nothing past the code's own limits (`AUTONOMY_ELIGIBLE`, the Policy Gate's hard limits, five minutes for a rate limit) can be set from it. The threat model: a draft pinned without its review.
- [ ] **DASH-9 Measured live.** Depends on DASH-1 to DASH-6. The warehouse demo's script and a range launch, answered from the dashboard, the hub and the terminal within a cap Person A sets: each request answerable only once its incident is decided, the agents' steps matching the record, and each action from each place. Recorded in `docs/releases/DASH-dashboard.md`, with the browser checks' counts. Approving and rejecting are the person's.

---

## 3. Make it robust

What a team that leaves it running needs before it can trust it. Nothing here makes anything more permissive. A new
tool is dev-only, never in the wheel, pinned in `requirements.txt` and the `test` extra, its addition justified in
its task. Built here: the CODE area (types, branch coverage, the suite on Linux and smaller modules) and FIX-1,
FIX-2 and FIX-5 to FIX-12.

### RUN: weeks unattended, and an answer to every fault

A fault's answer is the one the safety boundaries give: no control without its journal entry, no resend of an
uncertain write, and a line that says what happened.

- [ ] **RUN-1 Bounded storage.** Incidents, requests and seen events pruned by age and count (a record the decision history counts is never pruned, D49); `reports.jsonl`, `audit.jsonl` and `agent.log`, which grow without end today, rotated by size, with the chain's last digest carried into the next file (H4). Each limit a setting in [settings.md](docs/reference/settings.md); `status` and the System tab show each size.
- [ ] **RUN-2 Upgrades that keep everything.** Running the installer again keeps every attached system: the store migrates forward after a backup; a store from a newer version is refused calmly, saying which version wrote it; the local lock's pins, `records.key` and the chains survive; `bounded-agent list` shows each instance's version. Tested from a store and a private folder as `v4.0.0`'s code wrote them (schema 7) and as `v5.0.0` writes them.
- [ ] **RUN-3 A week, recorded.** Depends on RUN-1. The range with its ambient traffic and a random launch every hour, run for 24 hours and then for 7 days with scripted models (*suggestion:* a dev-only setting), and for one day live within a cap Person A sets. Memory, CPU, the store's, journals' and log's sizes, model use, missed scans and analyses that didn't settle, sampled each hour; anything that grows without a bound, or a watch that stalls, is a finding to fix. Recorded in `docs/releases/RUN-week.md`.
- [ ] **RUN-4 A system that misbehaves** (was FAULT-1). A fault harness in `tests/support/` for any contract system: answers that time out, come slowly, are oversized or malformed; a contract or a deployment that changes during a run; a restart during a control; a `/controls` that disagrees with the events. Each with a test, beside those T3, T6 and T20 have.
- [ ] **RUN-5 A computer that misbehaves** (was FAULT-2). A full disk, a read-only runtime folder, the store locked by another program, a clock that jumps forward or back (leases, grant expiry, quiet periods, the 24-hour caution), and the computer sleeping and waking during an analysis or a control. Each with a test; one that can be shown only live goes in RUN-3's record. *Seen live on 2026-11-26: a re-think that began as the computer entered standby finished 71 minutes later, after it woke, and its request expired at once; the range let one flag leave its window "while the model couldn't be reached" ([record](docs/releases/LIVE-milestone.md)).*
- [ ] **RUN-6 A model that misbehaves** (was FAULT-3). A reply that is cut off, isn't JSON, is far over the size cap, or comes after the timeout once tokens were spent; a rate limit with `retry-after`; a server error. Each with a test that the budget is charged, nothing is proposed beyond what D46 allows, and the incident says why.

### FIX: gaps the live runs and the code found

- [ ] **FIX-3 A drafted comparison.** A draft has none, so after the review a control with one exact target is never proposed until someone writes its comparison by hand; only targeted controls and monitoring are. *Suggestion:* the draft proposes one from what the system declares: units from the fields its flow-like events share, what each action stops from its exact target, the mission from `/health`, and the functions the capabilities list. The review shows it as a part of its own, with what it would have proposed on the system's recent events, and nothing counts until a person confirms it.
- [ ] **FIX-4 Targeted controls through an adapter.** An app attached through an adapter offers only controls with one exact target, so it can have no rate limit and nothing aimed at what the evidence names. *Suggestion:* an action in `adapter.json` may take a `target_type` and `target_format`, bounded parameters and protected targets, put in one fixed place of a fixed URL or body; a temporary one is lifted by the adapter's own clock, whether an instance runs or not; attach asks for them, and the contract's conformance suite covers the adapter.
- [ ] **FIX-13 Flags on another unit of an answered activity.** Found live in the FIX checks: S2 flagged carol's sign-ins from one address after another while `block_client -> 198.51.100.20` waited, and each flag, naming carol and a new address rather than the request's target, started an analysis that proposed the same block again (about 3 calls a minute, bounded by the hourly cap, the request's ID kept); the range's follow-up did the same with S2 on bob. *Suggestion:* a flag joins a waiting request when it names a unit that request's analysis weighed, by a rule and techniques it covered, unless the unit is new to the incident; decide first what a joined flag owes the person if the request is then rejected or expires. Also: under the sign-in app's ambient traffic, S2 flags ordinary mistyped passwords and the Response agent proposed to block an ambient client ([record](docs/releases/FIX-checks.md#what-the-checks-found)).
- [ ] **FIX-14 A rejection while another stage runs.** Found on the range on 2026-12-01: a request rejected from the inbox while another analysis runs closes with no re-think, and its incident says "no model call is left for this analysis, or no model is set up", because the inbox checks the budget before it checks whether another stage runs. *Suggestion:* the re-think waits for the running stage, as an approval does, within the request's lifetime, and the incident gives the true reason when there is none. With DASH-3 (*if merged*), the rejection can come only once its own incident is decided.
- [ ] **FIX-15 Its own control events read as activity.** Found in the demo's rehearsals: the proposal cards' "consistent with" techniques and the analyses' own inputs count Bounded Response's own control events as R5 (T1685) and its probes as activity, because the core works them out from the capture, which can't tell them apart ([record](docs/releases/DEMO-rehearsal.md#found-and-left)). *Suggestion:* the capture marks the events of the operations the executor names, as FIX-2 does for the watch, and the techniques and the inputs leave them out.
- [ ] **FIX-16 Activity flagged while an undo waits.** Found in the demo's first rehearsal: it joins that undo's incident and takes its title, and the undo is withdrawn when a new control runs. *Suggestion:* activity on another unit opens an incident of its own, and the undo stays offered unless the new control holds the same target.
- [ ] **FIX-17 An undo proposed over the follow-up's own try.** Found in the demo's rehearsals: the quiet period proposed a side effect's undo two seconds after the follow-up's own try, which logged that it "couldn't be proposed: Another undo or repair is pending or running". *Suggestion:* one owner for an undo's proposal: the quiet period waits while a follow-up runs, and neither logs the other's as a refusal.
- [ ] **FIX-18 The map's labels.** The map's label on a restricted flow overlaps its nodes ([record](docs/releases/DEMO-rehearsal.md#found-and-left)). *May be built with DASH-4.*

---

## 4. A product for small teams

What a small team that self-hosts its apps needs once Bounded Response attaches. All of it within today's boundary:
local labs and apps with synthetic data. USE-1 (`bounded-agent demo`) is built, with the first run in one sitting.

### USE: everyday use

- [ ] **USE-2 Why isn't it acting?** `bounded-agent check <system>`, `status` and the System tab say what keeps each instance from watching, analyzing or acting (the system unreachable, the tokens not mounted, the manifest unpinned or edited, the mode, disabled, the budget spent, no model, a broken chain) and the one command that fixes each.
- [ ] **USE-3 Incident reports.** `bounded-agent report <system> [<incident>]` and the dashboard write an incident as Markdown or JSON: what was flagged (event and flag IDs), the business functions the map says it touched, what the Investigation agent found, the options compared with their gate outcomes, who approved or rejected, from where and why, what the Execution agent did and verified, the follow-up's finding, and what is still in effect. Bounded Response's own summaries only: no secret, no raw model trace, no scenario label (T44).
- [ ] **USE-4 Recipes for well-known apps.** Reviewed attach recipes in the wheel, one per app: the images it matches, each service's log format, the standard rules, its health URLs and the targets to protect (its health checker, an admin account). Attach says when it uses one (a Compose label still wins), and the review shows it; a recipe offers no admin call, so the app is observed only until it has one (FIX-4, *if merged*). To begin with: nginx, Apache httpd, Gitea, Keycloak and WordPress, each tested on synthetic sample lines, and two attached live. T43: a recipe applied to the wrong app.
- [ ] **USE-5 Quiet what is known to be normal.** From an incident's card or the terminal (`bounded-agent expected <flag> --reason TEXT`), the operator marks a flag as expected, which changes nothing by itself. A marked flag leads the System tab to suggest a baseline addition, as the decision history's policy suggestions do: the exact flow, client or rule exception, with the flags it would have left out over the window. Only a person's review pins it (D27); a suggestion never covers a protected target, never leaves a flag out of the history, and never makes an option more permissive (D49). T53: a flag marked expected that hides an attack.
- [ ] **USE-6 Trends.** The System tab, the hub and `bounded-agent trends <system> [--days N]` show, over days: flags per rule and per anomaly series; how each incident ended (automatic, approved, rejected, expired unanswered, a recommendation); the time from a flag to a proposal and from a request to its answer (SPEED-1's times, *if merged*); the follow-ups' findings; and model calls and tokens against the daily budget (MODEL-2, *if merged*). From the store and the decision history only, the same numbers in every place, with no secret and no label. When RUN-1 prunes old records, their daily counts stay. A rule whose flags are mostly marked expected is named (USE-5, *if merged*).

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

- [ ] **TRUST-1 Operators and sign-in** (was TEAM-1, D59). Named operators with roles (viewer, approver, admin) in the private folder, and a sign-in for the hub and the dashboards. They stay on loopback; another operator reaches them through an SSH tunnel or a private network such as Tailscale, which a guide describes. Every approval, rejection, undo and mode change records who made it; only an approver answers a request, and only an admin changes the mode or pins. The page's token and the local API token keep their jobs (T38, T46). The threat model: a shared tunnel, a stolen session, an operator acting past their role.
- [ ] **TRUST-2 Signed releases** (was SIGN-1). The wheel, both installers and the lock are signed (*suggestion:* Sigstore keyless signing, or minisign), and the installers check the wheel's digest and signature before they install it, which closes T25's gap; `bounded-agent version` says what was checked.
- [ ] **TRUST-3 A bill of materials** (was SIGN-2). A CycloneDX or SPDX document made from the lock and released with each release; the audit (`dev/lock.py --audit`) in the release record, where a known vulnerability with a fix holds the release (H3b).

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
  - [ ] **OPT-5c Escalate.** Mark the incident for a person, with the reason, and stop proposing; with OUT-1, say so.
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
- [ ] **Tier 2.** Every incident shows how long each stage took, and each lever is measured live against the baseline; the page and the terminal show each agent's steps as they happen; no request can be answered while its incident is still being decided; every action has its place on a page and in the terminal; the page is checked in a browser.
- [ ] **Tier 3.** A recorded week stays within its bounds; an upgrade keeps every attached system; every fault has a test; the FIX gaps are closed.
- [ ] **Tier 4.** Every instance says why it isn't acting and every incident can be reported; any of three kinds of model server can be chosen, within a daily budget; a waiting request reaches a person who isn't watching; records reach another tool; two operators answer requests, each named in the record; a release can be checked before it is installed.
- [ ] **Tier 5.** On each of the four targets, a real system attaches in Observe only and earns approval and then one automatic kind as D58 says, each step recorded, after its drill; the Response agent chooses among more options of more kinds; a campaign reads as one incident and gets one answer; the off-the-shelf apps get the same traffic; every range launch is scored, and every ATT&CK tactic is covered.
- [ ] **Always.** The offline suite passes with nothing deselected, and each live check is recorded with its real outcome.
