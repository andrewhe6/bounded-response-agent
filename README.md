# Bounded Response Agent

An educational bounded response agent. It connects to a system through a **connector**, watches
it every few seconds without a model, and flags unusual activity: events that match reviewed
detection rules, and **anomalies** in the system's counters. Flagged activity gets one analysis
(Monitor, then Decision), which proposes the least disruptive response; the agent applies and
verifies it only after your approval, except the one action **bounded autonomy** may take by
itself. The first connector is the Docker warehouse lab ([bounded-response-docker](https://github.com/andrewhe6/bounded-response-docker)):
you trigger attacks from its **lab console** and answer them in the **agent dashboard**.
Everything is synthetic: nothing here touches a real system.

Other Docker systems connect through the **agent contract**, a small HTTP interface the agent pulls,
and a reviewed **manifest** of the system's actions, rules and model, with no Python of their own: the
lab repository's **document portal** is the second system, and the warehouse lab can be reached that
way too, through its adapter. `bounded-agent attach` connects any local Compose system in one guided
command, an off-the-shelf app included, through an adapter it writes for it.

## Quick start: install and attach

Python 3.14, pipx and Docker Desktop first ([docs/install.md](docs/install.md) has each step and what
success looks like). Then:

```powershell
pipx install --python 3.14 https://github.com/andrewhe6/bounded-response-agent/releases/download/v4.0.0/bounded_response_agent-4.0.0-py3-none-any.whl
bounded-agent setup              # the private settings folder, the model gateway and its key
bounded-agent attach             # choose a running Compose project; it asks the rest
bounded-agent review <system>    # confirm its manifest, part by part, to let the agent act
bounded-agent list               # each attached system, its agent's link, and its pin state
```

Every attached system observes only until you review and pin its manifest.
[docs/connect-a-system.md](docs/connect-a-system.md) walks through it. The rest of this page runs
the warehouse demo from a clone.

## What you need

- **Python 3.14**, **Git** and **Docker Desktop** (running).
- Ports **8765** and **8766** free for the lab's read and control interfaces. The dashboard and
  lab console choose free loopback ports automatically.
- For the agent's analysis: an **OpenAI-compatible model gateway** (Responses API) and its API
  key. Without it the lab, the dashboard and detection still work, but nothing is analyzed.

## First time only

Commands are for PowerShell; the bash equivalent is noted where it differs.

**1. Clone both repositories into the same folder.**

```powershell
git clone https://github.com/andrewhe6/bounded-response-agent.git
git clone --branch warehouse-v3.2.0 https://github.com/andrewhe6/bounded-response-docker.git
cd bounded-response-agent
```

The lab is pinned here: **`warehouse-v3.2.0`**, the one release this agent works with (Git
reports a detached HEAD, which is expected).

**2. Set up.** This creates `.venv`, installs the packages, and creates your private settings
in `~/.bounded-response-conf/` (it never overwrites existing files). To keep them elsewhere,
set `BRA_CONFIG_DIR` to a folder outside every repository first.

```powershell
py -3.14 tools\demo.py setup
```

bash: `python3.14 tools/demo.py setup`

**3. Fill in the settings it created**, in that folder:

- `integrations.toml`: set `lab_dir` to the full path of the lab's `warehouse` folder, for
  example `C:/Users/you/projects/bounded-response-docker/warehouse`.
- `overrides.toml`: set `model` and `base_url` to your gateway's values.
- `llm_gateway_key.txt` (create it beside them): the API key, alone on one line.

Comments in each file explain the other keys; the defaults are fine.

**Optional: the `bounded-agent` command.** `.venv\Scripts\python.exe -m pip install -e .` installs
it into the virtual environment: `bounded-agent serve` starts the agent alone, `bounded-agent check`
runs the setup checker and `bounded-agent version` prints the version and the settings folder. To
install the agent as a program instead, with no clone, see [docs/install.md](docs/install.md).

## Start the dashboard and the lab console

Start Docker Desktop, then from the `bounded-response-agent` folder:

```powershell
.venv\Scripts\python.exe tools\demo.py up
```

bash: `.venv/bin/python tools/demo.py up`

This starts the lab and the agent, and opens two browser tabs:

- **Agent dashboard:** prefers <http://127.0.0.1:8000>; the launcher prints and opens the actual URL.
- **Lab console:** opened from a link that carries the lab's access token; it works until the
  lab restarts. To open it again, run this from the lab's `bounded-response-docker\warehouse` folder and open the
  link it prints:

  ```powershell
  docker compose exec orders python demo.py console
  ```

The dashboard tries 8000–8099 and the console tries 8767–8799, skipping occupied ports. If those
ranges are full, the OS chooses a free port. Running `up` again reuses the running demo;
`tools\demo.py status` shows its dashboard URL and recorded console port.

To require an exact port, use `up --port 8001` for the dashboard or set
`$env:LAB_CONSOLE_PORT = "8768"` (bash: `export LAB_CONSOLE_PORT=8768`) for the console. An occupied
explicit port produces an error with instructions to return to automatic selection.

## Try it

In the **lab console**, click an attack under **Attacks**. Within a few seconds the dashboard
flags it, and after about 20 seconds the agent responds. Read the dashboard from the top:

1. **The agent now**: one line saying what the agent is doing. **YOUR TURN** means it needs you;
   the **Review response**, **Review undo** or **Review repair** shortcut takes you to the right card.
2. **Current incident**: what happens next. Expand **Incident steps and times** for the full timeline.
3. **Proposed response**, **Result**, **Undo and repair**: review the exact target and impact, then
   approve or reject. **Evidence and all six options** opens the assessment, comparisons and citations.
4. **Map**: the system as its connector draws it; the sentence above it says what is flagged and
   which controls are active.
5. **Activity**, **Incidents**, **Evidence**, **Audit**, **Model use** and **System**: the last
   shows the connector, anomaly detection and every control the agent sent.

What each attack gets:

| Attack | The agent's response |
| --- | --- |
| `exfil` or `burst` | Restricts that one network flow **by itself**, then offers to undo it |
| `stager` | Proposes blocking the archive destination: click **Approve and execute** |
| `drop` | Proposes disabling the helper's account |
| `compromise` | Proposes moving order intake to the backup, then isolating the workstation |
| `tamper` | Offers to lift a block applied outside the agent |
| `covered-burst` | Nothing to do: the activity is covered by an approved change |
| `siphon` | No rule matches (an approved process on an approved flow); the volume is an anomaly, and the agent proposes blocking the archive |

**Detection.** The rules (R1–R6, I1) are reviewed data in `reference/`. The anomaly detector
learns each counter's normal rate during a two-minute warm-up of ordinary traffic, then flags a
flow it never saw, a spike far above its rate, or a reviewed limit exceeded; the limit applies
from the start. A flag only asks for an analysis: it is never proof of intent.

**Modes.** The header's **Mode** is **Bounded autonomy** (the default: the flow restriction may
run by itself, within its budget and cooldown), **Approval only** (everything waits for you) or
**Observe only** (the agent watches, analyzes and proposes, and nothing runs). Expand **Scope and
limits** for the budget. **Writes** says whether this agent may change the lab: every control is
recorded before it is sent, one agent instance writes at a time, and after a restart an
unfinished control is checked against the lab and never sent again. Turn on **Explain** in the
header for a description of every panel. [docs/demo-script.md](docs/demo-script.md) walks through
every attack.

## Stop

```powershell
.venv\Scripts\python.exe tools\demo.py down
```

`down --volumes` also deletes the lab's state. `tools\demo.py status` says what is running.

## Connect another system

A system is reachable when it serves the [agent contract](docs/contracts/agent-contract-v1/README.md):
natively, with the agent's `contract_kit` (the document portal does), or through an adapter (the
warehouse lab's 3.2.0 adapter does, and `bounded-agent attach` writes one for an app that has
none). For the portal, from the lab repository's `portal/` folder, with Docker Desktop running:

