# Bounded Response Agent

An educational demo of a bounded response agent. The agent watches a Docker
warehouse lab, scanning it every 5 seconds. When it flags suspicious activity,
a Monitor model investigates it and a Decision model compares six possible
responses and proposes one. A deterministic Executor applies the proposal only
after a person approves that exact proposal. Then it verifies the result and
can roll it back. Everything is synthetic: nothing here touches a real system.

## Quick start

About 15 minutes the first time. Every command is for Windows PowerShell. Each
code block is one paste: copy it with the block's copy button and paste it into
the window named above it.

You use two PowerShell windows:

- The **agent window**, in the `bounded-response-agent` folder, for setup and
  the dashboard.
- The **lab window**, in the lab's `bounded-response-docker\warehouse` folder,
  for every lab command. Step 4 sets it up.

### What you need

- **Python 3.14**, **Git**, and **Docker Desktop** running Linux containers.
- Ports **8000** (dashboard), **8765** and **8766** (lab) free on this computer.
- An **OpenAI-compatible model gateway** that implements the Responses API, and
  its API key. Only analysis needs it; the lab and the tests run without it.

Check them in any PowerShell window:

```powershell
py -3.14 --version
git --version
docker info --format '{{.OSType}}'
Get-NetTCPConnection -State Listen -LocalPort 8000,8765,8766 -ErrorAction SilentlyContinue
```

Expect `Python 3.14.x`, a Git version and `linux`. The last line prints nothing
when the three ports are free.

### 1. Clone both repositories side by side

In a PowerShell window, go to the folder that should hold both clones, then:

```powershell
git clone https://github.com/andrewhe6/bounded-response-agent.git
git clone --branch warehouse-v2.1.0 https://github.com/andrewhe6/bounded-response-docker.git
Set-Location bounded-response-agent
```

