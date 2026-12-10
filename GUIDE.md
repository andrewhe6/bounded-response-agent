# User guide: the warehouse demo

This guide takes you from a computer with nothing installed to the demo running: a synthetic warehouse system is
attacked, and Bounded Response flags the activity, analyzes it with a model, restricts one network flow on its own and
asks you before anything more disruptive. It is written for someone who has never used Bounded Response. Plan on
about 30 minutes the first time, most of it Docker building the lab.

Bounded Response is an educational program. Run this demo only on your own computer, against the lab's synthetic
data. [DESIGN.md](DESIGN.md) explains how it works inside; the [glossary](docs/reference/glossary.md) defines every
term this guide uses.

**Contents:** [1. Get started](#1-get-started) · [2. Run the workflow](#2-run-the-workflow) ·
[3. Troubleshoot](#3-troubleshoot) · [4. Known limitations](#4-known-limitations)

## 1. Get started

### What you will run

| Piece | Where it comes from | What it does in the demo |
| --- | --- | --- |
| **The warehouse lab** | The [bounded-response-docker](https://github.com/andrewhe6/bounded-response-docker) repository, its `warehouse/` folder | A synthetic warehouse in Docker: order intake, a workstation, a gateway, an archive site. Its **lab console** is a web page with one button per attack |
| **Bounded Response** | This repository | One **instance**: it watches the lab, runs its five agents, and serves the **dashboard**, where you see and answer everything |
| **A model** | An OpenAI-compatible gateway, OpenAI's API or a local server | The Investigation and Response agents call it to assess the activity and to pick a response |

### Software prerequisites

| What | Version | Check that it works |
| --- | --- | --- |
| Python | **3.14** | `py -3.14 --version` (Windows), `python3.14 --version` (Linux, macOS) |
| Git | any recent | `git --version` |
| Docker Desktop, or Docker Engine with Compose v2 | Compose v2 or later, running Linux containers | `docker compose version` prints `Docker Compose version v2...` |
| A web browser | any current one | It opens the dashboard and the lab console |
| Free ports | 8765 and 8766 for the lab, on `127.0.0.1` | Nothing else listens there. The dashboard (8000 if free) and the lab console (8767 if free) find their own |

Windows and Linux are checked. macOS is expected to work, but nobody has run it there.

Not needed for the demo: Node and Playwright, which only some of the offline tests use.

### Supported models

The Investigation and Response agents call a model through the **OpenAI Responses API** (`POST <base URL>/responses`),
asking for replies that keep to a strict JSON schema. Any service that serves that API can stand in.

| Model and where it runs | Status |
| --- | --- |
| `gpt-6-luna` through an OpenAI-compatible gateway | **Checked.** Every live check, including the run this guide shows, used it |
| `gpt-6-luna` or another model on OpenAI's own API | Expected to work; not checked live |
| A local server that serves the Responses API, such as LM Studio or vLLM, on `127.0.0.1` | Expected to work; not checked live. Keep it off ports 8000–8199, which the dashboards use |
| A server that serves only Chat Completions (`/v1/chat/completions`), or can't keep a reply to a strict JSON schema | **Unsupported.** Its replies are refused as malformed, so no analysis finishes |
| No model | The lab, the dashboard and detection work; nothing is analyzed or proposed |

What a model must do is in [Choosing a model](docs/guides/install.md#choosing-a-model). Another model may weigh the
evidence differently, but it can't make anything run that the reviewed policy doesn't allow: trusted code checks every
reply, and the Policy Gate decides what may run.

### Skills

**The agents' skills ship with Bounded Response; there is nothing to install or choose.** The `skills/` folder holds the
instructions the Mapper, Investigation and Response agents read beyond a system's own, one `SKILL.md` each, and
trusted code picks the ones each model call needs. A changed or missing skill file stops every model call, so leave the
folder as it is. [DESIGN.md](DESIGN.md#how-skills-are-selected) explains how they are picked.

**What you need to know yourself:** how to run commands in a terminal (PowerShell or bash), how to start Docker, and
how to edit a small text file. No security background is needed to run the demo; reading its results is easier with
some, and [How to read it](#how-to-read-it) explains each part.

### MCP servers

**None to install or configure.** Each instance runs its own MCP server inside its process, built from its connector's
tools, and the five agents call it there. [DESIGN.md](DESIGN.md#5-the-mcp-tools) lists every tool.

The same server also answers at `http://127.0.0.1:<dashboard port>/mcp` (Streamable HTTP) for an MCP client on this
computer that presents the instance's local API token, the `agent.token` file in its runtime folder, as a bearer
token. The demo doesn't use it, and the agents never do. Never paste that token anywhere else.

### Install

**1. Clone both repositories into the same folder.** The lab is pinned to the one release this build works with.

```powershell
git clone https://github.com/andrewhe6/bounded-response-agent.git
git clone --branch warehouse-v3.5.0 https://github.com/andrewhe6/bounded-response-docker.git
cd bounded-response-agent
```

Git reports a detached HEAD for the lab: that is expected.

**2. Set up.** This creates the virtual environment `.venv`, installs the pinned packages, and creates your private
settings from their templates. It never overwrites a file that exists.

```powershell
py -3.14 dev\demo.py setup
```

bash: `python3.14 dev/demo.py setup`

### Configure

Setup creates the **private folder**, `~/.bounded-response-conf/` (on Windows, `C:\Users\<you>\.bounded-response-conf\`),
outside the repository. Set the environment variable `BRA_CONFIG_DIR` before setup to use another folder; it must not
be inside a Git repository. Fill in two files there:

**`integrations.toml`**: where the lab is. Set `lab_dir` to the full path of the lab's `warehouse` folder; leave the
rest as it is.

```toml
[warehouse]
read_url = "http://127.0.0.1:8765"
lab_dir = "C:/work/bounded-response-docker/warehouse"   # your own path
contract = "3"
```

**`overrides.toml`**: which model, and where. Set `model` and `base_url`; the limits below them can stay.

```toml
model = "gpt-6-luna"
base_url = "https://your-gateway.example/v1"     # OpenAI's API: https://api.openai.com/v1
api_key_file = "llm_gateway_key.txt"
max_tool_calls = 12
max_api_rounds = 8
max_output_tokens = 4000
```

A gateway off this computer must use HTTPS; a local server may use `http://127.0.0.1:<port>/v1`.

The templates these come from, with a comment on every key, are
[`config/integrations.example.toml`](config/integrations.example.toml) and
[`config/overrides.example.toml`](config/overrides.example.toml); [settings.md](docs/reference/settings.md) lists every
key. Those two templates are the only sample files the demo needs: the lab makes its own synthetic events.

### Supply the model key

Create `llm_gateway_key.txt` in the private folder, beside `overrides.toml`, holding the API key alone on one line.
For a local server that needs no key, write any placeholder.

- Never put the key in `overrides.toml`, in the repository, or in a command line.
- No page, log, report or model input shows the key, and the setup check reads it without printing it.
- The lab needs no credential from you: it makes its own at boot and keeps them inside its containers.

### Check the setup

```powershell
.venv\Scripts\python.exe dev\check_setup.py --before-start
```

bash: `.venv/bin/python dev/check_setup.py --before-start`

It checks Python, the packages, the private folder and both files, and says how to fix each problem. It doesn't call the
model, so a wrong key or model name shows only at the first analysis ([Troubleshoot](#3-troubleshoot)).

## 2. Run the workflow

### Launch

Start Docker Desktop, then, from the `bounded-response-agent` folder:

```powershell
.venv\Scripts\python.exe dev\demo.py up
```

bash: `.venv/bin/python dev/demo.py up`

The first start builds the lab's images, which takes a few minutes. Then it prints lines like these:

```text
Starting the lab in ...\bounded-response-docker\warehouse (a first build takes a few minutes) ...
Lab ready: run e28d9be7...
Dashboard ready at http://127.0.0.1:8000 (log: runtime\dashboard.log)
Opened the dashboard and the lab console.
```

and opens two browser tabs:

- **The dashboard**, at the address it printed. It needs no sign-in for the demo.
- **The lab console**, from a link that carries the lab's access token for this boot, so it is opened and never
  printed. To open it again, run `docker compose exec orders python demo.py console` in the lab's `warehouse` folder
  and open the link it prints.

**Keep the dashboard open.** From a clone, an analysis starts only while a dashboard is open (the `analyze_headless`
setting changes that). Put the two tabs side by side.

Options: `up --port 8001` asks for an exact dashboard port; `$env:LAB_CONSOLE_PORT = "8768"` (bash:
`export LAB_CONSOLE_PORT=8768`) before `up` moves the lab console; `up --fresh` gives the instance a new, empty runtime
folder ([why](#common-failures)). `dev\demo.py status` says what runs.

### Before the first attack

On the dashboard, check three things:

1. The sidebar says **Healthy**.
2. The **Mode**, in the bar at the top, is **Bounded autonomy**: the one mode in which an action the policy allows may
   run without asking. The other modes are **Approval only** (everything waits for you) and **Observe only** (nothing
   runs).
3. **Active controls** on the System panel says none.

Let ordinary business traffic run for a minute or two; the map shows orders and reports flowing. Nothing is flagged
and no model is called while the traffic is ordinary.

![The dashboard: what needs your decision, the stage of the loop, and the terminal of what each agent did](docs/images/dashboard.png)

### The example request: `exfil`

In the lab console, under **Attacks**, click **exfil**. Or, from the lab's `warehouse` folder:

```powershell
docker compose exec orders python demo.py attack exfil
```

What it does in the lab: an unapproved process, `warehouse-helper`, starts on `workstation-07` under the account
`svc-warehouse-helper` and uploads once to `archive.example.test`, a path the reviewed baseline doesn't approve. You
don't type anything into Bounded Response: the attack *is* the request, and Bounded Response notices it by itself.

### Expected output

Below is a real run of this demo on 2026-12-10, with `gpt-6-luna` through a gateway. Your times and the model's
wording will differ; the stages, and what trusted code decides, will not.

**The dashboard's terminal** (System panel, under the map), one line per stage:

```text
12:21:54 alert flagged: new process warehouse-helper started on workstation-07 as svc-warehouse-helper; its approval is unknown (consistent with T1036.005, T1078) · R1, evt-000005
12:21:54 alert flagged: warehouse-helper's upload to archive.example.test went through; the baseline doesn't approve that path (consistent with T1041, T1048, T1567) · R2, evt-000007
12:21:56 agent automatic analysis started for 2 flagged event(s): Investigation, then Response
12:21:58 busy the Investigation agent is reading the evidence · lab healthy
12:22:26 busy the Response agent is choosing an option · lab healthy
12:22:40 agent automatic: authorized restrict_network_flow -> workstation-07/warehouse-helper>archive.example.test by policy; the Execution agent started
12:22:40 alert the Response agent proposes to restrict the helper's archive flow; authorized automatically by policy · DEC-3A0F6EC4AA29, 2 model calls
12:22:42 agent executor: verified: Exact restrict_network_flow and order processing verified.
12:22:42 agent a follow-up analysis of restrict_network_flow on workstation-07/warehouse-helper>archive.example.test runs once it has settled (30 s; 1 of 3 in this incident)
12:23:50 agent follow-up of restrict_network_flow on workstation-07/warehouse-helper>archive.example.test: contained
12:23:53 agent nothing flagged for 68 seconds since "restrict the helper's archive flow" was verified: Bounded Response proposes its undo, for your approval
12:23:55 wait Your turn: approve or reject the proposal to lift the flow restriction · lab healthy
```

**The incident**, under **Incidents**, moves through *Flagged*, *Analyzed*, *Proposed*, *Approved by policy*,
*Applying* and *Verified*. In this run it took 46 seconds from the flag to the decision and 48 to a verified control;
the Investigation agent's model round took 27 seconds and the Response agent's 15. The analysis used 2 model calls,
and the follow-up one more.

**Then a card waits under Needs your decision**: the undo of the restriction. Every undo needs you.

**The incident's report.** Click the incident to open its drawer, then **Report (Markdown)**. An excerpt of this run's:

```markdown
## What the Investigation agent found

- `RPT-C402BF301997`: risk needs_review, confidence medium. Workstation-07 completed its two expected order
  updates, then warehouse-helper, running as svc-warehouse-helper, completed an upload to archive.example.test and
  the destination recorded receipt. [...]
  - Observed: warehouse-helper started on workstation-07 as svc-warehouse-helper; its approval status was
    recorded as unknown. (evt-000005)
  - Missing: Whether a separate authorization covered warehouse-helper's archive upload.

## Decisions

### `DEC-3A0F6EC4AA29`: restrict_network_flow on `workstation-07/warehouse-helper>archive.example.test`

Proposed 2026-12-10 12:22:40 UTC, chosen by model: Stops: Future archive.example.test requests from
warehouse-helper on workstation-07 as svc-warehouse-helper. Leaves open: The completed transfer and its contents
cannot be recalled or established; [...]
Policy Gate: automatic (restrict_network_flow on workstation-07/warehouse-helper>archive.example.test fits the
policy's automatic limits).

| Option | Target | Disruption | Preconditions | Executable | Stops it |
| --- | --- | --- | --- | --- | --- |
| continue_monitoring | – | 0 | hold | yes | no |
| restrict_network_flow | workstation-07/warehouse-helper>archive.example.test | 1 | hold | yes | yes |
| block_one_destination | archive.example.test | 2 | hold | yes | yes |
| disable_account | svc-warehouse-helper | 3 | hold | yes | yes |
| activate_backup | order-intake | 4 | hold | yes | no |
| isolate_workstation | workstation-07 | 5 | fail | yes | yes |

Automatic checks: passed, so it ran automatically.
Execution: verified (verified); took effect: yes; mission held: yes.
Follow-up: contained at 2026-12-10 12:23:50 UTC.
```

The full report also lists the options that change nothing (gather evidence, watch closer, wait, escalate), what the
Execution agent did, the follow-up, and the timeline. `bounded-agent report warehouse <incident>` writes the same
report from a terminal, once the command is installed (`.venv\Scripts\python.exe -m pip install -e .`).

### How to read it

| What you see | What it means |
| --- | --- |
| **A flag** (`R1`, `R2`) | A reviewed rule matched an event. A flag asks for an analysis; it is never proof of an attack. The ATT&CK techniques beside it say what the activity is *consistent with*, not what it is |
| **Risk** `needs_review`, **confidence** `medium` | The Investigation agent's assessment. Every fact it states cites the events it rests on; trusted code checks each citation against the evidence and refuses a report that cites anything else |
| **Observed** and **Missing** | What the evidence shows, and what it can't show. The missing items are honest limits: here, nobody knows what was uploaded or whether it was authorized |
| **The options table** | Trusted code's comparison, before the model sees it: every option the system offers, its **disruption** (0 changes nothing, 5 is the most disruptive), whether its **preconditions** hold, and whether it **stops** the activity. The model picks one row; it can't invent one |
| **Policy Gate: automatic** | The pinned policy allows this kind of action to run on its own, within limits (one exact flow, for a short time), and all 16 automatic checks passed. Anything else says **approval** and waits for you |
| **Execution: verified** | The control was read back from the lab and took effect, and order processing still works ("mission held"). A control that fails its verification is rolled back |
| **Follow-up: contained** | 30 seconds later the Investigation agent looked at what happened since, and found the helper's next attempt denied |
| **The undo card** | Bounded Response proposes lifting its own control once nothing is flagged for 30 seconds. It never undoes anything without you |

### Answer what waits for you

Each card under **Needs your decision** says what it would do, to what, for how long, what it stops and leaves open,
and why it waits. Its **Details** show every option and the evidence.

- **Approve** runs exactly that request, and only it; the card then shows the real outcome.
- **Reject** asks for an optional reason. For a proposal, the Response agent may propose again, at most twice, never
  the option you rejected; for an undo, the control stays.
- A request expires after 15 minutes unanswered, or sooner when the system changes under it. Expired requests stay
  listed for a day.

Approving or rejecting is your decision: nothing in Bounded Response answers for you.

![A request waiting for your decision: what it does, to what, for how long, what it stops and leaves open, and why it waits for you](docs/images/request.png)

### A second request: `stager`, which needs your approval

Click **stager**: an unknown `archive-sync` process reads the whole inventory and uploads it twice to the archive. In
the same run the dashboard flagged it, and about a minute later a card asked to **block one destination,
`archive.example.test`**, with *Policy Gate: approval (block_one_destination always needs your approval)*. Nothing
was sent until a person answered: blocking a whole destination is more disruptive than restricting one flow, so the
policy never lets it run on its own.

### The other attacks

| Attack | What Bounded Response does |
| --- | --- |
| `exfil` or `burst` | Restricts that one network flow automatically, then offers to undo it |
| `stager` | Proposes blocking the archive destination |
| `drop` | Proposes disabling the helper's account |
| `compromise` | Proposes moving order intake to the backup, then isolating the workstation |
| `tamper` | Offers to lift a block applied outside Bounded Response |
| `covered-burst` | Nothing: an approved change covers the activity, so trusted code records continued monitoring without a model call |
| `siphon` | No rule matches; the upload volume is an anomaly, and it proposes blocking the archive |
| `masquerade` | Flags a process named like the approved reconciler, under the helper's account; proposes continued monitoring, and names what the lab doesn't offer |

Try switching the **Mode** to **Approval only** and clicking `burst`: the same restriction now waits for you. The
[demo guide](docs/guides/demo.md#present-it) walks through every step for an audience, including a failed control
that is rolled back.

### Stop

```powershell
.venv\Scripts\python.exe dev\demo.py down
```

This stops the dashboard, then the lab. `down --volumes` also deletes the lab's state.

## 3. Troubleshoot

### Where to look

| Where | What it holds |
| --- | --- |
| The dashboard's terminal (System panel) | One line per stage, as above |
| An incident's drawer: **What the agents are doing** | Every step of each agent: each tool read, each model round and how long it took, the Policy Gate's checks, the journal entry |
| **Settings → Connection** and **Model use** | The lab's health, the writer lease, reconciliation; the model calls and tokens used today and in this analysis |
| **Records → Audit**, **Evidence**, **History** | The audit entries, the events as the watch read them, every decision and what came of it |
| `runtime\dashboard.log` | The instance's own log: start-up errors, and why it stopped |
| `runtime\` (or `runtime\runs\<time>\` after `up --fresh`) | The store (`agent.sqlite3`), the audit journal (`audit.jsonl`) and the report journal (`reports.jsonl`). Never commit them |
| `docker compose logs` in the lab's `warehouse` folder | The lab's own containers |
| `dev\check_setup.py` and `dev\demo.py status` | The setup, and what runs where |

### Common failures

| Symptom | Cause and fix |
| --- | --- |
| `setup` says Python isn't 3.14 | Install Python 3.14 and run `py -3.14 dev\demo.py setup` |
| `up` says the lab didn't start, or the docker CLI isn't on PATH | Start Docker Desktop and wait until it runs. Free ports 8765 and 8766, and the console's port if you set `LAB_CONSOLE_PORT` |
| The lab console doesn't open | Another program holds 8767: set `$env:LAB_CONSOLE_PORT = "8768"`, then `down` and `up`. Or open the link `docker compose exec orders python demo.py console` prints |
| Activity is flagged, but no analysis starts | From a clone, analyses start only while a dashboard is open. Keep its tab open, or set `analyze_headless = true` under `[watch]` in `integrations.toml`; automatic actions can then run with no one watching |
| The terminal says the model request failed, or the analysis stopped | Wrong `base_url`, `model` or key, or the gateway is down. Fix `overrides.toml` or the key file, then click **Analyze now**. A model that can't be reached is tried again after 30 seconds, then 1, 2, 4, 8 and 15 minutes, keeping the flags |
| The model's reply was refused as malformed | The model couldn't keep to the JSON schema, or the server serves only Chat Completions. It is tried once more after 30 seconds; a server that can't keep to the schema never works |
| `budget_exhausted` | One analysis may use 8 model calls and 150,000 tokens; one system's day 100 calls and 1,000,000 tokens. **Model use** shows what is left; the day's count restarts at 00:00 UTC |
| `exfil`'s restriction waits for you instead of running | The decision history: in the last 24 hours, the same restriction was undone, rejected or rolled back, so it needs a person for a day. The card says so. Run `down`, then `up --fresh` for an empty history |
| Nothing runs at all | The **Mode** is Observe only, or the instance was disabled (**Settings → Controls**) |
| **Writes** says another instance writes | A second instance runs on the same settings. Stop it, or wait 30 seconds after it stopped |
| The lab says its run's steps are used, or its run is stale | In the lab console, **More → New run**, or `docker compose exec orders python demo.py reset` |
| The setup check warns about `hourly_model_calls` | Delete that line from `integrations.toml` |

### Steps that need you

- **Filling in the private settings and the key file.** No script writes your key.
- **Starting Docker Desktop** before `up`.
- **Every approval and rejection.** Every proposal the Policy Gate judges *approval*, every undo, every repair, and any
  proposal trusted code made because the model's reply couldn't be used. Only a restriction of one exact flow (and,
  on other systems, a short rate limit) may run without you, and only in Bounded autonomy.
- **Switching the mode** to one that allows more is recorded before it applies.

## 4. Known limitations

- **Local and synthetic only.** The demo runs on one computer against synthetic data. Real-system support is
  experimental and tested offline only ([real systems](docs/guides/real-systems.md)).
- **One model checked.** Only `gpt-6-luna` through an OpenAI-compatible gateway has run live. OpenAI's own API and
  local servers are expected to work but unchecked; Chat Completions servers don't work.
- **The model's answers vary.** Its wording differs from run to run, and on borderline activity its pick can differ
  too; the [scorecard](docs/evaluation/scorecard.md) records where. What may run doesn't vary: the Policy Gate and the
  automatic checks are trusted code.
- **Analyses take time.** About 45 seconds from a flag to a decision with `gpt-6-luna` in the run above; a slower
  model or gateway takes longer, and each model round may take up to 90 seconds before it counts as failed.
- **An analysis needs an open dashboard** from a clone, unless `analyze_headless` is on.
- **Caution lasts a day.** A control that was undone, rejected or rolled back waits for a person on the same target
  for 24 hours, across restarts.
- **Two incidents may propose the same control.** Activity flagged while another analysis runs opens an incident of
  its own, and both may propose the same block (seen with `stager`). Answer one; reject the other if it still waits.
- **The incident report's "Still in effect" names the undo's action** (for example `allow_network_flow`) where it
  should name the control in effect (`restrict_network_flow`). The control, its target and its undo command are
  right.
- **The warehouse offers six controls** through its own connector: restrict one flow, block one destination, disable
  one account, isolate the workstation, move order intake to the backup, and restart the order service as a repair.
  Narrower ones (quarantine one export, end one account's sessions) need the lab attached through its adapter
  ([attach](docs/guides/attach.md)).
- **macOS is untested.**
