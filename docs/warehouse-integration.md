# Warehouse lab integration

The warehouse lab lives in the `warehouse/` folder of
[bounded-response-docker](https://github.com/andrewhe6/bounded-response-docker),
the repository that holds both applications; it was split out of
`environments/docker_demo/` in P1.2. Its `warehouse/contract/` folder specifies
the lab's API (warehouse API version 3, contract 3.2.0). This page holds the notes for agent
developers that used to sit in the lab's README: what the agent may call, how it handles
the credential and the run ID, and how the Executor verifies a response. The agent reaches the lab
through its connector, `integrations/warehouse/` ([connectors.md](connectors.md)).

**Through the agent contract (lab 3.2.0).** The lab can also be reached through the contract
connector: started with `docker compose --profile agent-contract up`, it runs an adapter that serves
the [agent contract](contracts/agent-contract-v1/README.md) on `127.0.0.1:8769` and sends controls
and verification steps with a scoped identity of its own, which reaches `/control` and the
`helper`, `reconcile` and `orders` steps only; the lab's own credential never reaches it. The
agent's `[contract]` table then names `system = "warehouse"`, `read_url = "http://127.0.0.1:8769"`,
`control_via = "exec"` with this folder as `exec_dir`, `exec_service = "adapter"` and
`exec_program = "contract-control"`, and the agent runs `manifests/warehouse/`, the warehouse
connector's model as reviewed data. Both connectors give the same answers
(`tests/warehouse/test_warehouse_through_contract.py`); the warehouse's own connector stays the default.

The agent repo holds no lab code. P1.3g removed its frozen copy, `environments/docker_demo/`;
the offline tests run the vendored lab in `tests/fixtures/warehouse_lab/` through
`tests/support/lab_fixture.py`. Change the lab
only in bounded-response-docker.

Start the lab from the `warehouse/` folder of a bounded-response-docker
checkout, as [demo.md](demo.md) says.
The agent finds it through the private `integrations.toml` in `~/.bounded-response-conf/` or
the folder `BRA_CONFIG_DIR` names (template: `config/integrations.example.toml`, loader:
`product/integration_settings.py`):

- `read_url` is the lab's read listener, loopback only, default
  `http://127.0.0.1:8765`. Every agent read uses it.
- `lab_dir` is the clone's `warehouse/` folder. The control transport runs
  `docker compose exec` from it, and refuses to run if it is unset or its
  `compose.yaml` doesn't declare `name: warehouse-demo`. The Executor checks
  this before it spends a grant.
- `contract` names the lab contract MAJOR this agent build speaks.

## Provenance

| Item | Value |
| --- | --- |
| Lab repository | `andrewhe6/bounded-response-docker`, folder `warehouse/` |
| Lab commit for agent commit `cb27139` | `6ac60dbb3f6874ac07ce03c7d19bbae5f470d985`, the subtree split of `environments/docker_demo` at agent `main` `2e5776f`; its files then moved from the repository root into `warehouse/` |
| Releases | `warehouse-v1.0.0` (lab commit `0256c2b`, 2026-11-10), with lab code byte-identical to `cb27139`; `warehouse-v1.0.1` (lab commit `af45c40`) adds only the `verify.py --local` fix; `warehouse-v2.0.0` (lab merge commit `0980d1a`, lab #6, 2026-11-12; tagged and released 2026-11-13) adopts lab gaps G1, G2 and G4 as contract version 2; `warehouse-v2.1.0` (lab commit `7adb097` on the lab's `andrew-changes` branch, 2026-11-13) adds the six response controls, `GET /controls` and the `reconcile` step as contract 2.1.0; `warehouse-v2.1.0` and `warehouse-v2.2.0` (the repair and event paging) were published on 2026-11-15. `warehouse-v3.0.0` (the living lab: seven services, ambient traffic on `GET /components`, three new attacks and the operator console) is tagged on the merge of the lab's MVP pull request; `warehouse-v3.1.0` (lab PR #10, merge `a3ec880`, 2026-11-18) adds labeled counters on `GET /metrics` and the `siphon` attack |
| Contract | The lab's `warehouse/contract/`, vendored at [integrations/warehouse/contract](../integrations/warehouse/contract/README.md) with its `SOURCE.json`. The agent's earlier copy, [contracts/warehouse-v1](contracts/warehouse-v1/README.md), is superseded |
| Test fixture | The lab's `warehouse/service.py`, `components.py` and `traffic.py` (contract 3.1.0), vendored at `tests/fixtures/warehouse_lab/` from the same commit; offline tests run them in process through `tests/support/lab_fixture.py`, and ambient business traffic advances only when a test calls its `tick()`. No application module imports them |

**Line endings.** The lab repo pins LF line endings, and its contract lists LF
SHA-256 values with git blob IDs. The vendored copies (C2a, C5a) pin LF bytes in
their `SOURCE.json` and are marked `eol=lf` in `.gitattributes`, so the hash-match
test holds on a Windows checkout with `core.autocrlf=true`. The W01–W09 manifest
still holds the CRLF values of such a checkout.

## What the agent may call

The contract's "What the agent may call" table (contract 3.1) is the rule:

- Investigation and Response, through read-only tools: `GET /events?limit=100&after=0`,
  `/health`, `/rules` and `/controls`, and the anomalies the analysis froze into
  its capture (never `/metrics` itself).
- The automatic watch, every 5 seconds whenever the server runs:
  `GET /ready`, `/health`, `/controls`, `/components`, `/metrics` and the event
  pages, through the same read-only adapter. `/metrics` is read strictly: the exact
  key sets, the bound run, the series and label values this build knows, and at
  most 256 series; anything else fails closed. The setup checker
  (`dev/check_setup.py`) reads the same routes once, plus `/rules`.
- Reconciliation after a restart (`integrations/warehouse/operations.py`): the
  same reads, never a write.
- The Executor: those reads, with the `run_id` guard on `/events`, plus `/ready`.
  Under a grant only, `POST /control` with one of the registry's ten pairs, each
  with its one exact target:

  | Control | Reversal | Target |
  | --- | --- | --- |
  | `restrict_network_flow` | `allow_network_flow` | `workstation-07/warehouse-helper>archive.example.test` |
  | `block_one_destination` | `unblock_one_destination` | `archive.example.test` |
  | `disable_account` | `enable_account` | `svc-warehouse-helper` |
  | `activate_backup` | `restore_primary` | `order-intake` |
  | `isolate_workstation` | `reconnect_workstation` | `workstation-07` |

  and `POST /operator/step` with `helper`, `reconcile` or `orders` as a
  verification probe.

Everything else is refused before sending: reset, authorize, fault, traffic, the
steps `bulk`, `stager`, `drop` and `compromise`, `/internal/*` and the lab's
operator console. The lab's internal peer routes are never agent tools, and must never
be exposed through MCP or the dashboard. Operator actions (scenario, reset, fault)
stay in the lab's own CLI.

## The agent's MCP tools

The dashboard's MCP server (`/mcp` on the dashboard port, loopback only) offers the
course description's tools. Investigation and Response get only the read tools, through a
capture-bound client; no model ever holds a control tool or a grant.

- **Read** (`integrations/warehouse/read_tools.py`, each bound to a server-held capture ID where it
  reads evidence): the `get_warehouse_*` evidence and reference reads,
  `get_response_policy`, `get_investigation_findings`, `get_mission_dependencies`,
  `verify_system_state`, `analyze_mission_impact`, `simulate_response` and
  `get_audit_log`.
- **Approval** (`integrations/warehouse/control_tools.py`): `request_operator_approval` records a
  pending request for the current proposal and never grants anything.
- **Control** (`integrations/warehouse/control_tools.py`): `block_network_flow` (`scope`
  `destination` or `flow`), `disable_account`, `isolate_endpoint`,
  `activate_backup_system` and `rollback_action`. Only the server's trusted code
  calls them, with the one-use grant it holds; without the matching grant a call
  is `denied` and changes nothing.

## The credential

The lab generates one runtime credential at boot, inside its `runtime` volume,
and rotates it when the coordinator restarts. It must never reach the host, the
dashboard, Investigation or Response tools, model prompts or traces.

- **R1 (today).** `warehouse_control.py` runs a constant program inside the
  `orders` container through `docker compose exec`. That program reads the
  credential in the container, so the credential never leaves it.
- **Later (P4.6, `warehouse-v1.1.0`).** An operator provisions a scoped adapter
  credential into the trusted adapter's memory through an operator-controlled
  channel.

Never mount the Docker socket into an agent container.

## The run ID

The lab's CLI (`demo.py`) looks up the current run automatically. That suits a
trusted operator only. An Executor must send the **approval-bound** run ID and
never substitute the latest one. `409 "Run is stale or reset is incomplete"`
means the approval is void for this run.

## Verifying a response and its reversal

A `200` from `/control` shows rule state, not a verified outcome. The Executor
checks fresh observations instead:

- Refuse to act unless `/ready` reports contract version 2.x and every run ID in
  `/ready.peers` equals the approval-bound run (G1, closed in contract v2). Also
  compare run IDs across `/health`, `/health.workstation` and `/rules`.
- Judge a control or a probe only by the events its response's `event_sequence`
  names (G2). The range must start at the fresh read taken just before the call
  and end at the read taken just after it; anything else is other activity, and
  the outcome is never verified.
- After a control, run its bounded probe steps, then confirm its own effect (for
  the block, the new request to the target was denied and logged and no new
  receiver receipt appeared) and, separately, that orders still advance with
  mission health healthy. Each action's checks are in the
  [action catalog](action-catalog.md). The probes go through the trusted control
  path; agent reads stay read-only.
- Verify a reversal's restored request path separately from mission health. If
  an unrelated fault persists, report that condition and leave it for the
  operator's fault clear or reset. Never claim that a rollback restored mission
  health when it didn't.
- Reconcile a lost `/control` response from the `control_changed` event plus a
  rules read-back. Never resend blindly.

`integrations/warehouse/executor.py` implements these checks (`probe` and `recover`). Before each
control write it calls the core's `before_write` hook, so the write is journaled as dispatched,
under the writer lease, before it is sent. Its
exact checks and verdicts are defined in the test-only
[response verification contract](../tests/warehouse_evaluation/response_verification_contract.md).

## Counters and anomalies (contract 3.1.0)

`GET /metrics` carries labeled cumulative counters of all the lab's work, ambient and step alike:
`gateway_requests_total` and `gateway_bytes_total` per flow and outcome (modeled sizes: reconciler
8 KiB, report-builder 16 KiB, helper 256 KiB, archive-sync 2 MiB, a siphon batch 1 MiB),
`process_runs_total`, `inventory_rows_read_total`, `orders_total` per station and outcome, and
`control_denials_total`. `integrations/warehouse/metrics.py` tells the core's anomaly detector what
to judge: a new or spiking upload flow, a new or spiking stock reader, and a lane whose orders
stopped (a note). Denied and failed outcomes are a control's effect and are never judged. The
reviewed baseline's `metric_limits` holds L1, the reconciler's archive uploads above 1 MiB a minute.

The `siphon` attack is the approved `inventory-reconciler`, on its approved flow, uploading six
1 MiB batches: no event rule matches it, and only the counters show it. The agent answers it with a
proposal to block the archive, which needs approval (matrix row MX-10).

