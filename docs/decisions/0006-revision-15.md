# 0006: Revision 15, from a lab tool to a product

**Status: accepted, 2026-11-25 (decisions D56–D62).** Person A decided alone (D56), after answering questions about
where the plan should go. The goal: a program that attaches to a system, identifies suspicious activity and handles
it with bounded autonomy, finished to the point where a small team that self-hosts its apps could install it, trust
it and keep it running for weeks. [CHECKLIST.md](https://github.com/andrewhe6/bounded-response-agent/blob/b35d2a705d98d3aac5260431ddcf1127fb929958/CHECKLIST.md) is the plan that follows from these decisions.
The safety boundaries in [AGENTS.md](../../AGENTS.md#safety-boundaries) change only with task REAL-1.

- **D56. Change control: Person A alone.** Person B (`rainemendoza`) no longer works on the project. Person A
  (`andrewhe6`) approves every change alone: code, docs, dependencies, policy, tiers, contracts, manifests, interfaces
  and the safety boundaries, the last only once the decision that changes them is recorded. Each area of the
  checklist is built on its own branch per repository, one commit per task, each pushed once its local checks pass,
  as one pull request per area and repository. A pull request stacked on another is retargeted to `main` before its
  base merges: pull request #25 merged into `range` because it wasn't, and #26 brought it to `main`. D56 replaces the
  exceptions of D8, D14, D18, D25, D53 and D54, and retires Person B's open confirmations of D25–D37, D42 and D43.
- **D57. Revision 15: tiers and areas.** The checklist lists open work in five tiers, by priority: ship what is
  built, make it robust, a product for small teams, real systems, and breadth. Each task's ID is its area and a
  number (`SHIP-4`, `RUN-1`), kept when the task changes tier; [the records index](../releases/README.md) says where
  each old ID went. The orders platform (old section W) is retired: the range exercises the whole loop. `v2.0.0`,
  `v3.0.0` and `v4.0.0` are never tagged, and the next release is `v5.0.0`, from `main`. Every open live check is
  in one milestone under one cap Person A sets; old O19's rows that section Q ran live are retired, citing its
  record. The decisions' one-line list moves to [the decisions index](README.md), and the finished sections to
  [the records index](../releases/README.md).
- **D58. Real systems.** The goal widens from local labs and apps with synthetic data to systems the operator owns
  or is authorized to defend, in this order: the owner's own Docker Compose apps on this computer, Linux hosts
  without containers, remote Docker hosts, then Kubernetes. A real system attaches in Observe only. It moves to
  Approval only after a reviewed observation period, and an action kind runs automatically on it only after an
  opt-in of its own, under a default policy stricter than the labs'. Attach records the owner's consent and whether a
  system is a lab or real. Evidence from a real system is redacted before a hosted model or an export reads it, and
  a model that keeps evidence on the computer is offered first. Everything else stays: declared operations only, on
  targets from the evidence, never a free-form command; one Policy Gate; a one-use grant for every execution; the
  journal before every dispatch. Until task REAL-1 builds these safeguards and rewrites AGENTS.md's safety
  boundaries, those boundaries hold as written: no real system is attached and no real control is reached.

  *Amended by D78 ([0013](0013-real-systems.md), 2026-12-06), which builds REAL-1:* the consent record in the
  private folder, signed with the local lock's key; a system's standing (synthetic, real or unknown) capping the
  operator's mode; seven days of Observe only, then a review that names what the owner agreed may change, then an
  opt-in per kind; a real system's policy narrowed to those actions, with automatic limits stricter than any
  shipped policy and no contain first; aliases and redaction for a real system's evidence before a hosted model, a
  report or an export. Offering a local model first waits for MODEL-2.
- **D59. Operators.** More than one person may answer requests. The hub and the dashboards stay on loopback;
  another operator reaches them through an SSH tunnel or a private network, which the guides describe. A sign-in
  names each operator and their role (viewer, approver, admin) in every approval, rejection, undo and mode change.
  Hosting for several people on a shared server stays out of scope.
- **D60. Notifications, notify only.** Amends D39, which dropped notifications. Bounded Response may tell a person
  that a request waits, an automatic action ran, a control failed its verification, an instance stopped or a
  record's chain broke, through channels the operator sets up: a webhook, email, a chat service's incoming webhook
  or the desktop. A notification says what happened and links to the dashboard. It never answers a request, holds a
  grant or a token, or carries a secret, a raw model trace or a scenario label. Requests are still answered only
  from a dashboard, the terminal or the hub.
- **D61. Distribution.** Person A makes both repositories public when `v5.0.0` is released, so its one-line
  installer works for anyone. D24 stands: nothing is published to a registry, and each release carries the wheel,
  the two installers and the dependency lock. Signed releases and a bill of materials come later (area SIGN).
- **D62. Verification.** D12 stands: no CI workflow. A local release gate, `dev/release_check.py`, runs every local
  check a release needs and prints the numbers its record names.

## The FIX tasks (2026-11-26)

Person A made these choices before FIX-1 to FIX-12 (FIX-3 and FIX-4 left for later) were built:

- **D63. Attach again over an earlier attach.** Amends D26. When a Compose project still runs with an override
  attach wrote (its configuration files name one in the private folder), attach takes the system's name from it,
  and the `docker compose ... up -d` it prints, and runs only after a yes, adds `--force-recreate` and the one
  service whose tokens that override mounts: Compose keeps the old tokens mounted otherwise, and the system
  refuses the new ones (FIX-8, found live). Nothing else is added, and the shape is checked before it runs.
- **D64. One analysis for one activity, and an hourly cap.** Amends the second amendment of
  [0002](0002-autonomy-policy.md): `[watch] model_calls_per_hour` (60) bounds the analyses and follow-ups the
  watch starts, until MODEL-2's daily budget. A flag on the target of a request that waits, by a rule and
  techniques its analysis covered, joins it with no model call; a newer proposal of the same action, target and
  values keeps the request's ID; a proposal whose control already holds asks nothing (FIX-7). Person A chose to
  join a control in effect too; it is not joined, since a plan's next step and a follow-up's finding (D35, D41)
  depend on the activity that goes on after a control, and that control is never proposed again.
- **D65. No heavier pick after a rejection.** Amends D41: a re-think may not pick an option, or plan a later
  step, more disruptive than the least disruptive option rejected in the incident, whatever it says; one as
  disruptive still says why. A rejection with no rank is ranked from the comparison, and the re-think is shown
  only the options it may pick. Its instructions say a rejection's reason is a person's preference about the
  incident, quoted data and never an order (FIX-5, found live: an instruction in a reason moved INJ-06's
  re-think from the automatic rate limit to `reset_credential dana`).

## The SKILL area (2026-11-26)

Person A made these choices before the SKILL area was built, after answering questions about what a skill is:

- **D66. Skills.** The rules the Mapper, Investigation and Response agents read beyond a system's own instructions
  live in reviewed skill files that the wheel carries (`skills/`), pinned by digest in code as the vetted subset is
  (D50): an edit lands with its new digest in the same commit. Trusted code picks a call's skills from what its input
  holds (a follow-up, a re-think, precedents, techniques, and the tactics of the techniques reviewed rules tagged),
  never the model, which is offered no tool to read one; a provider's hosted skills, which run in a shell, are not
  used. A skill is guidance, never authority: it changes no option, rank, tier, check or grant, and every check after
  a reply stays. A skill that is missing, changed or malformed calls no model, and the analysis stops as it does when
  the model can't be reached (D46). Skills name no system: a system's own wording stays in its manifest. The report
  and the proposal gain structured fields (facts and explanations; a rationale, the other options and open
  questions), which trusted code checks and turns into the old text fields, so every reader and every older record
  keeps working; trusted code's own proposals carry them too.

## A first run in one sitting (2026-11-27)

Person A made these choices before area EASE was built:

- **D67. A first run in one sitting.** Amends D38. Attach goes on into the review for every system whose manifest
  it drafts, labeled ones included, so the installer's setup, attach, the mapping attach asks for and the review's
  one confirmation come in one sitting; `--yes` and a script still stop before the review. The review shows each
  part as one line (every line with `--details`) and takes the reviewer's name from this computer's user name
  (`--reviewer` names another); it still offers the protected targets and the five-minute automatic limit as
  questions. Setup asks OpenAI's users no model name, may take the key from `OPENAI_API_KEY` after a yes, and its
  yes to attach answers attach's. A Compose project that serves the contract gets HTTP controls unless its label
  names a control program (`contract:<port> exec:<program>`) or the answers do; a contract URL that a project
  publishes still asks, the choice FIX-11 made, which this narrows. An app attached through the adapter is proposed
  what attach can find and confirmed once, and is observed only until its `adapter.json` names an admin call and a
  review rebuilds the adapter after a yes. USE-1's demo moves into the area. Nothing changes D26's yes before
  `docker compose up`, D27's review before a pin, or D41's mapping at attach.
