# Bounded Response Agent

An educational demo of a bounded response agent. A Docker warehouse lab runs by
itself, with business traffic flowing between seven services. The agent watches
it every 5 seconds without a model. When activity falls outside the reviewed
baseline, a Monitor model assesses it and a Decision model compares six possible
responses and proposes the least disruptive one that stops it. A deterministic
Executor applies a proposal only after you approve that exact proposal, with
one narrow exception you can switch off: restricting a single network flow. It
then verifies the result, rolls back on failure, and later proposes the undo.
Everything is synthetic: nothing here touches a real system.

## Quick start

About 15 minutes the first time. You need:

- **Python 3.14**, **Git** and **Docker Desktop** (or Docker Engine) running Linux containers.
- Ports **8000** (dashboard), **8765**, **8766** and **8767** (lab) free on this computer.
- For analysis only: an **OpenAI-compatible model gateway** with the Responses
  API, and its key. The lab, the dashboard and the tests run without it.

**1. Clone both repositories side by side.**

```text
git clone https://github.com/andrewhe6/bounded-response-agent.git
git clone --branch warehouse-v3.0.0 https://github.com/andrewhe6/bounded-response-docker.git
cd bounded-response-agent
```

The second clone checks out the one lab release this agent works with (Git
reports a detached HEAD, which is expected).

**2. Set up.** This creates `.venv`, installs the pinned packages, and copies
the two settings templates into `~/.bounded-response-conf/` without overwriting
anything already there.

| PowerShell (Windows) | bash (macOS, Linux) |
| --- | --- |
| `py -3.14 tools\demo.py setup` | `python3.14 tools/demo.py setup` |

Then edit the two files it names:

- `integrations.toml`: set `lab_dir` to the full path of
  `bounded-response-docker/warehouse`.
- `overrides.toml`: set `model` and `base_url` to your gateway's values. Put the
  API key, alone on one line, in `llm_gateway_key.txt` beside it.

**3. Start everything.** Start Docker Desktop first. This builds and starts the
lab, starts the dashboard in the background, checks both, and opens the
dashboard and the lab's console in your browser:

| PowerShell | bash |
| --- | --- |
| `.venv\Scripts\python.exe tools\demo.py up` | `.venv/bin/python tools/demo.py up` |

If another program already uses port 8767, give the lab's console another port
first: `$env:LAB_CONSOLE_PORT = "8768"` in PowerShell, or prefix the command
with `LAB_CONSOLE_PORT=8768` in bash.

