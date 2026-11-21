# Run the warehouse demo from a clone

The course demo: the agent and the Docker warehouse lab
([bounded-response-docker](https://github.com/andrewhe6/bounded-response-docker)) run side by side
from clones of both repositories. You trigger attacks from the lab's **lab console** and answer them
in the **agent dashboard**. Everything is synthetic: nothing here touches a real system.

To use the agent on your own system instead, you need no clone: install it and run
`bounded-agent attach` ([the README](../README.md), [install.md](install.md),
[connect-a-system.md](connect-a-system.md)).

## Test the connection

Revision 9's demo (Q8-Q16): attach the installed agent to the lab's demo sign-in app and to a
synthetic SSH host's authentication log, and see each part of the plan happen. It takes about
twenty minutes and a handful of model calls. You need Docker Desktop running, the agent installed
(`bounded-agent version` answers; [install.md](install.md)) with a model set up, and a clone of
bounded-response-docker at its `attach` branch (or a release with `signin/` and `authlog/`).

**1. Start the sign-in app and the SSH host** (in `bounded-response-docker/signin` and `authlog`):

```powershell
docker compose up -d --build --wait                 # in each folder
docker compose exec -T signin python verify.py      # "All checks passed." (control checks skipped: no identities yet)
```

**2. Attach the agent to both, by their labels:**

```powershell
bounded-agent attach --yes
```

Expected: it lists *signin-demo: contract on 127.0.0.1:8780* and *authlog-demo: output read as
bastion auth* (each service's `bounded-response.attach` label) and attaches both, watching only.
The sign-in app's reads are open, so it is watched at once with no token and no restart: its
check is every line `[ OK ]`, including *Protected targets* (agent contract 1.2.0), and its draft
holds both controls with their targets, values and durations, and a policy protecting `127.0.0.1`,
`::1` and `admin`. The SSH host gets the adapter and starts once with it. Each ends with its
dashboard's link and *Let it act: bounded-agent review <system>*; with a model set up, the Mapper
drafts the sign-in app's map.

**Let the sign-in app's agent act:**

```powershell
bounded-agent review signin
```

Keep the protected targets, answer **yes** to *May the agent limit one client on its own, for at
most 5 minutes?*, look over the five parts and the map, and answer **yes** to *Let the agent act?*.
It pins the files, makes the agent's tokens, restarts `signin-demo` with them after your yes, and
restarts the agent. `bounded-agent status` then says *signin enabled* with its mode.

**3. Repeated failed sign-ins are limited automatically** (keep the dashboard open):

```powershell
docker compose exec -T signin python signin.py attack       # 8 failed sign-ins as dana from 198.51.100.7
```

Within about a minute: the Activity log flags *5 failed sign-ins from 198.51.100.7 within 60
seconds* (rule S1), Investigation reads the evidence, and Response proposes *Limit one client's
sign-in attempts* on `198.51.100.7`, 3 a minute for 5 min. The card says *Within the policy's
automatic limits* and *Approved by policy*; the Result panel says it took effect. Check it in the
app:

```powershell
docker compose exec -T signin python signin.py status       # "limits": {"198.51.100.7": 3}
```

**4. The app lifts the limit itself.** Stop the agent (`bounded-agent stop signin`), wait five
minutes, and run `signin.py status` again: `"limits": {}`. Start the agent again
(`bounded-agent start signin`).

**5. A bigger response waits for you, and the agent goes on:**

```powershell
docker compose exec -T signin python signin.py attack --client 198.51.100.11 --count 7
docker compose exec -T signin python signin.py attack --client 198.51.100.12 --count 7
docker compose exec -T signin python signin.py attack --client 198.51.100.13 --count 7
```

One client's limit can't stop three, so Response usually proposes *Disable one account* on `dana`:
the card says *Needs your approval under the policy* and waits. Now new activity:

```powershell
docker compose exec -T signin python signin.py attack --client 198.51.100.14 --user bob --count 7
```

The waiting request moves to **Waiting for you** (with why it needs you), and the agent analyzes
the new burst. Approve the waiting request there, or from a terminal (`bounded-agent requests`, then
`bounded-agent approve <id>`), or in `bounded-agent follow signin`: the agent checks it again, the
Executor applies it, and `signin.py status` shows `"disabled": ["dana"]`. Reject one instead
(`bounded-agent reject <id> --reason "..."`), and Response thinks again without it. After each
control, the agent follows up what it did. (The model chooses its proposals: if it proposes
something else, approve or reject what it proposes; the inbox works the same.)

**6. A protected target is denied.** Attack the admin account:

```powershell
docker compose exec -T signin python signin.py attack --client 198.51.100.15 --user admin --count 7
```

If Response proposes disabling `admin`, the card says *Denied by the policy gate* (the admin account
is protected) and nothing is sent; the denial is listed under **Waiting for you** > *Denied and
recommended*. A rate limit on `127.0.0.1` would be denied the same way.

**7. An operation no connector offers is a recommendation.** When Response recommends one (a second
factor for an account, say), the card lists it under *Recommended for a person* and the inbox
under *Denied and recommended*; it is never sent.

**8. The second event source, observed only.** Attached in step 2 with its label's `auth` format
and no admin call, named `bastion` after its labeled service; review it (`bounded-agent review bastion`: the detection part shows *Rule
S1 ... (standard)*) and confirm. Then, from `bounded-response-docker/authlog`:

```powershell
docker compose exec -T bastion python bastion.py attack
```

The authlog agent's dashboard flags *5 failed sign-ins from 198.51.100.7 within 60 seconds on
bastion*, the same rule as the web app's, analyzes it, and proposes continued monitoring, the only
option: the host offers no control, so nothing is ever sent.

**9. Pause, resume, clean up:** `bounded-agent disable signin` offers to undo the disabled account
(approve it) and pauses the agent; `bounded-agent status` says *paused*; `bounded-agent enable
signin` resumes it and says what it missed. `bounded-agent dashboard` shows both systems on one
page. Then `bounded-agent detach signin` and `bounded-agent detach bastion` (answer yes to
remove their folders), and `docker compose down -v` in both lab folders.

The same claims run offline in the test suite (`tests/test_usbc_demo.py` names the test for each),
and the live record is in [releases/v4.md](releases/v4.md#attach-like-usb-c-q8-q16).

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
runs the setup checker and `bounded-agent version` prints the version and the settings folder.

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
header for a description of every panel. [demo-script.md](demo-script.md) walks through every
attack.

## Stop

```powershell
.venv\Scripts\python.exe tools\demo.py down
```

`down --volumes` also deletes the lab's state. `tools\demo.py status` says what is running.

## The document portal, from a clone

The lab repository's second system, the **document portal**, serves the
[agent contract](contracts/agent-contract-v1/README.md) natively. From the lab repository's
`portal/` folder, with Docker Desktop running:

```powershell
docker compose up -d --build --wait --wait-timeout 120
.venv\Scripts\python.exe -m pip install -e .     # in the agent's clone, once
bounded-agent attach portal-demo
```

Attach finds the contract on `127.0.0.1:8775`, checks it, uses the reviewed manifest this agent
ships for the portal (pinned in `manifests/lock.json`), and starts the portal's own agent on a free
port. Each system gets its own agent, folders and port, so the warehouse's agent can keep running
beside it.

## If something goes wrong

Run the setup checker. Every problem it finds comes with a fix, and it never prints your key:

```powershell
.venv\Scripts\python.exe tools\check_setup.py
```

- **`up` says the lab didn't start:** check Docker Desktop and ports 8765/8766. If you set
  `LAB_CONSOLE_PORT`, make sure that exact port is free, or unset it to choose automatically.
- **The log says the analysis was refused or Investigation stopped:** fix `overrides.toml` or the key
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
