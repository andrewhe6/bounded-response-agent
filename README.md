# Bounded Response Agent

An educational security agent for Docker Compose systems. It watches a system every few seconds,
flags unusual activity (events that match reviewed detection rules, and anomalies in the system's
counters), has a model analyze what it flagged, and proposes the least disruptive response. It
applies a response only after you approve it, except the one kind of action **bounded autonomy**
may take by itself, and only where the policy you reviewed allows it.

Attach it to your own Docker lab, another team's lab, or an off-the-shelf app with synthetic
data. Never to a real system, account, firewall or host.

## Install

You need **Docker Desktop** (or Docker Engine with Compose v2). Install the agent one of two
ways; both use the same script, which brings the rest ([uv](https://docs.astral.sh/uv/), Python
3.14 and the agent, in folders of their own), needs no administrator rights and ends the same way.

### Option 1: the one-line installer

Installs the latest release. **Windows**, in PowerShell:

```powershell
irm https://github.com/andrewhe6/bounded-response-agent/releases/latest/download/install.ps1 | iex
```

**macOS and Linux:**

```sh
curl -LsSf https://github.com/andrewhe6/bounded-response-agent/releases/latest/download/install.sh | sh
```

### Option 2: from a clone

Installs the code in your clone: before the release is public, or to read the code first. You
also need git. **Windows:**

```powershell
git clone https://github.com/andrewhe6/bounded-response-agent.git
cd bounded-response-agent
powershell -ExecutionPolicy ByPass -File install\install.ps1
```

**macOS and Linux:**

```sh
git clone https://github.com/andrewhe6/bounded-response-agent.git
cd bounded-response-agent
sh install/install.sh
```

The script builds the clone with uv and installs it; to upgrade, `git pull` and run it again. If
this terminal can't find `bounded-agent` afterwards, the script says so: open a new terminal.

### What happens next

```mermaid
flowchart LR
    A["Run the installer"] --> B["uv installs Python 3.14<br/>and bounded-agent"]
    B --> C["setup: choose a model,<br/>paste its key"]
    C --> D["attach: the agent<br/>watches your system"]
    D --> E["review: one yes<br/>lets it act"]
```

Setup asks which model the agent's analyses use: **OpenAI** (you paste an API key), **another
OpenAI-compatible gateway** that serves the Responses API (its URL and key), or **none for now**
(the agent watches and flags but analyzes nothing; run `bounded-agent setup` again to add one).
The key is never shown or printed. On a first install, when a Compose project is running, setup
offers to go straight on to attach.

**Success looks like** `bounded-response-agent 4.0.0`, every check `[ OK ]` (a warning about the
model is fine if you chose none), and `Setup OK.`. [docs/install.md](docs/install.md) has the
details: a wheel you were given, uv or pipx by hand, and where the files go.

## Attach it to your system

Start your system as you always do (`docker compose up -d` in its folder), then:

```
bounded-agent attach --yes                 # every project that says how it attaches, watching at once
bounded-agent attach my-project --yes      # or one project by name
bounded-agent review <system>              # one confirmation lets the agent act
```

Without `--yes`, attach asks each question with its default (press Enter to take it). It:

1. **Finds how to read the system.** A system that serves the
   [agent contract](docs/contracts/agent-contract-v1/README.md) is used as it is. For any other
   app, attach writes an **adapter**, one extra container that reads the services' output (web
   access, JSON or Linux authentication lines; it proposes the format from the last 50 lines) and
   health checks. A Compose label can say it for you: `bounded-response.attach: "contract:<port>"`
   or `"logs:access"` (`json`, `auth`).
2. **Watches at once.** A system whose reads are open on loopback is watched with no change to
   your project. One that needs the adapter or a token restarts once with the agent's override:
   attach prints the `docker compose ... up -d` command and runs it when you say yes. Your app's
   own files are never changed.
3. **Drafts what the agent knows about it**: detection rules, counters, each control's wording,
   targets and limits, and the targets it never acts on. The Mapper drafts the system's map.
4. **Starts the system's agent** in the background (and, if you say yes, at each login), and
   prints its dashboard's link.

Until you review the draft, the agent only watches and refuses every control. `bounded-agent
review <system>` shows every part at once, offers the protected targets and a five-minute rate
limit the agent may apply on its own, and asks one question: **Let the agent act?** On a yes it
pins the files, gives the agent its tokens (restarting your project once, after your yes) and
restarts the agent. [docs/connect-a-system.md](docs/connect-a-system.md) walks through each step.

## Every day

| Command | What it does |
| --- | --- |
| `bounded-agent status`, `list` | One line per attached system: enabled, paused or not running, its mode, what waits, the loop's step |
| `bounded-agent requests`, `approve <id>`, `reject <id> [--reason TEXT]` | Answer what waits for you, with the same checks as the dashboard |
| `bounded-agent follow <system>` | Watch one agent's loop as it goes, and answer what starts waiting |
| `bounded-agent dashboard` | One page for every attached system: what waits, Pause and Resume, each one's dashboard |
| `bounded-agent undo <id>` | Ask for the undo of a control the agent applied; it then waits for your approval |
| `bounded-agent disable <system>`, `enable <system>` | Pause an agent in place (it offers to undo what it left), or resume it |
| `bounded-agent start <system>`, `stop <system>`, `autostart on\|off <system>` | Start or stop one agent; whether it starts when you log in |
| `bounded-agent check <system>` | Check that agent's setup; it says how to fix each problem and prints no secret |
| `bounded-agent detach <system>` | Stop its agent (after offering to undo what it left) and, after asking, remove its settings |