The second clone checks out the one lab release the agent works with (Git
reports a detached HEAD, which is expected); see
[Connect the warehouse lab](#connect-the-warehouse-lab). This window is now the
agent window.

### 2. Install the agent

Agent window:

```powershell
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

Agent window. This creates the folder, copies both templates, points
`integrations.toml` at the lab you just cloned, and opens the two files you must
edit. Running it again keeps your `overrides.toml` and rewrites
`integrations.toml`.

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

Then check the setup so far, without printing the key. Agent window:

```powershell
.venv\Scripts\python.exe tools\check_setup.py --no-lab
```

It checks Python, the pinned requirements, both private files, that the key file
holds a key, Docker and the ports. Each line says `OK`, `WARN` or `FAIL`, and
every failure says how to fix it. It ends with `Setup OK.` when nothing failed.

### 4. Start the warehouse lab

Start Docker Desktop and wait until it says it is running. Then open a second
PowerShell window in the agent folder. In VS Code, use **Terminal > New
Terminal**; otherwise, run this in the agent window:

```powershell
Start-Process powershell -WorkingDirectory $PWD
```

In the new window, go to the lab's `warehouse` folder. This is the lab window,
and every lab command runs in it; anywhere else, `docker compose` reports
`no configuration file provided`:

```powershell
Set-Location ..\bounded-response-docker\warehouse
```

Lab window: build and start the lab:

```powershell
docker compose up -d --build --wait --wait-timeout 90
```

The first build takes a minute or two. The lab starts with no run; step 6
starts one.

### 5. Start the dashboard

Agent window. First check the whole setup now that the lab is up; this time it
also reads the lab's contract version. Until step 6 starts a run, it warns
`Lab: no run`, which is expected:

```powershell
.venv\Scripts\python.exe tools\check_setup.py
```

Then start the dashboard:

```powershell
.venv\Scripts\python.exe server.py
```

Open <http://127.0.0.1:8000> and leave this window running. The dashboard
opens in **Docker warehouse: six alternatives** mode:

- A strip across the top shows the lab's run, whether its whole history is
  readable, mission health, the controls in effect and the model calls used
  this hour.
- The left column shows what happened (**Activity**, **Assessment**,
  **Alternatives**); the right column shows what to do (**Decision**,
  **Outcome**, **Audit log**). Details such as citations, checks and model
  traces sit in collapsed sections.
- The **Activity** card scans the lab every 5 seconds, with no model call. It
  lists alerts and the agent's steps; tick **Show scans** to see every scan.
  **Lab commands**, under the log, holds the lab commands to copy.

Until step 6 starts a run, a note says the lab has no run.

### 6. Run a scenario

Lab window:

```powershell
docker compose exec -T orders python demo.py scenario suspicious
```

The scenario starts a new lab run and performs three steps in which an
unapproved `warehouse-helper` uploads to `archive.example.test`; see
[Scenarios](#scenarios) for the others. Within a few seconds the Activity log
prints a timestamped **ALERT** for each flagged event. Once the activity
settles, the watch starts Monitor and Decision automatically: usually one model
call each, about 20 seconds in all.

### 7. Respond

1. Read the proposal on the right. **Alternatives** on the left shows the six
   alternatives, least disruptive first: whether each would stop the activity,
   what it would disrupt, and whether it is eligible now (and if not, why).
2. Respond in one of three ways. The agent never approves or executes on its
   own:
   - Click **Approve and execute: …** (the button names the action) and confirm.
     The Executor applies the exact control, then **Outcome** shows separately
     whether the control took effect and whether order processing still met its
     requirement.
   - Click **Choose** on another eligible row, then approve that.
   - Click **Reject proposal**. Nothing changes.
3. After a verified action, **Outcome** offers **Request rollback**. Check the
   exact reversal, then approve it; the Executor reverses the action and
   verifies the result again.
4. Trigger more activity at any time. An attack adds one suspicious activity to
   the current run. Lab window:

   ```powershell
   docker compose exec -T orders python demo.py attack exfil
   ```

   See [Attacks](#attacks) and [Scenarios](#scenarios) for the others.
   **Analyze current run** starts an analysis by hand, and **Pause watch** stops
   the automatic scans.

The agent calls the model only when that can add something. A later attack that
the agent's own verified control already stopped is logged as **contained**,
with no analysis. When Monitor finds the activity routine and the application's
own checks agree, Decision records monitoring without a model call, and you can
still choose an alternative. Each analysis may spend at most 8 model calls and
150,000 tokens; the Decision card shows what it used.

### 8. Stop

Press Ctrl+C in the agent window to stop the dashboard. Then stop the lab and
delete its state. Lab window:

```powershell
docker compose down --volumes
```

## Attacks

Each attack adds one suspicious activity to the current run, for the watch to
catch. Run them in the lab window, or copy them from **Lab commands** on the
dashboard.

**`exfil`**: an unapproved `warehouse-helper` uploads once to
`archive.example.test`. The watch flags the unknown-approval process and the
completed upload.

```powershell
docker compose exec -T orders python demo.py attack exfil
```

**`burst`**: the same helper uploads three times in one step. The watch flags
the process and the three uploads.

```powershell
docker compose exec -T orders python demo.py attack burst
```

**`covered-burst`**: a bulk upload under a recorded, approved change. The watch
flags the same signals and notes the approved change; Decision usually
recommends monitoring.

```powershell
docker compose exec -T orders python demo.py attack covered-burst
```

**`tamper`**: `archive.example.test` is blocked from the lab CLI, outside the
agent. The watch flags a control changed outside the agent.

```powershell
docker compose exec -T orders python demo.py attack tamper
```

After a containment is approved, an attack shows its effect: for example, the
flagged upload is now denied at the gateway, and the Activity log records it as
contained by the agent's own control, with no model call. An attack starts a
new run by itself when the lab has none (after a restart) or the current run
lacks room for the agent's verification; its output says so in `new_run`.

## Scenarios

Each scenario starts a new run and performs three steps of one kind. Run them in
the lab window. The model's wording varies from run to run, but the
application's checks don't.

**`normal`**: routine order steps. Nothing is flagged. **Analyze current run**
gives a routine report and `continue_monitoring` with nothing to approve; only
Monitor calls the model.

```powershell
docker compose exec -T orders python demo.py scenario normal
```

**`suspicious`**: an unapproved `warehouse-helper` process sends requests to
`archive.example.test`. Expect a containment proposal, often
`restrict_network_flow`. Approve it: **Verified**. Then click **Request
rollback** and approve: **Restored**.

```powershell
docker compose exec -T orders python demo.py scenario suspicious
```

**`benign_bulk`**: the same requests, covered by an approved change record.
Expect `continue_monitoring`: the change record covers the requests, so no
containment is eligible. Monitor usually finds it routine, and then Decision
needs no model call.

```powershell
docker compose exec -T orders python demo.py scenario benign_bulk
```

**`verification_failure`**: like `suspicious`, but an order-service fault fires
on the first control. Approve the containment: **Rolled back**. The path is
restored and the mission is not, and the dashboard says so.

```powershell
docker compose exec -T orders python demo.py scenario verification_failure
```

**Backup first, then isolation.** Run `suspicious`. Click **Choose** on the
**Activate backup intake** row and approve it (**Verified**). Click **Analyze
current run**, then **Choose** on the **Isolate workstation** row and approve
it: orders continue from `backup-station-01`. Isolation is refused while orders
still depend on `workstation-07`.

## Your private settings

Every key is checked strictly when it is read: an unknown or missing key is an
error, never a guess. The tests never read these files. To edit them later, from
any window:

```powershell
notepad "$HOME\.bounded-response-conf\overrides.toml"
```

```powershell
notepad "$HOME\.bounded-response-conf\integrations.toml"
```

**`overrides.toml`** (all eight keys are required):

| Key | Meaning |
| --- | --- |
| `model` | The model name your gateway expects |
| `base_url` | The gateway's base URL, ending before `/responses`, such as `https://gateway.example/v1`. It must use HTTPS unless it is on this computer. The gateway must support the Responses API, function tools and strict JSON-schema output |
| `api_key_file` | The key file. A relative name resolves beside `overrides.toml` |
| `mcp_server_url` | Must be a loopback `/mcp` URL; keep the template's value. The dashboard always connects to its own MCP server in process, on whatever port it runs |
| `trace_directory` | Reserved; keep the template's value |
| `max_tool_calls` | Model-selected tool calls per stage (1–32). Only the reporting demo offers its model tools |
| `max_api_rounds` | Model calls per stage (2–16). A warehouse stage usually needs 1, and each warehouse analysis is capped at 8 calls and 150,000 tokens in all; the reporting demo's Monitor reads references itself and may need more |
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
README, in its `warehouse\` folder, explains its CLI and its `verify.py`
self-test.

The agent reads the lab only through `read_url`. Approved controls run inside
the lab's `orders` container through `docker compose exec` from `lab_dir`, so
the lab's control credential never leaves that container. See
[docs/warehouse-integration.md](docs/warehouse-integration.md).

## Troubleshooting

**Start with the setup checker.** It names most problems and how to fix them,
without printing the key. Agent window:

```powershell
.venv\Scripts\python.exe tools\check_setup.py
```

**`failed to connect to the docker API`.** Start Docker Desktop and wait until
it says it is running.

**A red banner says warehouse mode is unavailable.** The warehouse settings are
invalid, or the running lab is too old; the banner names which. Analysis and
approvals stay off until it is fixed. Fix `integrations.toml` (step 3), or see
**Lab version** below.

**Analyze says the warehouse read is unavailable.** The lab isn't running, or
`read_url` is wrong. Start the lab as in step 4.

**Analyze says the Monitor configuration is unavailable, or has missing or
unknown fields.** Fix `overrides.toml`; the check in step 3 names the problem.

**"The analysis reached its model budget".** One analysis may spend 8 model
calls and 150,000 tokens (decision 0002), and this one stopped before a
proposal. Click **Analyze current run** to start a new analysis with a fresh
budget.

**"The Monitor reached its model-round limit", or another stage failed.** An
analysis isn't retried automatically, because every retry spends model calls.
Click **Analyze current run** to try again. An automatic analysis is capped at 2
model calls per stage; a manual one uses `max_api_rounds` from `overrides.toml`:

```powershell
notepad "$HOME\.bounded-response-conf\overrides.toml"
```

**The Activity card says Paused.** It scans only while the dashboard is open in
warehouse mode. Keep the page open.

**A yellow note says the run's history is incomplete.** The lab's readable event
tail no longer covers the whole run, so every containment would be refused.
Start a fresh run in the lab window (`demo.py reset` or a scenario).

**The Activity card says Lab unreachable.** The lab isn't answering, for example
after Docker Desktop stopped. Start Docker Desktop, then, in the lab window:

```powershell
docker compose up -d --wait
```

**The Activity card says No lab run.** The lab is up but has no active run, as
right after it starts (before step 6) or restarts. Run a scenario (step 6), any
attack (it starts a run itself), or a reset. Lab window:

```powershell
docker compose exec -T orders python demo.py reset
```

**The Activity card says Lab version.** The running lab is older than this agent
needs (contract 2.1). Check out the pinned tag and rebuild. Lab window:

```powershell
git fetch --tags
git checkout warehouse-v2.1.0
docker compose up -d --build --wait
```

**A `demo.py` command prints an `error` with a `hint`.** Do what the hint says.
When the run is stale or its 12 steps are used, it says to reset (the command
above). If it says `service "orders" is not running`, start the lab as in
step 4.

**The Activity card says Budget used.** Automatic analyses may use 10 model
calls an hour. Wait for the time it names, or click **Analyze current run**.

**The Outcome card says No warehouse write authorized, with
`denied_transport_unavailable`.** Set `lab_dir` in `integrations.toml` to the
lab's `warehouse\` folder: rerun the first block of step 3, or edit the file:

```powershell
notepad "$HOME\.bounded-response-conf\integrations.toml"
```

**A proposal goes stale before you approve it.** The lab changed, or 15 minutes
passed. Click **Analyze current run** again.

**Port 8000 is in use.** Start the dashboard on another port, then open
<http://127.0.0.1:8001>. Agent window:

```powershell
.venv\Scripts\python.exe server.py --port 8001
```

## Run the tests

Agent window:

```powershell
.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
```

The tests are offline: no model calls, no Docker, and no private settings. CI
runs the same suite on the team's self-hosted runner only; see
[docs/ci-runner.md](docs/ci-runner.md).

If Windows reports an inaccessible pytest temp directory, give pytest a fresh
one:

```powershell
.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --basetemp "runtime/pytest-$([guid]::NewGuid())"
```

## Other ways to use it

### Reporting demo (no Docker)

The dashboard's **Workstation console** simulates a reporting workstation in
process. Set **Mode** to **Reporting demo**, click a scenario button such as
**Unusual activity**, then click **Run Monitor**, **Run Decision**, **Approve
proposal** and **Run Executor**. **Reset** restores every synthetic control.

### Undo a control from the lab

A trusted operator can also reverse a control from the lab window, outside the
agent. The Activity log then flags a control changed outside the agent. One
command per control:

- Undo a flow restriction:

  ```powershell
  docker compose exec -T orders python demo.py control allow_network_flow
  ```

- Undo a destination block:

  ```powershell
  docker compose exec -T orders python demo.py control unblock_one_destination
  ```

- Re-enable the account:

  ```powershell
  docker compose exec -T orders python demo.py control enable_account
  ```

- Move order intake back to the primary (refused while the workstation is
  isolated):

  ```powershell
  docker compose exec -T orders python demo.py control restore_primary
  ```

- Reconnect the workstation:

  ```powershell
  docker compose exec -T orders python demo.py control reconnect_workstation
  ```

## How it works

1. **Watch.** Every 5 seconds, while the dashboard is open, a deterministic
   scan reads the lab's health, controls and new events, with no model call.
   Fixed rules flag an unapproved process, an upload to the archive, a refused
   activity, a control changed outside the agent or an outage. When flagged
   activity settles, the watch starts one automatic analysis, capped at 2 model
   calls per stage and 10 model calls per hour (decision 0002). It analyzes
   nothing when every flag is an attempt the agent's own verified control
   already stopped, or a mission failure the Executor already reported. It
   skips the events the Executor's own verification probes produce.
2. **Monitor** reads the current run's evidence and every reviewed reference
   record through read-only MCP tools before any model call, then writes a
   report in one call. The application rejects invented citations, stale
   evidence and malformed output.
3. **Decision** independently rereads the evidence and the reviewed response
   policy. It reads the mission-impact analysis and simulation of every
   alternative through MCP, and proposes one exact action and target, with its
   mission impact and uncertainties, in one call. The application checks the
   choice. When Monitor finds the activity routine and the checked comparison
   agrees (no eligible containment would stop anything observed), Decision makes
   no model call: trusted code records monitoring from that comparison.
   Monitor and Decision share one budget per analysis: 8 model calls and 150,000
   tokens. A failed stage isn't retried; you analyze again.
4. **You review** the proposal, or choose another eligible alternative.
   Approval creates a one-use, short-lived grant bound to that exact proposal,
   run, evidence and policy digest. The model and the browser never see the
   grant.
5. **The Executor**, which is deterministic, rechecks everything and applies
   only the approved control, through its MCP control tool. It verifies the
   result with fresh observations, reports the control's effect and mission
   health separately, and makes at most one automatic rollback attempt.
6. **Rollback.** You can approve the rollback of a verified action; it gets its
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
| `warehouse_*.py` | Warehouse evidence reads, action registry, impact analysis, comparison, grants, MCP tools, control, Executor and the automatic watch |
| `tools/check_setup.py` | The setup checker; it prints no secret |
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
- Decision 0002's budgets are enforced for warehouse analyses: 8 model calls and
  150,000 tokens per analysis, and 10 calls per hour for the automatic watch.
  The monthly token cap and a durable usage ledger aren't implemented (plan task
  P2.4), and the reporting demo is limited only by `max_api_rounds` per stage.
  See [docs/releases/RC.md](docs/releases/RC.md).
- The watch's cursor, log and budget live in server memory and restart with the
  server, so after a restart its first scan treats the current run's earlier
  activity as new. Activity that happens while the Executor runs is not
  scanned, because the watch skips the Executor's own probe events then. Flags
  are fixed rule matches on modeled telemetry, not proof of intent, and a
  containment echo is recognized only for this agent's own verified controls.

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
