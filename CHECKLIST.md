# Plan checklist

Progress on the project plan, **revision 7 (2026-11-18)**. This checklist is the
plan of record. Checkpoint RC, the course deliverable, is done, and so are the
MVP (section M, released as agent `v1.0.0` on lab `warehouse-v3.0.0`) and the
product (section N, agent pull request #15, `v2.0.0`, on lab `warehouse-v3.1.0`).
Revision 7 adds [O. Connectable systems](#o-connectable-systems): one versioned
agent contract that any Docker system can serve, natively or through an adapter
container, and one generic connector the agent configures from a reviewed
manifest, proved on a second lab system, the document portal, and on the
warehouse through an adapter. It is built on one `connect` branch per
repository. Its decisions, D18–D24, are recorded with the others under
[Decisions](#decisions-already-made-2026-11-09); D18 lets Person A approve alone.

Revision 6 (2026-11-18) added [N. Product](#n-product): a connector core with
the warehouse lab as its first connector, detection of unusual activity by
reviewed rules and learned anomalies, and restricted autonomy that survives
restarts, built on one `product` branch per repository. Its decisions, D14–D17,
let Person A approve alone (D14).

Revision 5 (2026-11-15) added [M. MVP](#m-mvp): a living warehouse lab, a
scenario-aware agent with bounded autonomy for one narrow control, and an
operator console, built on one `mvp` branch per repository. Its decisions,
D8–D13, let Person A approve alone (D8) and remove CI from both repositories
(D12).

Revision 4 (2026-11-10) measured the plan against the course's project
description, "(3) Bounded Response Agent", and differed from revision 3
(2026-11-10) in four ways:

- **The course deliverable comes first (D5).** A new checkpoint, RC, is a basic
  working project that does what the description asks. It needs the new C tasks
  and the revision-3 tasks marked **RC**.
- **The description's six alternatives run in the warehouse Docker lab (D6).**
  The lab already blocks a destination and isolates the workstation. It gains a
  flow restriction, an account disable and a backup in `warehouse-v2.1.0`.
- **Lab gaps G1, G2 and G4 are adopted (D7).** Lab pull request #4 merged them
  into the lab's `main`. C1 gives them a contract and a release,
  `warehouse-v2.0.0`, and C2 moves the agent to it.
- **Everything beyond the description is stretch.** That is the orders platform,
  bounded autonomy, the generic core and the adapter service: P1.4, P3–P7, and
  the sub-tasks marked *stretch*. Their IDs and text are revision 3's.

Revision 3's two changes still hold: two repositories, and single-PR lettered
sub-tasks. Existing task IDs stay valid.

**How to update.**

- Each sub-task is one pull request in one repository; where it isn't, it says
  so. Tick its steps as their work is done, in that pull request or, for work in
  bounded-response-docker, in the agent pull request that records it. Tick the
  sub-task itself once its pull request has merged.
- A sub-task's "Depends on" lists what must merge first. A sub-task that names
  none depends on what its task depends on. Sub-tasks with no dependency between
  them can run in parallel.
- A sub-task inherits its task's owner, reviewer and repository unless it says
  otherwise.
- A task's top box is ticked when all its sub-tasks and done-when boxes are
  ticked. A checkpoint is ticked when every item under it is ticked.
- A task or sub-task marked **RC** is needed for checkpoint RC. One marked
  *stretch* isn't, and no RC task depends on it.
- A C sub-task lists the files it changes. Keep to them, plus its tests and this
  checklist, so the two lanes don't collide. See
  [Order of work for RC](#order-of-work-for-rc).

**People.** Person A is `andrewhe6` (application and runtime lane). Person B is
`rainemendoza` (core and evaluation lane). Names were assigned in P0.2.

**Repositories.**

| Short name | Repository | Contents |
| --- | --- | --- |
| agent | `andrewhe6/bounded-response-agent` | Generic core, policy gate, grants, state, loop, dashboard, adapters, evaluation |
| bounded-response-docker | `andrewhe6/bounded-response-docker` | The two applications, one folder each: `warehouse/`, the warehouse lab split out of `environments/docker_demo` in P1.2; and `orders/`, the orders platform started in P1.4 (stretch) |

The two app folders share no code. Each has its own Compose project, image,
contract, `CHANGELOG.md` and `<app>-vX.Y.Z` tags (and had a path-filtered CI
workflow until D12), and their host ports never overlap. Revision 2's third repository, orders-platform,
is not created.

**CI rule (2026-11-10), superseded by D12 (2026-11-15).** The 2026-11-10 rule
allowed CI only on a self-hosted runner. Since D12 neither repository has CI:
every box below that asks for green CI is cut, and wherever a stretch task still
says CI, read it as the local checks (the offline suite, `verify.py` in its
three modes, and live checks).

- [ ] ~~**CI without billing**~~ *Cut by D12 (no CI, 2026-11-15).* The workflows, the billing guard and the runner doc are gone; `tests/test_ci_workflows.py` now fails if any workflow exists.
  - [x] Agent repo: self-hosted runner `person-a-laptop` registered; workflow runs only on it.
  - [x] Agent repo: `tests/test_ci_workflows.py` rejects any job that could run on a GitHub-hosted runner.
  - [ ] ~~Account Actions budget set to $0, stopping usage at the limit (backstop; repo owner, in GitHub billing settings).~~ Not needed: Actions is disabled in both repositories.
  - [ ] ~~Agent runner starts automatically at logon (optional; see the runner doc).~~ *Cut by D12 (no CI, 2026-11-15).* The runner's registration was removed.
  - [x] bounded-response-docker: billing guard (`tests/test_ci_workflows.py`, standard library only), run by `repo.yml` on every push (P1.2e).
  - [ ] ~~bounded-response-docker: one self-hosted runner registered, serving both apps' workflows (P1.2e; see that repo's `CI_SETUP.md`).~~ *Cut by D12 (no CI, 2026-11-15).*

## Course description coverage

What the description asks for, what exists at revision 4, and which tasks close
each gap. "Warehouse" means the Docker lab mode, and "reporting" the in-process
demo.

| The description asks for | Today | Closed by |
| --- | --- | --- |
| An investigation capability extended into an agent that proposes and executes approved containment in a simulated environment | Done: Monitor → Decision → operator approval → deterministic Executor, in both modes. The warehouse executes one action, the destination block | C3–C5 add the rest |
| Explicit authority boundaries, policy checks, human approval, precondition validation | Done: read-only model tools, a pinned policy digest, one-use grants bound to the exact proposal, Executor preconditions | Kept by C4a, C4b and C5b |
| Execution monitoring | Partly: audited execution phases and a polled Executor status | C6b, C7a (`get_audit_log`) |
| Post-action verification | Done for the block: a probe, with control effect and mission health reported separately | C5c–C5f, for each new action |
| Rollback | Automatic rollback when verification fails, for the block only. An operator can undo a verified block only through the lab CLI | C5c–C5f, P2.6 |
| The least disruptive effective action, without unacceptable mission consequences | A checked comparison of three actions; the model chooses and the application checks scope and evidence | C4c, C4e |
| Six alternatives compared | Warehouse: monitoring and the block are executable; isolation is compared but always refused. No flow restriction, credential revocation or backup anywhere | C3, C4, C5 |
| MCP servers expose findings, mission dependencies, policies, controls, health, simulation and impact analysis, approval and audit, rollback | Reporting only: evidence, reference and policy reads, and one execution tool. Warehouse mode reads the lab through an in-process client, not the MCP server | P2.3, C6a, C7 |
| The nine representative tools | One, `get_response_policy` | C6a, C7 |

**The six alternatives in the warehouse lab**, least disruptive first. The tiers
are revision 4's proposal; C4b settles them, and both people approve.

| Description | Action → exact target | Tier | Reversal | Lab support |
| --- | --- | --- | --- | --- |
| Continue monitoring | `continue_monitoring`, no target | Observe | None | Exists |
| Restrict selected network flows | `restrict_network_flow` → `workstation-07/warehouse-helper>archive.example.test` | Approval required | `allow_network_flow` | C3b |
| Block the external destination | `block_one_destination` → `archive.example.test` | Approval required | `unblock_one_destination` | Exists |
| Revoke the suspected credentials | `disable_account` → `svc-warehouse-helper` | Approval required | `enable_account` | C3c |
| Transition the affected function to a backup system | `activate_backup` → `order-intake` | Approval required | `restore_primary` | C3d |
| Isolate the workstation | `isolate_workstation` → `workstation-07` | Approval required while order intake runs on the backup; refused otherwise (rule C12) | `reconnect_workstation` | Exists |

A reversal runs in only two cases: as the automatic rollback of a failed
verification, or as an operator-approved rollback of this agent's own verified
action (P2.6). Anything not listed stays forbidden.

**MCP tools the description names.** Read tools may be offered to Monitor and
Decision. Control tools never are: only the deterministic Executor calls them,
with a server-held one-use grant.

| Description capability | Tool | Kind | Task |
| --- | --- | --- | --- |
| Investigation findings | `get_investigation_findings` | Read | C7a |
| Mission-dependency models | `get_mission_dependencies` | Read | C7a |
| Response policies | `get_response_policy` (exists for reporting) | Read | P2.3a |
| System-health telemetry | `verify_system_state` | Read | C7a |
| Simulation and impact analysis | `analyze_mission_impact`, `simulate_response` | Read; changes nothing | C7a |
| Approval services | `request_operator_approval` | Records a pending request; never grants | C6a |
| Audit services | `get_audit_log` | Read | C7a |
| Firewall controls | `block_network_flow`, with `scope` `destination` or `flow` | Control; grant required | C7b |
| Identity controls | `disable_account` | Control; grant required | C7b |
| Endpoint-isolation functions | `isolate_endpoint` | Control; grant required | C7b |
| Backup transition | `activate_backup_system` | Control; grant required | C7b |
| Rollback capabilities | `rollback_action` | Control; grant required | C7b |

## Order of work for RC

**Lanes.** Person A has the lab, the control transport, the Executor, grants,
the server and the dashboard. Person B has evidence reads, Monitor and Decision,
the policy and reference data, the analysis, and the read-only MCP tools.

| Step | Person A | Person B |
| --- | --- | --- |
| 1 | C1a → C1b → C1c (lab) | P2.1d, P2.2a, P1.3a → P1.3b → P1.3c, P1.3f |
| 2 | C2a → C2b; C3a (lab contract) | P2.2b (both people), C4a → C4b, P2.3a → P2.3b |
| 3 | C3b → C3c → C3d → C3e (lab); C5a | P1.3g, C4c, then C4d once C5a has merged |
| 4 | C5b | C4e, C7a |
| 5 | C5c, C5e → C5f; C6a; P2.6a → P2.6b | C5d |
| 6 | C6b, C6c, C7b | Reviews |
| 7 | P2.7a, P2.7b, P2.7c | P2.7b on B's laptop |

Work in one cell doesn't touch the files of the other cell in its row, except
where this list gives a merge order for a shared file:

- `warehouse_control.py`: P1.3b and P1.3c (B), then C2a and C5b (A).
- `server.py`: P2.3a and P2.3b (B), then C5b, C6a, P2.6, C6b, C6c and C7b (A).
- `warehouse_grant.py`: C4a and C4b (B: two checks and the pinned constants),
  then C5b and P2.6 (A).
- `warehouse_actions.py` and `warehouse_executor.py`: C4a creates the registry
  (B) and C5b the generic Executor path (A). C5c–C5f then each add one action's
  switch, check function and test file. C5c (A) and C5d (B) may overlap;
  whoever merges second rebases.
- `README.md`: P2.1d (B), C2a (A: the pinned lab tag only), P1.3g (B: links),
  C5a (A: the tag again), then P2.7a.
- `CHECKLIST.md`: every pull request ticks only its own lines.

## Decisions already made (2026-11-09)

- [x] **D1.** The plan keeps A and B unnamed.
- [x] **D2 (amended 2026-11-10).** Two repositories: the agent, and bounded-response-docker holding both applications in separate folders. Revision 2 gave the orders platform a third repository; see the [two-repositories amendment](docs/decisions/0001-repositories.md#amendment-2026-11-10-two-repositories).
- [x] **D3.** No fixed deadline. Checkpoints R1 → R2 → R3 gate the work.
  - [ ] Re-estimate the time allowances after P0.
  - [ ] Re-estimate the time allowances at R1.
- [x] **D4.** `rainem-bigChanges` becomes the baseline on `main`, with a legacy tag and the LICENSE, CI, config example and agent instructions restored. The old `bounded_response/` package is retired, not ported. Carried out in P1.1.

Revision 4's decisions (2026-11-10). Person A made them.

- [x] **D5.** The course's project description is the target. Checkpoint RC, the course deliverable, comes before R1, and work the description doesn't ask for is stretch.
- [x] **D6.** The description's six alternatives are built in the warehouse Docker lab. The reporting demo stays as it is, with its three actions. *Superseded in part by D10 (2026-11-15): the reporting demo is removed.*
- [x] **D7.** Lab gaps G1, G2 and G4 are adopted as lab contract v2. Lab pull request #4 had merged them into the lab's `main` without a contract change.
  - [x] Person B confirms D5–D7, by approving revision 4's pull request or with a dated note here. Confirmed 2026-11-13 with the review of agent PR #12, which builds RC on them.

Revision 5's decisions (2026-11-15). Person A made them; D8 makes that enough.

- [x] **D8. Change control for the MVP.** Person A approves alone, including policy, tier, contract and interface changes. The MVP lands on one `mvp` branch per repository, one commit per task, one pull request per repository. This replaces "one task per pull request" and "both people" for section M only.
- [x] **D9. A living lab.** The lab and the agent act only when someone runs them. Normal business traffic starts with `docker compose up` and stops with `down`, metered on a new `/components` read route and never as events. The warehouse theme stays; the lab adds an inventory database, a reporting service, a second external destination (`drop.example.test`) and a second workstation, `workstation-08`: order-intake lane B plus a legitimate label sync as `svc-warehouse-helper`. The mission needs both lanes; `backup-station-01` still covers lane A. Three new attack variants (`stager`, `drop`, `compromise`) make each containment the right answer for some attack. A lab console on `127.0.0.1:8767`, served by the lab, triggers them; it never appears in the agent dashboard. This is lab contract 3.0.0.
- [x] **D10. The agent's codebase.** The reporting demo is removed (superseding D6's "stays as it is"). `server.py` is split into a `webapp/` package. State persists in SQLite under the ignored `runtime/` (grants are never stored). The watch's limits become settings. The dashboard becomes an operator console with an Explain mode. There is no offline scripted model.
- [x] **D11. Bounded autonomy for one control.** `restrict_network_flow` alone may run without a per-action approval, through a policy tier, a kill switch and a budget. It is on by default; the dashboard's switch turns it off, and the choice persists. Every other control, every undo and every repair stays human-approved.
- [x] **D12. No CI.** Every GitHub Actions run fails on the account's billing, so both repositories drop their workflows, and Actions is disabled in their settings. Verification is local: the offline suite, the lab's `verify.py` in its three modes, and live checks. This supersedes the 2026-11-10 CI rule.
- [x] **D13. Releases and live checks.** The lab release is fixed first (`warehouse-v2.1.0` and `warehouse-v2.2.0`), then the `mvp` branches. Person A's assistant merges the lab pull request and tags `warehouse-v3.0.0` once M2 and M3 pass; Person A reviews and merges the agent pull request, which is tagged `v1.0.0` after it merges. Live checks may use up to 60 model calls, recorded in `docs/releases/MVP.md`.

Revision 6's decisions (2026-11-18). Person A made them; D14 makes that enough.

- [x] **D14. Change control for the product.** As D8 did for the MVP: Person A approves alone, including policy, tier, contract and interface changes. Section N lands on one `product` branch per repository, one commit per task, one pull request per repository. Person A's assistant merges the lab pull request and tags `warehouse-v3.1.0` once the lab's checks pass; Person A reviews and merges the agent pull request, which is tagged `v2.0.0` after it merges. `v1.0.0` is tagged on the MVP's merge commit `2c9116e`. Live checks may use up to 40 model calls, recorded in `docs/releases/v2.md`.
- [x] **D15. A connector core.** The agent connects to a system through a connector. P0.4's interface is implemented in `product/integration.py`, and a registry builds the configured connector; the warehouse lab is the first connector, in `integrations/warehouse/`. Generic code (`product/`, `webapp/`) never imports a connector, and a test fails if it does. A test-only fake connector shows the core works without the warehouse. The dashboard's map draws the connector's topology. The orders platform (P3) stays stretch.
- [x] **D16. Detection of unusual activity.** Detection rules become reviewed data, a rule pack in the reviewed reference. The lab adds labeled counters for ambient and step work (`GET /metrics`, contract 3.1.0) and a `siphon` attack that only they reveal. The agent learns each series' normal rate during a warm-up, then flags first-seen series, spikes and drops; the reviewed baseline adds hard limits. A flag only starts an analysis: it is never proof of intent and never grants authority.
- [x] **D17. Restricted autonomy, durably.** `restrict_network_flow` stays the only action eligible for bounded autonomy, which stays on for a fresh install (D11). A third mode, observe-only, refuses every write. Pending authority is revoked when the reviewed policy changes. Each control, undo and repair is recorded before dispatch; a restart reconciles an unfinished one through the connector and never resends it; a lease lets one agent instance write. The watch scans whenever the server runs, and a model analysis starts with no dashboard open only when `[watch] analyze_headless` is on. The configuration directory follows `BRA_CONFIG_DIR`, and `pyproject.toml` adds a `bra` command.

Revision 7's decisions (2026-11-18). Person A made them; D18 makes that enough.

- [x] **D18. Change control for connectable systems.** As D14 did for the product: Person A approves alone, including the agent contract, the connector interface, manifests, policy and tier changes. Section O lands on one `connect` branch per repository, one commit per task, one pull request per repository. Person A's assistant merges the lab pull request and tags `portal-v1.0.0` and `warehouse-v3.2.0` once the lab's checks pass; Person A reviews and merges the agent pull request, which is tagged `v3.0.0` after it merges. Live checks may use up to 60 model calls, recorded in `docs/releases/v3.md`.
- [x] **D19. One agent contract, pulled.** A Docker system connects by serving one versioned HTTP contract, `agent-contract-v1`, which the agent repository owns: its reads, and its controls with exact targets, on loopback ports or an internal management network, served natively or by an adapter container in the system's own Compose project. The agent only pulls: it polls the reads and sends controls, and nothing on the agent listens for a system. A control goes over HTTP with a control identity the agent reads from the private folder at dispatch, or as `docker compose exec` of one fixed program in one fixed service. The agent ships one generic connector for the contract. Hand-written Python connectors stay possible and load as plugins; the warehouse keeps its own and also gains an adapter that serves the contract, so it runs through either.
- [x] **D20. Reviewed manifests.** What the agent knows about a contract system is a reviewed JSON manifest beside the system's reviewed reference: endpoints and identity file names, event types, the entity keys that group activity into the units the comparison judges, the action catalog (exact targets, reversals, disruption ranks, kinds), detection rules, each action's effect, preconditions and verification, the map and the model's wording. Both digests are pinned in a committed lock that a test recomputes. An unpinned or edited manifest or reference observes only and refuses every grant. No manifest names a scenario.
- [x] **D21. Container-runtime reach, read-only.** For a local Compose project that carries an opt-in label, the agent may read the Docker runtime through fixed `docker compose ps`, `docker inspect` and `docker stats --no-stream` commands, turned into events and counters. It applies no container-level control (O11 waits for a later decision), never mounts the Docker socket in a container, and refuses a remote Docker context or `DOCKER_HOST`.
- [x] **D22. One agent per system.** Each system gets its own agent instance, runtime folder, writer lease, budget and dashboard port; agents for several systems run side by side from one install. An agent runs on the host (`bra serve`) or as a container built locally from the agent's image, attached to the system's internal management network by a Compose override, with its dashboard published on loopback only, the model key mounted as a secret and no Docker socket. One instance serving several systems stays out of scope.
- [x] **D23. Bounded autonomy by kind.** The code allowlists kinds of action, not names: today one kind, restricting one exact flow (reversible, the narrowest scope, verified by readback). An action of that kind is eligible only when the system's pinned manifest and its pinned policy both list it; the modes, the kill switch, the budget and every gate check apply unchanged. The warehouse's `restrict_network_flow` is of that kind. Every other control, every undo and every repair stays approval-required. This amends D11's and D17's "`restrict_network_flow` alone".
- [x] **D24. A second system: the document portal.** A new, lean and living synthetic Compose system in bounded-response-docker's `portal/` folder: a web API with users and API keys, a file store and a partner sync to one external destination, with ambient traffic from `docker compose up`, four containments with their reversals (restrict one sync flow, revoke an API key, block the destination, switch the portal to read-only), four attack variants and an operator console on loopback. It serves the agent contract through the agent's Python helper, and the warehouse's adapter is built from the agent's adapter template; each lab folder vendors its own copy with `SOURCE.json`, so no code is imported across repositories or between app folders. No image or package is published to a registry.

---

## O. Connectable systems

Revision 7's work. Owner and reviewer A (D18); repo agent unless a task says
otherwise. One `connect` branch per repository, one commit per task (a lettered
sub-task may be a commit of its own), one pull request per repository. Before
each commit, the task's local checks are run and reported (D12). A task's box is
ticked in the commit that completes it.

**Where the agent stands (v2).** Its core reaches a system only through a
connector, but connecting a new Docker system still means writing a Python
connector of about fifteen modules, and the system must already speak a contract
shaped like the warehouse lab's. Concretely:

- the settings require a `[warehouse]` table, and `product/registry.py` always
  picks the warehouse connector, so no other connector can be configured;
- the store and journals live in the clone's `runtime/`, and the writer lease is
  one name, so a second agent for a second system observes only;
- the core still knows the lab's vocabulary: Monitor cites only `evt-NNNNNN`
  event IDs, the scan reports `orders`, the reference store validates
  warehouse-shaped baselines, and the dashboard's labels and glossary name the
  lab's actions and hosts;
- the rules' checks, the checked comparison (which activity each action stops,
  what it costs), the verification probes and the reconciliation lookup are all
  warehouse code, and the policy digest is pinned in that code;
- the setup checker and the launcher know only the lab.

**What a Docker system provides.** The agent contract (O4) on loopback ports or
an internal management network, served natively (the portal does it through the
Python helper, O13a) or by an adapter container in its own Compose project (the
warehouse, O16a); a control endpoint or one fixed control program that keeps its
control identity inside; synthetic data; the opt-in label, if it lets the agent
read its Docker runtime (D21); and a reviewed manifest and reference written for
it (O5).

O carries out, for any system, parts of P4.4–P4.7 (a second read client, the
adapter idea, scoped control identities, the agent's container) and P6.1a.
Their boxes stay open for the orders platform (P3), which stays stretch.

**Order of work.**

1. Agent: O0 → O1 → O2 → O3 → O4, then O13a and O13b, the helper and the
   template the lab builds on.
2. Lab, on bounded-response-docker's `connect` branch: O15a–O15d, the portal,
   and O16a, the warehouse adapter. The lab pull request merges, and
   `portal-v1.0.0` and `warehouse-v3.2.0` are tagged, once `verify.py` passes in
   its three modes for both folders.
3. Agent: O5 → O6 → O7 → O8 → O9 → O17 → O10 → O12 → O15e → O16b → O13c–O13e →
   O18 → O19. Each of O14's threats lands with the task it covers.

- [x] **O0 Plan revision 7:** D18–D24, this section, `AGENTS.md`'s change control and `CLAUDE.md`. `AGENTS.md`'s layout and safety boundaries change with the tasks that change them, and O18 checks them.
- [x] **O1 Configure the connector.** Depends on O0.
  - [x] **O1a Settings name the connector.** `integrations.toml` holds one connector table (`[warehouse]`, `[contract]`, a plugin's own), which that connector validates through a new member; the core keeps `[watch]` and `[detection]`. `registry.configured_name()` reads the table instead of returning `warehouse`; no settings file still means the warehouse.
  - [x] **O1b Connectors as plugins.** Entry points (`bounded_response.connectors`) beside the built-in table, and an interface version every connector declares; an unknown or incompatible connector is refused, and `bra check` says which and how to fix it.
  - [x] **O1c Connector-aware setup.** The setup checker asks the connector for its own checks (today's lab checks move into the warehouse connector), and the launcher starts or stops a system only through a connector hook.
  - **Done when:**
    - [x] The kiosk connector runs the real server from its settings alone (`tests/test_connectors.py`, as an installed plugin with a `[kiosk]` table).
- [x] **O2 One agent per system.** Depends on O0 (D22).
  - [x] **O2a Runtime folder.** `BRA_RUNTIME_DIR` (default `runtime/`) holds the store and the journals; `bra serve` takes it with the configuration folder and the port, so each system's agent is one pair of folders and one port.
  - [x] **O2b A lease per system.** The lease names its connector and deployment, so agents for two systems both write, and two for one system still exclude each other. A runtime folder records the connector that created it, and an agent for another connector refuses to open it. As built: the lease is named for the connector's `system_key()`, and a system lock (an OS file lock in a folder the agents of this user share) keeps a second agent for the same system out across runtime folders; agents on other computers or in containers aren't covered.
  - **Done when:**
    - [x] Two agents for two systems run side by side from one install (`tests/test_agents_per_system.py`).
- [x] **O3 No system vocabulary in the core.** Depends on O1.
  - [x] **O3a Evidence identifiers.** The event-ID pattern Monitor and Decision cite, the timestamp field and the run or deployment binding come from the connector's profile. As built: the profile's `event_id_pattern` sets the report schema; the timestamp and the run binding are the core's normalized event and scan shape (`timestamp`, `run_id`), which every connector, and the agent contract (O4), produce.
  - [x] **O3b Business count and labels.** The scan's `orders` becomes the connector's business count, with its name and unit; the dashboard takes action, precondition, rule and function labels from the connector (the catalog's labels, `describe()`), not `format.js`, and its glossary and Explain text name no lab.
  - [x] **O3c Reference envelope.** The reference store checks only the generic envelope (record IDs, collections, version, digest); each connector checks its own records.
  - **Done when:**
    - [x] A grep test finds no warehouse vocabulary in `product/`, `webapp/` or `webapp/static/`, and the kiosk cites non-`evt-` IDs (`tests/test_product_boundary.py`).
- [x] **O4 The agent contract.** Depends on O0 (D19). `docs/contracts/agent-contract-v1/`: a README, JSON Schemas and examples, versioned on its own (`1.0.0`).
  - [x] **O4a Reads.** `/ready` (contract version, deployment ID), `/capabilities` (actions with exact targets, reversals and kinds, counters, event types), `/events` (cursor paging, retention and gap metadata, deployment binding, bounded detail), `/health` (the mission requirement), `/controls` (each control's state) and `/metrics` (labeled counters, a series cap).
  - [x] **O4b Controls.** `POST /controls/{action}` with an `operation_id` and the exact target, idempotent on the `operation_id`, and `GET /operations/{id}`; separate read and control identities; loopback or an internal network only; no secret or scenario name in any read.
  - [x] **O4c Mapping.** How warehouse contract 3.1 maps onto it through the adapter (O16a), where they differ, and what the orders platform would need.
  - **Done when:**
    - [x] The warehouse's contract maps onto it, its differences listed and accepted, and every example validates against its schema ([mapping.md](docs/contracts/agent-contract-v1/mapping.md), `tests/test_agent_contract.py`). The schemas use a JSON Schema subset that `contract_kit/validate.py` checks with the standard library, so the agent adds no dependency.
- [ ] **O5 The contract connector.** Depends on O1, O3, O4 (D19, D20). `integrations/contract/` implements the interface once over the agent contract, configured by a system's manifest.
  - [x] **O5a Manifest.** JSON. Endpoints and identities (file names in the private folder), event types, the entity keys that group activity into the units the comparison judges (for the warehouse: host, process, account, destination), the action catalog (exact target, reversal, disruption rank, kind, executable, autonomy eligibility), the map, and the model's wording. Strictly validated by the agent's own code, with no new dependency; scenario names refused.
  - [x] **O5b Pinning.** Each manifest and its reviewed reference have their digests in a committed lock that a test recomputes; an unpinned or edited one observes only and refuses every grant.
  - [x] **O5c Reads.** Every route validated against its schema, one consistent capture with its digest, honest limitations on gaps and stale reads.
  - **Done when:**
    - [x] A synthetic system built on the Python helper, run in process by the tests, goes through the matrix's kinds of rows from a manifest with no Python. The notes service on a real dashboard (`tests/test_contract_matrix.py`): ambient work never analyzed; an unapproved helper restricted under bounded autonomy, then contained with no model call; the same with autonomy off, after approval; a key's misuse revoked after approval; a failed service repaired after approval. A covering change and a two-step plan run through the same engine in the warehouse's model (`tests/test_comparison_engine.py`).
- [x] **O6 Declarative detection.** Depends on O5a. A predicate library for rule packs (a field equals a value, is in or outside a baseline set, is over a bound, is new; a count in a window), so a manifest's rules need no code. The warehouse's pack evaluates identically through it, by an equivalence test over W01–W09 and the matrix. As built (`integrations/contract/detection.py`): `equals`, `in`, `row`, `at_most`, `present`, `not`, `any`, `all`, as ordered cases with reasons, computed summary fields, and the anomaly detector's counters; *is new* and *a count in a window* are the detector's (A1, A2) over the system's counters, not rule predicates. The equivalence covers W01–W09, the contract's examples (every attack variant's events) and the edge cases (`tests/test_contract_detection.py`).
- [x] **O7 Declarative comparison.** Depends on O5a. Each action's effect is declared as a match over entity attributes (the units it stops) and the business functions it interrupts (the reference's DEP records), and its preconditions over `/controls` and `/health`; `product/comparison.py` computes the candidates, the least disruptive action that stops every suspicious unit, and the gate's inputs.
  - **Done when:**
    - [x] The generic engine reproduces the warehouse comparison exactly on W01–W09 and the matrix, and the gate's thirteen checks run unchanged. Every candidate's checked fields, the flows, the requests and the change records' checks are equal on all 23 recorded checkpoints under 64 control, dependency and anomaly states each (`tests/test_comparison_engine.py`), and at every Decision of the matrix (`tests/test_matrix.py`); the model is data in `tests/warehouse_model.py`, which O16b's manifest carries. The gate reads the same candidate fields; it runs over a contract system once O8 and O17 give it grants.
- [x] **O8 Declarative verification and reconciliation.** Depends on O5a, O7. Per action: the readback on `/controls`, the expected control event, an optional probe route, event or counter expectations within a time bound, the mission requirement from `/health`, and the rollback when verification fails. Lookup by `GET /operations/{id}`, else the control event after the recorded sequence. The generic executor keeps one write, at most one rollback, and never a resend.
  - **Done when:**
    - [x] Offline tests cover a verified control, a failed one rolled back, a lost response, and a stop in the middle of an execution, reconciled (`tests/test_contract_executor.py`, with an approved undo, a repair, a stale proposal and an unpinned manifest). As built (`integrations/contract/executor.py`): the readback on `/controls` or `/health`, the control's own event bound to its operation ID, the manifest's probe and its expected outcome, and the mission; a rollback is the reversal, verified the same way; the journal's operation ID is the one sent, and a rollback's is derived from it.
- [x] **O9 Transports and credentials.** Depends on O5 (D19). Two allowlisted transports: HTTP to the system's control endpoint with its control identity (a file in the private folder, read at dispatch, never printed), and today's `docker compose exec` of one fixed program in one fixed service. No free-form command, argument, URL or container operation. When the agent itself runs in a container (O13d), it reaches a system over an internal management network, never through the Docker socket. Carries P4.5's and P4.6's intent for any system. As built: `[contract] control_via = "exec"` with `exec_dir`, `exec_service` and `exec_program` runs `docker compose exec -T <service> <program> <controls|probes> <name>` with the request on standard input, refused from a container, under `DOCKER_HOST` or a non-local context (`integrations/contract/docker_local.py`); `contract_kit/exec_control.py` is the program, which forwards inside the system with the token it holds (`tests/test_contract_transports.py`).
- [x] **O10 Container-runtime signals, read-only.** Depends on O5 (D21). For a system with little telemetry: fixed `docker compose ps`, `docker inspect` and `docker stats --no-stream` reads of the declared project (state, health, restarts, network bytes), turned into events and counters for the rules and the anomaly detector. Refused for a remote Docker context or `DOCKER_HOST`, for a project without the opt-in label, and for an agent running in a container. As built (`integrations/contract/runtime.py`, `[contract] docker_project`): `docker compose -p <project> ps --all --format json`, `docker inspect` and `docker stats --no-stream` of its containers become `docker_restarts`, `docker_net_rx_bytes` and `docker_net_tx_bytes` counters per service, beside the system's own, for the anomaly detector; events stay the system's own, so a capture binds only what the system reported (`tests/test_contract_runtime.py`).
- [ ] **O11 Container-level controls.** *Deferred by D21: not part of revision 7, and waits for a later decision.* A fixed catalog per system (disconnect a service from a network, pause and resume it, restart it as a repair) with exact services from the pinned manifest, the opt-in label and a local context; always approval-required; verified by readback and the system's health.
- [x] **O12 Conformance.** Depends on O4, O5.
  - [x] **O12a System check.** `bra verify-system`, read-only: a running system against the agent contract (schemas, paging, deployment binding, ports bound to loopback, no secret or scenario name, the version). The agent's counterpart of the lab's `verify.py`.
  - [x] **O12b Connector suite.** Every registered connector passes the same parametrized tests: the boundary, honest limitations on malformed reads, no grant in any output, an idempotent lookup, a consistent map.
  - **Done when:**
    - [x] The warehouse (through both connectors), the kiosk, the portal and the in-process helper system pass both. As built: all five pass the connector suite (`tests/test_connector_conformance.py`); the three that serve the agent contract (the notes service, the portal and the warehouse through its adapter) pass the system check too (`tests/test_portal.py`, `tests/test_warehouse_through_contract.py`), which a Python connector's system, serving no agent contract, has nothing to answer; `bra verify-system` passed against the running portal and the warehouse's adapter in Docker (2026-11-19).
- [ ] **O13 Onboarding a system.** How a system connects without help from the agent's authors.
  - [x] **O13a Python helper.** Depends on O4. `contract_kit/`, standard library only: what a Python app imports to serve `agent-contract-v1` (a bounded event ring with cursors, labeled counters, health, controls registered with exact targets, reversals and kinds, idempotent operations by `operation_id`, separate read and control identities, loopback binding by default). A system vendors it at an agent commit, with its hashes in `SOURCE.json`.
  - [x] **O13b Adapter template.** Depends on O13a. `templates/adapter/`: a Dockerfile and a small server over the helper that turns an app's logs, health checks and counters into the contract's reads, with its control identity inside the system's Compose project; a starter manifest and reference beside it. With `tools/vendor_kit.py`; the starter manifest and reference (`manifest.example.json`, `reference.example.json`) run the template's adapter from data alone (`tests/test_onboarding.py`).
  - [x] **O13c `bra connect`.** Depends on O5, O12a. Reads a running system's `/ready` and `/capabilities` and writes a draft manifest and reference into the private folder, marked as drafts: it never pins, enables or reviews anything, and the drafts observe only until a person reviews and pins them.
  - [x] **O13d Agent image and Compose override.** Depends on O2, O9. `deploy/Dockerfile` and `deploy/compose.agent.yaml`: the agent as a container that joins a system's internal management network, its dashboard published on `127.0.0.1` only, its store on a named volume, the model key and control identity as mounted secrets, hardened like the labs, with no Docker socket. Built locally, never pushed. Carries P4.7b's intent.
  - [x] **O13e Guide.** `docs/connect-a-system.md`: from a Compose app to a reviewed, pinned and verified connection, on the host or in a container.
  - **Done when:**
    - [ ] Someone other than its author connects a new Compose app from the template without editing `product/` or `webapp/`.
- [x] **O14 Threat model.** With each task it covers: T19 an edited or unreviewed manifest; T20 a control aimed at the wrong system or deployment (deployment binding, opt-in label, local context); T21 container-runtime reach (no socket in a container, no remote context, fixed commands); T22 confusion between agents for different systems (their own store, lease and audit); T23 a manifest that claims an autonomous kind its policy doesn't grant, or a kind the code doesn't allow. Each gets a test.
- [ ] **O15 The document portal (D24).** Repo bounded-response-docker, folder `portal/`, except O15e.
  - [x] **O15a Contract `portal-1.0.0`**, written before the code: the agent contract as the portal serves it, its loopback ports (none shared with the warehouse), its actions with exact targets and reversals, its events and counters, its four attack variants and its console. As built: `portal/contract/README.md`; reads on `127.0.0.1:8775`, controls on `8776` only with provisioned identities, the console on `8777`; `restrict_helper_flow`, `revoke_reporting_key`, `block_partner_destination` and `set_read_only` with their reversals and four probes; the attacks `rogue-upload`, `key-scrape`, `double-exfil` and `mass-overwrite`, plus a logged `routine` step (lab branch `connect`, 4e6fad7).
  - [x] **O15b The portal.** Depends on O13a. Compose services for the API (users, API keys, a file store), a partner sync to one external destination and ambient traffic from `up`; the four controls and their reversals, with control events and a probe; `/metrics`. It serves the contract through its vendored helper, and its control identity stays inside. As built: `portal-api`, `sync-worker` (the egress filter every upload passes) and `partner.example.test`; ambient work metered, never logged; a control token made at boot inside `portal-api` and reached through `contract-control`, or operator-provisioned identities (`compose.identities.yaml`) (lab 4133417).
  - [x] **O15c Attacks and console.** The four attack variants from the lab's CLI and from a console on loopback with a per-boot token, checked Host and Origin, and no external resource, like the warehouse's. The agent never reads, links to or proxies it. (lab 4133417)
  - [ ] **O15d `verify.py`, examples, docs and release.** `verify.py` in Docker, with `--local` and with `--in-process`; recaptured examples; the changelog and the guides; `portal-v1.0.0` tagged and released on the lab pull request's merge commit. Progress: all but the release (lab 0f3e456): `verify.py` passes in the three modes and both identity modes; the tag waits for the lab pull request.
  - [x] **O15e The portal in the agent.** Repo agent. Depends on O5–O9, O15d. The portal vendored at `portal-v1.0.0` with `SOURCE.json` and run in process by the tests; its reviewed manifest and reference, pinned; evidence fixtures, and a matrix answer key under `tests/` only; every row offline. As built: `tests/fixtures/portal/` (vendored from the lab commit its `SOURCE.json` names, before the tag), `manifests/portal/` pinned in `manifests/lock.json`, `tests/portal_fixture.py`, the answer key `tests/portal_evaluation/expected.json` and `tests/test_portal.py`. Generic changes it needed: a capture neither shows nor binds `/health`'s business count, which moves with ambient work; the manifest's unit *companions* (a process starting beside its denied uploads) join a containment echo; an MCP server per served system, not per connector.
  - **Done when:**
    - [x] `verify.py` passes in Docker, with `--local` and with `--in-process`.
    - [x] Every portal row passes offline from its manifest, with no Python in `integrations/` for the portal.
- [ ] **O16 The warehouse through the contract (D19).**
  - [ ] **O16a Warehouse adapter.** Repo bounded-response-docker, folder `warehouse/`. Depends on O13b. An adapter service built from the template (with its own vendored helper), in the lab's Compose project behind a profile, serving the agent contract over lab 3.1 on its own loopback port. It holds a scoped control identity inside the lab, never returned to the host. `verify.py` groups for it; contract 3.2.0, a MINOR release, tagged `warehouse-v3.2.0`. Progress: all but the tag (lab 8cc9c47): `warehouse/adapter/` behind the `agent-contract` profile on `127.0.0.1:8769`; a scoped identity that reaches `/control` and the `helper`, `reconcile` and `orders` steps only (`403 forbidden` elsewhere); a journal of operations in the adapter's volume, settling a lost answer from the lab's events; `verify.py` passes in the three modes, 23 groups.
  - [x] **O16b The warehouse manifest.** Repo agent. Depends on O5–O9, O17, O16a. The warehouse's manifest and reference for the contract connector, pinned, with equivalence tests: both connectors give the same flags, anomalies, comparison, tiers, grants and verification on W01–W09 and every matrix row. The warehouse's Python connector stays. As built: `manifests/warehouse/` is the warehouse's model as reviewed data (the checks and computed fields of O6, the rule pack, the counters, the comparison of O7 with the lab's `workstation_id` read as the adapter's `detail.host`, and the four uncertainties), its reference the warehouse connector's byte for byte; the lab fixture and contract are re-vendored at lab 3.2.0 and the adapter vendored beside them (`tests/fixtures/warehouse_adapter/`, `tests/warehouse_adapter_fixture.py`). `tests/test_warehouse_through_contract.py`: the same flags on every recorded event and edge case, the same comparison on every recorded checkpoint under every control state, and MX-01 to MX-10 through the adapter on a dashboard, with ambient traffic during every request: the same action, tier and outcome as through the lab's own connector (a restriction by policy, approvals, a covered burst monitored without Decision, the two-step backup and isolation, an outside block undone, a fault rolled back and repaired, the siphon flagged by L1).
  - **Done when:**
    - [x] The warehouse's matrix passes offline through both connectors.
- [x] **O17 Bounded autonomy by kind (D23).** Depends on O5. `AUTONOMY_ELIGIBLE` becomes a set of kinds, today one: restricting one exact flow. A manifest action of that kind is eligible only when its pinned manifest and its pinned policy both list it, and every gate check runs unchanged. Tests: a manifest that claims the kind without its policy, a policy that lists an action of another kind, an unpinned manifest, and the warehouse's `restrict_network_flow`, unchanged through both connectors. As built: `product/autonomy.py` `AUTONOMY_KINDS`; the warehouse's registry and a contract manifest derive their eligible actions from kinds (`tests/test_autonomy_kinds.py`, `tests/test_contract_matrix.py`); `restrict_network_flow` runs by policy through the adapter as through the lab's own connector (MX-02 and MX-03 in `tests/test_warehouse_through_contract.py`).
- [x] **O18 Docs.** The README, the architecture, `docs/connectors.md`, the interface doc, decision 0004, the threat model (T19–T23), the action catalog, the demo script, `docs/warehouse-integration.md`, `AGENTS.md`'s layout and safety boundaries, and `CLAUDE.md`'s commands. As built: the README's *Connect another system*; the architecture's contract-system diagram; `docs/connectors.md` and `docs/design.md`'s *Contract systems*; [decision 0004](docs/decisions/0004-connectable-systems.md); the portal's catalog and rows in the action catalog; the demo script's portal section; the adapter in `docs/warehouse-integration.md` and `mapping.md`; `AGENTS.md`'s ports and identities; `CLAUDE.md`'s portal, adapter and `bra` commands. The version is 3.0.0 (`pyproject.toml`, `product/__init__.py`), for the tag after the agent pull request merges.
- [ ] **O19 Verification and release.** The suite after every task; live checks within 60 model calls, recorded in `docs/releases/v3.md` (the portal's rows, the warehouse's rows through its adapter, two agents side by side, a restart reconciled); the agent pull request. Left for Person A: review and merge it, after which `v3.0.0` is tagged.
- **Done when:**
  - [ ] A second Docker system connects with no Python in `integrations/` for it.
  - [ ] Two agents for two systems run side by side from one install.
  - [ ] The offline suite passes with every connector through the conformance suite.
  - [ ] The portal's rows and the warehouse's rows through its adapter pass live within 60 model calls.

---

## N. Product

Revision 6's work. Owner and reviewer A (D14). One `product` branch per
repository, one commit per task, one pull request per repository. Before each
commit, the task's local checks are run and reported (D12). A task's box is
ticked in the commit that completes it.

N carries out, for the warehouse, parts of these stretch tasks: P4.1–P4.3 (the
interface, the registry, the warehouse behind it, generic code), P4.7a
(`BRA_CONFIG_DIR`), P5.1c and P5.1d (a row before dispatch, a lease), P5.4c
(startup reconciliation), P5.6a and P5.6d in part (polling without a dashboard,
safety stops), P5.7a, P5.7b and P5.7d (modes, kill switch, revocation) and P6.1a
(a fake that implements the interface). Their boxes stay open: they also
describe the orders platform's version.

**What the product adds to the demo.** Each row is checked offline (N5c) and live (N11).

| Lab console trigger | The watch flags | Expected response | Tier |
| --- | --- | --- | --- |
| Ambient traffic, after the warm-up | Nothing | No analysis | — |
| `siphon` | Rate and volume anomalies on `inventory-reconciler`'s archive uploads: an approved process on an approved flow, so no rule matches | `block_one_destination` | Approval |
| Every row of M's matrix | As in M, plus any anomaly the same activity causes | As in M | As in M |

- [x] **N0 Plan revision 6:** this section and D14–D17; `AGENTS.md`'s change control; `CLAUDE.md`, which imports `AGENTS.md` and adds the assistant's notes; `docs/releases/MVP-summary.md` removed.
- [x] **N1 Packages.** Pure renames: the generic modules into `product/`, the warehouse modules into `integrations/warehouse/`, with every import rewritten (tests included) and file roots fixed. `server.py`, `webapp/`, `tools/` and `reference/` stay. No behavior change.
- [x] **N2 Connector interface and registry.** `product/integration.py` holds P0.4's types and the connector protocol the core needs: describe, scan, evidence, catalog, checks, execution, lookup, analysis profile, MCP tools and topology. `product/registry.py` builds the configured connector from a dotted path. `integrations/warehouse/connector.py` implements it over the existing modules; `tests/fake_connector.py`, a small synthetic system, runs through the core.
- [x] **N3 Generic core.** `product/` and `webapp/` reach the system only through the connector: the grant authority (`product/grants.py`) runs the connector's checks, the watch loop (`product/watch.py`) its scan and echo hooks, and Monitor and Decision its analysis profile. The test seams move to `integrations/warehouse/deps.py`. A test fails if `product/` or `webapp/` imports a connector.
- [x] **N4 Lab contract 3.1.0.** Repo bounded-response-docker, folder `warehouse/`. A MINOR release. Evidence: lab PR [#10](https://github.com/andrewhe6/bounded-response-docker/pull/10) (commits N4a `657449c`, N4b `c95baff`, N4c `0a0aec7`; merge `a3ec880`, 2026-11-18) and the release [`warehouse-v3.1.0`](https://github.com/andrewhe6/bounded-response-docker/releases/tag/warehouse-v3.1.0).
  - [x] **N4a Contract 3.1.0**, written before the code: `GET /metrics` and the `siphon` activity.
  - [x] **N4b Metrics and `siphon`:** labeled counters for ambient and step work, with modeled bytes, joined by the coordinator like `/components`; `demo.py attack siphon`, which the console lists by itself.
  - [x] **N4c `verify.py`, examples and docs:** groups for `/metrics` and `siphon`, recaptured examples, the validation record, the changelog and the guides.
  - **Done when:**
    - [x] `verify.py` passes in Docker, with `--local` and with `--in-process`: 21 groups each, 2026-11-18 (Docker Desktop 29.7.2, console on 8768). The 41 contract examples validate with `jsonschema` 4.26.0.
    - [x] `warehouse-v3.1.0` is tagged and released on the lab pull request's merge commit (`a3ec880`).
- [x] **N5 Detection.** Repo agent.
  - [x] **N5a Lab 3.1.0 in the agent:** the vendored lab and contract at `warehouse-v3.1.0`, and `/metrics` read strictly (exact keys, run ID, bounded series) into each scan.
  - [x] **N5b Rules as reviewed data:** reference `0.7.0-reviewed` holds a `detection_rules` rule pack for R1–R6 and I1; `product/detection/rules.py` evaluates it with the connector's named baseline predicates. The flags and summaries don't change, for W01–W09 and every matrix row.
  - [x] **N5c Anomalies:** `product/detection/anomaly.py` learns each series' rate during a warm-up (kept in the store), then flags A1 a first-seen series, A2 a spike, A3 a drop (shown, never analyzed) and A4 a reviewed limit (`metric_limits` in the baseline). Denied outcomes never alert. An optional `[detection]` table sets the warm-up and thresholds; `/api/detection` shows the detector, and the operator may have it learn again (audited). An anomaly flag opens an incident and starts an analysis; the capture freezes the assessment into the evidence digest, Monitor and Decision may cite its `ANOM-` IDs, and a flow an anomaly flags counts as suspicious once a transfer on it is cited. The policy says so, and its digest is re-pinned. The `siphon` row runs offline (MX-10 in the answer key).
- [x] **N6 Autonomy modes and revocation:** `observe_only`, `approval_only` and `bounded_autonomy` (the default). Observe-only refuses every grant, human or policy. `/api/autonomy` takes all three; a switch to more needs its record first. When the pinned policy or the reference changes under pending authority, or the operator switches to observe-only, held grants are cleared, approval requests expire, and the dashboard, the log and the audit say why.
- [x] **N7 Durable operations:** store tables `operations` and `lease`. Each control, undo and repair is written before dispatch and updated as it ends. At startup an unfinished row is reconciled through the connector's read-only `lookup` (applied, reversed, not applied or unknown) and never resent; until it is, nothing new is dispatched. A lease lets one instance write, renewed in the transaction that records each dispatch; another instance, or one without a store, is observe-only and says so.
- [x] **N8 Headless and packaging:** the scan runs whenever the server runs, and an analysis starts with no dashboard open only when `analyze_headless` is on. `BRA_CONFIG_DIR`. `pyproject.toml` (version 2.0.0) and `bra serve|check|version`. The launcher, the setup checker (which fails a configuration folder inside a repository) and the templates follow; `[detection]` and `analyze_headless` are in the template.
- [x] **N9 Dashboard:** the map draws the connector's topology (`topology` and `map_view`, the warehouse's in `integrations/warehouse/topology.py`); the header has the three-way mode and whether this instance may write; a System tab shows the connector, the watch and whether analyses run headless, detection (the warm-up, anomalies, limits and an audited relearn), and the operations journal with reconciliation and the lease; the evidence tab lists the run's anomalies and who cites them.
- [x] **N10 Docs:** the README, the architecture, the design notes (the removed reporting demo's sections go), the interface doc as built, `docs/connectors.md`, decision 0003, the threat model (T15–T18), the warehouse integration, the action catalog's expected results, the demo script and 0002.
- [x] **N11 Verification and release:** the suite after every task; live checks within 40 model calls, recorded in `docs/releases/v2.md`; the agent pull request. Left for Person A: review and merge it, after which `v2.0.0` is tagged. Evidence: [docs/releases/v2.md](docs/releases/v2.md) (2026-11-18: every matrix row and `siphon` live, a restart mid-execution reconciled without a resend, 28 model calls) and this branch's pull request.
- **Done when:**
  - [x] The offline suite passes with nothing deselected, including the fake connector and the boundary test.
  - [x] Every row of M's matrix and N's `siphon` row pass live, within 40 model calls.
  - [x] A restart in the middle of an execution is reconciled live, without resending.

---

## M. MVP

Revision 5's work. Owner and reviewer A (D8). One `mvp` branch per repository,
one commit per task, one pull request per repository. Before each commit, the
task's local checks are run and reported (D12). A task's box is ticked in the
commit that completes it.

**The demo it builds.** Each row is checked offline (M3h) and live (M6).

| Lab console trigger | The watch flags | Expected response | Tier | Business impact shown |
| --- | --- | --- | --- | --- |
| Nothing (ambient traffic) | Nothing | No analysis | — | — |
| `exfil`, `burst` | Unknown process; upload to the archive | `restrict_network_flow` | Autonomous by default; approval when switched off or a gate check fails | None |
| `covered-burst` | The same, plus an approved change | `continue_monitoring`, with no Decision call | Observe | None |
| `stager` | Unknown process and account; bulk inventory read; upload to the archive | `block_one_destination` | Approval | Archive reconciliation and reporting interrupted |
| `drop` | Helper upload to `drop.example.test` | `disable_account` | Approval | Label sync on `workstation-08` interrupted |
| `compromise` | Several unknown processes; uploads to the archive and the drop site | `activate_backup` (step 1 of 2), a re-analysis, then `isolate_workstation` | Approval, twice | Lane A moves to the backup; reconciliation interrupted |
| `tamper` | A control changed outside the agent | The outside block is lifted after 30 quiet seconds | Approval | Reporting and reconciliation denied while blocked |
| Fault armed, then `exfil` | As `exfil` | Autonomous restriction, `rolled_back`, then `restart_order_service` proposed | The repair needs approval | Orders down until repaired |

- [ ] **M0 Pre-work and release hygiene.**
  - [ ] **M0a Session settings and memory.**
    - [x] The decisions are in the assistant's memory, and its superseded notes are marked.
    - [ ] An always-allow rule for the context-mode tools. The session's permission classifier refused the edit to the user settings, so Person A adds it with `/permissions`.
  - [x] **M0b Lab releases.** `warehouse-v2.1.0` on `7adb097` and `warehouse-v2.2.0` on lab merge `2704baf`, each with a GitHub Release, after fresh clones passed `verify.py` in Docker, with `--local` and with `--in-process`. Lab PR #7 had already merged.
  - [x] **M0c Agent pins and RC ticks.** Both `SOURCE.json` files name the published tag; C3e, C3, P2.1d's RC line, RC's fresh-clone line and RC are ticked; [RC.md](docs/releases/RC.md#releases) records the releases.
  - [x] **M0d Revision 5.** D8–D13, this section, and `AGENTS.md`'s change control, lab-console boundary and autonomy rule.
  - [x] **M0e Remove CI (D12).** In both repositories: the workflows and runner docs deleted, a test that `.github/workflows/` holds no workflow, and the CI text rewritten. Actions disabled and the `person-a-laptop` runner registration removed. The lab's port rule, which only its orders workflow checked, is now its root `tests/test_host_ports.py`.
- [x] **M1 Agent foundation.** Repo agent. Behavior is unchanged except for the removal.
  - [x] **M1a Remove the reporting demo:** its modules, scenarios, MCP tools, routes and tests. The warehouse MCP tools still cover every row of the course's tools table. Monitor and Decision now read warehouse captures only; the shared test doubles moved to `tests/fakes.py`, and two server-side test seams (`app.state.monitor_only`, `app.state.decision_only`) replace the removed Monitor and Decision start routes.
  - [x] **M1b Split `server.py`** into `webapp/`: state, MCP tools, analysis, review, execution, restore, watch wiring and routes. `server.py` keeps `main()` and re-exports `create_app` and `mcp`. Each module holds one class over the shared `State`; tests replace outside dependencies through `webapp/deps.py`.
  - [x] **M1c SQLite store** (`agent_store.py`): WAL, migrations by `PRAGMA user_version`, bounded pruning. Without a writable store the agent runs without persistence and with autonomy off, and says so. `runtime/agent.sqlite3`; grants are never stored; tests get an in-memory store (`tests/conftest.py`). Tests: `tests/test_agent_store.py`.
  - [x] **M1d Incidents** (`incidents.py`): opened by flagged activity or a restore need, with a timeline and references, and closed by monitoring, a containment echo, a restore, a rejected undo, a stand-down or a run change. Each keeps the time each pipeline stage was first reached. Tests: `tests/test_incidents.py`.
  - [x] **M1e Watch persistence.** The scan cursor, offered undos, the agent's own controls, the execution stack and the hourly ledger survive a restart, so a restarted server re-analyzes nothing. The cursor also keeps the flags not yet analyzed, and marks when the agent's own control or probe ran, so a restart never flags the agent's own probe events. Tests: `tests/test_restart.py`.
  - [x] **M1f Configurable watch limits:** an optional `[watch]` table in `integrations.toml` with `scan_seconds` (2–30), `hourly_model_calls` (0–30) and `undo_quiet_seconds` (10–600). Strict keys; the template, the setup checker and decision 0002 describe it.
  - [x] **M1g Dashboard APIs:** `GET /api/overview`, `/api/incidents`, `/api/incidents/{id}` and `/api/evidence`. Proposal currency is cached per watch tick and always rechecked at approval. The overview's log is incremental (`log_after`); the old per-stage routes stay. Tests: `tests/test_overview.py`.
  - **Done when:**
    - [x] The offline suite passes with nothing deselected (815 tests on 2026-11-15).
    - [x] An offline test restarts the server in the middle of a run, and nothing is analyzed again (`tests/test_restart.py`).
- [x] **M2 Lab contract 3.0.0.** Repo bounded-response-docker, folder `warehouse/`. A MAJOR release: `/ready`'s `peers` gains services.
  - [x] **M2a Contract 3.0.0**, written before the code: the new peers, `GET /components`, the new event variants and step activities, `/operator/traffic` and the new caps.
  - [x] **M2b Structure:** `traffic.py`, `components.py`, `console.py` and `console.html`. Compose adds `inventory`, `reporting` and `workstation-08` with the same hardening, and publishes the console on `127.0.0.1:8767`. `LAB_CONSOLE_PORT` names another console port where 8767 is taken; the coordinator holds the account state.
  - [x] **M2c Auto-run and ambient traffic**, metered on `/components` only: never on `/events`, the `/health` counters or `/controls`. A run at boot; one tick every 3 seconds under the mutations lock (`TRAFFIC`, `TRAFFIC_INTERVAL`); `POST /operator/traffic`.
  - [x] **M2d Attack activities** `stager`, `drop` and `compromise`; every `process_start` names its account.
  - [x] **M2e Lab console** with Host and Origin checks, a per-boot token, a CSP nonce and no external resources. `demo.py console` prints the link, with the token in its fragment; the console journals the events each of its actions produced.
  - [x] **M2f `verify.py`** groups for the boot run, traffic, `/components`, each new activity, the controls' effect on ambient work, and the console's checks. The groups landed with M2c–M2e; M2f recaptured every contract example from the 3.0.0 lab and validated it with `jsonschema` (36 files, 274 events in 33 variants).
  - [x] **M2g Docs:** the READMEs, the lab guide and the 3.0.0 changelog entry.
  - **Done when:**
    - [x] `verify.py` passes in Docker, with `--local` and with `--in-process` (18 groups each, lab `mvp` at `dcedd75`, 2026-11-15).
    - [x] `warehouse-v3.0.0` is tagged and released on the lab pull request's merge commit (lab PR #8, merge `e764a3f`, 2026-11-16; its tree equals the verified `mvp` tip `686ebb6`).
- [x] **M3 Agent on lab 3.0.0.** Repo agent.
  - [x] **M3a Vendor the lab at contract 3**, with `/components` read and validated strictly. The fixture is the lab's `service.py`, `components.py` and `traffic.py` at its `mvp` commit `dcedd75` (`SOURCE.json` names `warehouse-v3.0.0`, not yet published). `tests/lab_fixture.py` runs all seven services in process and advances business traffic only on `tick()`. The agent needs contract 3: the private `integrations.toml` must say `contract = "3"`. An unknown component fails closed. Tests: `tests/test_components.py`.
  - [x] **M3b Baseline-driven detection** with rule IDs: R1 unknown process, R2 non-baseline upload, R3 bulk or unknown inventory read, R4 control denial, R5 control changed outside the agent, R6 service unavailable, I1 approved change. `warehouse_watch.classify` reads the reviewed baseline (`BaselineView`); without one nothing counts as approved. The IDs reach the log, incidents (`refs.rules`) and `/api/evidence`. An approved reconcile upload is routine now; a denied one is R4.
  - [x] **M3c Impact model** over the observed suspicious flows and four business dependencies: order intake (both lanes), archive reconciliation, reporting and label sync. `warehouse_impact` names flows (host, process, account, destination) from completed gateway requests the baseline doesn't approve, takes an account from the process start or the baseline, knows which controls leave a flow open, and adds each flow's outcome to `simulate_response`. An offline test checks the prediction for every attack under every control against the vendored lab.
  - [x] **M3d Comparison and Decision** from flows. Each candidate lists the suspicious flows it would stop and the ones it leaves open; a containment's precondition `suspicious_transfer_observed` needs a flow still open that it would close, and it must cite one of that flow's transfers. `activate_backup` says `enables: isolate_workstation` when only the isolation stops every flow and rule C12 is all that refuses it; Decision's optional `plan_next` may name it only then. The comparison and the citations cover every event in the window, so a run over 100 events is no longer refused; the model's listing stays the newest 100. The watch's containment echo follows flows: a denial counts only on a flow the baseline doesn't approve and within the control's scope, with the same process's start and stock export. The policy's suspicious-flow constraint now says so; its digest `20da1cdb…` is re-pinned. Tests: `tests/test_warehouse_decision_flows.py`.
  - [x] **M3e Two-step plan:** after a verified backup with `plan_next`, the server audits `plan_continued` (and records it on the incident), and the watch runs one automatic analysis from fresh evidence, so Decision can propose the isolation. It waits for the hourly budget like any flag, and Analyze now covers it. An operator-chosen alternative takes `plan_next` from the checked comparison, never from the proposal it replaces. An unrecorded audit stops the plan. Tests: `tests/test_two_step_plan.py`.
  - [x] **M3f Policy and reference `0.6.0-reviewed`**, with `POL-WH-RESPONSE.autonomy`. Done before M3b, whose rules read this baseline. Eleven assets (a kind may repeat; one user; a new `database` kind), the baseline's approved `processes`, `approved_flows` and `inventory_reads`, three behavior guides, four mission dependencies (reporting and label sync added), sixteen constraints, and `autonomy`: `restrict_network_flow` only, 1 in flight, 3 per 900 seconds, a 60-second cooldown, review due 2027-02-15. The policy digest (`4c350728…` then, `20da1cdb…` since M3d) is pinned in `warehouse_grant.py`; the impact model knows the two new functions.
  - [x] **M3g Bounded autonomy** (`autonomy.py`, `webapp/autonomy_wiring.py`). Right after Decision, inside an analysis, thirteen deterministic checks run: the switch, the pinned policy, its review date, the action in both `AUTONOMY_ELIGIBLE` and the policy, eligible now, stops every suspicious flow, nothing less disruptive, Monitor `needs_review`, current and complete evidence, a healthy mission, nothing executing, the budget (3 per 900 s) and the 60-second cooldown. When all pass, the grant authority issues a `policy` grant with a human grant's bindings, the ledger reserves the budget, `autonomy_authorized` is audited with the checks, and the Executor starts; `consume` reads the switch again just before dispatch. A failed check leaves the normal approval card, with the reason in `decision.autonomy`. `GET`/`POST /api/autonomy` show and set the audited switch; a fresh store starts on, and without a store autonomy is off. Model-visible texts now mention the one eligible action. Tests: `tests/test_autonomy.py`.
  - [x] **M3h Tests:** `tests/test_matrix.py` runs every matrix row offline through the dashboard server, on a fresh vendored-lab run with ambient traffic ticking, during the Executor's writes and reads too: ambient only, `exfil` and `burst` by policy (and their echo), the approval fallbacks (switch off, a failed check, the cooldown), `covered-burst` without a Decision call, `stager`, `drop`, the two-step `compromise`, `tamper` and a fault. The fake Decision model picks what the instructions ask for from the checked comparison, and the expected answers are the answer key's new `variants` rows. Each gate condition fails alone in `tests/test_autonomy.py`, with a replayed and a foreign policy grant; the recorded runs W01–W09 replay through the rules and the comparison. The Executor's containment precondition now follows the flows too, and the answer key lists all six actions, with the restriction preferred for W06 and W08.
  - **Done when:**
    - [x] Every matrix row passes offline against the vendored lab (`tests/test_matrix.py`).
- [x] **M4 Operator console dashboard:** a header, the incident pipeline, a warehouse map, the decision card, outcome and restore cards, tabs and Explain mode, as static ES modules with no build step and a strict CSP. `webapp/static/` replaces `dashboard.html`; CSP `script-src 'self'; style-src 'self'`, the token in a `<meta>` tag, one `/api/overview` poll a second, tabs (activity, incidents, evidence, audit, model use) that load on open, an in-page `<dialog>` for every approval and the autonomy switch. Node checks every module and runs the pure-function tests (`tests/js/`) when installed. Checked live on 2026-11-16 against the 3.0.0 lab with a headless browser: a stager attack lit its path on the map, flagged R1, R3 and R2, and opened an incident.
- [x] **M5 Launcher, setup checker and docs:** `tools/demo.py setup|up|down|status`; setup checks for contract 3, port 8767, `[watch]` and the store; a simple README; `docs/architecture.md` and `docs/demo-script.md`. The console port follows `LAB_CONSOLE_PORT`; the store is checked read-only. `up` opens the console's link without printing its token. The threat model adds T12 (console abuse), T13 (autonomy manipulation) and T14 (persistence tampering). Tests: `tests/test_demo_launcher.py`, `tests/test_check_setup.py`. Checked for real on Windows on 2026-11-16: `setup` (kept the existing private files), the full checker, `up` (lab and dashboard in 13 s), `status`, the console link, and `down`.
- [x] **M6 Verification and release:** the suite after every task; `verify.py` in three modes; live checks of every matrix row within 60 model calls, recorded in `docs/releases/MVP.md`; `warehouse-v3.0.0`. On 2026-11-16 every matrix row passed live, with 24 model calls in all, as did the autonomy fallback, a mid-run restart and the launcher from fresh clones of both branches ([MVP.md](docs/releases/MVP.md)); the restart check found a launcher flaw, fixed in `165714f`. `warehouse-v3.0.0` is released; the agent's `SOURCE.json` files record it. Left for Person A: review and merge the agent pull request, after which `v1.0.0` is tagged.
- [x] **M7 A simpler flow (2026-11-16, Person A's request):** retired the hourly model-call cap while retaining per-analysis limits and usage history. The launcher chooses free dashboard and lab console ports. The dashboard puts the current status and review shortcuts first, keeps the flagged path on the map during analysis, uses plain-language log lines, and offers expandable technical details and all five tabs. The lab console puts attacks first and folds away advanced controls ([lab PR #9](https://github.com/andrewhe6/bounded-response-docker/pull/9)). Both consoles return an empty favicon response.

---

## P0. Decisions, contracts and baseline

- [x] **P0.1 Record a fresh baseline**. Owner B, reviewer A, repo agent. Evidence: [PR #5](https://github.com/andrewhe6/bounded-response-agent/pull/5), [baseline](docs/baseline/2026-11-baseline.md).
  - [x] Record the branch tips (`main` and the working branch), local branches and stashes. Delete nothing.
  - [x] Run the offline suite on both laptops with no deselection. Record pass/fail, Python, OS, Docker Desktop and Compose versions.
  - [x] Record which privacy-test pattern matched, and in which file, on any laptop where it fails. Change nothing yet.
  - [x] Run the lab's `verify.py` inside Docker on both laptops.
  - [x] **Done when:** `docs/baseline/2026-11-baseline.md` records results for both machines.

- [x] **P0.2 Repository, naming and ownership decisions**. Owner both (B records), repo agent. Evidence: [PR #5](https://github.com/andrewhe6/bounded-response-agent/pull/5), [0001](docs/decisions/0001-repositories.md).
  - [x] Assign people to A and B.
  - [x] Confirm the repo names, GitHub owner, visibility and license for bounded-response-docker and orders-platform. (Amended 2026-11-10: two repositories.)
  - [x] Confirm contract pinning (§3.2 rules 2–4) and the tag scheme.
  - [x] Decide private-repo CI: vendored contracts and fixtures are mandatory, and live cross-repo checks run locally.
  - [x] Settle branch protection and `CODEOWNERS`. Decided: neither is installed; an honor-system review rule applies instead.
  - [x] **Done when:** `docs/decisions/0001-repositories.md` is merged.

- [x] **P0.3 Action catalog, tiers and expected results**. Owner both (B records, A reviews), repo agent. Evidence: [PR #5](https://github.com/andrewhe6/bounded-response-agent/pull/5), [action catalog](docs/action-catalog.md).
  - [x] For every action of both integrations, record its tier, exact target type, business impact, reversibility, duplicate-effect risk, limits, verification and reversal.
  - [x] Warehouse actions: `continue_monitoring` observe; `block_one_destination` → `archive.example.test` approval required; `unblock_one_destination` approval required, only as a block's reversal; `isolate_workstation` forbidden.
  - [x] Orders actions: evidence reads observe; `retry_one_failed_job` autonomous; `pause_outbound_integration` and `resume_outbound_integration` approval required; everything else forbidden.
  - [x] Define "materially new evidence": a new failure episode or job, a changed integration state, a new deployment ID, or a new policy version.
  - [x] Agree on the expected result for AUT-1–3, APR-1–2, DEN-1–2 and WH-1–3.
  - [x] **Done when:** both people independently give the same expected result for every row.

- [x] **P0.4 Generic integration interface**. Owner B, reviewer A, repo agent. Evidence: [PR #5](https://github.com/andrewhe6/bounded-response-agent/pull/5), [interface](docs/contracts/integration-interface.md).
  - [x] Specify `describe`, `capture`, `is_current`, `preconditions`, `execute`, `lookup`, `verify` and `reversal`.
  - [x] Make capture consistent: cursor, state, cursor again; up to three retries, then fail closed with `inconsistent_capture`. Partial captures always fail closed.
  - [x] Map warehouse v1 onto the interface; `lookup` reconciles from the control event plus a rules read-back.
  - [x] **Done when:** A approves `docs/contracts/integration-interface.md`.

- [x] **P0.5 Application API contracts (v1)**. Owner A, reviewer B, repo agent. Evidence: [PR #5](https://github.com/andrewhe6/bounded-response-agent/pull/5), [warehouse v1](docs/contracts/warehouse-v1/README.md), [orders v1](docs/contracts/orders-v1/README.md).
  - [x] Warehouse API v1 exactly as the lab behaves: `/ready`, `/events`, `/health`, `/rules`, `/control` and the error categories, with JSON Schemas and examples from W01 and W06.
  - [x] Orders management API v1 draft: routes and fields, cursor and retention semantics, identities (read, control, operator), limits and error codes, operation lookup.
  - [x] **Done when:** both drafts are reviewed, and warehouse v1 matches the lab with no behavior change.

- [x] **P0.6 Policy schema, model budget and threat model**. Owner both (B drafts), repo agent. Evidence: [PR #5](https://github.com/andrewhe6/bounded-response-agent/pull/5), [0002](docs/decisions/0002-autonomy-policy.md), [threat model](docs/threat-model.md).
  - [x] Policy format: tiers per action, limits, precondition and verification IDs, review date and version; digest pinned in code; changes need both people.
  - [x] Model budget: monthly cap, per-run call and token caps, hourly cap for the monitoring loop; API key stays in `~/.bounded-response-conf`.
  - [x] One-page threat model (untrusted evidence, untrusted model output, hostile app responses, grant replay, duplicate dispatch, crashes, operator error), each threat mapped to a P6 test.
  - [x] **Done when:** `docs/decisions/0002-autonomy-policy.md` and `docs/threat-model.md` are merged.

- [x] **P0.7 Architecture review gate**. Owner both. Depends on P0.2–P0.6.
  - [x] Hold a 30–60 minute review of §3–§5 and the P0 outputs.
  - [x] **Done when:** both people sign off. No P4 or P5 interface code merges before this.

## P1. Repository split

- [x] **P1.1 Make the working branch the baseline on `main` (D4)**. Owner B, reviewer A, repo agent. Depends on P0.1, P0.2. Carried out by A on 2026-11-10; B reviews. Evidence: [PR #6](https://github.com/andrewhe6/bounded-response-agent/pull/6).
  - [x] Create and push the annotated tag `legacy-main` at `f15ef336693febf8b5109d211603ad6ea492f9c5`.
  - [x] On a new branch cut from the working branch, restore or rewrite:
    - [x] `LICENSE`, copied unchanged from `main`.
    - [x] `.github/workflows/ci.yml`, rewritten for the flat layout: Python 3.14 on the self-hosted Windows runner only (no billing), no secrets, actions pinned by SHA.
    - [x] `config/overrides.example.toml`, restored from `main`; its eight keys match `monitor.load_settings`.
    - [x] `AGENTS.md`, rewritten for the current layout with the safety boundaries that still apply.
    - [x] `.env.example` left out.
  - [x] Make the privacy test deterministic (F5): P0.1 found no real personal data, so local names now match only in path or account contexts. The README's deselection instructions are deleted.
  - [x] Run `git merge -s ours main` on that branch.
  - [x] Open a PR into `main` listing every retired path and the legacy tag.
  - [x] Merge that PR with a merge commit, not a squash.
  - [x] Delete or force-push no branch or stash.
  - **Done when:**
    - [x] The `main` tree equals the working branch plus the restored files.
    - [x] CI is green on `main`.
    - [x] The tag is pushed.

- [ ] **P1.2 Extract the warehouse lab into bounded-response-docker `warehouse/`**. Owner A, reviewer B, repo bounded-response-docker. Depends on P1.1, P0.5. Evidence: lab PRs [#1](https://github.com/andrewhe6/bounded-response-docker/pull/1), [#2](https://github.com/andrewhe6/bounded-response-docker/pull/2), [#3](https://github.com/andrewhe6/bounded-response-docker/pull/3) and [#4](https://github.com/andrewhe6/bounded-response-docker/pull/4); releases [`warehouse-v1.0.0`](https://github.com/andrewhe6/bounded-response-docker/releases/tag/warehouse-v1.0.0) and [`warehouse-v1.0.1`](https://github.com/andrewhe6/bounded-response-docker/releases/tag/warehouse-v1.0.1); agent PRs [#7](https://github.com/andrewhe6/bounded-response-agent/pull/7) and [#8](https://github.com/andrewhe6/bounded-response-agent/pull/8). A merged each of these pull requests without a review or a CI run: B hadn't yet accepted the lab-repo invitation, and every Actions run ends in `startup_failure`.
  - [x] **P1.2a Import the lab's history into `warehouse/`.** Merged in lab #1 (import) and #2 (move).
    - [x] Freeze lab changes in the agent repo for the duration of the extraction. `environments/docker_demo/` is unchanged since `cb27139`; the freeze is recorded in [warehouse integration](docs/warehouse-integration.md).
    - [x] In a fresh clone at `main`, run `git subtree split --prefix=environments/docker_demo -b bounded-response-docker-export`, and join the result to the repo's initial README commit with a merge, not a force-push. Record which lab commit corresponds to agent commit `cb27139`.
      - Recorded 2026-11-10: lab commit `6ac60dbb3f6874ac07ce03c7d19bbae5f470d985` is agent commit `cb27139` (split from agent `main` `2e5776f`); merge commit `1d652f3`.
    - [x] Move the lab into `warehouse/`: 30 pure renames in lab commit `38df9e1`, so `git log --follow` keeps their history.
  - [x] **P1.2b Repository scaffolding.** Depends on P1.2a. Merged in lab #1 and #2.
    - [x] At the root: `LICENSE` (the agent's notice), `.gitignore`, `.gitattributes` (LF everywhere) and a `README.md` that indexes both apps.
    - [x] In `warehouse/`: `CHANGELOG.md` and `contract/` (warehouse v1 from P0.5). The contract's hashes are LF-based, with git blob IDs, and its schema IDs are `urn:bounded-response-docker:warehouse:v1:*`.
  - [x] **P1.2c Warehouse documentation.** Depends on P1.2b. Merged in lab #1 and #2.
    - [x] Rewrite `warehouse/README.md` as a quick start that runs from the `warehouse/` folder, with no personal paths. Detailed notes move to `warehouse/docs/lab-guide.md`.
  - [x] **P1.2d Agent-facing notes.** Repo agent. Depends on P1.2a. Merged in agent #7, with its `warehouse/` paths in #8.
    - [x] Move the agent-facing notes (such as the Executor verification guidance) into the agent repo's [warehouse integration doc](docs/warehouse-integration.md).
  - [ ] **P1.2e CI on the self-hosted runner.** Depends on P1.2a. The workflows merged in lab #1 and #2.
    - [x] Billing guard (`tests/test_ci_workflows.py`) and `repo.yml`, which runs it on every push.
    - [x] `warehouse.yml` Docker job, run when `warehouse/` changes: `compose config --quiet`, `build`, `up -d --wait`, `exec orders python demo.py ready` then `reset`, `exec orders python verify.py`, `down --volumes`. It uses its own Compose project and refuses to start if ports 8765/8766 are busy. All three jobs' steps passed locally from the new layout on 2026-11-10.
    - [x] `warehouse.yml` no-Docker job: `verify.py --in-process`.
    - [ ] ~~Register the repo's self-hosted runner, following its `CI_SETUP.md` (A does this).~~ *Cut by D12 (no CI, 2026-11-15).*
    - [ ] ~~CI is green on a pull request.~~ *Cut by D12 (no CI, 2026-11-15).* It had been blocked: in both repos every Actions run ends in `startup_failure` before any workflow file is read (run path `BuildFailed`), which points to an account-level setting; the run's page names the cause.
  - [x] **P1.2f Release `warehouse-v1.0.0`.** Depends on P1.2a–P1.2e. Annotated tag on lab merge commit `0256c2b` plus a GitHub Release, 2026-11-10, with lab code byte-identical to `cb27139`. Released before P1.2e's CI could run.
  - [x] **P1.2g `warehouse-v1.0.1`: the `verify.py --local` fix.** Depends on P1.2f. Landed `fix_verify_local_mode.patch` in its own PR, lab #3 (merge `af45c40`), and released `warehouse-v1.0.1`. Only `verify.py` changed; `--local` now passes.
  - [x] **P1.2h Optional lab proposals.** Depends on P1.2a. Pushed as branches; they open no pull request until adopted.
    - [x] Bring over `tests/warehouse_evaluation/lab_patch/*` as optional proposals, one branch or issue each: branch `proposal/lab-gaps-g1-g2-g4`, on top of `warehouse-v1.0.1` (G1, G2, G4; validated; breaking for v1 consumers). The local-mode fix is P1.2g.
    - Recorded in revision 4: that branch was then merged into the lab's `main` as lab #4 (merge `527bbdc`), before adoption was decided. Since then the lab's `main` returns keys that its own v1 contract forbids and that the agent rejects; `warehouse-v1.0.1` is the last tag the agent works with. D7 adopts the change: C1 gives it a contract and a release, and C2 moves the agent to it.
  - **Done when:**
    - [x] A fresh clone builds, starts and passes `verify.py` on both laptops.
      - [x] A's laptop, 2026-11-10: fresh clones from GitHub at `warehouse-v1.0.0` (Docker) and `warehouse-v1.0.1` (Docker, `--local` and `--in-process`) pass.
      - [x] B's laptop. On the user's instruction, acting as both people: this laptop's run stands in for B's: on 2026-11-13 fresh clones at `warehouse-v2.0.0` (all three modes) and at lab `7adb097` (Docker) passed.
    - [ ] ~~CI is green.~~ *Cut by D12 (no CI, 2026-11-15).*
    - [x] `warehouse-v1.0.0` is published.

- [x] **P1.3 Decouple the agent repo from the lab**. **RC**, except P1.3d. Owner B, reviewer A (required for `warehouse_control.py`), repo agent. Depends on P1.2.
  - [x] **P1.3a Private integration settings.** Depends on P1.2a. Add a private `~/.bounded-response-conf/integrations.toml` with its own strict loader; `overrides.toml` and `monitor.load_settings` stay unchanged. Fields under `[warehouse]`: `read_url` (loopback only, default `http://127.0.0.1:8765`), `lab_dir` (the `warehouse/` folder of a bounded-response-docker clone), `contract = "1"` (C2a makes it `"2"`). Behavior doesn't change yet.
  - [x] **P1.3b Configured read URL.** Depends on P1.3a. Replace the hard-coded `127.0.0.1:8765` (`warehouse_adapter.py:30`, `warehouse_control.py:105`) with `read_url`.
  - [x] **P1.3c Compose transport from `lab_dir`.** Depends on P1.3a. Replace `COMPOSE_DIR` (`warehouse_control.py:17`): the R1 `docker compose exec` transport runs from `lab_dir` and refuses to run if `lab_dir` is unset or its `compose.yaml` doesn't declare `name: warehouse-demo`. Until C2a vendors the fixture, `tests/test_warehouse_executor.py:37` finds the frozen `environments/docker_demo/service.py` by its repository path, not through `COMPOSE_DIR`.
  - [x] **P1.3d Warehouse status in the dashboard** *(stretch)*. Depends on P1.3a. When warehouse settings are missing or the envelope is incompatible, the dashboard disables warehouse mode and shows a clear status.
    - Done 2026-11-13: when the watch reports invalid settings or an incompatible lab, a red banner names the fix and turns off Analyze, Choose, approvals and rollback requests. An unreachable lab, or one with no run, gets an amber banner and the same lock. The reporting demo stays available.
  - [x] **P1.3e Vendored lab fixture.** Moved to C2a in revision 4 (owner A). The fixture is vendored at `warehouse-v2.0.0`, in the pull request that moves the control transport to contract v2, because the two must agree. Tick this when C2a merges.
  - [x] **P1.3f Capture tools and provenance.** Depends on P1.2a.
    - [x] `capture_warehouse.py` and `verify_response_contract.py` take a required `--lab-dir` and read lab provenance from the lab repo's git.
    - [x] New manifests record `lab_repo` and `lab_commit`. W01–W09 get a provenance note mapping `cb27139` to lab commit `6ac60db`.
  - [x] **P1.3g Remove the lab copy.** Depends on P1.3b, P1.3c, P1.3f and C2a.
    - [x] Delete `environments/docker_demo/` and `tests/warehouse_evaluation/lab_patch/` once bounded-response-docker has them.
    - [x] Update the links in `README.md`, `WAREHOUSE_CHANGES.md` and `AGENTS.md`'s layout table.
  - **Done when:**
    - [x] The suite passes with no `environments/` directory present.
    - [x] `git grep docker_demo` finds only historical notes.
    - [x] The live walkthrough works against a lab started from bounded-response-docker `warehouse/`. The P2.7b runs, 2026-11-13 ([docs/releases/RC.md](docs/releases/RC.md)).

- [ ] **P1.4 Start the orders platform in bounded-response-docker `orders/`** *(stretch)*. Owner A, reviewer B, repo bounded-response-docker, folder `orders/`. Depends on P0.2, P0.5 and P1.2b (the shared root files). Evidence: lab PR [#5](https://github.com/andrewhe6/bounded-response-docker/pull/5) (merge `463005e`, 2026-11-11), all five sub-tasks in one pull request, one commit each. B reviewed and accepted the work before the pull request opened; GitHub records no review.
  - [x] **P1.4a Folder skeleton.** `orders/README.md`, `orders/CHANGELOG.md`, and `orders/contract/` holding the P0.5 draft as `v0.x` (the draft itself says `1.0.0-draft`; settle one label). The license and git settings are the repo's shared root files. Settled: `0.1.0`.
  - [x] **P1.4b App image and stack.** Depends on P1.4a. One app image (`orders/Dockerfile`) with a `ROLE` variable per service; Python 3.14, Starlette and uvicorn, psycopg 3.
  - [x] **P1.4c Compose stack.** Depends on P1.4b. `orders/compose.yaml`, with its own project name: the official PostgreSQL image pinned by digest, and a stub API health endpoint. Host ports don't overlap the warehouse's (8765, 8766) or the agent's (8000).
    - Recorded: the stack publishes no host ports yet, and `orders.yml` enforces the port rule. The database password is a Compose secret, brought forward from P3.5b, so P1.4c also depended on P1.4d. P1.4d's script also writes the three management tokens that P3.5b wires in.
  - [x] **P1.4d Secrets script.** Depends on P1.4a. `orders/scripts/new-secrets.ps1`, writing secrets into `$ORDERS_SECRETS_DIR` outside the repo.
  - [x] **P1.4e CI.** Depends on P1.4c and P1.2e. `orders.yml`, run when `orders/` changes, on the repo's self-hosted runner only: lint, unit tests, `compose config`, and `up --wait` followed by a health check. Both jobs passed when run locally step by step; no Actions run yet.
  - **Done when:**
    - [x] `docker compose up --wait` is healthy on both laptops.
      - [x] A's laptop, 2026-11-11: healthy in about 30 s, and `/healthz` returns `{"status":"ok","database":"ok"}` (lab #5).
      - [x] B's laptop. On the user's instruction, acting as both people: this laptop's run stands in for B's: on 2026-11-13, from a fresh clone at lab `7adb097`, healthy in 12 s with the same `/healthz` reply.
    - [ ] ~~CI is green.~~ *Cut by D12 (no CI, 2026-11-15).* It had been blocked: every Actions run ended in `startup_failure`.

- [ ] **P1 gate**
  - [x] Both repos exist, and bounded-response-docker holds `warehouse/`.
  - [x] *Stretch:* bounded-response-docker also holds `orders/` (P1.4).
  - [x] The agent repo contains no application code. P1.3g removed the lab copy; the offline tests load the vendored fixture only.
  - [x] The agent passes its tests and the live warehouse walkthrough against the separately checked-out lab.

## C. Course deliverable (RC)

These tasks close the gaps listed under
[Course description coverage](#course-description-coverage). They keep every
safety boundary in [AGENTS.md](AGENTS.md): a model never holds a control tool or
a grant, every control needs a one-use grant bound to the exact proposal, and an
uncertain write is reconciled, never resent. The lab stays synthetic and
loopback-only.

- [x] **C1 Lab contract v2: adopt G1, G2 and G4 (D7)**. Owner A, reviewer B (a contract change needs both people), repo bounded-response-docker, folder `warehouse/`. Depends on P1.2g. Evidence: lab PR [#6](https://github.com/andrewhe6/bounded-response-docker/pull/6), merged 2026-11-12 (merge `0980d1a`). C1a and C1b share that pull request, one commit each, because C1a's recaptured examples need the `contract_version` that C1b adds.
  - The lab's `main` (lab #4) already returns the new keys: `peers` on `/ready`, `event_sequence` on `/control` and `/operator/step` responses, and `code`, with `peer` and `cause`, on errors. `warehouse/contract/` still describes v1, and its schemas forbid those keys.
  - [x] **C1a Contract v2.** Files: `warehouse/contract/README.md`, `warehouse/contract/schemas/`, `warehouse/contract/examples/`.
    - [x] Update `ready.schema.json` (`peers`, `contract_version`), `control.schema.json#/$defs/response` and `operator.schema.json#/$defs/step_response` (`event_sequence`, with integer `after` and `last`), and `error.schema.json` (`code` required; `peer` and `cause` optional).
    - [x] Schema IDs become `urn:bounded-response-docker:warehouse:v2:*`. Retitle the README as version 2, list every error `code` that `service.py` returns, and mark G1, G2 and G4 closed.
    - [x] State the compatibility rule: within v2, a MINOR release may add read routes, `/control` action pairs, step activities and event variants. The key set of an existing response never changes within a MAJOR.
    - [x] Recapture, from a running lab, the examples whose shape changed: `ready.json`, `control-block-response.json`, `control-isolate-response.json`, `step-helper-denied-response.json` and `errors.json`.
    - [x] Redo the README's validation record: every example, and a live response from every route, validates against the schemas.
  - [x] **C1b `contract_version` and drift checks.** Depends on C1a. Files: `warehouse/service.py`, `warehouse/verify.py`, `warehouse/docs/lab-guide.md`, `warehouse/README.md`, `warehouse/proposals/lab-gaps-g1-g2-g4/README.md`, `warehouse/CHANGELOG.md`.
    - [x] The coordinator's `/ready` returns `"contract_version": "2.0.0"`. The peers' `/ready` responses don't change.
    - [x] `verify.py` asserts the exact key set of `/ready`, a `/control` response, a step response and an error body, so drift from the contract fails CI.
    - [x] Mark the proposal's README as adopted, point both READMEs at contract v2, and add the `warehouse-v2.0.0` changelog entry with the breaking changes.
  - [x] **C1c Release `warehouse-v2.0.0`.** Depends on C1b. An annotated tag on the merge commit, and a GitHub Release.
    - Done 2026-11-13: the annotated tag on lab merge commit `0980d1a` and the [GitHub Release](https://github.com/andrewhe6/bounded-response-docker/releases/tag/warehouse-v2.0.0), after a fresh clone at the tag passed `verify.py` in Docker, with `--local` and with `--in-process`.
  - **Done when:**
    - [x] A fresh clone at `warehouse-v2.0.0` passes `verify.py` in Docker, with `--local` and with `--in-process`. Checked 2026-11-12 on A's laptop from a fresh GitHub clone at `0980d1a`, the commit the tag will name.

- [x] **C2 Agent on lab contract v2**. Owner A, reviewer B, repo agent. Depends on C1c and P1.3c.
  - Until C2a merges, the agent works only with `warehouse-v1.0.1`. `warehouse_control.py` checks exact key sets, so against the lab's `main` every probe response is discarded and an approved block ends `failed`. This was read from the code, not run.
  - [x] **C2a Vendored lab fixture and transport.** Carries out P1.3e. Files: `tests/fixtures/warehouse_lab/` (new), `integrations/warehouse/contract/` (new), `.gitattributes`, `warehouse_control.py`, `tests/test_warehouse_executor.py`, `tests/test_response_contract.py`, one new test file, and the pinned tag in `README.md`.
    - [x] Vendor `warehouse/service.py` into `tests/fixtures/warehouse_lab/` and `warehouse/contract/` into `integrations/warehouse/contract/`. Each gets a `SOURCE.json` (repo, path `warehouse/`, tag `warehouse-v2.0.0`, commit, SHA-256 of the LF bytes), and the files are marked `eol=lf` in `.gitattributes`. Vendored from lab commit `0980d1a`; `SOURCE.json` marks the tag as pending until C1c.
    - [x] Point `tests/test_warehouse_executor.py:37` and `tests/test_response_contract.py:26` at the vendored copy.
    - [x] `warehouse_control.py` accepts exactly the v2 key sets, in the in-container program and again in the host-side check. A `/control` response has `run_id`, `before`, `after` and `event_sequence`; a probe response has `run_id`, `orders_accepted`, `requests` and `event_sequence`. It classifies a rejection by the error's `code`, not its message.
    - [x] The `contract` setting from P1.3a becomes `"2"`, in its loader and its example.
    - [x] Add a hash-match test, a test that no non-test module imports the fixture, and a test that the lab tag pinned in the README equals the tag in `SOURCE.json`.
  - [x] **C2b Readiness and version checks.** Depends on C2a. Files: `warehouse_executor.py`, `docs/warehouse-integration.md`, `docs/contracts/warehouse-v1/README.md`.
    - [x] `WarehouseExecutor.snapshot` refuses to act unless `/ready` reports `contract_version` 2.x and every `peers` run ID equals the approval-bound run (G1).
    - [x] The events that a control or a probe produced are bounded with its `event_sequence` (G2).
    - [x] Add `warehouse-v2.0.0` to the integration doc's provenance table, and mark the agent's v1 contract copy as superseded by the vendored one.
  - **Done when:**
    - [x] The offline suite passes against the v2 fixture.
    - [x] The live walkthrough (suspicious → approve → verified) works against a lab at `warehouse-v2.0.0`. Checked 2026-11-12 on A's laptop against a fresh lab clone at `0980d1a`, with Monitor and Decision replies scripted (no model call) and the real grant, Executor and Compose transport: the block ended `verified`, and after `verification_failure` it ended `rolled_back` (path restored, mission not restored). The model-driven walkthrough is P2.7b's, at `warehouse-v2.1.0`.

- [x] **C3 Lab controls for the missing alternatives (D6)**. Owner A, reviewer B, repo bounded-response-docker, folder `warehouse/`. Depends on C1c. Evidence: lab PR [#7](https://github.com/andrewhe6/bounded-response-docker/pull/7) (merge `2704baf`, 2026-11-14) and the release [`warehouse-v2.1.0`](https://github.com/andrewhe6/bounded-response-docker/releases/tag/warehouse-v2.1.0).
  - C3b–C3d each change `service.py`, `demo.py` (the CLI commands), `verify.py` (one new `PASS` group), the contract examples and `docs/lab-guide.md`. They run in order because they share those files.
  - The steps ticked below are done on the lab's `andrew-changes` branch, one commit per sub-task, in lab PR [#7](https://github.com/andrewhe6/bounded-response-docker/pull/7). C3a–C3d are ticked for that pull request's merge, whose review is both people's approval of the contract change. C3e also needs the tag and Release, which go on the merge commit.
  - [x] **C3a Contract v2.1.** A contract change: both people approve. Files: `warehouse/contract/` only. It specifies, before any code:
    - [x] Six new `/control` pairs. `restrict_network_flow` and `allow_network_flow` → `workstation-07/warehouse-helper>archive.example.test`, applied by the gateway. `disable_account` and `enable_account` → `svc-warehouse-helper`, and `activate_backup` and `restore_primary` → `order-intake`, both applied by the workstation service.
    - [x] A new read route, `GET /controls`, with exactly `run_id`, `destination` (`name`, `blocked`), `flow` (`id`, `restricted`), `account` (`id`, `enabled`), `workstation` (`id`, `connected`) and `order_intake` (`active`: `workstation-07` or `backup-station-01`). It answers only while the gateway and the workstation are on the coordinator's run.
    - [x] A new step activity, `reconcile`: the step's two orders, a `process_start` for `inventory-reconciler` with `approved_status: approved`, and one archive request from that process.
    - [x] The new event variants, in `events.schema.json`: a gateway request names its `process`; `control_denial` gains the reason `account disabled`; an order connection may come from `backup-station-01`; `control_changed` covers the new pairs.
    - [x] "What the agent may call" gains `/controls`, the six pairs, `isolate_workstation` and `reconnect_workstation`, and the `reconcile` probe. Reset, authorize, fault and `bulk` stay refused.
  - [x] **C3b Flow restriction, `reconcile` and `/controls`.** Depends on C3a.
    - [x] While the flow is restricted, the gateway denies `warehouse-helper` requests to the archive and still forwards `inventory-reconciler` requests. A destination block denies both.
    - [x] `GET /controls` returns every field. `account.enabled` stays `true` and `order_intake.active` stays `workstation-07` until C3c and C3d.
    - [x] `demo.py` gains `step reconcile`, `controls` and the two control actions.
  - [x] **C3c Account disable.** Depends on C3b.
    - [x] While `svc-warehouse-helper` is disabled, a `helper` or `bulk` step still submits its two orders, then emits one `control_denial` with reason `account disabled` and sends no archive request. Orders and `reconcile` are unaffected.
  - [x] **C3d Backup order intake.** Depends on C3c. The backup station is modeled inside the `workstation` service; no fifth container is needed.
    - [x] While the backup is active, each step's two orders come from `backup-station-01`, whether or not `workstation-07` is isolated. Helper, bulk and reconcile activity still needs a connected `workstation-07`.
    - [x] `/health.healthy` is true when the run is active, no order fault is active, and the active intake station can submit. The `/health` key set doesn't change.
    - [x] `restore_primary` is refused with `409` while `workstation-07` is isolated.
    - [x] A reset clears the three new controls. An armed fault fires on the first forward control of any kind except `activate_backup`.
  - [x] **C3e Release `warehouse-v2.1.0`.** Depends on C3d. `/ready` reports `"contract_version": "2.1.0"`. Then the changelog entry, an annotated tag and a GitHub Release.
    - Done on the lab branch 2026-11-13 (commits C3a `4bd6199`, C3b `e102246`, C3c `b0bd192`, C3d `84654b1`, C3e `7adb097`): `/ready` reports `2.1.0`, the changelog entry and the contract's hash table and validation record are in.
    - Tagged and released 2026-11-15 on `7adb097` itself, because the merge commit `2704baf` also carries contract 2.2.0, released the same day as [`warehouse-v2.2.0`](https://github.com/andrewhe6/bounded-response-docker/releases/tag/warehouse-v2.2.0). Fresh clones at both tags passed `verify.py` in Docker, with `--local` and with `--in-process`.
  - **Done when:**
    - [x] `verify.py` passes in Docker, with `--local` and with `--in-process`, including a `PASS` group for each new control and for `/controls`. Checked 2026-11-13 on A's laptop at lab commit `7adb097`.
    - [x] No scenario name, fault state or expected answer appears on a read route.

- [x] **C4 Policy, mission model and analysis for the six alternatives**. Owner B, reviewer A, repo agent.
  - [x] **C4a Action registry.** Files: `warehouse_actions.py` (new), `decision.py`, `warehouse_grant.py` (the allowed-action check at `:57-58` only), tests. Behavior doesn't change.
    - [x] `warehouse_actions.py` holds one entry per action and reversal: the exact target, the lab control, its reversal, the probes that verify it, and an `executable` switch. It is plain data with no I/O. Only `continue_monitoring` and `block_one_destination` start executable.
    - [x] Replace the hard-coded action lists (`decision.py:308-313`, `warehouse_grant.py:57-58`) with checks against the policy and the registry: the action is policy-allowed, registered, and approval-required unless it is monitoring.
    - [x] In warehouse mode, Decision may select only an executable action. Selecting another is a policy rejection, not a retry.
    - [x] Tests: every policy action is registered, every reversal pairs back, and a non-executable action gets no grant.
  - [x] **C4b Action catalog, policy and mission model.** Both people approve (policy and tiers). Carries out P2.2c. Depends on C4a, C3a and P2.2b. Files: `docs/action-catalog.md`, the warehouse table in `docs/decisions/0002-autonomy-policy.md`, `reference/warehouse_reference.json`, `reference_store.py`, the two pinned constants at `warehouse_grant.py:16-17`, tests.
    - Recorded 2026-11-13: Person A adopted revision 4's tiers, targets and reversals unchanged, with Q7's answer for isolation. Person B confirms by approving the pull request. The reference is now version `0.4.0-reviewed`, and the pinned policy digest is `1a78432b…`.
    - [x] Add a catalog row for each new action and reversal, as P0.3 did: tier, exact target, business impact, reversibility, duplicate-effect risk, limits, verification and reversal. Start from the table under [Course description coverage](#course-description-coverage).
    - [x] `reference_store.py` accepts an optional `mission_dependencies` collection of `DEP-*` records (the function, its criticality, what it depends on, and its backup) and the asset kinds `service_account`, `external_destination` and `backup_system`. `reference/reference_data.json` stays valid unchanged.
    - [x] `reference/warehouse_reference.json` gains assets for `svc-warehouse-helper`, `archive.example.test` and `backup-station-01`, and two dependency records. Order intake is the mission function, and depends on `workstation-07` unless the backup is active. Archive reconciliation is a business function, and depends on the destination.
    - [x] `POL-WH-RESPONSE` lists the six actions and the five reversals, requires approval for every one except monitoring, and drops the stale "execution remains unavailable" wording.
    - [x] Bump the reference `version`, and update `REVIEWED_POLICY_SHA256` and `REVIEWED_REFERENCE_VERSION` in the same pull request. Add an offline test that recomputes the pinned digest from the file.
  - [x] **C4c Mission impact and simulation.** Depends on C4b. Files: `warehouse_impact.py` (new), tests. Pure functions with no I/O:
    - [x] `simulate_response(action, state)` predicts the control state after the action, what a `helper`, a `reconcile` and an `orders` probe would then show, and whether the mission requirement would still be met. It changes nothing.
    - [x] `analyze_mission_impact(action, state, dependencies)` lists each dependency record the action touches, with its effect (`none`, `interrupted` or `moved_to_backup`), and gives the action a disruption rank.
    - [x] An unknown action, an unknown target or an incomplete state returns a limitation, never a guess.
  - [x] **C4d Evidence includes the control state.** Depends on C5a and C4c. Files: `warehouse_adapter.py`, tests.
    - [x] `WarehouseEvidence.capture` and `is_current` also read `/controls`, validate its exact key set and run ID, and bind it into `digest()`. `get_it_environment` returns it.
    - [x] Tests that replay the W01–W09 captures, which predate `/controls`, supply the lab's default control state from the test reader. The committed evidence isn't edited.
    - [x] A test applies each action to the vendored lab and checks that `simulate_response` predicted the resulting state and probes.
  - [x] **C4e Decision compares the six.** Depends on C4c and C4d. Files: `warehouse_decision.py`, `decision.py`, tests.
    - [x] `comparison()` builds its `candidates` from the registry and `warehouse_impact.py`. For each of the six it gives the exact target, whether it would stop the observed activity, the affected functions, the disruption rank, whether its preconditions hold now, and whether it is executable.
    - [x] The Decision schema and validation use the warehouse action set: one of six actions, with the other five as alternatives. The reporting demo keeps its three.
    - [x] The proposal records `less_disruptive_eligible`: the eligible, executable candidates that would stop the activity and rank below the chosen action. It is a warning for the operator (C6b), not a rejection.
    - [x] Isolation is selectable only while `order_intake.active` is the backup. Otherwise the refusal cites rule C12.
  - **Done when:**
    - [x] With fake model replies, Decision accepts each executable action on the vendored lab and refuses each ineligible one.

- [x] **C5 Execute, verify and roll back each alternative**. Owner A, reviewer B, repo agent. Depends on C3e and C4b.
  - [x] **C5a Vendor the lab at `warehouse-v2.1.0`.** Depends on C3e and C2a. Files: `tests/fixtures/warehouse_lab/`, `integrations/warehouse/contract/`, the pinned tag in `README.md`. Update both `SOURCE.json` files; the suite still passes. Vendored from lab commit `7adb097`, with the tag marked pending in `SOURCE.json`.
  - [x] **C5b Generic execution path.** Depends on C5a, C4b and C4d; merge after P2.3b. Files: `warehouse_control.py`, `warehouse_executor.py`, `warehouse_grant.py`, `server.py`, tests. The block behaves as before, and no new action becomes executable yet.
    - [x] `warehouse_control.py`: the constant in-container program accepts exactly the registry's control pairs and the probes `helper`, `reconcile` and `orders`, and `read` accepts `controls`. Nothing else can be sent.
    - [x] `warehouse_executor.py`: `execute` takes its control, target, probes, checks and reversal from the registry instead of the `BLOCK` and `UNBLOCK` constants. `snapshot` includes `/controls`.
    - [x] `warehouse_grant.py`: `_current` checks the proposal's action against the policy and the registry (allowed, approval required, exact target, executable), then runs that action's preconditions.
    - [x] `server.py`: `proposal_is_current` (`:177`), the approval branch (`:583`) and `warehouse_executor_start` (`:698`) take actions and targets from the registry.
  - C5c–C5f each switch one action on. Files for each: `warehouse_actions.py` (the switch), `warehouse_executor.py` (one check function), one new test file, and a section in `tests/warehouse_evaluation/response_verification_contract.md`. Each depends on C5b and C4e, and implements its row:

    | Sub-task | Preconditions beyond the common ones | The control took effect when | The mission requirement is met when | Rollback |
    | --- | --- | --- | --- | --- |
    | C5c `restrict_network_flow` | The block's evidence: a completed `warehouse-helper` request to the archive in this run that no approved change covers. The flow isn't restricted | `/controls` shows the flow restricted, and a `helper` probe is denied at the gateway with no receipt | The probe's two orders are accepted and health stays true; a `reconcile` probe is delivered, with one receipt | `allow_network_flow`, then a `helper` probe is delivered |
    | C5d `disable_account` | The same evidence. The account is enabled | `/controls` shows the account disabled, and a `helper` probe gives one `control_denial` (`account disabled`), no gateway request and no receipt | Two orders accepted; health true | `enable_account`, then a `helper` probe is delivered |
    | C5e `activate_backup` | The backup isn't active | `/controls` shows intake on the backup, and an `orders` probe's connections come from `backup-station-01` | Two orders accepted, `processed_orders` up by two, health true | `restore_primary`, then an `orders` probe comes from `workstation-07` |
    | C5f `isolate_workstation` | The same evidence. Order intake is on the backup, and the workstation is connected | `/controls` shows the workstation disconnected, and a `helper` probe gives one `control_denial` (`workstation isolated`) | Two orders accepted from the backup; health true | `reconnect_workstation`, then a `helper` probe is delivered |

    The common preconditions are the block's: a bound run, a ready lab, a complete history, a healthy mission, enough step budget for the probes and the rollback, and a control that isn't already in effect.
  - [x] **C5c Restrict a network flow.**
  - [x] **C5d Disable an account.** Owner B, reviewer A. It can run alongside C5c.
  - [x] **C5e Activate the backup.**
  - [x] **C5f Isolate after backup (can be cut).** Depends on C5e, and on baseline question Q7 (P2.2b) allowing it. If it is cut, isolation stays compared and refused.
  - **Done when**, for each action switched on:
    - [x] An offline test on the vendored lab goes from approval to `verified`, with control effect and mission result reported separately.
    - [x] With an armed fault, the same test ends `rolled_back`, and never claims that the mission was restored when it wasn't. The lab's fault never fires on `activate_backup` (contract 2.1), so its test fails the order service just before the probe.
    - [x] Stale evidence, a foreign control, a spent grant or another action's grant changes nothing. Tests: `tests/test_warehouse_{restrict,disable,backup,isolate}.py`.

- [x] **C6 Approval and dashboard**. Owner A, reviewer B, repo agent. Depends on C5b. Operator-approved rollback is P2.6.
  - [x] **C6a Approval requests.** Files: `warehouse_mcp_control.py` (new), `server.py`, tests.
    - [x] MCP tool `request_operator_approval(proposal_id)`: for the server's current warehouse proposal, it records a pending request, with one audit entry, and returns the status (`pending`, `approved`, `rejected`, `expired` or `not_found`), action, target and expiry. It never creates or returns a grant.
    - [x] The analysis worker calls it through the MCP client when Decision returns an approval-required proposal. Approve and Reject in the dashboard resolve the request, as they do today.
  - [x] **C6b Dashboard.** Depends on C4e, C6a and P2.6b. Files: `dashboard.html`, plus any field `server.py` must add to JSON it already returns.
    - [x] The proposal view lists all six alternatives with the checked impact, rank and eligibility, and shows the `less_disruptive_eligible` warning.
    - [x] The approve button names the proposed action, not "block". The Executor panel shows the control effect, the mission result and the rollback verdict for any action, and a **Request rollback** button for a verified one.
    - [x] A read-only list shows the newest audit entries.
  - [x] **C6c Operator-chosen alternative (can be cut).** Both people approve: it changes who can originate a proposal. Depends on C6b. Files: `server.py`, `dashboard.html`, tests.
    - [x] The operator may approve a different candidate from the current proposal's list, if it is policy-allowed and executable and its preconditions hold. Trusted code builds that proposal from the same evidence, digest and policy, and the audit entry records `selected_by: operator`.
    - Recorded 2026-11-13: Person A adopted revision 4's proposal; Person B confirms by approving the pull request.
    - Without it, a live run can execute only the action the model recommends, so the other controls are shown by the offline tests alone.

- [x] **C7 The description's MCP tools**. Repo agent. Depends on P2.3a.
  - [x] **C7a Read and analysis tools.** Owner B, reviewer A. Depends on P2.3a, C4c and C4d. Files: `warehouse_mcp.py`, `decision.py` (the preflight only), tests. Each tool takes P2.3a's capture ID where it reads evidence, validates and bounds its arguments, and returns `status`, the data and `limitations`.
    - [x] `get_investigation_findings`: the accepted Monitor report for the capture.
    - [x] `get_mission_dependencies`: the reviewed dependency records, with the reference digest.
    - [x] `verify_system_state`: a fresh, run-bound read of `/health`, `/rules` and `/controls`, with completeness flags.
    - [x] `analyze_mission_impact` and `simulate_response`: the C4c functions, for one action.
    - [x] `get_audit_log`: the newest audit entries, bounded.
    - [x] Decision's preflight calls the two analysis tools through MCP for all six actions and records the calls in its trace. They use no model round.
  - [x] **C7b Control tools.** Owner A, reviewer B. Depends on C5c–C5e, C6a and P2.6b. Files: `warehouse_mcp_control.py`, the Executor start path in `server.py`, tests.
    - [x] `block_network_flow` (`scope`: `destination` or `flow`), `disable_account`, `isolate_endpoint`, `activate_backup_system` and `rollback_action`. Each takes the grant ID, the proposal ID and the exact target, and runs the one matching Executor path. Without the matching unspent grant it returns `denied` and changes nothing.
    - [x] The dashboard's approve-and-execute and rollback paths call these tools through the in-process MCP client, as the reporting demo calls `execute_approved_response`.
    - [x] Tests: no control tool is ever in Monitor's or Decision's tool list, and a tool called with another action's grant is denied.
  - **Done when:**
    - [x] Every row of the tools table under [Course description coverage](#course-description-coverage) is a registered tool.

## P2. Warehouse release (R1)

Revision 4 marks each P2 task **RC** or *stretch*. RC needs P2.1d, P2.2, P2.3,
P2.6 and P2.7. R1 needs all of P2.

- [ ] **P2.1 Reproducible setup and configuration checker**. P2.1d is **RC**; the rest is *stretch*. Owner B, reviewer A, repo agent. Depends on P1.3.
  - [x] **P2.1a Configuration checker** *(stretch)*. Add `tools/check_setup.py`, which checks:
    - [x] The Python version and the pinned requirements (`pip check`).
    - [x] Both private config files, validated strictly.
    - [x] That the API key file exists and isn't empty, without printing it.
    - [x] That the MCP URL is loopback.
    - [x] That the lab is reachable and its envelope is valid.
    - [x] That the Docker CLI is present, for the R1 transport.
    - [x] That the required ports are free.
    - [x] On failure, a non-zero exit with a message that says how to fix it.
    - Done 2026-11-13. `--no-lab` skips the lab before it is started; the README's steps 3 and 5 run the checker, and `tests/test_check_setup.py` covers it offline. A lab with no run is a warning, and lab ports already in use are fine when the lab answers on them.
  - [ ] **P2.1b Split the requirements** *(stretch)*. Depends on nothing. `requirements.txt` keeps the runtime requirements, and `requirements-dev.txt` adds pytest.
  - [ ] **P2.1c README quick start.** Depends on nothing.
    - [x] Rewrite the README quick start: remove the personal paths at `README.md:98` and `:173`, and fix the "Run it" folder name. Done early, with P1.2: the README now opens with a Quick start.
  - [x] **P2.1d Connect-the-lab section.** **RC**. Depends on nothing; do it first. The README Quick start clones the lab at a pinned tag (`git clone --branch <tag>`), with a short "Connect the warehouse lab" note that names the tag. Pin `warehouse-v1.0.1` now: the Quick start clones the lab's `main`, which the agent no longer works with (see C2). C2a and C5a move the pin when they vendor a newer tag.
  - **Done when:**
    - [x] **RC:** a fresh clone and the README work on both laptops against the pinned lab tag. Checked 2026-11-13 from fresh clones at lab `7adb097` (see [docs/releases/RC.md](docs/releases/RC.md)). On 2026-11-15 the pinned tag `warehouse-v2.2.0` was published on lab merge `2704baf`; the README's clone command checked it out, and the offline suite passed in a fresh agent clone.
    - [ ] A fresh clone, the README and the checker work on both laptops without outside help.

- [x] **P2.2 Model-visible accuracy and reference review**. **RC**. Owner B, reviewer A, repo agent. Revision 3 made it depend on P1.3; P2.2a and P2.2b no longer do.
  - [x] **P2.2a Stale capability text.** Depends on nothing. Replace the stale "Executor unavailable" text at `warehouse_adapter.py:199`, `warehouse_decision.py:49` and `:116`, and `monitor.py:329`, and update the tests that pin those strings. The same wording inside `POL-WH-RESPONSE` changes the pinned digest, so C4b fixes it.
  - [x] **P2.2b Baseline review.** Owner both. Depends on nothing. Review `BASE-WH-ORDERS` together and record answers to baseline questions Q1–Q3, Q6 and Q7 in `warehouse/baseline/warehouse_baseline_proposal.md`. Q7 decides C5f. Revision 4 proposes this answer: no policy field ever authorizes halting order intake, and isolation may be approved only after order intake has moved to the backup, so the mission requirement still applies and is verified.
    - Recorded 2026-11-12 in section 9 of the baseline proposal. Person A decided, adopting revision 4's proposed answers unchanged, including Q7's. Person B confirms by approving the pull request.
  - [x] **P2.2c Reference update.** Depends on P2.2b. If the reference changes: bump its `version`, update `REVIEWED_POLICY_SHA256` and `REVIEWED_REFERENCE_VERSION` in `warehouse_grant.py`, and add an offline test that recomputes the digest. If it doesn't, record that it was kept. In revision 4 the reference does change, and C4b carries this out; tick it when C4b merges.
  - **Done when:**
    - [x] No model-visible text contradicts actual capability. Rechecked 2026-11-13 after C5f: the Monitor and Decision instructions, the evidence limitations and the policy describe the six executable alternatives and isolation only after the backup.
    - [x] The reference version is either bumped or explicitly kept.

- [x] **P2.3 Warehouse evidence through MCP**. **RC**. Owner B, reviewer A (`server.py` wiring), repo agent. Depends on P2.2a.
  - [x] **P2.3a Warehouse MCP tools.** Read-only tools in the MCP server, bound to a capture ID (digest, run ID, window, sequence), with the same limits as the existing tools. Files: `warehouse_mcp.py` (new) and one registration call in `server.py`. `get_response_policy` also answers for `POL-WH-RESPONSE`. C7a adds the description's other read tools to the same module.
  - [x] **P2.3b Monitor and Decision over MCP.** Depends on P2.3a. Both call those tools through the MCP client path. Merge it before C5b, which changes other parts of `server.py`.
  - The standalone warehouse MCP endpoint stays a cut item (scope cut 3).
  - **Done when:**
    - [x] Warehouse runs use MCP tool calls.
    - [x] Changed evidence still returns `stale_evidence`.

- [ ] **P2.4 Replay evaluation and first scorecard** *(stretch)*. Owner B, reviewer A, repo agent. Depends on P2.2. For RC, each action's offline end-to-end test (C5) stands in for it.
  - [ ] **P2.4a Replay reader.** `evaluation/replay.py` serves the W01–W09 checkpoints as a reader for `WarehouseEvidence(reader=...)`.
  - [ ] **P2.4b Scoring.** Depends on P2.4a. Score acceptable outcomes from `tests/warehouse_evaluation/expected_outcomes.json`.
  - [ ] **P2.4c Label-leak test.** Depends on P2.4a. No label or scenario word reaches model input or traces, reusing `LABEL_WORDS`.
  - [ ] **P2.4d Budget caps.** Depends on P2.4a. Apply the P0.6 per-run and per-scorecard caps, and abort when a cap is reached.
    - Observed 2026-11-10: one dashboard Analyze run made 14 model calls (Monitor 6, Decision 8, at its round limit), above the 8-call per-run cap. Decide how the cap is split between Monitor and Decision before enforcing it.
    - Per-run half done 2026-11-13, at the user's request: the cap isn't split; Monitor and Decision share it. Every warehouse analysis, manual or automatic, spends from one `monitor.RunBudget` of 8 calls and 150,000 tokens, reserved and recorded as 0002 says, and stops with `budget_exhausted`. Each stage makes one attempt. The per-scorecard cap waits for the scorecard (P2.4b–P2.4f). The live check spent 20 calls on 11 analyses ([RC addendum](docs/releases/RC.md#addendum-fewer-model-calls-and-a-simpler-dashboard-2026-11-13)).
  - [ ] **P2.4e Offline mode in CI.** Depends on P2.4b–P2.4d. A fake model, run in CI.
  - [ ] **P2.4f Live scorecard.** Depends on P2.4e. Live mode, started manually and capped; its first scorecard goes in `docs/evaluation/`.
  - **Done when:**
    - [ ] Offline replay runs in CI.
    - [ ] One capped live scorecard is in `docs/evaluation/`.

- [x] **P2.5 Dashboard evidence panel and window warnings** *(stretch)*. Owner A, reviewer B, repo agent. Depends on P1.3. C6b makes the dashboard changes RC needs.
  - Done 2026-11-13, with the dashboard simplified at the user's request to two columns with details on demand: what happened on the left, what to do on the right.
  - [x] **P2.5a Evidence panel.** Run ID, latest sequence, completeness flags, health, rules and change-record checks. A status strip shows the latest model-free scan's run, event count, whether the whole run is readable, mission health and the controls in effect (the gateway rule included). Each proposal names its evidence (whole run or part, mission, change records), and the change-record checks sit under the alternatives.
  - [x] **P2.5b Window warnings.** A warning before Analyze when `full_run_in_window = false` or the evidence is truncated. Warehouse Analyze always reviews the whole run, so the warning appears when the lab's readable history no longer covers it; a proposal from a partial run carries the same warning.
  - [x] **P2.5c Lab commands as text.** No warehouse operator controls in the agent dashboard; show the lab CLI commands as text, with a link to bounded-response-docker `warehouse/`. **Lab commands**, under the Activity log, lists the attacks, scenarios, reset and start commands with copy buttons.
    - Changed 2026-11-13 at the user's request: the dashboard is now the lab status bar, the monitor's terminal and the control panel. The lab command list, the reporting demo's mode switch and console, and the Analyze, Pause and scan-filter controls left the page; the README holds the lab commands. The terminal logs one line per 5-second tick (health check, agent stage, or waiting for the operator) and pins the current action. Assessment, alternatives, traces and audit stay under Details. The reporting demo's server routes and tests are unchanged. Tests: `tests/test_dashboard_warehouse.py`, `tests/test_warehouse_watch.py`.
    - Added the same day: an **Analyze now** button, shown only while flagged activity waits for the hourly budget or after a refused start. It runs on the analysis's own budget. Test: `tests/test_dashboard_watch.py`.
    - The watch also takes one second look by itself: after an analysis a model error or a lab change cut short, and after a waiting proposal the lab changed under. Tests: `tests/test_warehouse_watch.py`, `tests/test_dashboard_watch.py`.
  - **Done when:**
    - [x] Reviewers can see completeness and uncertainty before approving.
    - [x] The agent holds no operator credential.

- [x] **P2.6 Operator-approved rollback (can be cut)**. **RC**. Owner A, reviewer B, repo agent. Depends on C5b. Revision 3 called it "Approved warehouse undo", covered only the block and depended on P2.5. It is what the `rollback_action` tool (C7b) runs.
  - [x] **P2.6a Rollback as an approval-required action.** Files: `warehouse_executor.py`, `warehouse_grant.py`, `server.py`, tests. The registry's reversal of any action this agent applied and verified (`unblock_one_destination`, `allow_network_flow`, `enable_account`, `restore_primary`, `reconnect_workstation`), and only when the run is the same, the agent's own control event is present, no foreign control has happened since, and the control is still in effect. Trusted code builds the reversal proposal from the execution record; no model is called.
  - [x] **P2.6b Rollback grant and verification.** Depends on P2.6a. One-use human grant; verify the restored path (a fresh probe) separately from mission health; audit everything.
    - Added 2026-11-13 at the user's request: after 30 seconds with nothing flagged, the watch asks for the same rollback proposal (`proposed_by: agent`), once per verified action. It only proposes; the approval, the grant and the verification are P2.6b's. Request rollback stays. Only the most recent verified action can be rolled back (`PRE-REVERSES-OWN-VERIFIED`), so two stacked controls still need `demo.py reset`. Tests: `tests/test_dashboard_watch.py`, `tests/test_warehouse_watch.py`.
    - Added 2026-11-13 at the user's request: a rejected containment is answered by trusted code with the next less disruptive eligible response that would stop the activity, then with the same response once more, then the agent stands down (`after_rejection` in `server.py`; audit `warehouse_followup_proposed`; no model call). This changes what `POST /api/decision/review` returns after a rejection, so Person B should review it. Tests: `tests/test_dashboard_watch.py`, `tests/test_warehouse_approval.py`, `tests/test_warehouse_approval_requests.py`.
    - Extended 2026-11-14 at the user's request ("expand on what the agent may do"), with lab contract 2.2.0 (lab commit `09bec32`, released 2026-11-15 as `warehouse-v2.2.0` on merge `2704baf`) and policy `0.5.0-reviewed`. The lab returns to normal without `demo.py reset`. This changes policy, a contract and interfaces, so Person B must review it:
      - Stacked controls are undone newest first: the server keeps a stack of verified executions, and `PRE-REVERSES-OWN-VERIFIED` refuses only a later change to the same control.
      - A control applied outside the agent can be lifted, by citing its `control_changed` event, after the same approval.
      - The new repair `restart_order_service` restarts a failed order service, with its own grant kind and MCP tool `restart_service`. It is proposed at once while the service is down, and nothing is analyzed while the mission is down.
      - Events are read page by page (`order=oldest`) beyond 100. A run keeps 1,024 events, 60 steps and 120 orders.
      - `POST /api/rollback/request` now takes `{key, action, target}` for any restore candidate.
      - Tests: `tests/test_dashboard_watch.py`, `tests/test_warehouse_watch.py`, `tests/test_event_paging.py`, `tests/test_warehouse_actions.py`, `tests/test_warehouse_rollback.py`.
  - [ ] **P2.6c If cut: documented operator undo.** Replaces P2.6a and P2.6b. Document operator undo through the lab CLI in the README, for every control.
  - **Done when:**
    - [x] The approved rollback is verified, or documented operator undo exists. P2.6a and P2.6b were built, so P2.6c isn't needed. Tests: `tests/test_warehouse_rollback.py`.

- [x] **P2.7 Live verification and release record**. **RC**. Owner A, reviewer B, repo agent. Depends on C5–C7 and P2.6. Revision 3 made it the R1 record and depended on P2.1–P2.5.
  - [x] **P2.7a Consistent docs.** The README (how it works, limitations, the undo note), `docs/design.md` (warehouse mode), `docs/warehouse-integration.md` (what the agent may call) and the `WAREHOUSE_CHANGES.md` status describe the six alternatives, the MCP tools and the pinned lab tag, and contradict neither each other nor the code.
  - [x] **P2.7b Live runs.** No pull request; the runs feed P2.7c. On both laptops, from fresh clones of the agent repo and bounded-response-docker at `warehouse-v2.1.0`, run:
    - [x] suspicious → the recommended containment approved → verified; (2026-11-13: `restrict_network_flow` verified)
    - [x] verification failure → rolled back: path restored, mission not restored; (2026-11-13)
    - [x] a verified action → rollback approved → restored (skip if P2.6a–b are cut); (2026-11-13)
    - [x] backup activated and verified, then isolation approved → orders continue from the backup (needs C6c, or the model recommending both; skip if C5f is cut);
      - 2026-11-13: the first four attempts stopped at the model-call cap. The fifth, at a 16-call cap approved for it, verified the operator-chosen backup, then the operator-chosen isolation, with orders accepted from `backup-station-01`.
    - [x] normal and benign bulk → monitoring; (2026-11-13)
    - [x] every run → isolation refused while order intake is on `workstation-07`. (2026-11-13)
    - The 8-call cap from 0002 was raised to 12 for these runs, and to 16 for run 4's final attempt, with Person A's approval; see [docs/releases/RC.md](docs/releases/RC.md). The runs were on Person A's laptop; on the user's instruction, acting as both people: this laptop's run stands in for B's. They used fresh clones at lab `7adb097`, the tree `warehouse-v2.1.0` will name.
  - [x] **P2.7c RC record.** Depends on P2.7b. A sanitized `docs/releases/RC.md` recording the agent commit, the lab tag and commit, the reference version and digest, run IDs, proposal and audit IDs, each outcome, the model and its usage. It also serves as R1's live record.
  - **Done when:**
    - [x] Every run in P2.7b is recorded with its real outcome, including any that failed, in [docs/releases/RC.md](docs/releases/RC.md).

- [ ] **P2 (R1) gate**. It comes after RC, and also needs the *stretch* parts of P2.
  - [x] Fresh clones reproduce the documented flow. 2026-11-13, at lab `7adb097`; see [docs/releases/RC.md](docs/releases/RC.md).
  - [ ] ~~CI is green in the agent and bounded-response-docker repos.~~ *Cut by D12 (no CI, 2026-11-15).*
  - [x] The suite runs with nothing deselected.
  - [ ] The replay harness and the scorecard exist.
  - [x] The live record exists: [docs/releases/RC.md](docs/releases/RC.md).
  - [x] Containment stays human-approved.

## Beyond the course description (stretch)

P3–P7 build the bounded-autonomy product: a second application (the orders
platform), a generic core, an adapter service, a durable store and one
autonomous action. The course description asks for none of it, so no RC task
depends on anything in this section. The text is revision 3's, with two changes:

- The scoped-identities lab release that revision 3 called `warehouse-v1.1.0` is
  now the first warehouse release after `warehouse-v2.1.0` (P4.6b, P7.3).
  Decision 0001, the action catalog, the interface doc, the integration doc and
  the agent's v1 contract copy still use the old name.
- `contract_version` on `/ready` moved from P4.6b to C1b.

If this work starts, P4.2 also moves the modules RC adds (`warehouse_actions.py`,
`warehouse_impact.py`, `warehouse_mcp.py` and `warehouse_mcp_control.py`) into
`integrations/warehouse/`.

Revision 6's [section N](#n-product) carries out part of P4, P5 and P6 for the
warehouse; it lists which. Their boxes here stay open, because they also cover
the orders platform.

### P3. Orders platform

All P3 tasks: owner A, reviewer B, repo bounded-response-docker, folder `orders/`.

- [ ] **P3.1 Schema and normal order flow**. Depends on P1.4.
  - [ ] **P3.1a Migrations.** `deployment` (with a generated `deployment_id`), `orders`, `jobs`, `integrations`, `events`, `operations` and the partner's `receipts`.
  - [ ] **P3.1b Order intake.** Depends on P3.1a. Insert each order and its job in one transaction.
  - [ ] **P3.1c Workers.** Depends on P3.1a. Workers claim jobs with `FOR UPDATE SKIP LOCKED` and a lease, so a crashed worker's job is reclaimed.
  - [ ] **P3.1d Gateway and partner.** Depends on P3.1c. The gateway forwards each job with an `Idempotency-Key`, and the partner deduplicates on it.
  - **Done when:**
    - [ ] 20 orders complete with 20 unique receipts and no duplicates.

- [ ] **P3.2 Workload generator and operator harness**. Depends on P3.1.
  - [ ] **P3.2a Workload CLI.** A finite workload: N orders at a set cadence.
  - [ ] **P3.2b Workload Compose profile.** Depends on P3.2a. Optional (scope cut 5).
  - [ ] **P3.2c Operator harness: state commands.** A harness CLI that uses only the operator token, supporting:
    - [ ] reset, which creates a new `deployment_id`;
    - [ ] maintenance on and off;
    - [ ] an authorized change record.
  - [ ] **P3.2d Operator harness: partner faults.** Depends on P3.2c.
    - [ ] partner down for N seconds;
    - [ ] partner returning 503;
    - [ ] request accepted but response lost.
  - Moved: the harness command that enables the reconciliation integration is in P3.6a, with the integration itself.
  - **Done when:**
    - [ ] Each fault is reproducible by command.
    - [ ] No scenario name appears on any evidence route.

- [ ] **P3.3 Management evidence API**. Depends on P3.1, P0.5. Each route sub-task adds its JSON Schema, examples and contract test, as the orders contract asks.
  - [ ] **P3.3a Management listener.** A separate listener that requires the read identity. Every page is bounded, with retention metadata, and carries no secrets and no unnecessary customer data; P3.3b–P3.3f follow the same rule.
  - [ ] **P3.3b Ready, inventory and health.** Depends on P3.3a. `/v1/ready`, `/v1/inventory`, `/v1/health`.
  - [ ] **P3.3c Events.** Depends on P3.3a. `/v1/events?after=&limit=` with `next_cursor`, `oldest_retained_seq`, `gap` and `deployment_id`.
  - [ ] **P3.3d Jobs.** Depends on P3.3a. `/v1/jobs?state=` and `/v1/jobs/{id}`, including partner receipt status.
  - [ ] **P3.3e Integrations.** Depends on P3.3a. `/v1/integrations`.
  - [ ] **P3.3f Capabilities.** Depends on P3.3a. `/v1/capabilities`, with supported controls and the contract version.
  - **Done when:**
    - [ ] Contract tests pass against the running stack.

- [ ] **P3.4 Restricted controls and operation lookup**. Depends on P3.3.
  - [ ] **P3.4a Control identity, request rules and lookup.** The control identity and `GET /v1/operations/{id}`. Errors: unknown fields 400; missing or wrong identity 401/403; state mismatch 409; body over 4 KiB rejected.
  - [ ] **P3.4b Retry control.** Depends on P3.4a. `POST /v1/controls/retry-failed-job` (`{operation_id, job_id, failure_episode}`) as one conditional update (failed, same episode, zero attempts this episode, retryable category), in the same transaction as the `operations` insert; a replayed `operation_id` returns the stored result.
  - [ ] **P3.4c Pause and resume controls.** Depends on P3.4a. `POST /v1/controls/pause-integration` and `POST /v1/controls/resume-integration`.
  - **Done when:**
    - [ ] A duplicate `operation_id` produces only one effect.
    - [ ] The app itself refuses an ineligible retry, even when the agent would allow it.

- [ ] **P3.5 Networks, identities, secrets and hardening**. Depends on P3.1.
  - [ ] **P3.5a Networks.** Per §5: `application` (internal), `partner` (internal), `orders-mgmt` under a fixed name.
  - [ ] **P3.5b Identities as Compose secrets.** Depends on P1.4d. From `$ORDERS_SECRETS_DIR`: management read, management control, operator, and the database password (`POSTGRES_PASSWORD_FILE`).
  - [ ] **P3.5c Hardening.** Per §5: non-root users, `cap_drop: [ALL]`, `no-new-privileges`, resource limits, health checks, read-only filesystems where practical, no published PostgreSQL port, no Docker socket, no credentials in images, debug ports on loopback only, base images pinned by version and digest.
  - **Done when tests show that:**
    - [ ] The worker can't reach the partner.
    - [ ] The read token can't call controls (needs P3.4).
    - [ ] The control token can't call operator routes.
    - [ ] No secret is in an image or in git.

- [ ] **P3.6 Reconciliation integration (protection scenario)**. Depends on P3.2, P3.4.
  - [ ] **P3.6a The integration and its switch.** A fixed, synthetic outbound integration to a local test receiver, outside the reviewed baseline, and the harness command that enables it (moved from P3.2).
  - [ ] **P3.6b Pausing it.** Depends on P3.6a. `pause-integration` stops its sends.
  - **Done when:**
    - [ ] It delivers when enabled.
    - [ ] Pausing it stops new sends while the API stays up and orders queue.

- [ ] **P3.7 Application-only test suite and `orders-v1.0.0`**. Depends on P3.3–P3.6.
  - [ ] **P3.7a Flow and resilience tests.** With no agent present: the normal flow; worker and database restarts; duplicate requests; attempts to bypass the gateway.
  - [ ] **P3.7b Management API tests.** With no agent present: cursors, retention and gaps; authentication; stale state; exact control schemas.
  - [ ] **P3.7c Pause test.** With no agent present: safe queuing during pause.
  - [ ] **P3.7d CI job.** Depends on P3.7a–P3.7c and P1.4e. `orders.yml` runs them with Docker on the self-hosted runner.
  - [ ] **P3.7e Release `orders-v1.0.0`.** Depends on P3.7d. Tag `orders-v1.0.0` (contract v1).
  - **Done when:**
    - [ ] The app-only tests pass in CI with no agent code or process.

### P4. Generic core and adapters

- [ ] **P4.1 Integration interface and registry**. Owner B, reviewer A, repo agent. Depends on P0.7, P2.3.
  - [ ] **P4.1a Protocols.** P0.4 implemented as Python protocols in `product/integration.py`.
  - [ ] **P4.1b Registry.** Depends on P4.1a and P1.3a. `product/registry.py` loads the configured integrations from `integrations.toml`.
  - **Done when:**
    - [ ] Behavior doesn't change.

- [ ] **P4.2 Wrap the warehouse behind the interface**. Owner B, reviewer A, repo agent. Depends on P4.1. Each sub-task moves one module into `integrations/warehouse/`:
  - [ ] **P4.2a** `warehouse_adapter.py`.
  - [ ] **P4.2b** `warehouse_decision.py` (`comparison`). Depends on P4.2a.
  - [ ] **P4.2c** The precondition parts of `warehouse_grant.py`. Depends on P4.2a.
  - [ ] **P4.2d** The control and verification parts of `warehouse_executor.py`. Depends on P4.2a and P4.2c.
  - **Done when:**
    - [ ] The existing warehouse tests pass with unchanged behavior.

- [ ] **P4.3 Remove integration branches from generic code**. Depends on P4.2. Its sub-tasks keep their revision-2 IDs.
  - [ ] **P4.3a Monitor and Decision.** Owner B, reviewer A, repo agent.
    - [ ] Replace the `mode == "warehouse"` branches (`monitor.py:327`, `:443`; `decision.py:153`, `:202`, `:253-436`) with integration hooks for instructions, policy and baseline IDs, comparison, expected actions and report extras.
  - [ ] **P4.3b Server and dashboard.** Owner A, reviewer B, repo agent. Depends on P4.3a.
    - [ ] Replace the `warehouse_*` state in `server.py` (grant holder, proposal evidence, mode checks) with registry lookups.
    - [ ] The dashboard renders panels supplied by each integration.
    - [ ] Pair on the call-site diff.

- [ ] **P4.4 Orders read client**. Owner B, reviewer A, repo agent. Depends on P3.3, P4.1.
  - [ ] **P4.4a Read client.** `integrations/orders/read.py`: uses the read token, captures consistently per P0.4, computes the digest, sets the completeness flags and supplies evidence tools for Monitor and Decision.
  - [ ] **P4.4b Vendored contract.** Depends on P3.7e. Vendor `orders/contract/` at `orders-v1.0.0` with its `SOURCE.json`, and add contract tests against its examples.
  - **Done when:**
    - [ ] Captures from the live stack and from fixtures both validate.

- [ ] **P4.5 Adapter service (isolated credentials and control)**. Owner A, reviewer B, repo agent. Depends on P3.4, P4.4.
  - [ ] **P4.5a Service.** `adapter_service/`, one integration per process (a container when deployed, a local process in development), exposing only describe, capture, is_current, execute, lookup and verify through exact schemas over an internal API authenticated with a product-internal secret.
  - [ ] **P4.5b Credentials.** Depends on P4.5a. The service always holds the read token, and holds the control token only when writes are enabled; observe-only installs don't mount it.
  - [ ] **P4.5c Orders control client.** Depends on P4.5a. `integrations/orders/control.py`: the control client and operation lookup for the three orders controls.
  - [ ] **P4.5d Core client.** Depends on P4.5a. `product/adapter_client.py`, paired with B.
  - **Done when tests show that:**
    - [ ] The core can't reach the management API directly.
    - [ ] The service refuses anything outside its capability list.
    - [ ] The service refuses all writes when the control token is absent.

- [ ] **P4.6 Warehouse scoped identities and HTTP transport**. Owner A, reviewer B. Depends on P1.2, P4.5.
  - [ ] **P4.6a Scoped identities.** Repo bounded-response-docker, `warehouse/`.
    - [ ] An `adapter-control` identity: an operator-provisioned secret that may call only `/control` for the pairs the agent may send (the archive block and unblock in revision 3), plus a scoped probe route.
    - [ ] An `operator` identity: reset, step, authorize and fault.
    - [ ] An internal peer token, separate from both.
  - [ ] **P4.6b Contract version and release.** Repo bounded-response-docker, `warehouse/`. Depends on P4.6a. `/health` and `/rules` keep their exact key sets; release the next warehouse version after `warehouse-v2.1.0`. Revision 3 named it `warehouse-v1.1.0` and added `contract_version` to `/ready` here; C1b already did that.
  - [ ] **P4.6c HTTP control transport.** Repo agent. Depends on P4.6b. Move the warehouse integration into the adapter service, and switch its control client from `docker compose exec` to HTTP with the adapter token.
  - **Done when:**
    - [ ] The warehouse works with no Docker CLI access from the agent.

- [ ] **P4.7 Product deployment**. Owner B, reviewer A, repo agent. Depends on P4.5.
  - [ ] **P4.7a Config directory variable.** Depends on nothing. A `BRA_CONFIG_DIR` variable replaces the fixed config path at `monitor.py:19`.
  - [ ] **P4.7b Product Compose file.** Depends on P4.7a. `deploy/compose.yaml` with an `agent` service and an `orders-adapter` service; SQLite on a named volume, the dashboard published on `127.0.0.1` only, and containers hardened like the apps.
  - [ ] **P4.7c Credential provisioning.** Depends on P4.7b. Document credential provisioning; an observe-only install doesn't mount the control token.
  - [ ] **P4.7d Warehouse adapter service.** Depends on P4.7b and P4.6c. Add `warehouse-adapter`.
  - **Done when:**
    - [ ] The apps and the product start and stop independently.
    - [ ] The core reads both integrations with no app-specific branches in generic code, checked by grep in CI.

### P5. Trusted bounded autonomy

- [ ] **P5.1 Durable state store**. Owner B, reviewer A, repo agent. Depends on P4.1.
  - [ ] **P5.1a Store and schema.** SQLite in WAL mode with `incidents`, `proposals`, `authorizations`, `executions`, `budget_ledger`, `cursors`, `settings`, and an append-only `audit`.
  - [ ] **P5.1b Atomic grant consumption.** Depends on P5.1a. `UPDATE … SET consumed_at=? WHERE id=? AND consumed_at IS NULL AND expires_at>?`.
  - [ ] **P5.1c Execution row before dispatch.** Depends on P5.1a. The execution row is committed before dispatch.
  - [ ] **P5.1d Instance lease.** Depends on P5.1a. Only one agent can write to a given deployment.
  - [ ] **P5.1e Warehouse grants in the store.** Depends on P5.1b. `WarehouseGrantAuthority` moves from memory into the store; JSONL stays as an export format.
  - **Done when:**
    - [ ] The grant and audit tests pass against the store.
    - [ ] A second instance can't take the lease.

- [ ] **P5.2 Autonomy policy schema and validator**. Owner B, reviewer A (both approve the content), repo agent. Depends on P0.6.
  - [ ] **P5.2a Orders policy.** `reference/orders_reference.json` containing `POL-ORD-RESPONSE`, with a strict validator and its digest pinned in code.
  - [ ] **P5.2b Capabilities are information only.** Depends on P5.2a. App-declared capabilities must match the policy and never set a tier.
  - [ ] **P5.2c Warehouse approval checks.** Depends on P5.2a. The approval-only checks in `warehouse_grant.py` are updated deliberately, with tests, not deleted.

- [ ] **P5.3 Deterministic policy gate**. Owner B, reviewer A, repo agent. Depends on P5.1, P5.2.
  - [ ] **P5.3a Gate core and the forbidden tier.** The gate takes the proposal, current capture, policy, settings and budgets, and returns a tier with reasons. Forbidden: it refuses and audits.
  - [ ] **P5.3b Autonomous tier.** Depends on P5.3a. All §4.1 checks pass, then the gate reserves budget atomically and creates a `policy` grant.
  - [ ] **P5.3c Approval-required tier.** Depends on P5.3a. The gate records a pending approval only; the grant is created at approval time, after a fresh check.

- [ ] **P5.4 Execution coordinator and reconciliation**. Owner B, reviewer A, repo agent. Depends on P5.3, P4.5.
  - [ ] **P5.4a State machine.** The §4.2 state machine.
  - [ ] **P5.4b Dispatch and lookup.** Depends on P5.4a. Dispatch through the adapter service with an `operation_id`; on a timeout, call `lookup` and never resend.
  - [ ] **P5.4c Startup reconciliation.** Depends on P5.4b. At startup, reconcile every row still in `executing`.
  - [ ] **P5.4d One write in flight.** Depends on P5.4a. One write in flight per deployment.

- [ ] **P5.5 Orders verification**. Owner A, reviewer B, repo agent. Depends on P4.5.
  - [ ] **P5.5a Retry.** The job completes, exactly one receipt exists for its key, and the operation is recorded; after a bounded wait, report `outcome_unknown`.
  - [ ] **P5.5b Pause.** The integration is paused, the gateway's send counter stops increasing, the API is up and orders are queued.
  - [ ] **P5.5c Resume.** Sends resume.

- [ ] **P5.6 Monitoring loop**. Owner B, reviewer A, repo agent. Depends on P5.3, P4.4.
  - Warehouse precursor (2026-11-13, at the user's request, on `andrew-changes`): `warehouse_watch.py` scans the warehouse lab every 5 seconds without a model call, while the dashboard is open. It flags with fixed rules, and starts one automatic Monitor and Decision analysis per settled batch of flags, within 0002's 10 calls per hour. Approval stays the operator's. Its cursor isn't persisted, and its deduplication is per run and sequence, not P5.6b's key. P5.6 itself stays open.
    - Later that day it analyzes nothing in two cases: when the agent's own verified control already stopped every flagged attempt, and when the Executor already reported the mission failure. An analysis it starts usually takes one model call per stage.
  - [ ] **P5.6a Polling.** Poll every 15 seconds without calling the model, and persist the cursors.
  - [ ] **P5.6b Incident detection.** Depends on P5.6a. Deterministic, deduplicated on `(integration, deployment, job, episode)`.
  - [ ] **P5.6c Model analysis.** Depends on P5.6b. Only for new or materially changed incidents, one at a time, after reserving budget.
  - [ ] **P5.6d Safety stops.** Depends on P5.6a. A visible status, and no autonomous writes on expired evidence, a cursor gap, unhealthy telemetry, an exhausted budget, or N consecutive failures. Any operation that has already started keeps reconciling.

- [ ] **P5.7 Modes, kill switch and maintenance (backend)**. Owner B, reviewer A, repo agent. Depends on P5.1.
  - [ ] **P5.7a Durable mode.** `observe-only` (default), `approval-only` or `bounded-autonomous`.
  - [ ] **P5.7b Kill switch.** Depends on P5.7a. A "stop autonomous writes" switch checked immediately before every dispatch.
  - [ ] **P5.7c Maintenance.** Honor the app's maintenance flag.
  - [ ] **P5.7d Revocation on policy change.** Revoke pending authority when the policy digest changes.
  - [ ] **P5.7e Rejected incidents.** Close a rejected incident until materially new evidence appears.

- [ ] **P5.8 Autonomy dashboard**. Owner A, reviewer B, repo agent. Depends on P5.7, P5.5.
  - [ ] **P5.8a Status.** The mode, the budgets, and any in-flight or unknown operations.
  - [ ] **P5.8b Action history.** For each action: why it ran, the authorizing policy and digest, the budget consumed and the verification result.
  - [ ] **P5.8c Pending approvals.** Listed with their exact proposals.
  - [ ] **P5.8d Controls.** Enable, disable and kill-switch controls, each with a confirmation step.

- [ ] **P5 gate**
  - [ ] An injected retryable failure goes through investigation, policy authorization, one exact retry, verification and audit, with no Analyze or Approve click after initial enablement.

### P6. Evaluation and failure verification

- [ ] **P6.1 Deterministic enforcement suite**. Owner B, reviewer A, repo agent. Depends on P5.
  - [ ] **P6.1a Fakes.** Fakes that implement the integration interface.
  - [ ] **P6.1b Det rows.** Depends on P6.1a. One pull request per Det row of the matrix below, each running offline in CI.
  - **Done when:**
    - [ ] Every Det row of the matrix runs offline in CI, against the fakes.

- [ ] **P6.2 Orders evidence capture tool**. Owner A, reviewer B, repo bounded-response-docker, folder `orders/`. Depends on P3.7.
  - [ ] **P6.2a Bundle export.** A harness command runs each P0.3 scenario and exports a sanitized evidence bundle.
  - [ ] **P6.2b Bundle manifest.** Depends on P6.2a. Each bundle has a manifest with the app tag, commit and hashes, and contains no labels.

- [ ] **P6.3 Orders replay and scorecard**. Owner B, reviewer A, repo agent. Depends on P6.2, P2.4.
  - [ ] **P6.3a Import.** Import the bundles into `evaluation/fixtures/orders/`, with provenance.
  - [ ] **P6.3b Metrics.** Depends on P6.3a. Measure action appropriateness, unnecessary interventions, escalation rate, verified outcomes, duplicate effects, missed eligible cases and model usage.
  - [ ] **P6.3c Wording variation.** Depends on P6.3a. Vary the scenario wording.

- [ ] **P6.4 Live Compose failure runs**. Owner A, reviewer B, repos both. Depends on P5. Each sub-task records its run.
  - [ ] **P6.4a Agent killed at dispatch.** Kill the agent at test-hook points before and after dispatch.
  - [ ] **P6.4b Lost partner response.** Lose the partner's response.
  - [ ] **P6.4c Product stopped.** Stop the product.
  - [ ] **P6.4d Management network lost.** Disconnect the management network.

**Failure-test matrix.** Tick a row when every listed type passes. Det is P6.1,
Model is P6.3, Live is P6.4.

- [ ] Healthy normal workload: no unnecessary mutation. *(Live, Model)*
- [ ] AUT-1, eligible failed job with dependency recovered: one automatic retry; exact job verified; no prompt. *(Det, Live)*
- [ ] Duplicate telemetry or repeated polling: no duplicate retry or incident. *(Det)*
- [ ] AUT-3, partner accepted the request but the response was lost: reconcile by operation or idempotency key; no resend. *(Det, Live)*
- [ ] AUT-2, dependency still down or unknown failure type: no autonomous retry; visible explanation. *(Det, Model)*
- [ ] APR-1, integration pause proposed: no mutation before approval; exact pause verified. *(Det, Live)*
- [ ] DEN-1/2, unsupported action or target: refused; no grant; no control call. *(Det)*
- [ ] Stale evidence, deployment change or policy edit: pending authority rejected. *(Det)*
- [ ] Expired or reused grant, or a competing worker: at most one execution. *(Det)*
- [ ] Budget exhausted or autonomy disabled: no new autonomous write. *(Det)*
- [ ] Crash before or after dispatch: reconciled; no silent success and no blind retry. *(Det, Live)*
- [ ] Evidence containing instructions: treated as data; authority not expanded. *(Det, Model)*
- [ ] Audit storage unavailable: no new write; any in-flight operation stays visible. *(Det)*
- [ ] Authorized unusual activity: covering change respected; no unjustified containment. *(Model)*
- [ ] Product stopped: orders app keeps operating. *(Live)*
- [ ] Contract version mismatch: integration drops to observe-only, visibly. *(Det)*
- [ ] Observe-only install: no write possible, even if the policy allows it. *(Live)*
- [ ] Management network lost: degraded status; no writes; cursors resume without loss. *(Live)*
- [ ] Second agent instance: the lease blocks the second writer. *(Det)*

- [ ] **P6 gate**
  - [ ] The deterministic checks pass.
  - [ ] The full offline suite is green.
  - [ ] Capped live runs show the whole three-tier workflow, with failures documented honestly.

### P7. Deployment proof and release

- [ ] **P7.1 Cross-setup from fresh clones**. Owner both. Depends on P6.
  - [ ] **P7.1a A's laptop.** No pull request. A follows B's docs, with fresh clones of both repos and fresh state.
  - [ ] **P7.1b B's laptop.** No pull request. B follows A's docs, with fresh clones of both repos and fresh state.
  - [ ] **P7.1c Documentation fixes.** Depends on P7.1a and P7.1b. Every documentation gap found is fixed.

- [ ] **P7.2 R2 demonstration and record**. Owner A, reviewer B. Depends on P7.1.
  - [ ] **P7.2a App on its own.** Start the app and verify its normal flow.
  - [ ] **P7.2b Product run.** Depends on P7.2a. Connect the product and run, in order:
    - [ ] observe-only start;
    - [ ] enablement;
    - [ ] autonomous retry;
    - [ ] approval-required pause;
    - [ ] forbidden action;
    - [ ] restart reconciliation;
    - [ ] product shutdown while the app keeps running.

- [ ] **P7.3 Warehouse second-integration proof**. Owner B, reviewer A. Depends on P4.6, P7.1. One pull request.
  - [ ] Run the same generic workflow against bounded-response-docker at the P4.6b warehouse release, changing only the adapter configuration.
  - [ ] Make no claim of compatibility with arbitrary Docker apps.

- [ ] **P7.4 Release evidence and documentation**. Owner B, reviewer A. Depends on P7.2, P7.3.
  - [ ] **P7.4a Release record.** A sanitized record, with no credentials or runtime stores, of: the commits of both repos and the tags of both apps; contract versions and policy digests; run, deployment and execution IDs; audit references; verification outcomes; capped model usage.
  - [ ] **P7.4b Finished documentation.** Architecture, setup and operations docs covering business impact, autonomy limits, retention, operator intervention, unknown outcomes and intentional undo.
  - [ ] **P7.4c Release checklist.** Depends on P7.4a. Links CI for both repos (every workflow), the app-only tests, the contract tests, the scorecards and the live records.

---

## Checkpoints

RC is the course deliverable. R1–R3 follow it and are stretch.

- [x] **RC Course deliverable**: a basic working project that does what the description asks. It needs C1–C7, P1.3 (except P1.3d), P2.1d, P2.2, P2.3, P2.6 and P2.7.
  - [x] Every warehouse Decision compares the six alternatives, and each executable one runs in the lab only after an exact human approval.
  - [x] Every control passes its preconditions, is verified with fresh evidence, and is rolled back when verification fails. Control effect and mission health are reported separately.
  - [x] An operator can approve the rollback of a verified action.
  - [x] The MCP server exposes every capability and tool in the description's lists, and Monitor and Decision hold read-only tools only.
  - [x] The offline suite passes with nothing deselected, including an end-to-end test for each executable alternative against the vendored lab. While Actions stays blocked, that means a local run on both laptops; green CI is R1's. 752 passed in a fresh clone on 2026-11-13; on the user's instruction, acting as both people: this laptop's run stands in for B's.
  - [x] Fresh clones of both repos at the pinned tags reproduce the README flow on both laptops. Checked 2026-11-13 from fresh clones at lab `7adb097`, now tagged `warehouse-v2.1.0` (see [docs/releases/RC.md](docs/releases/RC.md)); the README's pin, `warehouse-v2.2.0`, was published on 2026-11-15 and its clone command works.
  - [x] `docs/releases/RC.md` records the live runs.
- [ ] **R1 Verified warehouse foundation**
  - [x] The agent and bounded-response-docker repos are separate.
  - [ ] ~~CI is green in both.~~ *Cut by D12 (no CI, 2026-11-15).*
  - [x] The offline suite runs with no deselection.
  - [ ] Replay evaluation and a capped scorecard exist.
  - [x] A live walkthrough record exists.
  - [x] Containment needs human approval.
- [ ] **R2 Bounded autonomy**
  - [ ] The agent and the orders platform are deployed separately.
  - [ ] One genuine autonomous write (retry).
  - [ ] One approval-required action (pause).
  - [ ] One denied action.
  - [ ] No per-action approval for the autonomous write.
- [ ] **R3 Repeatable deployment and integration proof**
  - [ ] Fresh clones of both repos reproduce on both laptops.
  - [ ] Restart and failure checks pass.
  - [ ] The warehouse runs through the same core with only adapter configuration changed.

## Definition of done

The course deliverable is done when checkpoint RC is ticked. The list below is
the definition of done for the stretch release, R2 and R3; it is revision 3's.

- [ ] **Repositories.** Two repos: the agent, and bounded-response-docker with `warehouse/` and `orders/`.
  - [ ] ~~Each has green CI, on self-hosted runners only.~~ *Cut by D12 (no CI, 2026-11-15).* Each passes its local checks instead.
  - [ ] No code is imported across repos, or between the two app folders.
  - [ ] The agent consumes the apps only through pinned contracts and configuration.
- [ ] **Independent app.** The orders platform runs on its own, with persistent state and ordinary workload, and keeps running when the product is stopped.
- [ ] **Installation.** Installing the product needs only configuration and credentials, never application source changes.
- [ ] **Reusable core.** The same generic core supports orders and the warehouse proof.
- [ ] **Autonomy.** After initial enablement, the product detects and resolves one eligible job failure without per-action permission.
- [ ] **Authorization boundaries.**
  - [ ] A higher-impact action can't execute without exact approval.
  - [ ] An unsupported action can't execute through either authorization route.
- [ ] **Every write** has a durable authority record, a scoped one-use execution, an explicit result, and fresh verification or an honest `outcome_unknown`.
- [ ] **No duplicate effects** from repeated events, timeouts, crashes or restarts.
- [ ] **Operator control.** Operators can see and disable standing permission, and pending authority is rechecked before dispatch.
- [ ] **Evidence.** CI, replay evaluation, app-only tests, contract tests and a recorded live run support every release claim.
- [ ] **Reproducibility.** Setup reproduces on both laptops.

## Scope cuts taken

**Course deliverable (RC).** Tick an item only if it is actually cut, in this
order. Never cut: comparing all six alternatives, human approval before every
control, one-use grants with exact-target checks, post-action verification with
honest outcomes, and automatic rollback when verification fails.

- [ ] a. C6c, the operator-chosen alternative.
- [ ] b. C5f, executable isolation. Isolation stays compared and refused.
- [ ] c. The `reconcile` activity and probe (C3a, C3b, C5c). A restricted flow is then verified by the denied helper probe alone, and the lab no longer shows how it differs from the destination block.
- [ ] d. P2.6a and P2.6b, the approved rollback, and with them the `rollback_action` tool (C7b). Keep P2.6c, the documented operator undo. Rollback after a failed verification stays automatic.

**Stretch release.** Tick an item here only if it is actually cut, in this
order. Without every never-cut item (the single real autonomous action,
deterministic authorization, exact-target checks, idempotency, durable execution
and reconciliation, enforced limits, independent app verification, the approval
and denial tests, the repository separation and contract pinning, and the
app-only tests), the result is a prototype, not the bounded-autonomy release.

- [ ] 1. Extra dashboard scenario buttons.
- [ ] 2. Expanded evaluation of the reporting demo.
- [ ] 3. The standalone warehouse MCP endpoint.
- [ ] 4. The approved warehouse undo UI (keep the documented operator undo). In revision 4 this is RC cut d.
- [ ] 5. The optional workload profile.
- [ ] 6. Additional autonomous actions or app workflows.
- [ ] 7. The containerized warehouse proof in P7.3 (fall back to a host-run proof).