**4. Trigger an attack** from the **lab console** (the second browser tab),
then watch the dashboard. See [What to try](#what-to-try).

**5. Stop.** `tools/demo.py status` says what runs; `tools/demo.py down` stops
the dashboard and the lab (`down --volumes` also deletes the lab's state).

The full presenter's walkthrough is [docs/demo-script.md](docs/demo-script.md).

## The two pages

**The dashboard** (<http://127.0.0.1:8000>) is the agent's operator console:

- **Header:** lab health and run, orders per minute, controls in effect, the
  hour's model calls, the **bounded autonomy** switch with its budget, and
  **Explain** (captions on every panel) and **Glossary**. Under it, the agent's
  current activity, and **Analyze now** when flagged activity waits.
- **Incident:** where the current incident stands: Detected, Assessed,
  Proposed, Approved (or Authorized by policy), Executing, Verified (or Rolled
  back), Undo proposed, Restored.
- **Warehouse:** a live map of the nine components. Flagged paths turn orange,
  controls show where they act, and **Show the effect of approval** previews
  the pending proposal.
- **Decision:** the proposed action and its exact target, why, its impact,
  Monitor's assessment, the six compared responses with the flows each would
  stop or leave open, other eligible options, and **Approve and execute** or
  **Reject**, each confirmed in a dialog.
- **Outcome** and **Undo and repair:** what the Executor verified, and the undo
  or repair the agent proposes.
- **Tabs:** Activity (the watch's log), Incidents, Evidence (every event, with
  the rule it matched and what cited it), Audit and Model use.

**The lab console** is served by the lab, for the operator only: the agent never
reads or links to it. It shows the lab's state and business traffic, and
triggers attacks, scenarios, a new run, the traffic switch and a fault. Its
journal is the ground truth: which events each action produced. Its link
carries a per-boot token; reopen it with
`docker compose exec orders python demo.py console` from the lab's `warehouse`
folder.

## What to try

Each row is one button in the lab console. The agent's wording varies; its
checks don't.

| Trigger | What the watch flags | What the agent does |
| --- | --- | --- |
| Nothing | Nothing: business traffic is counted, never flagged | Only health checks; no model call |
| `exfil` or `burst` | An unknown process and its upload to the archive | Restricts that one flow **by itself** (bounded autonomy), verifies it, and proposes the undo after 30 quiet seconds |
| `covered-burst` | The same, plus an approved change that covers it | Records monitoring; no containment fits |
| `stager` | An unknown process and account, a bulk inventory read, uploads to the archive | Proposes **blocking the archive** for your approval; reconciliation and reports stop while it is in effect |
| `drop` | An upload to a second site, `drop.example.test` | Proposes **disabling the helper's account**; the label sync on workstation-08 stops while it is in effect |
| `compromise` | Several unknown processes, uploads to the archive and the drop site | Proposes **moving order intake to the backup** first, then, from a fresh analysis, **isolating workstation-07**; two approvals |
| `tamper` | A control changed outside the agent | Proposes lifting it after 30 quiet seconds |
| `fault arm`, then `exfil` | As `exfil` | Its autonomous restriction breaks the order service, so it rolls back by itself and proposes **restarting the order service** |

Bounded autonomy is on by default and covers `restrict_network_flow` alone,
within limits from the reviewed policy (one at a time, three per 15 minutes, a
minute apart). Switch it off in the header: every response then waits for your
approval. Every other control, every undo and every repair always does.

## Your private settings

They live outside every repository, in `~/.bounded-response-conf/`. Every key is
checked strictly; an unknown or missing key is an error, never a guess. The
tests never read these files.

**`overrides.toml`** (all eight keys are required):

| Key | Meaning |
| --- | --- |
| `model` | The model name your gateway expects |
| `base_url` | The gateway's base URL, ending before `/responses`. HTTPS unless it runs on this computer. The gateway must support the Responses API and strict JSON-schema output |
| `api_key_file` | The key file; a relative name resolves beside `overrides.toml` |
| `mcp_server_url` | A loopback `/mcp` URL; keep the template's value |
| `trace_directory` | Reserved; keep the template's value |
| `max_tool_calls` | Model-selected tool calls per stage (1–32) |
| `max_api_rounds` | Model calls per stage (2–16); a stage usually needs 1, and an analysis is capped at 8 calls and 150,000 tokens |
| `max_output_tokens` | Output tokens per call (300–8000) |

**`integrations.toml`**: a `[warehouse]` table with `read_url`
(`http://127.0.0.1:8765`, loopback only), `lab_dir` (the lab clone's `warehouse`
folder; without it the Executor refuses every control) and `contract` (`"3"`).
An optional `[watch]` table sets `scan_seconds` (2–30, default 5),
`hourly_model_calls` (0–30, default 10) and `undo_quiet_seconds` (10–600,
default 30).

## Connect the warehouse lab

The agent works with one release of the warehouse lab, pinned here:
**`warehouse-v3.0.0`**. Clone the lab at that tag, as the Quick start does. A
lab release that changes the contract needs a matching agent change before the
pin moves. The agent reads the lab only through `read_url`; an approved control
runs inside the lab's `orders` container through `docker compose exec` from
`lab_dir`, so the lab's credential never leaves it. See
[docs/warehouse-integration.md](docs/warehouse-integration.md).

## Troubleshooting

**Start with the setup checker.** It names most problems and how to fix them,
and prints no secret: `tools/demo.py setup` runs it before the lab starts, and
you can run it any time with `.venv\Scripts\python.exe tools\check_setup.py`
(PowerShell) or `.venv/bin/python tools/check_setup.py` (bash).

- **`up` says the lab didn't start.** Docker Desktop isn't running, or a port is
  taken. For the console's port, set `LAB_CONSOLE_PORT` as in step 3.
- **Analyses are refused, "Monitor configuration unavailable".** Fix
  `overrides.toml` and the key file. Detection, the map and the lab still work.
- **The health checks stop.** The agent scans only while the dashboard is open.
- **Lab status says Unhealthy.** Orders aren't processed. The agent proposes
  the repair or undo that would fix it; otherwise clear the fault or start a new
  run from the lab console.
- **Wrong lab version.** Check out `warehouse-v3.0.0` in the lab clone and run
  `tools/demo.py up` again: it rebuilds the lab.
- **Analysis waiting for the hourly budget.** Automatic analyses share 10 model
  calls an hour. **Analyze now** runs one at once, on its own 8-call budget.
- **No warehouse write authorized (`denied_transport_unavailable`).** Set
  `lab_dir` in `integrations.toml`.
- **Port 8000 is in use.** `tools/demo.py up --port 8001`.

## Run the tests

| PowerShell | bash |
| --- | --- |
| `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider` | `.venv/bin/python -m pytest -q -p no:cacheprovider` |

They are offline: no model calls, no Docker, no private settings. They run the
lab's own code in process for every row of [What to try](#what-to-try). With
Node installed they also check the console's modules. There is no CI, so run
them before every commit.

## How it works

1. **Watch.** Every 5 seconds, while the dashboard is open, a model-free scan
   reads the lab's health, controls and new events. Review rules flag a
   process, upload or inventory read outside the reviewed baseline (R1–R3), a
   refused activity (R4), a control changed outside the agent (R5) or an outage
   (R6). When flagged activity settles, the watch starts one analysis, within
   10 model calls an hour. Attempts the agent's own verified control already
   stopped are logged as contained, with no analysis.
2. **Monitor** reads the run's evidence and every reviewed reference record
   through read-only MCP tools, then reports in one model call. The application
   rejects invented citations, stale evidence and malformed output.
3. **Decision** rereads the evidence and the reviewed policy, with a checked
   comparison of all six responses: which suspicious flows (host, process,
   account, destination) each would stop or leave open, and what each costs
   the business. It proposes one exact action in one model call; the
   application checks the choice. When only isolation would stop everything,
   it proposes the backup first, with isolation as the planned next step.
4. **Authorization.** You approve the exact proposal, and trusted code holds a
   one-use, short-lived grant bound to it, the run, the evidence and the policy
   digest. Bounded autonomy issues the same kind of grant, for
   `restrict_network_flow` only, after thirteen deterministic checks; the
   switch is checked again just before dispatch. The model and the browser
   never see a grant.
5. **The Executor** rechecks everything, applies only that control, verifies
   its effect and the mission separately with fresh observations, and rolls
   back once if verification fails.
6. **Restore.** After 30 quiet seconds the agent proposes undoing its newest
   control, and at once proposes restarting a failed order service; each needs
   your approval.

The six responses, least disruptive first: `continue_monitoring`,
`restrict_network_flow` (the helper's flow to the archive),
`block_one_destination` (the archive), `disable_account`
(`svc-warehouse-helper`), `activate_backup` (order intake to
`backup-station-01`) and `isolate_workstation` (`workstation-07`, only while
intake is on the backup). The incidents, the watch's cursor, the agent's
controls and its ledgers persist in SQLite under `runtime/`, so a restarted
dashboard resumes the run without analyzing it again; grants are never stored.

| Path | Contents |
| --- | --- |
| `server.py`, `webapp/`, `webapp/static/` | Dashboard and MCP server, loopback only; the console is static ES modules with no build step |
| `monitor.py`, `decision.py` | Monitor and Decision |
| `autonomy.py`, `agent_store.py`, `incidents.py` | The autonomy gate, the SQLite store, incidents |
| `warehouse_*.py` | Evidence reads, action registry, impact model, comparison, grants, MCP tools, control, Executor, watch |
| `tools/demo.py`, `tools/check_setup.py` | The launcher and the setup checker |
| `reference/` | The reviewed baseline and policy |
| `config/` | Templates for the private settings |
| `tests/` | Offline test suite |

## Limitations

- Model conclusions are opinions. The application enforces policy, scope and
  evidence; no rule here proves malicious intent.
- Business traffic is counted on the lab's `/components`, not logged as events:
  a modeling simplification. Process telemetry is modeled.
- A lab run keeps its newest 1,024 events and allows 120 steps.
- The monthly token cap and a usage ledger across analyses aren't implemented;
  the per-analysis and hourly caps are.
- Undoing a control reopens what it closed. A restart of the order service
  doesn't show what made it fail.
- macOS and Linux steps are documented but were verified only on Windows.

## More documentation

- [docs/architecture.md](docs/architecture.md): components, the pipeline and the trust boundaries.
- [docs/demo-script.md](docs/demo-script.md): a presenter's walkthrough of every attack.
- [docs/design.md](docs/design.md): detailed behavior of every part.
- [docs/warehouse-integration.md](docs/warehouse-integration.md): how the agent connects to the lab.
- [docs/action-catalog.md](docs/action-catalog.md) and [docs/threat-model.md](docs/threat-model.md): actions, tiers and threats.
- [docs/decisions/](docs/decisions/0001-repositories.md) and [docs/contracts/](docs/contracts/integration-interface.md): decisions and interfaces.
- [docs/releases/](docs/releases/RC.md): verification records.
- [CHECKLIST.md](CHECKLIST.md) and [AGENTS.md](AGENTS.md): the plan and the rules for agents and reviewers.
