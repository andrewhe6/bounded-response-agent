# Documentation

Start with the [README](../README.md). Every word used here is in the
[glossary](reference/glossary.md).

## Start here

| Doc | For |
| --- | --- |
| [Install](guides/install.md) | Install, upgrade and uninstall Bounded Response |
| [Attach a system](guides/attach.md) | Connect a system, review it, and let Bounded Response act |
| [Everyday use](guides/everyday.md) | Why an instance isn't acting, incident reports, flags marked expected, and trends |
| [Real systems](guides/real-systems.md) | The owner's consent, a drill on a copy, the observation period, and each kind of real target |
| [More than one operator](guides/operators.md) | Operators, their roles, sign-in, and reaching a page through an SSH tunnel |
| [Demos](guides/demo.md) | The sign-in app, the warehouse lab (and how to present it) and the document portal |
| [The range](guides/range.md) | Try every part of the loop on one lab system, with any simulated technique |

## How it works

[Architecture](architecture.md) is the overview. Then one doc for each part:

| Part | What it answers |
| --- | --- |
| [Attach](parts/attach.md) | How does a system connect? |
| [Mapping](parts/mapping.md) | How does it learn which flows matter? |
| [Detection](parts/detection.md) | How is unusual activity noticed? |
| [Investigation](parts/investigation.md) | What happened, and to what? |
| [Response](parts/response.md) | Which option is the least disruptive? |
| [Attack knowledge](parts/attack-knowledge.md) | What could it be, and what counters it? |
| [Policy Gate](parts/policy-gate.md) | May it run, and who decides? |
| [Execution](parts/execution.md) | How is a control applied and proven? |
| [Follow-up](parts/follow-up.md) | Did it work? |
| [Answering requests](parts/answering-requests.md) | How do you approve, reject and undo? |
| [Modes and safety](parts/modes-and-safety.md) | How far may it go? |
| [Decision history](parts/decision-history.md) | What came of it before? |
| [Storage](parts/storage.md) | What does it remember? |

## Reference

| Doc | What is in it |
| --- | --- |
| [Glossary](reference/glossary.md) | Every term, and the words that are retired |
| [Commands](reference/commands.md) | Every `bounded-agent` command |
| [Every action in both places](reference/places.md) | Each command's dashboard or hub control, and its route (D71) |
| [Settings](reference/settings.md) | Every setting, file, folder and port |
| [API](reference/api.md) | The dashboard's local API and the MCP tools |
| [Layout](reference/layout.md) | Every module in the repository |
| [Connectors](reference/connectors.md) | How a system is reached, and how to add a connector |
| [Agent contract](contracts/agent-contract-v1/README.md) | What a system serves, and its [schemas](contracts/agent-contract-v1/schemas/) |
| [Adapter template](../templates/adapter/README.md) | Serve the contract for an app |
| [Action catalog](reference/action-catalog.md) | Every action, its tier and its business impact |
| [Notifications](reference/notifications.md) | What an instance tells a person who isn't watching, by webhook, email or the desktop, and how a receiver checks a webhook's signature |
| [Records out](reference/records-out.md) | The audit journal and closed incidents' reports, sent to a webhook (Splunk, Elastic), a file or syslog, at least once, and how a receiver checks their chain |
| [Threat model](reference/threat-model.md) | What could go wrong, and what stops it |
| [What the model sees](reference/model-inputs.md) | The fields each agent sends to the model's provider, and what never leaves |
| [Making a release](reference/releasing.md) | The release key, the gate, a release's signed files, the bill of materials and the audit |

## Systems

[Warehouse lab](systems/warehouse.md) · [Document portal](systems/portal.md) ·
[Sign-in app and SSH host](systems/signin.md) · [Range](systems/range.md) ·
[Reviewed manifests](../manifests/README.md) ·
[Technique coverage](systems/coverage.md)

## Decisions

Why it is built this way. Each keeps the words of its time. [The decisions index](decisions/README.md) has one
line for each decision in force.

