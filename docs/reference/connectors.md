# Connectors

How Bounded Response reaches a system, and how to add one. Its core (`product/`, and the dashboard
and MCP server in `webapp/`) knows no system. Everything it does with one goes through a
**connector**: an object that implements the `Connector` protocol in
[`product/integration.py`](../../product/integration.py).

Two connectors ship with it:

| Connector | Package | For |
| --- | --- | --- |
| Contract | `integrations/contract/` | Any system that serves the [agent contract](../contracts/agent-contract-v1/README.md), described by a manifest |
| Warehouse | `integrations/warehouse/` | The warehouse lab, through its own API |

A small synthetic kiosk, [`tests/support/fake_connector.py`](../../tests/support/fake_connector.py),
runs through the same core in the tests. It proves that the core needs nothing else.

## Choosing the connector

The private `integrations.toml` holds exactly one connector table, named for the connector it
configures, beside the core's own `[watch]` and `[detection]` tables
([settings.md](settings.md)). `product/registry.py` builds the connector that the table names; with no
settings file it builds the warehouse connector. The core never reads the connector table's keys.

The registry looks in three places, in order:

1. **Built in**: the two connectors above.
2. **Registered** at run time with `registry.register(name, "module:Class", setup="module:Class")`.
3. **Plugins**: an installed package's entry points in the group `bounded_response.connectors` (the
   connector) and, optionally, `bounded_response.setup` (its setup hooks). A plugin never takes a
   built-in or registered name.

Every connector declares the interface it implements, `interface = 2`. The registry refuses an unknown
connector, one built for another interface, and one that doesn't implement the protocol. Nothing under
`product/` or `webapp/` imports `integrations.*`; `tests/repository/test_product_boundary.py` fails
otherwise.

## Setup hooks

The setup check and `dev/demo.py` run before the packages are installed. So a connector's setup hooks
(`ConnectorSetup`) load with the standard library alone:

| Member | What it does |
| --- | --- |
| `id` | The connector's name |
| `settings(table, base)` | Validates the connector's table; `ValueError` says what is wrong |
| `checks(live=)` | The connector's own setup checks, read-only; with `live`, the running system too |
| `launcher()` | How `dev/demo.py` starts, stops and describes the system, or None |

## The rules every connector follows

- **No authority.** No member issues, holds or returns a grant, and none sees the model. The executor
  consumes a grant through the authority it is handed, immediately before its one write.
- **No secrets cross the interface.** Results carry validated fields and bounded identifiers, never
  raw response bodies, exception text or headers.
- **Fail closed.** A fact the connector can't establish is reported as not established.
- **Expected conditions are values.** Rejections, stale evidence and an unready system come back as
  results.
- **Tiers come from the policy.** The catalog says what exists, never who may run it.
- **Never resend.** An unsettled operation is answered by `lookup`, which only reads.

## The members

| Group | Members | What the core does with them |
| --- | --- | --- |
| Identity | `id`, `interface`, `title`, `policy_id`, `baseline_id`, `catalog`, `describe(scan, problem)`, `system_key()` | Names the system in proposals, the audit and the dashboard; `system_key()` names the writer lease and the system lock |
| The scan | `scanner()`, `reader()`, `reviewed_baseline()`, `baseline_view()`, `classify(event, view)`, `applied_controls()`, `own_controls()`, `contained()`, `read_problem()`, `business_count()`, `problem_kinds`, `transient_problems`, `repair_rules`, `wording` | The watch's scan: new events, the rule each matches, the echo, and the watch's sentences |
| Counters | `metric_scope()`, `metric_ignore()`, `describe_series()`, `metric_limits(baseline)` | The anomaly detector: which series to judge, which labels mark a control's effect, how to word a series, and the reviewed limits |
| Flows and the map | `flow_evidence(events, metrics, runtime)`, `pinned_map()` | The flow graph, and the system's pinned map |
| Evidence | `capture(minutes, end=, anomalies=, carried=)`, `carry(notes, scan)`, `response_capture()`, `references()`, `evidence_client()`, `proposal_current()`, `pinned_policy()`, `proposal_effect()` | One consistent capture bound by a digest; the agents' read-only view of it; whether a waiting proposal still holds |
| Authority and execution | `grant_checks()`, `executor(grants, journal, before_write=)`, `lookup(operation)`, `control_tool_call()`, `register_tools(mcp)`, `live_executions()`, `restore_candidates()` | The connector's half of every grant, the executor, the read-only lookup, and what could be undone or repaired |
| Presentation | `flagged_rows()`, `topology()`, `map_view(...)` | The dashboard's map |

