# Plan checklist

The plan of record, **revision 17 (2026-12-07)**: the open work that makes Bounded Response a finished product, named
FINAL-01 to FINAL-15 in priority order, in three tiers (D83). Do the tasks in their order, except where a task says it
may start at any time. Nothing on the list runs for more than a day. Each task names the ID it had before.

- What is built, and where each old task ID went: [the records index](docs/releases/README.md).
- The decisions in force: [the decisions index](docs/decisions/README.md); this revision's are D83–D86, in
  [decision 0016](docs/decisions/0016-revision-17.md).
- How to work on a task (branches, commits, checks, ticks, live calls): [AGENTS.md](AGENTS.md#change-control).
- The words to use: [the glossary](docs/reference/glossary.md).

**The goal.** A program that attaches to a system, identifies suspicious activity and handles it with bounded
autonomy, finished to the point where a small team that self-hosts its apps could install it, trust it and leave it
running: with a model that was checked, or a local one, within a daily budget, reaching a person who isn't watching,
saying when it stops, and sending its records on. It is checked on labs and apps with synthetic data; real systems
are offered as experimental (D84). Making both repositories public is Person A's step after `v6.0.0` (SHIP-5, D86),
and isn't on this list.

**Where it stands.** Sections RC to H and the areas of revisions 15 and 16 are built as far as
[the records index](docs/releases/README.md#sections) lists them, and are on `main`; the last were TRUST, REAL
(untested on a real system) and OPT. Agent contract 1.5.0 is released in the lab (`portal-v1.3.0`, `signin-v1.3.1`,
`range-v1.2.1`, `warehouse-v3.5.0`). The offline suite has 3300 tests, and `tests/browser/` 22 of them in Chromium.
The latest release is [`v5.0.0`](https://github.com/andrewhe6/bounded-response-agent/releases/tag/v5.0.0), and both
repositories are still private. Person A (`andrewhe6`) owns the project and approves every change alone (D56).

| Tier | What it is for | Tasks |
| --- | --- | --- |
| [1. What a team needs](#1-what-a-team-needs) | A checked model or a local one, a daily budget, notifications, its own health, the model's pick kept, and records out | FINAL-01 to FINAL-06 |
| [2. Honest and checked](#2-honest-and-checked) | Real systems said to be experimental, a security review, a night unattended, one drill, and current docs | FINAL-07 to FINAL-11 |
| [3. Released](#3-released) | The first run and the approvals live, `v6.0.0`, and someone outside the team | FINAL-12 to FINAL-15 |

**Repositories.** "Repo agent" is `andrewhe6/bounded-response-agent`, this one. "Repo bounded-response-docker" is
`andrewhe6/bounded-response-docker`: the lab systems, one folder each (`warehouse/`, `portal/`, `signin/`,
`authlog/`, `range/`), each with its own Compose project, contract, `CHANGELOG.md` and `<app>-vX.Y.Z` tags, and
host ports that never overlap. A task names its repository only when it isn't this one.

---

## 1. What a team needs

What a team that leaves Bounded Response running needs from it. Nothing here makes anything more permissive, and a
model call in a check needs a cap Person A sets first.

- [ ] **FINAL-01 The checked model by default, and a local one** (was MODEL-1 and MODEL-3; D85). Setup's default model becomes `gpt-6-luna`, the model every live check in the records ran on (through the team's OpenAI-compatible gateway), instead of `gpt-4.1-nano` (`bounded_agent/firstrun.py`, the README, [install.md](docs/guides/install.md)), once the scorecard's rows (precedents, injection, the range) confirm it on OpenAI's own API within a cap Person A sets; if that API doesn't serve it, Person A chooses the default again. Setup's gateway choice takes a local server that serves the Responses API on loopback (*suggestion:* LM Studio or vLLM), with no key where the server needs none, so no evidence leaves the computer, and the same rows run on it. Both are recorded in [the scorecard](docs/evaluation/scorecard.md); [install.md](docs/guides/install.md) and [model-inputs.md](docs/reference/model-inputs.md) say how to choose, what each choice sends where, and that another model may propose worse options while the Policy Gate's limits hold whatever it says. No new client and no new dependency: a server that can't keep to the strict JSON schema is named as unsupported. *Built, its live checks open:* setup's gateway choice takes a local server on loopback, with a placeholder in the key file unless it needs a key, which `bounded-agent check` knows; [install.md](docs/guides/install.md#choosing-a-model) and [model-inputs.md](docs/reference/model-inputs.md#where-it-goes) say how to choose, what goes where and what a server must do. Left: the scorecard's rows on OpenAI's own API with `gpt-6-luna` and on a local server, within a cap Person A sets, and then the default.
- [x] **FINAL-02 A daily model budget** (was MODEL-2; D85). Each system has a daily model budget, in calls and tokens (its default recorded in [decision 0002](docs/decisions/0002-autonomy-policy.md) as an amendment), shown in `status`, `check` and the dashboard. Once it is spent, the instance goes on detecting and flagging but makes no model call until the next day (*suggestion:* a UTC day), says so wherever it shows its stage, and FINAL-04 sends it on. It replaces decision 0002's month cap, which was never built; `model_calls_per_hour` stays. *Done:* [D85; decision 0002's seventh amendment: `model_calls_per_day` and `model_tokens_per_day`, 100 calls and 1,000,000 tokens a UTC day by default, every agent's call reserved against them whoever asked, and the day shown in `status`, `usage`, `check`, the dashboard and the trends](docs/decisions/0002-autonomy-policy.md).
- [x] **FINAL-03 Notifications that only notify** (was OUT-1; D60). When a request waits, an automatic action ran, a control failed its verification, an incident was escalated (OPT-5c), an instance stopped or was disabled, or a chain broke: a webhook (JSON, signed with a key in the private folder), email over SMTP, or a desktop notification on the computer the instance runs on. Each says what happened and links to the dashboard. None answers a request, holds a grant or a token, or carries a secret, a raw model trace or a scenario label. Batched and rate-limited; each channel's secret lives in the private folder; `bounded-agent notify test <system>` sends one, and has its place on the page (D71). The threat model: a notification that leaks evidence, and one forged to send an operator elsewhere. *Done:* [the `[notify]` table's webhook (signed), email and desktop channels, batched and rate-limited, `bounded-agent notify <system> [test]` and Controls' *Notifications*, and threats T78 and T79](docs/reference/notifications.md).
- [x] **FINAL-04 Watch the watcher** (was OUT-2). Depends on FINAL-02 and FINAL-03. A stopped instance, a watch that stalled, a store it can't write and a budget spent are noticed by the hub or the login entry, shown in `status` and the hub, and sent through FINAL-03's channels. Each instance's own health (its last scan and analysis, budget left, journal sizes, version) at a local route behind the local API token, and in `status`. *Done:* [each instance looks at itself every 30 seconds and notifies a stalled watch, a store it can't write and a spent budget once each; the hub and `start` notice a run that ended without a clean stop; `/api/health`, `status` and the hub show it](docs/reference/notifications.md#the-instances-health).
- [x] **FINAL-05 The model's pick, kept** (new). When the Response agent's reply is refused only because it lists more than eight open questions (`MAX_QUESTIONS`), trusted code proposes in its place (D46) and the model's pick is lost, as in [FIX's](docs/releases/FIX-gaps.md#what-the-checks-found) and [OPT's](docs/releases/OPT-options.md#live-verification) live runs. Trusted code keeps that reply with its first eight open questions instead, and the agents' steps and the record say the rest were dropped. Every other check of the reply, and the Policy Gate, hold as they are; scripted-model tests show both. *Done:* [the first eight kept, the rest dropped, and the trace, the agents' steps and the decision's record (`questions_dropped`) say how many](docs/parts/response.md#how-it-works-step-by-step).
- [x] **FINAL-06 Records out** (was OUT-3). Incidents (USE-3's fields) and the audit journal, sent to a webhook, a JSON-lines file or syslog (RFC 5424), with a documented shape for Splunk's HTTP Event Collector and Elastic. At least once, with a cursor, so a restart neither loses a record nor repeats one without saying so; each line carries its chain digest (H4), so a receiver can check it. A real system's records leave redacted (D78). Never a secret, a grant, a raw model trace or a label. *Done:* [the `[forward]` table: a webhook (signed JSON lines, Splunk, Elastic), a file or syslog, each with its stream's chain, a cursor in the store and repeats and gaps said](docs/reference/records-out.md).

---

## 2. Honest and checked

What a published product must say plainly, and the checks that show it holds. FINAL-07 and FINAL-10 may start at any
time; the rest start once tier 1 is done, so they check the code that ships.

- [x] **FINAL-07 Real systems, said to be experimental** (new; D84). Real-system support stays in the release, tested offline and on one drill (FINAL-10) but never on a real system, and every place a person meets it says so: the README, [real-systems.md](docs/guides/real-systems.md), [modes-and-safety.md](docs/parts/modes-and-safety.md), and what `attach --real` and `bounded-agent consent` print first. The templates for Linux hosts, remote Docker hosts and Kubernetes (`templates/host/`, `templates/kubernetes/`, REAL-3 to REAL-5) are said to be untested, for a drill on a copy only. [AGENTS.md](AGENTS.md#safety-boundaries)'s safety boundaries hold as written: a real system means the owner's own Compose app on this computer, drilled on a copy first. *Done:* [said in the README, the guide, the part doc and both templates, and first by `attach --real` and `consent`](docs/guides/real-systems.md).
- [ ] **FINAL-08 A security review** (new). A focused review of what a release exposes: the installers and their release check (TRUST-2), sign-in, roles and sessions (TRUST-1), the page's token, the local API token and `/mcp` (D47), the Policy Gate and grants, attach's fixed commands and the adapter template, and FINAL-03's and FINAL-06's outbound channels. Each finding is fixed with its test, or recorded in [the threat model](docs/reference/threat-model.md) with its reason. Recorded in `docs/releases/FINAL-checks.md`.
- [ ] **FINAL-09 A night, recorded** (was RUN-3, a week). After FINAL-08. The range with its ambient traffic and a random launch every hour, run for at most 12 hours with scripted models (*suggestion:* a dev-only setting). Memory, CPU, the store's, journals' and log's sizes, model use, missed scans and analyses that didn't settle, sampled each hour; anything that grows without a bound, or a watch that stalls, is a finding to fix. Recorded in `docs/releases/FINAL-checks.md`.
- [ ] **FINAL-10 One drill** (was REAL-2's live check). A copy with synthetic data of one Compose app (*suggestion:* a USE-4 recipe's app, such as Gitea), attached with `--synthetic`, and each action its owner might agree to applied with Person A's approval, verified, and then undone or left to end, so the copy's decision history shows what a real system's review asks of its drill ([real-systems.md](docs/guides/real-systems.md)). Within a day and a cap Person A sets; recorded in [REAL-targets.md](docs/releases/REAL-targets.md). *A person's check.*
- [ ] **FINAL-11 The docs, current** (new). Repos agent and bounded-response-docker. After FINAL-01 to FINAL-10, so they describe what ships. Every version and contract number a reader meets is current (the lab README's range row still says agent contract 1.3.0, and the warehouse's README and contract name its adapter's as 1.0.0 and 1.4.0); decisions 0009 and 0013 to 0015 say they are accepted, and the decisions index lists 0009 and 0012; the README and [install.md](docs/guides/install.md) say macOS is expected to work but untested (D86). The lab's `orders/` skeleton, retired by D57, is removed with its README row (git keeps it), and the lab's checks run in all three modes. The README shows the dashboard, a waiting request and the hub, in screenshots taken with synthetic data (*suggestion:* from the browser checks' pages). The lines that say "before the release is public" stay until SHIP-5.

---

## 3. Released

- [ ] **FINAL-12 The first run, live** (was LIVE-12 and EASE-9). After tiers 1 and 2. From a wheel of `main`, within a cap of 40 calls Person A sets: on Windows, a fresh install's first run in one sitting on the Docker sign-in app and on one off-the-shelf app through the adapter, with the mapping attach asks for, and `bounded-agent demo`; then an install of `v5.0.0` with an attached system, upgraded to this wheel, which keeps the system (RUN-2); on Linux, in a throwaway container as TRUST-2's check ran, the installer, setup and `bounded-agent demo`. Recorded in `docs/releases/FINAL-checks.md`, with the questions each first run asked and how long it took.
- [ ] **FINAL-13 Your approvals, live** (new). After tiers 1 and 2. What [DASH-9](docs/releases/DASH-dashboard.md) and [OPT](docs/releases/OPT-options.md#live-verification) left for Person A, on the Docker labs from a wheel of `main`, within a cap Person A sets: the warehouse demo's script and a range launch, each request answered from the dashboard, from the hub and from the terminal, and each action from each place ([places.md](docs/reference/places.md)); OPT's new controls approved, among them a change with no undo with its acknowledgement, and the gateway's five-minute lift seen live. Recorded in `docs/releases/FINAL-checks.md`. *A person's check: approving and rejecting are Person A's own acts.*
- [ ] **FINAL-14 `v6.0.0`, released** (was SHIP-8; D86). Depends on FINAL-01 to FINAL-13. The version moves to 6.0.0 wherever 5.0.0 is named as the current version: a MAJOR, for the one change that breaks a script (`attach --yes` on a drafted system now stops unless `--synthetic` or `--real` is given), which the release's notes say. The release gate passes with `--linux`, `--browser`, `--labs` and `--docker`; `dev/release_assets.py v6.0.0 --sign` makes the wheel, both installers, the lock, the bill of materials and the signed `SHA256SUMS` from that commit on `main`; the tag goes on it, released with them, and the release is recorded in `docs/releases/FINAL-v6.md`. Nothing is published to a registry (D24). *The tag and the release need Person A's go-ahead.*
- [ ] **FINAL-15 Someone outside the team** (was SHIP-6). Depends on FINAL-14. While the repositories are private, Person A gives one person who didn't build it read access, or the release's files; following only the guides, they install `v6.0.0` and attach it to a Compose app of their own (an off-the-shelf app, or another team's Docker lab), with no edit to `product/`, `webapp/` or `integrations/`. Where they got stuck becomes a task. *A person's check.*

---

## Definition of done

The list is done when its boxes are ticked and these hold:

- [ ] **Tier 1.** A team chooses the checked model or a local server; a daily budget holds; a waiting request, an automatic action, a failed verification and a stopped instance reach a person who isn't watching; the model's pick survives a reply with too many open questions; records reach another tool.
- [ ] **Tier 2.** Real systems are said to be experimental wherever a person meets them, and one drill is recorded; the security review's findings are fixed or recorded; a night unattended stays within its bounds; the docs of both repositories are current.
- [ ] **Tier 3.** `v6.0.0` is released from `main`, signed, after its first run was recorded live on Windows and Linux and an upgrade over `v5.0.0` on Windows; Person A answered requests live from every place; someone outside the team installed and attached it from the guides alone.
- [ ] **Always.** The offline suite passes with nothing deselected, and each live check is recorded with its real outcome.
