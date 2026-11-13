# Bounded Response Agent

An educational demo of a bounded response agent. A Monitor model investigates
synthetic evidence, a Decision model proposes one bounded response, and a
deterministic Executor applies it only after a person approves. Everything is
synthetic: nothing here touches a real system.

## Quick start

You need Python 3.14, Git, and Docker Desktop running Linux containers, with
ports 8000, 8765 and 8766 free. The commands are for PowerShell on Windows.
Before your first analysis, [configure the model](#configure-the-model) once.

1. Clone both repositories side by side, the lab at its pinned tag (see
   [Connect the warehouse lab](#connect-the-warehouse-lab)):

   ```powershell
   git clone https://github.com/andrewhe6/bounded-response-agent.git
   git clone --branch warehouse-v2.1.0 https://github.com/andrewhe6/bounded-response-docker.git
   ```

2. Install the agent:

   ```powershell
   Set-Location bounded-response-agent
   py -3.14 -m venv .venv
   .venv\Scripts\python.exe -m pip install -r requirements.txt
   ```

3. Start the warehouse lab and prepare a run:

   ```powershell
   Set-Location ..\bounded-response-docker\warehouse
   docker compose up -d --build --wait --wait-timeout 90
   docker compose exec -T orders python demo.py scenario suspicious
   ```

4. Start the dashboard, then open <http://127.0.0.1:8000>:

   ```powershell
   Set-Location ..\..\bounded-response-agent
   .venv\Scripts\python.exe server.py
   ```

5. In the dashboard, set **Monitor mode** to **Docker warehouse: six
   alternatives** and **Review window** to **10 minutes**, then click **Analyze
   current run**. Monitor and Decision take a minute or two. Decision compares
   the six alternatives and proposes one. If it proposes a control, click
   **Approve and execute: …** (the button names the action); the Executor
   applies it and shows its verification. You can instead choose another
   eligible alternative from the comparison table, or reject the proposal.

6. To stop, press Ctrl+C in the server window, then stop the lab:

   ```powershell
   Set-Location ..\bounded-response-docker\warehouse
   docker compose down --volumes
   ```

## Connect the warehouse lab

The agent works with one release of the warehouse lab, pinned here:
**`warehouse-v2.1.0`**. Clone the lab at that tag, as the Quick start does. The
lab's `main` branch can be ahead of the agent: a lab release that changes the
contract needs a matching agent change before the pin moves.

Tell the agent where the lab is, once. From the agent folder:

```powershell
$conf = Join-Path $HOME '.bounded-response-conf'
New-Item -ItemType Directory -Force $conf | Out-Null
Copy-Item config\integrations.example.toml (Join-Path $conf 'integrations.toml')
notepad (Join-Path $conf 'integrations.toml')
```

Set `lab_dir` to the full path of the lab clone's `warehouse/` folder. The
Executor refuses every approved control until `lab_dir` names a folder whose
`compose.yaml` declares the `warehouse-demo` project; reads work without it.

## Configure the model

Monitor and Decision call an OpenAI-compatible model gateway. Their settings
live outside the repository, in `.bounded-response-conf` in your user profile:

```powershell
$conf = Join-Path $HOME '.bounded-response-conf'
New-Item -ItemType Directory -Force $conf | Out-Null
$settings = Join-Path $conf 'overrides.toml'
if (-not (Test-Path $settings)) { Copy-Item config\overrides.example.toml $settings }
notepad $settings
notepad (Join-Path $conf 'llm_gateway_key.txt')
```

In `overrides.toml`, set `model` and `base_url` for your gateway and keep the
other keys; all eight are required. `max_api_rounds` limits the model calls
per stage. In `llm_gateway_key.txt`, paste the API key on one line by itself and
save. The key is read only when a run starts, never copied into the project,
and never shown in the dashboard. Keep `mcp_server_url` on loopback.

## Run the tests

```powershell
.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
```

The tests are offline: no model calls, no Docker. If Windows reports an
inaccessible pytest temp directory, add
`--basetemp "runtime/pytest-$([guid]::NewGuid())"`. CI runs the same suite on
the team's self-hosted runner only; see [docs/ci-runner.md](docs/ci-runner.md).

## Other ways to use it

- **Reporting demo (no Docker).** The dashboard's **Workstation console**
  simulates a reporting workstation in process. Click a scenario button such
  as **Unusual activity**, keep **Monitor mode** on **Reporting demo**, then
  click **Run Monitor**, **Run Decision**, **Approve proposal** and **Run
  Executor**. **Reset** restores every synthetic control.
- **Other warehouse runs.** Replace `scenario suspicious` with `normal`,
  `benign_bulk` or `verification_failure`; the lab's README explains each.
  Each scenario starts a new run, which invalidates any pending proposal.
- **Roll back a verified action.** A verified control stays in effect. In the
  Executor panel, click **Request rollback**, check the exact reversal, then
  approve it; the Executor applies the reversal and verifies the restored path
  and the mission separately. A trusted operator can also undo a control from
  the lab's `warehouse/` folder, for example
  `docker compose exec -T orders python demo.py control unblock_one_destination`
  (the reversals are `allow_network_flow`, `unblock_one_destination`,
  `enable_account`, `restore_primary` and `reconnect_workstation`).
- **Another port.** Add `--port 8001` to `server.py`. The MCP endpoint is
  `/mcp` on the same port.

## How it works

1. **Monitor** reads the current run's evidence and reviewed reference data
   through read-only MCP tools, then writes a report. The application rejects
   invented citations, stale evidence and malformed output.
2. **Decision** independently rereads the evidence and the reviewed response
   policy, reads the mission-impact analysis and simulation of every
   alternative through MCP, and proposes one exact action and target with its
   mission impact and uncertainties. The application checks the choice.
3. **You review** the proposal, or choose another eligible alternative.
   Approval creates a one-use, short-lived grant bound to that exact proposal,
   run, evidence and policy digest. The model and the browser never see the
   grant.
4. **The Executor**, which is deterministic, rechecks everything, applies only the
   approved control through its MCP control tool, and verifies the result with
   fresh observations. It reports the control's effect and mission health
   separately, and makes at most one automatic rollback attempt.
5. **Rollback.** You can approve the rollback of a verified action; it gets its
   own one-use grant and its own verification.

In warehouse mode Decision compares six alternatives, least disruptive first:
`continue_monitoring`, `restrict_network_flow` (only the helper's flow to the
archive), `block_one_destination` (`archive.example.test`), `disable_account`
(`svc-warehouse-helper`), `activate_backup` (order intake moves to
`backup-station-01`) and `isolate_workstation` (`workstation-07`). Every one
except monitoring needs approval. Isolation is refused while order intake runs
on `workstation-07`; it is allowed only after the backup is active. The
dashboard warns when a less disruptive eligible alternative would also stop the
activity. Missing, truncated or changed evidence produces a limitation instead
of an action.

The MCP server exposes the course description's tools: investigation findings,
mission dependencies, response policies, system state, impact analysis and
simulation, approval requests and the audit log (read tools), plus the
firewall, identity, endpoint-isolation, backup and rollback controls. Monitor
and Decision get read-only tools only; only the server's trusted code calls a
control tool, with the grant it holds.

| Path | Contents |
| --- | --- |
| `server.py`, `dashboard.html` | Dashboard and MCP server, loopback only |
| `monitor.py`, `decision.py` | Monitor and Decision, for both modes |
| `executor.py`, `environment.py`, `scenarios/` | Reporting demo Executor and its simulated workstation |
| `warehouse_*.py` | Warehouse evidence reads, action registry, impact analysis, comparison, grants, MCP tools, control and Executor |
| `reference/` | Reviewed reference data and policies |
| `runtime/` | Accepted reports and audit log, as JSONL (not in Git) |
| `tests/` | Offline test suite |

## Limitations

- Model conclusions are opinions; the application enforces policy, scope and
  evidence, and no rule here proves malicious intent.
- The lab's read API returns a 100-event tail of 256 retained events, and its
  process telemetry is modeled.
- Proposals, grants and traces live in server memory. A crash can interrupt
  verification, so inspect the lab before acting again.

## More documentation

- [docs/design.md](docs/design.md): detailed behavior of every part.
- [docs/warehouse-integration.md](docs/warehouse-integration.md): how the agent
  connects to the lab.
- [docs/action-catalog.md](docs/action-catalog.md) and
  [docs/threat-model.md](docs/threat-model.md): actions, tiers and threats.
- [docs/contracts/](docs/contracts/integration-interface.md) and
  [docs/decisions/](docs/decisions/0001-repositories.md): interfaces and decisions.
- [CHECKLIST.md](CHECKLIST.md): the project plan's progress.
- [AGENTS.md](AGENTS.md): rules for coding agents and reviewers.
