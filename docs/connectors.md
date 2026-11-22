# Connectors

How the agent reaches a system, and how to add one. The agent's core (`product/`, the dashboard
and MCP server in `webapp/`) knows no system: everything it does with one goes through a
**connector**, an object that implements the `Connector` protocol in
[`product/integration.py`](../product/integration.py) (decision D15). The warehouse lab's connector
is [`integrations/warehouse/connector.py`](../integrations/warehouse/connector.py); a small
synthetic kiosk, [`tests/support/fake_connector.py`](../tests/support/fake_connector.py), runs through the same
core in the tests to prove the core needs nothing else.

## Choosing the connector

The private `integrations.toml` holds exactly one connector table, named for the connector it
configures (`[warehouse]`, a plugin's own), beside the agent's own `[watch]` and `[detection]`
tables. `product/registry.py` builds the connector that table names; without a settings file it
builds the default, the warehouse. The core never reads the connector table's keys: the connector
validates its own.

The registry finds a connector by name in three places, in order:

- **Built in**: `warehouse` → `integrations.warehouse.connector:WarehouseConnector`.
- **Registered** at run time with `registry.register(name, "module:Class", setup="module:Class")`
  (the tests register the kiosk this way).
- **Plugins**: an installed package's entry points in the group `bounded_response.connectors` (the
  connector class) and, optionally, `bounded_response.setup` (its setup hooks). A plugin never
  takes a built-in or registered name, and damaged package metadata means no plugins, not a crash.

