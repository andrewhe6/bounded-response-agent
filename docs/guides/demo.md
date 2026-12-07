# Run the demos

Four demos, each with a lab system from
[bounded-response-docker](https://github.com/andrewhe6/bounded-response-docker). Everything is
synthetic: nothing here touches a real system.

| Demo | What it shows | Needs |
| --- | --- | --- |
| [The built-in demo](#the-built-in-demo) | The loop on the sign-in app, in five minutes | Bounded Response installed; no Docker |
| [The sign-in app and the SSH host](#the-sign-in-app-and-the-ssh-host) | Attach, the whole loop, the inbox, a protected target, an observed-only system | Bounded Response installed |
| [The warehouse lab](#the-warehouse-lab) | The course demo: seven attacks, and a different answer to each | Clones of both repositories |
| [The document portal](#the-document-portal) | A second system beside the first | A clone, or an install |

To use Bounded Response on your own system, you need no clone: [install it](install.md) and
[attach your system](attach.md).

## The built-in demo

The installed program carries a copy of the sign-in app. It needs no Docker and no clone:

```
bounded-agent demo            # the app on 127.0.0.1:8771 and :8773, attached with its shipped manifest
bounded-agent demo attack     # eight failed sign-ins as dana from the test client 198.51.100.7
bounded-agent demo stop       # detach it, stop the app, remove what the demo wrote
```

With a model, the attack is flagged, analyzed, and limited for at most five minutes on its own, as the
shipped policy allows; the dashboard shows each stage, and the follow-up says whether it held. With none,
it is flagged. The demo uses the system name `signin`, so it refuses to start while the Docker sign-in app
is attached under that name.

## The sign-in app and the SSH host

It takes about twenty minutes and a handful of model calls. You need Docker Desktop running,
Bounded Response installed with a model, and a clone of bounded-response-docker that has `signin/`
and `authlog/`.

**1. Start both** (in `bounded-response-docker/signin` and `authlog`):

```powershell
docker compose up -d --build --wait                 # in each folder
docker compose exec -T signin python verify.py      # "All checks passed."
```

**2. Attach both, by their labels:**

```powershell
bounded-agent attach --yes --synthetic
```

It lists *signin-demo: contract on 127.0.0.1:8780* and *authlog-demo: output read as bastion auth*,
and attaches both, watching only. The sign-in app's reads are open, so it is watched at once. The SSH
host gets an adapter and starts once with it. With a model set up, the Mapper agent drafts the sign-in
app's map.

**3. Let Bounded Response act on the sign-in app:**

```powershell
bounded-agent review signin
```

Keep the protected targets. Answer **yes** to *May Bounded Response limit one client on its own, for
at most 5 minutes?* Look over the five parts and the map, and answer **yes** to *Let Bounded Response
act?* It pins the files, makes the tokens, restarts `signin-demo` with them after your yes, and
restarts the instance. `bounded-agent status` then says *signin enabled*, with its mode.

**4. Failed sign-ins are limited automatically.** Keep the dashboard open:

```powershell
docker compose exec -T signin python signin.py attack       # 8 failed sign-ins as dana from 198.51.100.7
```

Within about a minute, the terminal flags *5 failed sign-ins from 198.51.100.7 within 60 seconds*
(rule S1), the Investigation agent reads the evidence, and the Response agent proposes *Limit one
client's sign-in attempts* on `198.51.100.7`, 3 a minute for 5 minutes. The card says *Within the
policy's automatic limits* and *Approved by policy*. Check it in the app:

```powershell
docker compose exec -T signin python signin.py status       # "limits": {"198.51.100.7": 3}
```

**5. The app lifts the limit itself.** Run `bounded-agent stop signin`, wait five minutes, and run
`signin.py status` again: `"limits": {}`. Then `bounded-agent start signin`.

**6. A bigger action waits for you, and the loop goes on:**

```powershell
docker compose exec -T signin python signin.py attack --client 198.51.100.11 --count 7
docker compose exec -T signin python signin.py attack --client 198.51.100.12 --count 7
docker compose exec -T signin python signin.py attack --client 198.51.100.13 --count 7
```

One client's limit can't stop three, so the Response agent usually proposes *Disable one account* on
`dana`. The card says *Needs your approval under the policy*. Now start new activity:

```powershell
docker compose exec -T signin python signin.py attack --client 198.51.100.14 --user bob --count 7
```

The request stays under **Needs your decision**, at the top, and the new burst is analyzed. Answer the request there,
from a terminal (`bounded-agent requests`, then `bounded-agent approve <id>`), or in
`bounded-agent follow signin`. Approve it, and `signin.py status` shows `"disabled": ["dana"]`. Reject
it instead (`bounded-agent reject <id> --reason "..."`), and the Response agent re-thinks without it.
After each control, a follow-up looks at what it did. The model chooses its own proposals: if it
proposes something else, answer that one; the inbox works the same.

**7. A protected target is denied:**

```powershell
docker compose exec -T signin python signin.py attack --client 198.51.100.15 --user admin --count 7
```

If the Response agent proposes to disable `admin`, the card says the Policy Gate denied it, and
nothing is sent. The denial is listed under **Needs your decision** > *Denied and recommended*.

**8. An operation no connector offers is a recommendation.** When the Response agent recommends one
(a second factor for an account, say), the card and the inbox list it. It is never sent.

**9. The second source, observed only.** The SSH host is named `bastion`, after its labeled service.
Review it (`bounded-agent review bastion`) and confirm. Then, from `authlog/`:

```powershell
docker compose exec -T bastion python bastion.py attack
```

Its dashboard flags *5 failed sign-ins from 198.51.100.7 within 60 seconds on bastion*, with the same
rule as the web app's. It proposes continued monitoring, the only option: the host offers no control.

**10. A guessed password that works, and one account from many clients.**
`docker compose exec -T signin python signin.py attack --count 3 --succeed` flags S2 (three failures, then the
right password); the card shows the techniques it is consistent with and a plan trusted code worked out from
D3FEND ([attack knowledge](../parts/attack-knowledge.md)). `... signin.py spread --user carol` flags S3: one
account's failures from five clients, which S1 never sees.

**11. Disable, enable, clean up.** `bounded-agent disable signin` offers to undo the disabled account
(approve it) and disables the instance. `bounded-agent enable signin` enables it and says what it
missed. `bounded-agent dashboard` shows both systems on one page. Then
`bounded-agent detach signin` and `bounded-agent detach bastion`, and `docker compose down -v` in both
folders.

The same claims run offline (`tests/systems/test_usbc_demo.py` names the test for each), and the live
record is in [releases/Q-attach.md](../releases/Q-attach.md#attach-like-usb-c-q8-q16).

## The warehouse lab

You trigger attacks from the **lab console** and answer them in the **dashboard**.
[Present it](#present-it) walks a presenter through it.

### What you need

- **Python 3.14**, **Git** and **Docker Desktop** (running).
- Ports **8765** and **8766** free for the lab. The dashboard and the lab console choose free loopback
  ports themselves.
- For analyses: an **OpenAI-compatible model gateway** (Responses API) and its key. Without it, the
  lab, the dashboard and detection still work, but nothing is analyzed.

### First time only

Commands are for PowerShell; the bash form follows where it differs.

**1. Clone both repositories into the same folder.**

```powershell
git clone https://github.com/andrewhe6/bounded-response-agent.git
git clone --branch warehouse-v3.5.0 https://github.com/andrewhe6/bounded-response-docker.git
cd bounded-response-agent
```

The lab is pinned here: **`warehouse-v3.5.0`**, the one release this build works with. Git reports a
detached HEAD, which is expected.

**2. Set up.** This creates `.venv`, installs the packages, and creates your private settings. It
never overwrites an existing file.

```powershell
py -3.14 dev\demo.py setup
```

bash: `python3.14 dev/demo.py setup`

**3. Fill in the settings it created** in the private folder, `~/.bounded-response-conf/`:

- `integrations.toml`: set `lab_dir` to the full path of the lab's `warehouse` folder.
- `overrides.toml`: set `model` and `base_url`.
- `llm_gateway_key.txt` (create it beside them): the API key, alone on one line.

**Optional.** `.venv\Scripts\python.exe -m pip install -e .` installs the `bounded-agent` command into
the virtual environment.

### Start

Start Docker Desktop, then from the `bounded-response-agent` folder:

```powershell
.venv\Scripts\python.exe dev\demo.py up
```

bash: `.venv/bin/python dev/demo.py up`

This starts the lab and an instance, and opens two browser tabs:

- the **dashboard**, on <http://127.0.0.1:8000> if that port is free;
- the **lab console**, from a link that carries the lab's access token. To open it again, run this in
  the lab's `warehouse` folder and open the link it prints:
  `docker compose exec orders python demo.py console`.

`up --port 8001` asks for an exact dashboard port, and `$env:LAB_CONSOLE_PORT = "8768"` for an exact
console port. Running `up` again reuses the running demo; `dev\demo.py status` says what runs.

`up --fresh` starts the instance with a store and journals of its own, in a new folder under
`runtime\runs\`, so nothing an earlier run decided carries over: the
[decision history](../parts/decision-history.md) keeps an undone or rejected control waiting for you for a
day, and a fresh folder starts that history empty. Nothing is deleted; `status` names the folder. Run
`down` first if a demo runs, so the lab starts a new run too.

### Try it

In the lab console, click an attack under **Attacks**. Within seconds the dashboard flags it, and
after about 20 seconds there is an answer. The sidebar on the left moves between views; start on the **System panel**:

1. **The bar at the top**: one line that says what the instance is doing, and the **Mode**. When something needs
   you, an amber **Needs your decision** bar under it names the incident on every view and takes you to it. The
   sidebar's **System panel** and the browser tab count what waits.
2. **Incidents**, on the left: each flagged incident with its own ID. **Needs your decision** comes first: everything
   that waits for you (a proposal, a request, an undo or a repair), one card each, with the page's only Approve and
   Reject buttons. A card says what it stops and what it costs; its **Details** show why, every option and the
   evidence. A request whose incident the Response agent is still deciding shows once it is done. Then the other open
   incidents with the stage each has reached; closed ones, with their outcome, are in History. A change with no undo is
   marked *Permanent · no undo*, and its approval asks for one more tick. Click an incident, or its ID anywhere, to
   open its drawer: its stages with their times, its **Decision** and its **Result**, and **What the agents are
   doing**. **In effect** lists the controls that hold now.
3. **The map**, top right, and **the terminal** under it: one line per stage, naming its incident. While nothing
   happens, the scans fold into one line that says how long it has been running.
4. **Records** in the sidebar: **History** (every incident, with its decisions and what came of them), the evidence
   and the audit.
5. **Settings** in the sidebar: **Controls** (analyze now, the watch, disable, the counters, the system check),
   **Policy** (the modes, suggestions, a draft), **Flows**, **Model use** and **Connection**. **Theme** switches light
   and dark.

| Attack | What Bounded Response does |
| --- | --- |
| `exfil` or `burst` | Restricts that one network flow automatically, then offers to undo it |
| `stager` | Proposes blocking the archive destination |
| `drop` | Proposes disabling the helper's account |
| `compromise` | Proposes moving order intake to the backup, then isolating the workstation |
| `tamper` | Offers to lift a block applied outside Bounded Response |
| `covered-burst` | Nothing: an approved change covers the activity |
| `siphon` | No rule matches; the volume is an anomaly, and it proposes blocking the archive |
| `masquerade` | Flags a process named like the approved reconciler, under the helper's account; proposes continued monitoring, since its uploads ride an approved flow, and names what the lab doesn't offer |

Switch the **Mode** in the bar at any time. Turn on **Explain**, in the sidebar, for a description of every panel.

### Present it

About 25 minutes, for an audience. The model's wording varies from run to run; trusted code's checks don't, and
the offline suite runs every step without Docker or a model (`tests/warehouse/test_matrix.py`). A 10-minute version
(`exfil`, `stager` and `drop`, with their undos) was rehearsed live on 2026-11-29: its timings and what it found are
in [the record](../releases/DEMO-rehearsal.md).

**Before the audience arrives.** Put the dashboard and the lab console side by side, and check: **Healthy** in the
sidebar, **Active controls** none on the **System panel**, **Mode** Bounded autonomy in the bar. Let ordinary traffic run for two
minutes, until **Controls** shows the counters' learned rates **ready**, before `siphon`. In the lab console, open
**More** and click **New run**. If you rehearsed the failure step in the last 24 hours, or undid or rejected the
restriction yourself, `exfil`'s restriction will wait for you: the
[decision history](../parts/decision-history.md) remembers it across runs. Point at the reason on the card, or
start with `dev\demo.py down`, then `dev\demo.py up --fresh`.

You may leave an offered undo waiting while you launch the next attack: activity flagged meanwhile opens an incident
of its own beside the undo's, and the undo stays offered unless the new control holds its target, or needs or hides
it (FIX-16).

Then, in this order:

1. **No attack.** The map shows orders on both lanes, stock reads, and reconciliation and reports reaching the
   archive. Business traffic is counted, not logged as events, so it never looks suspicious, and a scan makes no
   model call.
2. **`exfil`.** Two flags (R1, a new process; R2, an upload the baseline doesn't approve), then **Approved by
   policy**, **Applying** and **Verified**: the one action that may run without asking, within the limits
   **Automatic actions** shows on the **System panel**. After 30 quiet seconds its undo is proposed; every undo needs you.
3. **Approval only.** Switch the mode and click `burst`: the same restriction now waits under **Needs your decision**, with
   why and its business impact on its card; open **Map** and **Preview: if you approve** shows it there.
4. **`covered-burst`.** The same signals, plus an approved change that covers them: trusted code records
   **continue monitoring** with no model call. The rules flag; the checks decide.
5. **`stager`, `drop`, `compromise`.** Different attacks, different answers, each with its business impact:
   block one destination; disable one account; move order intake to the backup, then isolate the workstation as
   the plan's next step.
6. **`tamper`.** A control changed outside Bounded Response is listed under **Active controls**, and its undo is
   proposed.
7. **A failure, rolled back.** **More**, **Arm fault**, then `exfil`: verification fails, the Execution agent
   rolls its control back, and a repair is proposed, which always needs you. Click `exfil` again: the same
   restriction now waits for you, and its card and **History** say why. What went wrong makes it more careful for a
   day; nothing that went well makes it less careful.
8. **`siphon`.** No rule matches; the counters do (A4 over the reviewed limit, or A2 far above the learned
   rate). An anomaly is a measurement worth an analysis, never proof.
9. **Observe only, and a restart.** In Observe only, `exfil` is flagged, analyzed and proposed, and nothing runs.
   Back in Bounded autonomy, stop the instance (Ctrl+C) during **Applying** and run `up` again: **Connection**
   shows the control **reconciled after a restart**, read from the lab and never sent again.
10. **More systems.** The [document portal](#the-document-portal) beside it (`rogue-upload` restricted
    automatically; `key-scrape`, `mass-overwrite` and `tainted-upload` waiting for you), and the
    [sign-in app](#the-sign-in-app-and-the-ssh-host)'s plans worked out from ATT&CK and D3FEND. The core is the
    same for every system; what differs is reviewed data.
11. **More options.** Attached through the lab's adapter (`bounded-agent attach warehouse-demo`), the warehouse offers
    narrower controls than the course's six: `stager` is answered by quarantining the one export it staged, and `drop`
    by ending the helper account's sessions on `workstation-07` only. Every card's **Details** also list the choices that
    change nothing (gather evidence, watch closer, wait, escalate), and the narrowest scope comes first. Once the
    quarantine holds, the comparison offers wiping the export, marked *Permanent · no undo* and ranked last; its
    approval asks for one more tick. On the portal, `link-leak` proposes suspending one document's share link, and
    `rogue-upload`'s options include rate-limiting the partner uploads for five minutes, a kind that may run
    automatically (D81) and that the portal lifts by itself.

Finish on **History**, **Audit**, **Evidence** and **Connection**.

### Stop

```powershell
.venv\Scripts\python.exe dev\demo.py down
```

`down --volumes` also deletes the lab's state.

## The document portal

The portal serves the [agent contract](../contracts/agent-contract-v1/README.md) itself. From the lab
repository's `portal/` folder, with Docker Desktop running:

```powershell
docker compose up -d --build --wait --wait-timeout 120
bounded-agent attach portal-demo
```

Attach finds the contract on `127.0.0.1:8775`, checks it, uses the reviewed manifest this build ships,
and starts the portal's instance on a free port. The warehouse's instance can keep running beside it.

## If something goes wrong

The setup check says how to fix each problem, and never prints your key:

```powershell
.venv\Scripts\python.exe dev\check_setup.py
```

- **`up` says the lab didn't start:** check Docker Desktop and ports 8765 and 8766. If you set
  `LAB_CONSOLE_PORT`, make sure that port is free.
- **The log says an analysis was refused, or that the Investigation agent stopped:** fix
  `overrides.toml` or the key file.
- **Flagged activity waits for a dashboard:** from a clone, an analysis starts only while the
  dashboard is open. Set `analyze_headless = true` under `[watch]` in `integrations.toml` to change
  that; automatic actions can then run with no one watching.
- **Writes says another instance writes:** a second instance runs on the same settings. Stop it, or
  wait 30 seconds after it stopped.
- **The setup check warns about `hourly_model_calls`:** delete that line from `integrations.toml`.

## Run the tests

```powershell
.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
```

They run offline: no model, no Docker, no lab and no private settings.
