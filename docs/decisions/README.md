# Decisions

Why Bounded Response is built the way it is: one line for each decision in force, and the file with its full text.
Each file keeps the words of its time. A task that would cross a decision stops and asks (see
[AGENTS.md](../../AGENTS.md#change-control)).

| File | Decisions |
| --- | --- |
| [0001](0001-repositories.md) | Repositories and ownership (D2) |
| [0002](0002-autonomy-policy.md) | The policy format and the model budget, with its amendments |
| [0003](0003-product.md) | From demo to product (D14–D17) |
| [0004](0004-connectable-systems.md) | Connectable systems (D18–D24) |
| [0005](0005-revisions-8-to-14.md) | Revisions 8 to 14: attaching, the loop, the cleanup, reliability, the decision history, attack knowledge, the range and hardening (D25–D55) |
| [0006](0006-revision-15.md) | Revision 15: from a lab tool to a product (D56–D62), the FIX tasks' choices (D63–D65), skills (D66) and a first run in one sitting (D67) |
| [0007](0007-revision-16.md) | Revision 16: faster and clearer (D68–D71), and contain first, proposed there and accepted in 0008 |
| [0008](0008-tier-2.md) | Tier 2's build: agent contract 1.4.0 (D72) and contain first (D73) |
| [0009](0009-permanent-changes.md) | Changes with no undo: never automatic, ranked last (D74) |
| [0010](0010-fix-gaps.md) | The FIX gaps: what a joined flag owes the person (D75) |
| [0011](0011-everyday-use.md) | Everyday use: recipes and expected flags (D76) |
| [0012](0012-trust.md) | Operators and their roles, signed releases, and a bill of materials (D77) |
| [0013](0013-real-systems.md) | Real systems' safeguards: consent, earned authority and real data (D78) |
| [0014](0014-real-targets.md) | Real systems, target by target (D79) |
| [0015](0015-more-options.md) | More options: container-level controls, flow rate limits, choices that change nothing (D80 to D82) |
| [0016](0016-revision-17.md) | Revision 17: a publishable product (D83–D86) |
| [0017](0017-going-public.md) | Going public: no plan in the repository, one email channel, `gpt-6-luna` by default, and `v6.0.0` first (D87–D90) |

D1–D13 have their full text in [revision 7's checklist][rev7-decisions].

## Revisions 1–7 (2026-11-09 to 2026-11-18)

- **D1.** The plan left A and B unnamed; P0.2 then named them. *Superseded by D56.*
- **D2.** Two repositories: the agent, and bounded-response-docker with one folder per application ([0001](0001-repositories.md), amended 2026-11-10).
- **D3.** No fixed deadline. *Its checkpoints R1–R3 and their time estimates are retired; each tier's done-when boxes gate it.*
- **D4.** `rainem-bigChanges` became the baseline on `main`. The old `bounded_response/` package is retired and kept at the `legacy-main` tag.
- **D5.** The course's project description was the target, and checkpoint RC came first. *Done.*
- **D6.** The description's six alternatives are built in the warehouse Docker lab. *The reporting demo it kept was removed by D10.*
- **D7.** Lab gaps G1, G2 and G4 became lab contract v2.
- **D8.** Change control for the MVP (section M): Person A approves alone, on one `mvp` branch per repository. *Superseded by D56.*
- **D9.** A living lab: ambient traffic, more services, a second destination and workstation, three attack variants and a lab console on loopback (lab contract 3.0.0).
- **D10.** The reporting demo is removed; `server.py` became `webapp/`; state persists in SQLite under `runtime/` (never a grant); the dashboard became an operator console.
- **D11.** Bounded autonomy for one control, on by default, with a way to turn it off and a budget; every other control, undo and repair is human-approved. *Amended by D23.*
- **D12.** No CI. Verification is local: the offline suite, the lab's `verify.py` in its three modes, and live checks. *With D62's release gate.*
- **D13.** The MVP's releases and live checks (60 model calls, [M-mvp.md](../releases/M-mvp.md)).
- **D14.** Change control for the product (section N), as D8. *Superseded by D56.*
- **D15.** A connector core: generic code reaches a system only through a connector and never imports one.
- **D16.** Detection: rules as reviewed data, and learned anomalies; a flag starts an analysis and never proves intent.
- **D17.** Restricted autonomy, durably: three modes, revocation when the policy changes, the journal before dispatch, reconciliation, a writer lease, the headless watch, `BRA_CONFIG_DIR` and the `bra` command.
- **D18.** Change control for connectable systems (section O), as D14; live checks within 60 model calls. *Superseded by D56; its live checks are D57's milestone.*
- **D19.** One agent contract, pulled: any Docker system serves it, natively or through an adapter, and Bounded Response ships one connector for it.
- **D20.** Reviewed manifests, their digests pinned in a committed lock; an unpinned or edited manifest observes only. *Amended by D27.*
- **D21.** Read-only container-runtime reach for opted-in local projects; container-level controls deferred. *Amended by D26 and D31.*
- **D22.** One instance per system, with its own runtime folder, lease, budget and port.
- **D23.** Bounded autonomy by kind: today one kind, restricting one exact flow, when the system's pinned manifest and policy both list it. *Amended by D33.*
- **D24.** A second system, the document portal; no image or package is published to a registry. *With D61.*

## Revisions 8–14 (2026-11-19 to 2026-11-25)

Full text: [0005](0005-revisions-8-to-14.md).

- **D25. Change control.** Each section on its own branch, one commit per task, one pull request per repository. *Superseded by D56.*
- **D26. Install and attach.** Installed like a program, from its release; `bounded-agent attach` does the rest, with fixed read-only Compose commands, for local Docker Compose projects with synthetic data whose owners agreed. *D58 plans real systems.*
- **D27. Local pinning.** A person's review pins an attached system's manifest and reference in a local lock.
- **D28. The Mapper agent.** A pinned map changes the comparison; an unreviewed one only adds caution.
- **D29. Attack knowledge.** A vetted subset of ATT&CK and D3FEND; a tag is never proof or authority. *Settled by D50.*
- **D30. Decision history.** Recorded and consulted; it never grants or relaxes anything. *Settled by D49.*
- **D31. More options.** More controls, container-level ones always after approval, and choices that apply none (area OPT).
- **D32. Attach like USB-C.** One event format, one kind of request, one Policy Gate; agent contract 1.1.0.
- **D33. Rate-limit autonomy.** A second kind that may run automatically: one client, at most 300 seconds, lifted by the system.
- **D34. One Policy Gate.** Automatic, approval, denied or recommendation, for every request.
- **D35. Own options.** The Response agent may make a plan; it needs approval the first time, and a person may pin it. *Amended by D51.*
- **D36. The inbox.** A request waits while the instance goes on, and is judged again when approved. *Amended by D69: answered only once its incident is decided.*
- **D37. The agents' names.** Detection, Investigation, Response and Mapper.
- **D38. The simplest connection.** Attach watches at once; one confirmation lets it act; a Compose label says how a service attaches.
- **D39. Approve anywhere.** The dashboard, the terminal and the hub, with the same checks and record; analyses with no dashboard open, for an attached system. *Amended by D60: notifications, notify only; and by D69.*
- **D40. Disable, enable, detach.** In place, persistently, offering the undo of what it left.
- **D41. One loop.** Mapping at attach, at most two re-thinks per incident, one follow-up per action and three per incident.
- **D42. Clean up.** One glossary, one index, one style; nothing behaves differently.
- **D43. Everyday use.** A demo, recipes, reports, a daily model budget (area USE and MODEL).
- **D44. Declared protected targets.** Agent contract 1.2.0.
- **D45. Evidence on a long run.** Evidence is the window, not the whole run. *Amended by D48.*
- **D46. Every flag has an answer.** Trusted code answers a reply that can't be used, for approval; a model that can't be reached is tried again until the flags leave the window; with no model, nothing is proposed.
- **D47. Undo what is in effect, from every place.** Each control in effect can be undone; what a dashboard does works from the terminal; `/mcp` needs the local API token. *Amended by D71: every action in both places.*
- **D48. The rest of a long run.** The warehouse connector and the window as a setting; approved changes and answered activity carried over; options reviewed against the run's flows.
- **D49. How the history counts.** Six things make an option wait for a person for at least 24 hours; nothing in the history makes one more permissive.
- **D50. Techniques are evidence.** ATT&CK 20.1 and D3FEND 1.6.0, pinned; tags from reviewed rules and the Investigation agent's hypotheses, beside the comparison; none changes an action, a rank, a tier or a grant.
- **D51. Countermeasures it works out itself.** Trusted code derives plans from the techniques seen and the declared operations; each is an own option that needs approval the first time; a missing countermeasure is a D3FEND recommendation, never sent.
- **D52. Agent contract 1.3.0.** Four targeted, reversible kinds that always need approval: `block_client`, `end_sessions`, `reset_credential`, `quarantine_file`.
- **D53. Change control for H and K.** Person A approves sections H and K alone. *Superseded by D56.*
- **D54. Change control for L, E, F and J.** Person A approves sections L, E, F and J alone. *Superseded by D56.*
- **D55. The attack range.** A fifth lab system, `range/`, that exercises the whole loop; its catalogue and console are the lab operator's ground truth, never evidence; only a rate limit on one test client, for at most five minutes, runs automatically there.

## Revision 15 (2026-11-25)

Full text: [0006](0006-revision-15.md).

- **D56. Change control: Person A alone.** Every change, the safety boundaries included once their decision is recorded; one branch per area, one commit per task; a stacked pull request retargeted to `main` before its base merges.
- **D57. Tiers and areas.** Open work in five tiers by priority, each task named by its area; the orders platform retired; `v2.0.0`–`v4.0.0` never tagged, `v5.0.0` next; one live milestone. *Amended by D68.*
- **D58. Real systems.** Own Compose apps, then Linux hosts, remote Docker hosts and Kubernetes; Observe only first, Approval only after a reviewed observation period, automatic actions only after their own opt-in; the boundaries hold as written until task REAL-1. *D78 (proposed) builds REAL-1.*
- **D59. Operators.** Several operators, each signed in and named in the record; the hub stays on loopback, reached through a tunnel.
- **D60. Notifications, notify only.** They say what happened and link to the dashboard; they never answer a request.
- **D61. Distribution.** Both repositories public at `v5.0.0`; still no registry.
- **D62. Verification.** No CI; a local release gate.
- **D63. Attach again over an earlier attach.** Amends D26: the earlier system's name, and `--force-recreate` for
  the one service whose tokens attach mounts, when the project still runs with an override attach wrote.
- **D64. One analysis for one activity.** An hourly cap of the watch's model calls (60), a flag on what waits joins
  it, a waiting request keeps its ID, and a control in effect is never proposed again.
- **D65. No heavier pick after a rejection.** Amends D41: a re-think never picks an option more disruptive than one
  rejected, and a rejection's reason is a preference, never an order.
- **D66. Skills.** Reviewed skill files, pinned by digest, that trusted code picks for each model call; guidance,
  never authority; a broken one calls no model. Structured fields in the report and the proposal, turned into the
  old text fields.
- **D67. A first run in one sitting.** Amends D38: attach ends in the review, setup and the review ask less, and a
  label may name the control program.

## Revision 16 (2026-12-02)

Full text: [0007](0007-revision-16.md).

- **D68. Fewer areas.** Amends D57: five tiers (ship, faster and clearer, robust, small teams, later) and fourteen
  areas; done tasks leave the checklist; a task that moves to another area takes its next number.
- **D69. Decide once the Response agent is done.** Amends D36 and D39: a request is answerable, from every place,
  only while nothing is being decided for its incident, and its lifetime doesn't run until then.
- **D70. The agents' steps on the page.** What trusted code records of each agent's steps, live and kept with the
  incident; text only, no prompt, secret or label, and no extra model call.
- **D71. Every action in both places.** Amends D47: every command has a control and every view a command; the model
  key, `serve`, `history --reseal` and `demo attack` stay in the terminal, shown on the page as their commands.
- *Proposed then:* contain first, an automatic action as soon as a reviewed rule flags, before the analysis;
  accepted as D73.

## Tier 2's build (2026-12-02)

Full text: [0008](0008-tier-2.md).

- **D72. Agent contract 1.4.0.** A read of `/events` may wait for new events; Bounded Response waits between its
  scans on a system that serves it, settles flagged activity by quiet seconds, and starts an analysis at once for
  a reviewed rule that says so.
- **D73. Contain first.** Amends D11 and D46: a flag of a reviewed rule the pinned policy names is answered at
  once with trusted code's pick, through the Policy Gate and every automatic check but the model's assessment, for
  the kinds the code and the policy list as eligible; the analysis that follows keeps it, undoes it or proposes
  more.

## Changes with no undo (2026-12-03, accepted 2026-12-06)

Full text: [0009](0009-permanent-changes.md).

- **D74. Permanent actions** (accepted 2026-12-06). Amends D31 and agent contract 1.5.0: a forward action may have no
  reversal, with its reason; it is never automatic, ranks last, needs a reversible step in effect first and one more
  acknowledgement from the person, and is never taken on a real system. Built by OPT-7.

## The FIX gaps (2026-12-04)

Full text: [0010](0010-fix-gaps.md).

- **D75. What a joined flag owes the person.** Amends D64: a flag on a unit a waiting request's analysis weighed, by
  a rule and techniques it covered, joins that request; the request lists the joined units; if it is rejected or
  expires, its joined flags are analyzed again together, the rejected options excluded, within the hourly cap.

## Everyday use (2026-12-04)

Full text: [0011](0011-everyday-use.md).

- **D76. A recipe only suggests, and a mark only asks.** Amends D38 and D67: a reviewed recipe in the wheel fills
  what attach would ask for a service whose image it matches, below a Compose label and the person's answer, and adds
  no action or pin; a flag marked expected changes nothing by itself and only leads to a suggested baseline addition,
  which a person's review pins.

## Operators and releases (2026-12-05)

Full text: [0012](0012-trust.md).

- **D77. Who answers, and what was released.** Amends D59 and D61: operators in the private folder, written only from
  the terminal, with roles (viewer, approver, admin) the instance checks on every route and a session in memory;
  sign-in on once someone is listed; the record names each operator. A release's `SHA256SUMS` signed with Person
  A's Ed25519 key, checked by the installers before they install; a CycloneDX bill of materials from the lock; a
  known vulnerability with a fix holds the release.

## Real systems' safeguards (2026-12-06)

Full text: [0013](0013-real-systems.md).

- **D78. Consent, earned authority and real data.** *Proposed; accepted when Person A merges REAL-1.* Amends D17,
  D26, D27 and D58: attach asks whether a system's data is synthetic or real and records a real system's owner's
  consent, signed, in the private folder; with no record only a manifest that says synthetic is; a real system
  observes only for seven days, then needs approval for the actions its owner agreed to after a review, and runs a
  kind automatically only after its own opt-in, under limits stricter than any shipped policy; its evidence reaches a
  hosted model aliased and redacted, and a report or an export redacted.

## Real systems, target by target (2026-12-06)

Full text: [0014](0014-real-targets.md).

- **D79. One shape per target, the same boundary for all.** *Proposed; accepted when Person A merges REAL-2 to
  REAL-6.* Amends D58: a real Compose app's review names a copy with synthetic data each agreed action was drilled
  on, and a control the app dropped is named, never resent; a Linux host through a helper on loopback with one
  nftables set and its own identity, never a shell; a remote Docker host through an instance on the host itself,
  reached through an SSH tunnel (D26 unchanged); Kubernetes through an in-cluster helper with a least-privilege Role in
  one namespace.

## More options (2026-12-06)

Full text: [0015](0015-more-options.md).

- **D80. Container-level controls.** *Proposed; accepted when Person A merges area OPT.* Amends D21 and D26: a fixed
  catalog (disconnect a service from a network, pause and unpause it, restart it as a repair) for the services a
  local project labels and its pinned manifest names, run as fixed `docker` arguments on this computer's engine,
  never from a container or a socket, always after approval, verified and reconciled by `docker inspect`.
- **D81. Flow rate limits may run automatically.** *Proposed.* Amends D33: a rate limit on one exact flow joins the
  rate limit on one client, within the same limits.
- **D82. Choices that change nothing.** *Proposed.* Amends D31 and D34: gather evidence, watch closer, wait with a
  deadline and escalate are options of the comparison that change nothing in the system, run on the pick within the
  pinned policy's `observe_limits`, and need no gate or grant.

## Revision 17 (2026-12-07)

Full text: [0016](0016-revision-17.md).

- **D83. A publishable product.** Amends D57 and D68: the open work only, as FINAL-01 to FINAL-15 in priority order
  in three tiers, for a small team that self-hosts its apps; nothing that runs for more than a day; campaigns,
  grading and steady picks retired.
- **D84. Real systems, offered as experimental.** Amends D58 and D79: what REAL built stays, said to be experimental,
  with one drill on a copy; the other targets' drills and live checks leave the list, and the boundaries hold as
  written.
- **D85. The checked model, a local one, and a daily budget.** Amends decision 0002: no new client; `gpt-6-luna` by
  default once OpenAI's own API is shown to serve it; a local server through the gateway choice; a daily budget per
  system instead of the month cap.
- **D86. Version 6.0.0, then public.** Amends D61: `v6.0.0` checked on Windows and Linux, macOS said to be untested;
  someone outside the team installs it while the repositories are private; public when Person A chooses, after it.

## Going public (2026-12-10)

Full text: [0017](0017-going-public.md).

- **D87. No plan in the repository.** Amends D83: `CHECKLIST.md` is removed and its open work dropped; the records
  say what is built and what wasn't checked.
- **D88. One email channel.** Amends D60: the second way to send email folds into the `[notify]` table's email
  channel, with daily, weekly and monthly reports by email on a schedule the instance keeps.
- **D89. `gpt-6-luna` by default.** Amends D85: the model the live checks ran on, through the team's gateway; OpenAI's
  own API wasn't checked, and the install guide says so.
- **D90. `v6.0.0` first, then public.** Amends D86: released once the full release gate passes, with the live checks
  that weren't done said in its notes; the lab repository is an optional demo; a security policy.

[rev7-decisions]: https://github.com/andrewhe6/bounded-response-agent/blob/053760a535d6e67d204eb9e0458b2e7701b3d830/CHECKLIST.md#decisions-already-made-2026-11-09