```powershell
docker compose up -d --build --wait --wait-timeout 120
.venv\Scripts\python.exe -m pip install -e .     # in the agent's clone, once
bounded-agent attach portal-demo
```

Attach finds the contract on `127.0.0.1:8775`, checks it, uses the reviewed manifest this agent
ships for the portal (pinned in `manifests/lock.json`), and starts the portal's own agent on a free
port. Each system gets its own agent, folders and port, so the warehouse's agent can keep running
beside it. [docs/connect-a-system.md](docs/connect-a-system.md) has the whole path, the adapter and
the review.

## If something goes wrong

Run the setup checker. Every problem it finds comes with a fix, and it never prints your key:

```powershell
.venv\Scripts\python.exe tools\check_setup.py
```

- **`up` says the lab didn't start:** check Docker Desktop and ports 8765/8766. If you set
  `LAB_CONSOLE_PORT`, make sure that exact port is free, or unset it to choose automatically.
- **The log says the analysis was refused or Monitor stopped:** fix `overrides.toml` or the key
  file.
- **Flagged activity waits for a dashboard:** the agent scans all the time but starts an analysis
  only while the dashboard is open. To analyze without it, set `analyze_headless = true` under
  `[watch]` in `integrations.toml`; bounded autonomy can then act with no one watching.
- **Writes says another instance writes:** a second agent is running on the same settings; stop it,
  or wait 30 seconds after it stopped.
- **The setup checker warns that `hourly_model_calls` is no longer used:** delete that line from
  `integrations.toml`; there is no hourly cap any more.
- **An explicit dashboard port is taken:** omit `--port`; plain `tools\demo.py up` selects a free one.

## Run the tests

```powershell
.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
```

They run offline: no model, no Docker, no lab and no private settings.

## More documentation

- [docs/install.md](docs/install.md) and [docs/connect-a-system.md](docs/connect-a-system.md): install the agent like a program, and attach it to a system.
- [docs/demo-script.md](docs/demo-script.md): a presenter's walkthrough.
- [docs/architecture.md](docs/architecture.md): how the parts fit together, and the trust boundaries.
- [docs/connectors.md](docs/connectors.md): the connector interface, and how to add a system.
- [docs/connect-a-system.md](docs/connect-a-system.md) and [the agent contract](docs/contracts/agent-contract-v1/README.md): connecting a Docker system with no Python of its own.
- [docs/design.md](docs/design.md): detailed behavior, settings and limits.
- [docs/warehouse-integration.md](docs/warehouse-integration.md): how the agent connects to the lab.
- [docs/action-catalog.md](docs/action-catalog.md) and [docs/threat-model.md](docs/threat-model.md): actions, tiers and threats.
- [docs/decisions/0003-product.md](docs/decisions/0003-product.md) and [0004-connectable-systems.md](docs/decisions/0004-connectable-systems.md): why the agent is built this way.
- [docs/releases/v4.md](docs/releases/v4.md), [docs/releases/v2.md](docs/releases/v2.md) and [docs/releases/MVP.md](docs/releases/MVP.md): the live verification records.
- [CHECKLIST.md](CHECKLIST.md) and [AGENTS.md](AGENTS.md): the plan, and the rules for agents and reviewers.
