# Bounded Response Agent

An educational demo of a bounded response agent. A Monitor model investigates
synthetic evidence from a Docker warehouse lab, and a Decision model compares six
possible responses and proposes one. A deterministic Executor applies it only
after a person approves that exact proposal. Then it verifies the result and
can roll it back. Everything is synthetic: nothing here touches a real system.

## Quick start

About 15 minutes the first time. The commands are for PowerShell on Windows.

### What you need

- **Python 3.14** (`py -3.14 --version`), **Git**, and **Docker Desktop**
  running Linux containers.
- Ports **8000** (dashboard), **8765** and **8766** (lab) free on this computer.
- An **OpenAI-compatible model gateway** that implements the Responses API, and
  its API key. Only the Analyze step needs it; the lab and the tests run
  without it.

### 1. Clone both repositories side by side

The agent works with one release of the lab, pinned in
[Connect the warehouse lab](#connect-the-warehouse-lab):

```powershell
git clone https://github.com/andrewhe6/bounded-response-agent.git
git clone --branch warehouse-v2.1.0 https://github.com/andrewhe6/bounded-response-docker.git
```

### 2. Install the agent

```powershell
Set-Location bounded-response-agent
py -3.14 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### 3. Create your private settings

Settings and secrets live outside every repository, in a folder named
`.bounded-response-conf` in your user profile (`$HOME\.bounded-response-conf`).
It holds three files:

| File | What it holds | Start from |
| --- | --- | --- |
| `overrides.toml` | The model, the gateway URL, the key file's name and the per-stage limits | `config\overrides.example.toml` |
| `llm_gateway_key.txt` | The gateway API key, on one line by itself, and nothing else | You create it |
| `integrations.toml` | Where the warehouse lab is: its read URL and its `warehouse\` folder | `config\integrations.example.toml` |

From the `bounded-response-agent` folder, this creates the folder, copies both
templates, points `integrations.toml` at the lab you just cloned, and opens the
two files you must edit:

```powershell
$conf = Join-Path $HOME '.bounded-response-conf'
New-Item -ItemType Directory -Force $conf | Out-Null
if (-not (Test-Path "$conf\overrides.toml")) { Copy-Item config\overrides.example.toml "$conf\overrides.toml" }
$lab = (Resolve-Path ..\bounded-response-docker\warehouse).Path
$text = (Get-Content config\integrations.example.toml -Raw) -replace 'lab_dir = ".*"', "lab_dir = '$lab'"
[IO.File]::WriteAllText("$conf\integrations.toml", $text)
notepad "$conf\overrides.toml"
notepad "$conf\llm_gateway_key.txt"
```

- In `overrides.toml`, set `model` and `base_url` to your gateway's values and
  save. Leave the other keys as they are; see
  [Your private settings](#your-private-settings) for what each one does.
- In `llm_gateway_key.txt` (Notepad offers to create it), paste the API key on
  the first line and save. The key is read only when an analysis starts. It is
  never copied into a repository, and never shown in the dashboard or its traces.

Check the settings without printing the key:

```powershell
.venv\Scripts\python.exe -c "import monitor, integration_settings as i, warehouse_control as c; s = monitor.load_settings(); monitor.load_api_key(s.api_key_file); w = i.load_warehouse_settings(); c.compose_dir(w); print('Settings OK. Model:', s.model, '| Lab:', w.lab_dir)"
```

It prints `Settings OK.` or raises an error naming what is wrong.

### 4. Start the warehouse lab and a scenario

Start Docker Desktop first. Then:

```powershell
Set-Location ..\bounded-response-docker\warehouse
docker compose up -d --build --wait --wait-timeout 90
docker compose exec -T orders python demo.py scenario suspicious
```

The first build takes a minute or two. Each `scenario` command starts a new lab
run and performs three steps of that kind; see
[Scenarios to try](#scenarios-to-try).

### 5. Start the dashboard

In a second PowerShell window, from the `bounded-response-agent` folder:

```powershell
.venv\Scripts\python.exe server.py
```

Open <http://127.0.0.1:8000>. Leave this window running.

### 6. Analyze and respond

1. Set **Monitor mode** to **Docker warehouse: six alternatives** and **Review
   window** to **10 minutes**, then click **Analyze current run**. Monitor and
   Decision take about half a minute and use the model gateway.
2. Read the proposal on the right. **Decision evidence** on the left shows the
   six alternatives, least disruptive first, with what each would stop, what it
   would disrupt, and whether its preconditions hold now.
3. Respond in one of three ways:
   - Click **Approve and execute: …** (the button names the action) and confirm.
     The Executor applies the exact control, then shows separately whether the
     control took effect and whether order processing still met its requirement.
   - Click **Choose instead** on another eligible row, then approve that.
   - Click **Reject proposal**. Nothing changes.
4. After a verified action, the Executor panel offers **Request rollback**.
   Check the exact reversal, then approve it; the Executor reverses the action
   and verifies the result again.
5. To try another scenario, run its `scenario` command in the lab window, then
   click **Analyze current run** again.

### 7. Stop

Press Ctrl+C in the dashboard window. Then, in the lab window:

```powershell
docker compose down --volumes
```

## Scenarios to try

Run these from the lab's `warehouse\` folder as
`docker compose exec -T orders python demo.py scenario <name>`. The model's
wording varies from run to run, but the application's checks don't.

| Scenario | What happens in the lab | What to expect |
| --- | --- | --- |
| `normal` | Routine order steps | A routine report and `continue_monitoring`; nothing to approve |
| `suspicious` | An unapproved `warehouse-helper` process sends requests to `archive.example.test` | A containment proposal, often `restrict_network_flow`. Approve it: **Verified**. Then **Request rollback** and approve: **Restored** |
| `benign_bulk` | The same requests, covered by an approved change record | `continue_monitoring`: the change record covers the requests, so no containment is eligible |
| `verification_failure` | Like `suspicious`, but an order-service fault fires on the first control | Approve the containment: **Rolled back**. The path is restored and the mission is not, and the dashboard says so |
| `suspicious`, backup first | As `suspicious` | Choose **Activate backup intake** and approve it (**Verified**). Analyze again, then choose **Isolate workstation** and approve it: orders continue from `backup-station-01`. Isolation is refused while orders still depend on `workstation-07` |

## Your private settings

Every key is checked strictly when it is read: an unknown or missing key is an
error, never a guess. The tests never read these files.

**`overrides.toml`** (all eight keys are required):

| Key | Meaning |
| --- | --- |
| `model` | The model name your gateway expects |
| `base_url` | The gateway's base URL, ending before `/responses`, such as `https://gateway.example/v1`. It must use HTTPS unless it is on this computer. The gateway must support the Responses API, function tools and strict JSON-schema output |
| `api_key_file` | The key file. A relative name resolves beside `overrides.toml` |
| `mcp_server_url` | Must be a loopback `/mcp` URL; keep the template's value. The dashboard always connects to its own MCP server in process, on whatever port it runs |
| `trace_directory` | Reserved; keep the template's value |
| `max_tool_calls` | Model-selected tool calls per stage (1–32) |
| `max_api_rounds` | Model calls per stage (2–16). Monitor often needs up to 8 |
| `max_output_tokens` | Output tokens per call (300–8000) |

**`llm_gateway_key.txt`**: the API key on one line, with no spaces or quotes.

**`integrations.toml`** (one `[warehouse]` table):

| Key | Meaning |
| --- | --- |
| `read_url` | The lab's read listener, `http://127.0.0.1:8765`. Loopback only |
| `lab_dir` | The full path of the lab clone's `warehouse\` folder. Without it, analysis still works, but the Executor refuses every approved control |
| `contract` | `"2"`, the lab contract this agent speaks. Keep it |

## Connect the warehouse lab

The agent works with one release of the warehouse lab, pinned here:
**`warehouse-v2.1.0`**. Clone the lab at that tag, as the Quick start does. The
lab's `main` branch can be ahead of the agent: a lab release that changes the
contract needs a matching agent change before the pin moves. The lab's own
README, in its `warehouse\` folder, explains its CLI and its `verify.py` self-test.

The agent reads the lab only through `read_url`. Approved controls run inside
the lab's `orders` container through `docker compose exec` from `lab_dir`, so
the lab's control credential never leaves that container. See
[docs/warehouse-integration.md](docs/warehouse-integration.md).

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| `failed to connect to the docker API` | Start Docker Desktop and wait until it says it is running |
| Analyze says the warehouse read is unavailable | The lab isn't running, or `read_url` is wrong. Run step 4 again |
| Analyze says the Monitor configuration is unavailable or has missing or unknown fields | Fix `overrides.toml`; the check in step 3 names the problem |
| **The Monitor reached its model-round limit** | Raise `max_api_rounds` in `overrides.toml` (up to 16), then analyze again |
| The Executor says **No warehouse write authorized** with `denied_transport_unavailable` | Set `lab_dir` in `integrations.toml` to the lab's `warehouse\` folder |
| A proposal goes stale before you approve it | The lab changed, or 15 minutes passed. Click **Analyze current run** again |
| Port 8000 is in use | Start `server.py --port 8001` and open <http://127.0.0.1:8001> |

## Run the tests

```powershell
.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
```

The tests are offline: no model calls, no Docker, and no private settings. If
Windows reports an inaccessible pytest temp directory, add
`--basetemp "runtime/pytest-$([guid]::NewGuid())"`. CI runs the same suite on
the team's self-hosted runner only; see [docs/ci-runner.md](docs/ci-runner.md).

## Other ways to use it

- **Reporting demo (no Docker).** The dashboard's **Workstation console**
  simulates a reporting workstation in process. Click a scenario button such
  as **Unusual activity**, keep **Monitor mode** on **Reporting demo**, then
  click **Run Monitor**, **Run Decision**, **Approve proposal** and **Run
  Executor**. **Reset** restores every synthetic control.
- **Undo from the lab.** A trusted operator can also undo a control from the
  lab's `warehouse\` folder, for example
  `docker compose exec -T orders python demo.py control unblock_one_destination`
  (the reversals are `allow_network_flow`, `unblock_one_destination`,
  `enable_account`, `restore_primary` and `reconnect_workstation`).

## How it works

1. **Monitor** reads the current run's evidence and reviewed reference data
   through read-only MCP tools, then writes a report. The application rejects
   invented citations, stale evidence and malformed output.
2. **Decision** independently rereads the evidence and the reviewed response
   policy. It reads the mission-impact analysis and simulation of every
   alternative through MCP, and proposes one exact action and target, with its
   mission impact and uncertainties. The application checks the choice.
3. **You review** the proposal, or choose another eligible alternative.
   Approval creates a one-use, short-lived grant bound to that exact proposal,
   run, evidence and policy digest. The model and the browser never see the
   grant.
4. **The Executor**, which is deterministic, rechecks everything and applies
   only the approved control, through its MCP control tool. It verifies the
   result with fresh observations, reports the control's effect and mission
   health separately, and makes at most one automatic rollback attempt.
5. **Rollback.** You can approve the rollback of a verified action; it gets its
   own one-use grant and its own verification.

In warehouse mode Decision compares six alternatives, least disruptive first:

- `continue_monitoring`;
- `restrict_network_flow`, only the helper's flow to the archive;
- `block_one_destination`, `archive.example.test`;
- `disable_account`, `svc-warehouse-helper`;
- `activate_backup`, which moves order intake to `backup-station-01`;
- `isolate_workstation`, `workstation-07`.

Every one except monitoring needs approval. Isolation is refused while order
intake runs on `workstation-07`, and allowed only after the backup is active.
The dashboard warns when a less disruptive eligible alternative would also stop
the activity. Missing, truncated or changed evidence produces a limitation
instead of an action.

The MCP server (`/mcp` on the dashboard's port) exposes the course
description's tools. The read tools cover investigation findings, mission
dependencies, response policies, system state, impact analysis and simulation,
approval requests and the audit log. The controls cover the firewall,
identity, endpoint isolation, the backup and rollback. Monitor and Decision get
read-only tools only. Only the server's trusted code calls a control tool,
with the grant it holds.

| Path | Contents |
| --- | --- |
| `server.py`, `dashboard.html` | Dashboard and MCP server, loopback only |
| `monitor.py`, `decision.py` | Monitor and Decision, for both modes |
| `executor.py`, `environment.py`, `scenarios/` | Reporting demo Executor and its simulated workstation |
| `warehouse_*.py` | Warehouse evidence reads, action registry, impact analysis, comparison, grants, MCP tools, control and Executor |
| `reference/` | Reviewed reference data and policies |
| `config/` | Templates for the private settings |
| `runtime/` | Accepted reports and audit log, as JSONL (not in Git) |
| `tests/` | Offline test suite |

## Limitations

- Model conclusions are opinions. The application enforces policy, scope and
  evidence, and no rule here proves malicious intent.
- The lab's read API returns a 100-event tail of 256 retained events, and its
  process telemetry is modeled.
- Proposals, grants and traces live in server memory. A crash can interrupt
  verification, so inspect the lab before acting again.
- Decision 0002's budget of 8 model calls per analysis isn't enforced in code
  yet (plan task P2.4d). With the template's limits, an analysis can make up to
  16 calls; the live runs needed 5 to 12. See
  [docs/releases/RC.md](docs/releases/RC.md).

## More documentation

- [docs/design.md](docs/design.md): detailed behavior of every part.
- [docs/warehouse-integration.md](docs/warehouse-integration.md): how the agent
  connects to the lab.
- [docs/action-catalog.md](docs/action-catalog.md) and
  [docs/threat-model.md](docs/threat-model.md): actions, tiers and threats.
- [docs/releases/RC.md](docs/releases/RC.md): the course deliverable's live
  verification record.
- [docs/contracts/](docs/contracts/integration-interface.md) and
  [docs/decisions/](docs/decisions/0001-repositories.md): interfaces and decisions.
- [CHECKLIST.md](CHECKLIST.md): the project plan's progress.
- [AGENTS.md](AGENTS.md): rules for coding agents and reviewers.