Every connector declares the connector interface it implements, `interface = 2`
(`product.integration.INTERFACE`; 2 added the flow graph's evidence and the reviewed map, section S). The registry refuses an unknown connector, one built for another
interface, and one that doesn't implement the protocol, with a message that names it and says what
to do; `bounded-agent check` prints it, and `bounded-agent serve` stops with it. The dashboard and the watch get the
connector they are handed, and `tests/repository/test_product_boundary.py` fails if any module under
`product/` or `webapp/` imports `integrations.*`.

## Setup hooks

The setup checker (`bounded-agent check`) and the launcher (`dev/demo.py`) run before the agent's packages
are installed, so a connector's setup hooks (`ConnectorSetup` in `product/integration.py`) load
with the standard library alone, apart from the connector:

| Member | What it does |
| --- | --- |
| `id` | The connector's name |
| `settings(table, base)` | Validates the connector's own table of `integrations.toml`; `ValueError` says what is wrong |
| `checks(live=)` | The connector's own setup checks (`Check(status, name, detail, fix)`), read-only; with `live`, the running system too |
| `launcher()` | How `dev/demo.py up`, `down` and `status` start, stop and describe the system, or None when the operator does it |

The warehouse's are in `integrations/warehouse/setup.py`: its settings (`settings.py`), the lab
folder, Docker, the lab's read-only routes and its ports, and a launcher that runs `docker compose`
in the lab folder. Loopback ports and fixed local commands for both come from `product/localhost.py`.

## The rules every connector follows

- **No authority.** No member issues, holds or returns a grant, and none sees the model. Grant
  checks answer yes or no; the core's `GrantAuthority` decides and holds the grant. The executor
  consumes a grant through the authority it is handed, immediately before its one write.
- **No secrets cross the interface.** Credentials stay inside the connector. Results carry validated
  fields and bounded identifiers, never raw response bodies, exception text or headers.
- **Fail closed.** A fact the connector can't establish is reported as not established, never
  replaced by a default.
- **Expected conditions are values.** Rejections, stale evidence and an unready system come back as
  results; reads raise only `ValueError` or `OSError`, which `read_problem` classifies.
- **Tiers come from the reviewed policy.** The catalog says what exists; whether an action may run,
  and with whose authorization, comes from the pinned policy and the core's gates.
- **Never resend.** An operation a stopped server left unsettled is answered by `lookup`, which
  only reads.

## The members

| Group | Members | What the core does with them |
| --- | --- | --- |
| Identity | `id`, `interface`, `title`, `policy_id`, `baseline_id`, `catalog`, `describe(scan, problem)`, `system_key()` | Names the system in proposals (`mode`), the audit and the dashboard; `system_key()` (an address, never a secret) names the writer lease and the system lock, so a second agent for the same system observes only |
| The watch's scan | `scanner()`, `reader()`, `reviewed_baseline()`, `baseline_view()`, `classify(event, view)`, `applied_controls()`, `own_controls()`, `contained()`, `read_problem()`, `business_count()`, `problem_kinds`, `transient_problems`, `repair_rules`, `wording` | The model-free scan every few seconds: new events, the rule each matches (rules are reviewed data, `product/detection/rules.py`), the containment echo that needs no analysis, and the watch's own sentences |
| Counters | `metric_scope()`, `metric_ignore()`, `describe_series()`, `metric_limits(baseline)` | The anomaly detector (`product/detection/anomaly.py`): which series to learn and judge, which labels mark a control's effect, how to word a series, and the reviewed hard limits |
| Flows and the map | `flow_evidence(events, metrics, runtime)`, `pinned_map()` | The flow graph (`product/flowgraph.py`, S1): the flows the events and counters show in the system's own entity keys (which key a flow starts at and which it reaches), whether the baseline approves each and whether it is suspicious, the services and their container networks, the targets outside the system, and which flows each forward action would cut. The core builds a bounded graph with stable IDs from it, knowing none of its words. `pinned_map()` gives the system's reviewed map (`product/flowmap.py`, S3) only when a lock pins exactly its bytes; the contract connector reads `manifests/<system>/map.json` |
| Evidence | `capture(minutes, end=, anomalies=)`, `response_capture()`, `references()`, `evidence_client()`, `proposal_current()`, `pinned_policy()`, `proposal_effect()` | One consistent capture bound by a digest, with the watch's anomalies frozen into it; Investigation's and Response's read-only MCP view of it; whether a waiting proposal still holds |
| Authority and execution | `grant_checks()`, `executor(grants, journal, before_write=)`, `lookup(operation)`, `control_tool_call()`, `register_tools(mcp)`, `live_executions()`, `restore_candidates()` | The connector's half of every grant, the executor that applies and verifies one control (calling `before_write` immediately before each write), the read-only reconciliation of an unsettled operation, and what would bring the system back to normal |
| Presentation | `flagged_rows()`, `topology()`, `map_view(...)` | The dashboard's map: the system's parts and paths, and their state now and after approving the waiting proposal |

The analysis profile a capture carries (`evidence.profile`; for the warehouse,
`integrations/warehouse/profile.py`) tells Investigation and Response what they need about the system:
the model instructions, the event IDs a report may cite (`event_id_pattern`; the warehouse's are
`evt-NNNNNN`, the kiosk's `ksk-NNNNN`), the comparable actions and their exact targets, the policy
and baseline IDs, the checked comparison, and the system's own rules for a proposal.

**No system in the core (O3).** The core and the dashboard name no system: a test fails if
`product/`, `webapp/` or the page holds the warehouse's vocabulary. Whatever the page shows about a
system comes from its connector: `describe()` carries `business` (what its business count's rate is
called), `mission` (one sentence) and `labels` (plain words for its actions, preconditions, rules
and business functions). Events reach the core in one normalized shape (`event_id`, `timestamp`,
`event_type`, `source_asset`, `outcome`, `detail`), bound to the run the scan names (`run_id`);
the scan's business count is `business`.

## Adding a system

1. **Write the contract first.** The routes the agent may read, their shapes, the events and
   counters, and the controls with their exact targets. Keep scenario names and expected answers
   out of everything the agent reads.
2. **Write a reviewed reference.** A baseline (with its detection rules and any `metric_limits`), a
   response policy (allowed actions, which need approval, autonomy limits if any) and the records
   Investigation and Response may cite. The core checks the envelope and the records it reads
   (`product/reference_store.py`); the connector checks its own (`ReferenceStore(path, records=…)`;
   the warehouse's are in `integrations/warehouse/reference.py`). Pin the policy's digest in the
   connector's grant checks.
3. **Implement the connector** in `integrations/<system>/`, delegating to modules beside it the way
   the warehouse does. Start from `tests/support/fake_connector.py`: it implements every member in a few
   lines.
4. **Register it**: declare `interface = 2`, write its setup hooks, and either add both to
   `product/registry.py`'s built-in tables or publish them as entry points of a package
   (`bounded_response.connectors`, `bounded_response.setup`). Its settings go in its own table of
   `integrations.toml`.
5. **Test it offline**: run the system in process if you can (the warehouse vendors its lab under
   `tests/fixtures/`), add it to `tests/core/test_connectors.py`'s parametrized tests, and give each
   detection rule, control and verification its own test. The boundary test must still pass.

## The contract connector

A system that serves the [agent contract](contracts/agent-contract-v1/README.md) needs no
connector of its own: `integrations/contract/` implements the interface once over the contract,
configured by the system's reviewed manifest (decisions D19, D20). The `[contract]` settings table
names the system and where it listens; `manifests/<system>/manifest.json` and its reference say what
the agent knows about it, and `manifests/lock.json` pins both. A manifest that isn't pinned observes
only. Every answer is checked against the contract's schema and the run; the scan, the capture,
Investigation's tools and the reconciliation lookup (`/operations/{id}`) all read through
`client.py`. The format of a manifest is in `integrations/contract/manifest.py`.

Two systems run through it today, each with a pinned manifest and an offline matrix:

- **The document portal** (`manifests/portal/`), served natively with `contract_kit`, vendored in
  `tests/fixtures/portal/` and run in process by `tests/systems/test_portal.py`: its rules, the comparison
  over two kinds of units (partner uploads and document access), its four containments and their
  probes, and bounded autonomy for one flow restriction.
- **The warehouse lab** (`manifests/warehouse/`), through the adapter it gained in lab 3.2.0: the
  warehouse connector's checks, rules, counters and comparison as data, with the lab's
  `workstation_id` read as the adapter's `detail.host`.
  `tests/warehouse/test_warehouse_through_contract.py` holds both connectors to the same flags on every
  recorded event, the same comparison on every recorded checkpoint, and the same answers on every
  matrix row.

A manifest can state what a coded connector would compute: events that make a *unit* and the
*companions* that accompany it, each action's effect and verification probe, the mission and each
business function as predicates over the controls, two-step plans (`requires`), covering changes
(`changes`) and the comparison's uncertainties. [connect-a-system.md](connect-a-system.md) is the
path from a Compose app to a pinned manifest.

**Contract 1.1.0 (revision 9, D32).** The connector reads 1.0.0 and 1.1.0 systems alike: a 1.0.0
answer is a valid 1.1.0 answer. What 1.1.0 adds reaches the agent in steps. Today (Q9): the client
validates and sends targeted, temporary controls (a target the request names, bounded parameters, a
duration the system enforces itself, `expires_at` in `/controls`), the system check
(`verify-system`) checks that targeted actions name a target format and that standard events (a
`login`) keep their shape, and a manifest may list no actions, so its system is observed only
whatever it offers. Next: the manifest's targeted actions and one policy gate over every request
(Q11), and the Response agent's own options (Q13).

**Contract 1.2.0 (revision 12, D44).** The connector reads 1.0.0, 1.1.0 and 1.2.0 systems alike. A
targeted action may list the targets the system always refuses (`protected_targets`); attach's draft
(`bounded_agent/draft.py`, Q17) copies them, and loopback for an address target, into the drafted
policy's `limits.protected`, so the gate denies them before any request reaches the system, and the
system check fails a protected target out of its format or one the system holds. The draft is now
complete for targeted controls: their target's type, format and event path, their parameters and
durations.

**Its flows and its map (section S).** The connector's flow evidence (`integrations/contract/flows.py`)
comes from the same model: every event a unit comes from is a flow (the first unit field is where it
starts, the last where it goes), the counters `units.anomalies` names meter flows, and an opted-in
project's `docker inspect` gives each service's networks. So a flow that no unit source covers isn't
in the graph: the warehouse's units are gateway uploads, so its order intake and label sync are not
(see [the live record](releases/S-mapper.md)). A reviewed map beside the manifest
(`manifests/<system>/map.json`, pinned as the system's `map` in `lock.json`) reaches the comparison,
the impact tool and the grant recheck alike.

## The warehouse connector

| Module | Role |
| --- | --- |
| `connector.py` | The protocol, over the modules below |
| `settings.py`, `setup.py` | The `[warehouse]` settings table, and the setup hooks: the lab's setup checks and its launcher |
| `reference.py`, `labels.py` | The reviewed reference's own record checks, and what the dashboard calls the lab's actions, rules and functions |
| `adapter.py` | Strict read adapter: fixed GET routes on the loopback read port, every shape validated |
| `watch.py`, `rules.py`, `metrics.py` | The scanner, the rules' checks and default pack, and the counters the detector judges |
| `actions.py`, `impact.py`, `response.py`, `profile.py` | The action registry, mission impact and simulation, the checked comparison, and the analysis profile |
| `grant.py`, `executor.py`, `control.py`, `operations.py` | Grant checks and the pinned policy digest, the Executor, the control transport (`docker compose exec`, the credential stays in the lab) and the read-only lookup |
| `read_tools.py`, `control_tools.py` | The capture-bound read tools and the grant-bound control tools on the dashboard's MCP server |
| `topology.py` | The lab's map |
| `contract/` | The lab's contract, vendored at the pinned tag with `SOURCE.json` |

[warehouse-integration.md](warehouse-integration.md) describes the lab's side.
