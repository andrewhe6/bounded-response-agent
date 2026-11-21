# Bounded Response Agent

An educational security agent for Docker Compose systems. It watches a system every few seconds,
flags unusual activity (events that match reviewed detection rules, and anomalies in the system's
counters), has a model analyze what it flagged, and proposes the least disruptive response. It
applies a response only after you approve it, except the one kind of action **bounded autonomy**
may take by itself, and only where the policy you reviewed allows it.

Attach it to your own Docker lab, another team's lab, or an off-the-shelf app with synthetic
data. Never to a real system, account, firewall or host.

## Install

You need **Docker Desktop** (or Docker Engine with Compose v2). The installer brings everything
else: [uv](https://docs.astral.sh/uv/), Python 3.14 and the agent, in folders of their own, with no
administrator rights.

**Windows** (PowerShell):

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://github.com/andrewhe6/bounded-response-agent/releases/latest/download/install.ps1 | iex"
```

**macOS and Linux:**

```sh
curl -LsSf https://github.com/andrewhe6/bounded-response-agent/releases/latest/download/install.sh | sh
```

At the end it asks which model the agent's analyses use: **OpenAI** (you paste an API key),
**another OpenAI-compatible gateway** that serves the Responses API (you give its URL and key), or
**none for now**. With none, the agent still watches, detects and flags, but analyzes nothing; run
`bounded-agent setup` again to add one. The key is never shown or printed.

**Success looks like** `bounded-response-agent 4.0.0`, every check `[ OK ]` (a warning about the
model is fine if you chose none), and `Next: ... bounded-agent attach`. Open a new terminal if
`bounded-agent` isn't found in this one.

Want to read the installer first? It is short: [install/install.ps1](install/install.ps1),
[install/install.sh](install/install.sh). Download it and the wheel from the
[latest release](https://github.com/andrewhe6/bounded-response-agent/releases/latest), then run
`powershell -ExecutionPolicy ByPass -File install.ps1 .\bounded_response_agent-4.0.0-py3-none-any.whl`
(or `sh install.sh ./bounded_response_agent-4.0.0-py3-none-any.whl`).
[docs/install.md](docs/install.md) has the details, and pipx instead of uv.

## Attach it to your system

Start your system as you always do (`docker compose up -d` in its folder), then:

```
bounded-agent attach --yes                 # every project that says how it attaches, watching at once
bounded-agent attach my-project --yes      # or one project by name
bounded-agent review <system>              # one confirmation lets the agent act
bounded-agent requests                     # what waits for you; or `follow <system>`, or a dashboard
bounded-agent status                       # one line per attached system
```

Without `--yes`, attach asks each question with its default (press Enter to take it). It:

1. **Finds how to read the system.** A system that serves the
   [agent contract](docs/contracts/agent-contract-v1/README.md) is used as it is. For any other
   app, attach writes an **adapter**: one extra container that reads the services' output and
   health checks. It proposes each service's output format from its last 50 lines (**web access
   lines**, **JSON lines** or **Linux authentication lines**), or you write patterns. A Compose
   label can say it for you: `bounded-response.attach: "contract:<port>"` or `"logs:access"`
   (`json`, `auth`); `bounded-agent attach` with no project attaches every labeled one, watching
   only, after one yes.
2. **Watches at once.** A system whose reads are open on loopback is watched with no token, no
   change to your project and no restart. One that needs the adapter, or whose reads need a token,
   starts once with the agent's override; attach prints the `docker compose ... up -d` command and
   runs it when you say yes. Your app's own files are never changed.
3. **Drafts what the agent knows about it**: its title and mission, a detection rule for each kind
   of refused event and for a service going down, the counters to learn, each control's wording,
   targets, values and durations, and the targets it never acts on (those the system declares, and
   loopback). The Mapper drafts the system's map, when a model is set up.
4. **Starts the system's agent** in the background (and, if you say yes, at each login), with its
   analyses running with no dashboard open, and prints its dashboard's link.

Until you review the draft, the agent only watches and refuses every control.
`bounded-agent review <system>` shows every part at once (with the map, when there is one), offers
the protected targets and a five-minute rate limit the agent may apply on its own, and asks one
question: **Let the agent act?** On a yes it pins the files, gives the agent its tokens (restarting
your project once, after your yes) and restarts the agent. [docs/connect-a-system.md](docs/connect-a-system.md)
walks through each step and what success looks like.

## Every day

| Command | What it does |
| --- | --- |
| `bounded-agent status`, `list` | One line per attached system: enabled, paused or not running, its mode, what waits, the loop's step |
| `bounded-agent requests`, `approve <id>`, `reject <id> [--reason TEXT]` | Answer what waits for you, with the same checks as the dashboard |
| `bounded-agent follow <system>` | Watch one agent's loop as it goes, and answer what starts waiting |
| `bounded-agent dashboard` | One page for every attached system: what waits, Pause and Resume, each one's dashboard |
| `bounded-agent undo <id>` | Ask for the undo of a control the agent applied; it then waits for your approval |
| `bounded-agent disable <system>`, `enable <system>` | Pause an agent in place (it offers to undo what it left), or resume it |
| `bounded-agent start <system>`, `stop <system>` | Start or stop one system's agent in the background |
| `bounded-agent autostart on\|off <system>` | Whether its agent starts when you log in |
| `bounded-agent review <system>` | Let the agent act (or pin the map the Mapper drafted since) |
| `bounded-agent check <system>` | Check that agent's setup; it says how to fix each problem and prints no secret |
| `bounded-agent detach <system>` | Stop its agent (after offering to undo what it left) and, after asking, remove its settings |
| `bounded-agent setup` | Add a model, or check this computer again |

In the dashboard, **The agent now** says what it is doing and **YOUR TURN** marks what needs you.
The header's **Mode** is **Bounded autonomy**, **Approval only** or **Observe only**; switch at
any time.

## How it works: one loop

Once a system is attached, its agent runs one loop. Detection and the Executor are trusted code
with no model; the Mapper, Investigation and Response are model roles with read-only tools; the
policy gate is trusted code too. `bounded-agent status`, `follow`, the dashboards' **Now** say
which step it is at.

1. **Attach.** The agent starts watching the system (`bounded-agent attach`).
2. **Map.** The Mapper drafts the system's map from what the system already holds; your review
   pins it with the manifest. Until then a map only adds caution.
3. **Detect.** Detection (rules, thresholds and anomalies in the counters) flags unusual activity
   and hands it to Investigation. A flag asks for an analysis; it is never proof.
4. **Investigate.** Investigation gathers the context and names the affected units and the target.
5. **Respond.** Response compares the options and proposes the best one; the policy gate judges it:
   automatic, approval, denied or recommendation.
6. **Act.** The Executor applies it, journaled and verified: at once within the policy's automatic
   limits, or after you approve. When you reject it, Response thinks again (at most twice, less
   disruptive options first; your reason is a note it weighs, never an instruction).
7. **Follow up.** Investigation analyzes what the action did (contained, continuing or a side
   effect, checked against Detection), and the loop goes back to step 3.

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

Run the installer again to upgrade; your settings are kept. It stops the running agents first;
start each again with `bounded-agent start <system>`. To uninstall, detach each system
(`bounded-agent detach <system>`), then `uv tool uninstall bounded-response-agent`.
[docs/install.md](docs/install.md#uninstall) says which folders remain and how to remove them.

## If something goes wrong

- **`bounded-agent` isn't found:** open a new terminal; the installer put it on your PATH.
- **Attach finds no project:** start the system first (`docker compose up -d`), or give its folder:
  `bounded-agent attach C:\path\to\project`.
- **The check fails:** `bounded-agent check <system>` says what to fix; then run
  `bounded-agent attach <system>` again. It continues where it stopped.
- **Nothing is analyzed:** no model is set up (`bounded-agent setup` adds one), or no dashboard is
  open: the agent starts an analysis only while its dashboard is open, unless you set
  `analyze_headless = true` under `[watch]` in the system's `integrations.toml`.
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
