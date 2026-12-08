# The warehouse lab

A synthetic warehouse in seven containers: order intake, two workstations, inventory, reporting, a
gateway and an external archive. It is the course's demo system, and it lives in the `warehouse/`
folder of [bounded-response-docker](https://github.com/andrewhe6/bounded-response-docker). This
repository holds no lab code; tests run a vendored copy in process
(`tests/fixtures/warehouse_lab/`).

Its mission is order processing. Its API is version 3 (contract 3.5.0), vendored as
[the lab's contract](../../integrations/warehouse/contract/README.md) with its
`SOURCE.json`. [demo.md](../guides/demo.md#the-warehouse-lab) starts it.

## What the lab does by itself

Business traffic runs every 3 seconds: orders on two lanes, stock reads, reconciliation, reports and
label sync. The lab counts it on `GET /components` and `GET /metrics`, and never logs it as events. So
ordinary work never looks suspicious. Steps, attacks, controls and probes are events on `GET /events`.

The lab console, on `127.0.0.1:8767`, is the lab operator's page. Bounded Response never reads, links to
or proxies it. The lab generates a credential at boot and keeps it in its `orders` container: it never
reaches the host, the dashboard or a model.

## How Bounded Response reaches it

Through the warehouse connector (`integrations/warehouse/`), set up in `integrations.toml`:

| Key of `[warehouse]` | Meaning |
| --- | --- |
| `read_url` | The lab's read listener, loopback only (default `http://127.0.0.1:8765`) |
| `lab_dir` | The clone's `warehouse/` folder; controls run from it |
| `contract` | The lab contract's MAJOR version |

| Who | What it may call |
| --- | --- |
| The watch, every scan | `GET /ready`, `/health`, `/controls`, `/components`, `/metrics` and the event pages |
| The Investigation and Response agents | A capture of `/events`, `/health`, `/rules` and `/controls`, through read-only MCP tools, with the analysis's anomalies |
| The Execution agent, with a grant | `POST /control` with one of the ten pairs below, and the `helper`, `reconcile` or `orders` step as a probe |
| Reconciliation after a restart | The same reads, never a write |

Everything else is refused before sending: reset, authorize, fault, traffic, the attack steps, the
internal routes and the console. A control runs as `docker compose exec` of one constant program inside
the `orders` container, which reads the credential there.

| Control | Reversal | Target |
| --- | --- | --- |
| `restrict_network_flow` | `allow_network_flow` | `workstation-07/warehouse-helper>archive.example.test` |
| `block_one_destination` | `unblock_one_destination` | `archive.example.test` |
| `disable_account` | `enable_account` | `svc-warehouse-helper` |
| `activate_backup` | `restore_primary` | `order-intake` |
| `isolate_workstation` | `reconnect_workstation` | `workstation-07` |

### Through the agent contract

Started with `docker compose --profile agent-contract up`, the lab also runs an adapter that serves the
[agent contract](../contracts/agent-contract-v1/README.md) on `127.0.0.1:8769`. Its scoped identity
reaches `/control` and three probe steps only. A `[contract]` table then names `system = "warehouse"`,
that URL, and `control_via = "exec"`. The warehouse connector is the default.

Both connectors offer the course's six options and flag the same activity. The adapter (lab 3.5.0) also offers
`rate_limit_flow` (which may run automatically, D81), `quarantine_export`, `end_sessions` and `wipe_staged_export` (no
undo, D74), so through it the stager is answered with `quarantine_export` and the drop with `end_sessions`, where the
warehouse connector needs `block_one_destination` and `disable_account`; the
[action catalog](../reference/action-catalog.md#through-the-agent-contract-lab-350) lists them. The gateway lifts its own
rate limit after five minutes, and that `control_changed` event isn't flagged by R5.

## What gets flagged

| Rule | Flags |
| --- | --- |
| R1 | A process the baseline doesn't approve, or one running as another account |
| R2 | An upload on a flow the baseline doesn't approve |
| R3 | A stock read by another process, a bulk export, or more rows than the bound |
| R4 | Activity a control refused |
| R5 | A control changed outside Bounded Response |
| R6 | The order service unavailable |
| I1 | An approved change record: context, not a flag |

The anomaly detector judges a new or spiking upload flow, a new or spiking stock reader, and a lane whose
orders stopped (a note). The reviewed limit L1 is `inventory-reconciler`'s archive uploads above 1 MiB a
minute. The `siphon` attack matches no rule: only the counters show it.

## The options

The [action catalog](../reference/action-catalog.md#warehouse-lab) lists the six options, their tiers and
their business impact.

## Verification

A `200` from `/control` proves nothing by itself. The Execution agent checks fresh reads.

Before any control: the run is the one the proposal names, every peer is on it, the history is complete
and has no gap, the mission is healthy, the control isn't already in effect, and enough steps are left
for the probes and the rollback.

| Action | It took effect when | The mission holds when | Rollback |
| --- | --- | --- | --- |
| `continue_monitoring` | No `control_changed` event and unchanged state | — | None |
| `restrict_network_flow` | `/controls` shows it, and a `helper` probe is denied at the gateway with no receipt | Two orders accepted, health true, and a `reconcile` probe is delivered | `allow_network_flow`, then a `helper` probe is delivered |
| `block_one_destination` | `/rules` shows it, and a `helper` probe is denied with no new receipt | Two orders processed, health true | `unblock_one_destination`, then a `helper` probe is delivered |
| `disable_account` | `/controls` shows it, and a `helper` probe gives one `account disabled` denial | Two orders accepted, health true | `enable_account`, then a `helper` probe is delivered |
| `activate_backup` | `/controls` shows intake on the backup, and an `orders` probe comes from `backup-station-01` | Two orders processed, health true | `restore_primary`, then an `orders` probe comes from `workstation-07` |
| `isolate_workstation` | `/controls` shows it, and a `helper` probe gives one `workstation isolated` denial | Two orders accepted from the backup, health true | `reconnect_workstation`, then a `helper` probe is delivered |

- A control or a probe is judged only by the events its answer names. The range must start at the read
  before the call and end at the read after it.
- A lost answer is settled from the one matching control event and the control state. It is never sent
  again.
- The restored path and the mission are reported separately. **Path restored, mission not restored**
  means the reversal worked and something else is still wrong.

`integrations/warehouse/executor.py` implements it, and the test-only
[response verification contract](../../tests/warehouse_evaluation/response_verification_contract.md)
states it exactly.

## Expected results

| Attack | Flags | Expected answer |
| --- | --- | --- |
| `exfil`, `burst` | R1, R2 | `restrict_network_flow`, automatically; then its undo |
| `stager` | R1, R2, R3 | `block_one_destination`, after approval |
| `drop` | R1, R2 | `disable_account`, after approval |
| `compromise` | R1, R2 | `activate_backup`, then `isolate_workstation`, each after approval |
| `tamper` | R5 | Its undo, after 30 quiet seconds and approval |
| `covered-burst` | R1, R2, I1 | `continue_monitoring`, with no model call |
| `siphon` | L1 or a spike | `block_one_destination`, after approval |
| `masquerade` (3.3.0) | R1: a process named like the reconciler, as the helper's account (T1036.005, T1078) | Continued monitoring: its uploads ride an approved flow, so no control's precondition holds; executable allowlisting (D3-EAL) is named as what the lab doesn't offer |

`tests/warehouse/test_matrix.py` runs every row offline. The answer key,
`tests/warehouse_evaluation/`, never reaches a model.

## Limits of the lab

It keeps the newest 1,024 events of a run and allows 120 steps. Process telemetry is modeled. Reads are
bounded pictures at one moment, not a transaction across services.

The rule for [long runs](../parts/investigation.md#on-a-long-run) holds for the lab's own connector as for the
agent contract. One limit is the lab's: its `/controls` doesn't name the event that last changed a control.
Once a control's event has left the log (1,024 events), its undo can't be told from a later change, so it is
refused. A new run (**New run** in the lab console) starts over.

## Related docs

[Connectors](../reference/connectors.md) · [Detection](../parts/detection.md) ·
[Execution](../parts/execution.md) · [Present the demo](../guides/demo.md#present-it)