The analysis profile that a capture carries (`evidence.profile`) tells the Investigation and Response
agents what they need about the system: the instructions, the event IDs a report may cite, the options
and their exact targets, the policy and baseline IDs, the comparison, and the system's own rules.

The core and the dashboard name no system. Whatever the page shows about one comes from `describe()`:
the business count's name, the mission in one sentence, and plain words for its actions, preconditions,
rules and business functions.

## The contract connector

A system that serves the agent contract needs no connector of its own. The `[contract]` table names the
system and where it listens; its manifest and reference say what Bounded Response knows about it. An
unpinned manifest observes only.

- Every answer is checked against the contract's schema and the run (`client.py`).
- The manifest's format is in `integrations/contract/manifest.py`. It states as data what a coded
  connector would compute: the units of suspicious activity, each action's effect and verification
  probe, the mission and each business function, plans (`requires`) and covering changes.
- It reads systems on contract 1.0.0 to 1.5.0 alike. 1.1.0 adds targeted and temporary controls, standard
  events, and systems with no control; 1.2.0 declared protected targets; 1.3.0 four kinds that always need
  approval; 1.4.0 a read of `/events` that waits; 1.5.0 changes with no undo
  ([the contract's versions](../contracts/agent-contract-v1/README.md#versions)).
- Its flows come from the same model (`flows.py`), so a flow that no unit covers isn't in the graph.
- A pinned map beside the manifest reaches the comparison, the impact tool and the grant check alike.

Three systems run through it with a pinned manifest and an offline matrix: the
[document portal](../systems/portal.md), the [sign-in app](../systems/signin.md), and the
[warehouse lab](../systems/warehouse.md#through-the-agent-contract) through its adapter.
`tests/warehouse/test_warehouse_through_contract.py` holds both connectors to the same flags, the same
comparison and the same answers.

## The warehouse connector

| Module | Role |
| --- | --- |
| `connector.py` | The protocol, over the modules below |
| `settings.py`, `setup.py` | The `[warehouse]` table, and the setup hooks |
| `reference.py`, `labels.py` | The reference's own record checks, and the dashboard's words |
| `adapter.py` | Strict reads: fixed GET routes on the loopback read port, every shape validated |
| `watch.py`, `rules.py`, `metrics.py` | The scanner, the rules' checks and default pack, and the counters to judge |
| `flows.py` | Its flows for the flow graph |
| `actions.py`, `impact.py`, `response.py`, `profile.py` | The action registry, mission impact and simulation, the comparison, and the analysis profile |
| `grant.py`, `executor.py`, `control.py`, `operations.py` | Grant checks and the pinned policy digest, the executor, the control transport and the read-only lookup |
| `read_tools.py`, `control_tools.py` | The MCP tools: capture-bound reads, and grant-bound controls |
| `topology.py` | The lab's map |
| `contract/` | The lab's contract, vendored at the pinned tag with `SOURCE.json` |

## Adding a connector

1. **Write the contract first**: the routes to read, their shapes, the events and counters, and the
   controls with their exact targets. Keep scenario names and expected answers out.
2. **Write a reviewed reference**: a baseline with its rules and limits, a policy, and the records the
   agents may cite. Pin the policy's digest in the connector's grant checks.
3. **Implement the connector** in `integrations/<system>/`. Start from
   `tests/support/fake_connector.py`.
4. **Register it**: declare `interface = 2`, write its setup hooks, and add both to
   `product/registry.py` or publish them as entry points.
5. **Test it offline**: run the system in process if you can, and give each rule, control and
   verification its own test.

## Related docs

[Agent contract](../contracts/agent-contract-v1/README.md) · [Attach](../parts/attach.md) ·
[Layout](layout.md) · [Threat model](threat-model.md)
