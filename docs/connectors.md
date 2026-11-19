# Connectors

How the agent reaches a system, and how to add one. The agent's core (`product/`, the dashboard
and MCP server in `webapp/`) knows no system: everything it does with one goes through a
**connector**, an object that implements the `Connector` protocol in
[`product/integration.py`](../product/integration.py) (decision D15). The warehouse lab's connector
is [`integrations/warehouse/connector.py`](../integrations/warehouse/connector.py); a small
synthetic kiosk, [`tests/fake_connector.py`](../tests/fake_connector.py), runs through the same
core in the tests to prove the core needs nothing else.

## Choosing the connector

`product/registry.py` builds the configured connector by name. The built-in table maps
`warehouse` to `integrations.warehouse.connector:WarehouseConnector`; a dotted path
`module:Class` loads another. The dashboard and the watch get the connector they are handed, and
`tests/test_product_boundary.py` fails if any module under `product/` or `webapp/` imports
`integrations.*`.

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
| Identity | `id`, `title`, `policy_id`, `baseline_id`, `catalog`, `describe(scan, problem)` | Names the system in proposals (`mode`), the audit and the dashboard |
| The watch's scan | `scanner()`, `reader()`, `reviewed_baseline()`, `baseline_view()`, `classify(event, view)`, `applied_controls()`, `own_controls()`, `contained()`, `read_problem()`, `business_count()`, `problem_kinds`, `transient_problems`, `repair_rules`, `wording` | The model-free scan every few seconds: new events, the rule each matches (rules are reviewed data, `product/detection/rules.py`), the containment echo that needs no analysis, and the watch's own sentences |
| Counters | `metric_scope()`, `metric_ignore()`, `describe_series()`, `metric_limits(baseline)` | The anomaly detector (`product/detection/anomaly.py`): which series to learn and judge, which labels mark a control's effect, how to word a series, and the reviewed hard limits |
| Evidence | `capture(minutes, end=, anomalies=)`, `decision_capture()`, `references()`, `evidence_client()`, `proposal_current()`, `pinned_policy()`, `proposal_effect()` | One consistent capture bound by a digest, with the watch's anomalies frozen into it; Monitor's and Decision's read-only MCP view of it; whether a waiting proposal still holds |
| Authority and execution | `grant_checks()`, `executor(grants, journal, before_write=)`, `lookup(operation)`, `control_tool_call()`, `register_tools(mcp)`, `live_executions()`, `restore_candidates()` | The connector's half of every grant, the executor that applies and verifies one control (calling `before_write` immediately before each write), the read-only reconciliation of an unsettled operation, and what would bring the system back to normal |
| Presentation | `flagged_rows()`, `topology()`, `map_view(...)` | The dashboard's map: the system's parts and paths, and their state now and after approving the waiting proposal |

The analysis profile a capture carries (`evidence.profile`; for the warehouse,
`integrations/warehouse/profile.py`) tells Monitor and Decision what they need about the system:
the model instructions, the comparable actions and their exact targets, the policy and baseline
IDs, the checked comparison, and the system's own rules for a proposal.

## Adding a system

1. **Write the contract first.** The routes the agent may read, their shapes, the events and
   counters, and the controls with their exact targets. Keep scenario names and expected answers
   out of everything the agent reads.
2. **Write a reviewed reference.** A baseline (with its detection rules and any `metric_limits`), a
   response policy (allowed actions, which need approval, autonomy limits if any) and the records
   Monitor and Decision may cite. Pin the policy's digest in the connector's grant checks.
3. **Implement the connector** in `integrations/<system>/`, delegating to modules beside it the way
   the warehouse does. Start from `tests/fake_connector.py`: it implements every member in a few
   lines.
4. **Register it** in `product/registry.py` or name it by dotted path.
5. **Test it offline**: run the system in process if you can (the warehouse vendors its lab under
   `tests/fixtures/`), add it to `tests/test_connectors.py`'s parametrized tests, and give each
   detection rule, control and verification its own test. The boundary test must still pass.

## The warehouse connector

| Module | Role |
| --- | --- |
| `connector.py` | The protocol, over the modules below |
| `adapter.py` | Strict read adapter: fixed GET routes on the loopback read port, every shape validated |
| `watch.py`, `rules.py`, `metrics.py` | The scanner, the rules' checks and default pack, and the counters the detector judges |
| `actions.py`, `impact.py`, `decision.py`, `profile.py` | The action registry, mission impact and simulation, the checked comparison, and the analysis profile |
| `grant.py`, `executor.py`, `control.py`, `operations.py` | Grant checks and the pinned policy digest, the Executor, the control transport (`docker compose exec`, the credential stays in the lab) and the read-only lookup |
| `read_tools.py`, `control_tools.py` | The capture-bound read tools and the grant-bound control tools on the dashboard's MCP server |
| `topology.py` | The lab's map |
| `contract/` | The lab's contract, vendored at the pinned tag with `SOURCE.json` |

[warehouse-integration.md](warehouse-integration.md) describes the lab's side.
