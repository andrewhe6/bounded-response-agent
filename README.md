# Bounded Response Agent

An educational demo of a bounded response agent. A Docker warehouse lab runs by itself; you
trigger attacks from the **lab console**, and the agent detects them, proposes the least
disruptive response and, after your approval, applies and verifies it in the **agent
dashboard**. Everything is synthetic: nothing here touches a real system.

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
git clone --branch warehouse-v3.0.0 https://github.com/andrewhe6/bounded-response-docker.git
cd bounded-response-agent
```

The lab is pinned here: **`warehouse-v3.0.0`**, the one release this agent works with (Git
reports a detached HEAD, which is expected).

**2. Set up.** This creates `.venv`, installs the packages, and creates your private settings
in `~/.bounded-response-conf/` (it never overwrites existing files).

```powershell
py -3.14 tools\demo.py setup
```

bash: `python3.14 tools/demo.py setup`

**3. Fill in the settings it created**, in `~/.bounded-response-conf/`:

- `integrations.toml`: set `lab_dir` to the full path of the lab's `warehouse` folder, for
  example `C:/Users/you/projects/bounded-response-docker/warehouse`.
- `overrides.toml`: set `model` and `base_url` to your gateway's values.
- `llm_gateway_key.txt` (create it beside them): the API key, alone on one line.

Comments in each file explain the other keys; the defaults are fine.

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
4. **Warehouse map**: the sentence above it says what is flagged and which controls are active.
5. **Activity**, **Incidents**, **Evidence**, **Audit** and **Model use**: all five tabs remain available
   for a closer look.

What each attack gets:

| Attack | The agent's response |
| --- | --- |
| `exfil` or `burst` | Restricts that one network flow **by itself**, then offers to undo it |
| `stager` | Proposes blocking the archive destination: click **Approve and execute** |
| `drop` | Proposes disabling the helper's account |
| `compromise` | Proposes moving order intake to the backup, then isolating the workstation |
| `tamper` | Offers to lift a block applied outside the agent |
| `covered-burst` | Nothing to do: the activity is covered by an approved change |

The only action the agent takes without asking is the flow restriction. Switch that off with
**Bounded autonomy** in the dashboard's header; then everything waits for your approval. Expand
**Scope and limits** for its budget and cooldown. Turn on
**Explain** in the header for a description of every panel. [docs/demo-script.md](docs/demo-script.md)
walks through every attack.

## Stop

```powershell
.venv\Scripts\python.exe tools\demo.py down
```

`down --volumes` also deletes the lab's state. `tools\demo.py status` says what is running.

## If something goes wrong

Run the setup checker. Every problem it finds comes with a fix, and it never prints your key:

```powershell
.venv\Scripts\python.exe tools\check_setup.py
```

- **`up` says the lab didn't start:** check Docker Desktop and ports 8765/8766. If you set
  `LAB_CONSOLE_PORT`, make sure that exact port is free, or unset it to choose automatically.
- **The log says the analysis was refused or Monitor stopped:** fix `overrides.toml` or the key
  file.
- **Nothing is happening:** the agent only scans while the dashboard tab is open.
- **The setup checker warns that `hourly_model_calls` is no longer used:** delete that line from
  `integrations.toml`; there is no hourly cap any more.
- **An explicit dashboard port is taken:** omit `--port`; plain `tools\demo.py up` selects a free one.

## Run the tests

```powershell
.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
```

They run offline: no model, no Docker and no private settings.

## More documentation

- [docs/demo-script.md](docs/demo-script.md): a presenter's walkthrough.
- [docs/architecture.md](docs/architecture.md): how the parts fit together, and the trust boundaries.
- [docs/design.md](docs/design.md): detailed behavior, settings and limits.
- [docs/warehouse-integration.md](docs/warehouse-integration.md): how the agent connects to the lab.
- [docs/action-catalog.md](docs/action-catalog.md) and [docs/threat-model.md](docs/threat-model.md): actions, tiers and threats.
- [docs/releases/MVP.md](docs/releases/MVP.md): the live verification record.
- [CHECKLIST.md](CHECKLIST.md) and [AGENTS.md](AGENTS.md): the plan, and the rules for agents and reviewers.