In the dashboard, **Now** names the loop's step, **The agent now** says what it is doing and
**YOUR TURN** marks what needs you.
The header's **Mode** is **Bounded autonomy**, **Approval only** or **Observe only**; switch at
any time.

## How it works: one loop

Each attached system gets its own agent, which runs one loop. Detection, the policy gate and the
Executor are trusted code with no model; the Mapper, Investigation and Response are model roles
with read-only tools.

```mermaid
flowchart TD
    S[("Your Compose system")] -- "events, health, counters" --> D["Detect: rules and anomalies"]
    D --> I["Investigate: what happened, to what"]
    I --> R["Respond: the least disruptive option"]
    R --> G{"Policy gate"}
    G -- "within the automatic limits" --> X["Act: apply and verify"]
    G -- "needs your approval" --> P["You approve or reject"]
    P -- "approve" --> X
    P -- "reject, with a reason" --> R
    X -- "one control" --> S
    X --> F["Follow up: did it work?"]
    F --> D
```

- **Map.** At attach, the Mapper drafts the system's map; your review pins it. Until then a map
  only adds caution.
- **Detect.** A flag asks for an analysis; it is never proof.
- **Respond.** The policy gate judges each proposal: automatic, approval, denied, or a
  recommendation that is never sent. After a rejection, Response thinks again (at most twice;
  your reason is a note it weighs, never an instruction).
- **Act and follow up.** Every control is journaled before it is sent and verified after; then
  Investigation checks what it did (contained, continuing or a side effect) and the loop goes on.

`bounded-agent status`, `follow` and the dashboards say which step it is at.

## What the agent will and won't do

- It proposes; you approve. One exact flow restriction, or a rate limit on one client for a few
  minutes that the system lifts itself, may run without you, and only when both the manifest and
  the policy you pinned allow it, within the policy's limits. It never acts on a protected target.
- It applies one control at a time, verifies it, rolls it back once if that fails, and never
  resends a control whose outcome it lost.
- It never runs a free-form command, never reads beyond what the contract's routes answer, and
  never changes your app's files. Beyond reading your projects' Docker configuration, attach
  runs only the `docker compose up` it printed, after your yes.
- Everything stays on your computer: the agent's dashboard and the system's contract are on
  `127.0.0.1`, and your settings, key and tokens stay in `~/.bounded-response-conf`.

## Upgrade and uninstall

To upgrade, run the one-line installer again, or `git pull` in your clone and run its script
again; your settings are kept, and the agents it stops for the upgrade start again. To uninstall, detach each system (`bounded-agent detach <system>`), then
`uv tool uninstall bounded-response-agent`; [docs/install.md](docs/install.md#uninstall) says which
folders remain.

## If something goes wrong

- **`bounded-agent` isn't found:** open a new terminal, or run it by the full path the installer
  printed.
- **The installer stops with "Access is denied":** a `bounded-agent` command still runs in another
  terminal (`follow`, `dashboard`); stop it with Ctrl+C and run the installer again.
- **Attach finds no project:** start the system first (`docker compose up -d`), or give its folder:
  `bounded-agent attach C:\path\to\project`.
- **The check fails:** `bounded-agent check <system>` says what to fix; then run
  `bounded-agent attach <system>` again. It continues where it stopped.
- **Nothing is analyzed:** no model is set up; `bounded-agent setup` adds one.
- **The agent proposes only monitoring:** its manifest has no comparison yet, which tells it what
  each control stops and costs. See [docs/connect-a-system.md](docs/connect-a-system.md#4-review-and-pin).

## The demo labs and development

The course demo runs the agent from a clone next to the
[bounded-response-docker](https://github.com/andrewhe6/bounded-response-docker) labs: you trigger
attacks from the warehouse lab's console and answer them in the dashboard. [docs/demo.md](docs/demo.md)
has its setup, the attacks and what each one gets. The offline tests run from a clone with
`.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider`: no model, no Docker, no private
settings.

## More documentation

- [docs/install.md](docs/install.md) and [docs/connect-a-system.md](docs/connect-a-system.md): install the agent, and attach it to a system.
- [docs/demo.md](docs/demo.md) and [docs/demo-script.md](docs/demo-script.md): the warehouse demo, and a presenter's walkthrough.
- [docs/architecture.md](docs/architecture.md): how the parts fit together, and the trust boundaries.
- [docs/connectors.md](docs/connectors.md) and [the agent contract](docs/contracts/agent-contract-v1/README.md): the connector interface, and the HTTP interface a system serves.
- [templates/adapter/README.md](templates/adapter/README.md): the adapter, for writing one by hand.
- [docs/design.md](docs/design.md): detailed behavior, settings and limits.
- [docs/warehouse-integration.md](docs/warehouse-integration.md): how the agent connects to the warehouse lab.
- [docs/action-catalog.md](docs/action-catalog.md) and [docs/threat-model.md](docs/threat-model.md): actions, tiers and threats.
- [docs/decisions/0003-product.md](docs/decisions/0003-product.md) and [0004-connectable-systems.md](docs/decisions/0004-connectable-systems.md): why the agent is built this way.
- [docs/releases/v4.md](docs/releases/v4.md), [docs/releases/v2.md](docs/releases/v2.md) and [docs/releases/MVP.md](docs/releases/MVP.md): the live verification records.
- [CHECKLIST.md](CHECKLIST.md) and [AGENTS.md](AGENTS.md): the plan, and the rules for agents and reviewers.