- [0001](decisions/0001-repositories.md): repositories and ownership
- [0002](decisions/0002-autonomy-policy.md): the policy format and the model budget
- [0003](decisions/0003-product.md): from demo to product
- [0004](decisions/0004-connectable-systems.md): connectable systems
- [0005](decisions/0005-revisions-8-to-14.md): attaching, the loop, the cleanup, reliability, the decision history,
  attack knowledge, the range and hardening
- [0006](decisions/0006-revision-15.md): from a lab tool to a product: real systems, operators, notifications and
  the release
- [0007](decisions/0007-revision-16.md): faster and clearer: fewer areas, a decision only once the Response agent
  is done, the agents' steps on the page, and every action in both places
- [0008](decisions/0008-tier-2.md): tier 2's build: agent contract 1.4.0, events as they arrive, and contain first
- [0009](decisions/0009-permanent-changes.md): changes with no undo, never automatic, ranked last
- [0010](decisions/0010-fix-gaps.md): what a flag that joined a waiting request is owed: analyzed again if it is rejected or expires
- [0011](decisions/0011-everyday-use.md): what a recipe for a well-known app and a flag marked expected may change
- [0012](decisions/0012-trust.md): operators and their roles, signed releases, and a bill of materials
- [0013](decisions/0013-real-systems.md): a real system's owner's consent, the authority it earns, and its data redacted
- [0014](decisions/0014-real-targets.md): each kind of real target (own Compose apps, Linux hosts, remote Docker hosts, Kubernetes)
- [0015](decisions/0015-more-options.md): container-level controls, flow rate limits that may run automatically, and the choices that change nothing
- [0016](decisions/0016-revision-17.md): revision 17: a publishable product, its open work in priority order, real systems offered as experimental, and `v6.0.0`

- [0017](decisions/0017-going-public.md): going public: no plan in the repository, one email channel, `gpt-6-luna`
  by default, and `v6.0.0` first

## History

Live records: what ran, what happened, and what was found. Each keeps the words of its time.
[The records index](releases/README.md) lists what each section built, its pull requests and releases, and where
each old task ID went.

- [RC](releases/RC.md), [M: the MVP](releases/M-mvp.md), [N: the product](releases/N-product.md),
  [S: the Mapper](releases/S-mapper.md), [Q: attach to any system](releases/Q-attach.md),
  [X: the cleanup](releases/X-cleanup.md), [Z: reliability](releases/Z-reliability.md),
  [U: decision history](releases/U-history.md), [T: attack knowledge](releases/T-techniques.md),
  [L: the attack range](releases/L-range.md), [H: hardening](releases/H-hardening.md),
  [SHIP: the v5.0.0 release](releases/SHIP-v5.md), [LIVE: the live milestone](releases/LIVE-milestone.md),
  [FIX: the live checks](releases/FIX-checks.md), [FIX: the gaps that were left](releases/FIX-gaps.md),
  [SKILL: skills, measured live](releases/SKILL-skills.md),
  [DEMO: the 10-minute demo, rehearsed live](releases/DEMO-rehearsal.md),
  [CODE: checks that find mistakes first](releases/CODE-health.md),
  [SPEED: stage times, before and after](releases/SPEED-timing.md),
  [DASH: a dashboard that shows its work](releases/DASH-dashboard.md),
  [USE: everyday use](releases/USE-everyday.md),
  [TRUST: operators, and releases you can check](releases/TRUST-checks.md),
  [REAL: the safeguards for real systems](releases/REAL-safeguards.md),
  [REAL: real systems, target by target](releases/REAL-targets.md),
  [OPT: more options](releases/OPT-options.md),
  [FINAL: the checks of a finished product](releases/FINAL-checks.md),
  [v6.0.0: the release before going public](releases/FINAL-v6.md)
- [The scorecard](evaluation/scorecard.md): decisions with and without precedents, and prompt injection
