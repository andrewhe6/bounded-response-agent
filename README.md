# Bounded Response

An educational security program for Docker Compose systems. It watches a system every few seconds and
flags unusual activity. A model analyzes what was flagged and proposes the least disruptive answer. It
applies a control only after you approve it, or automatically where the policy you reviewed allows it.

Attach it to your own Docker lab, another team's lab, or an off-the-shelf app with synthetic data. Never to
a real system, account, firewall or host.

Every term is in the [glossary](docs/reference/glossary.md), and every doc in the [index](docs/README.md).

## Install

You need **Docker Desktop** (or Docker Engine with Compose v2). Install Bounded Response one of two ways.
Both use the same script, which brings the rest ([uv](https://docs.astral.sh/uv/), Python 3.14 and the
program, in folders of their own) and needs no administrator rights.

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

Installs the code in your clone: before the release is public, or to read the code first. You also need
git. **Windows:**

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

### What happens next

```mermaid
flowchart LR
    A["Run the installer"] --> B["uv installs Python 3.14<br/>and bounded-agent"]
    B --> C["setup: choose a model,<br/>paste its key"]
    C --> D["attach: an instance<br/>watches your system"]
    D --> E["review: one yes<br/>lets it act"]
```

Setup asks which model to use: **OpenAI**, **another OpenAI-compatible gateway**, or **none for now** (it
watches and flags, but analyzes nothing). Your key is never shown or printed. On a first install, when a
Compose project is running, setup names it and one yes goes straight on to attach.

**Success looks like** `bounded-response-agent 5.0.0`, `5 check(s) passed.` and `Setup OK.`
[install.md](docs/guides/install.md) has the details, how to upgrade and uninstall, and what to do when
something goes wrong.

## Attach it to your system

Start your system as you always do (`docker compose up -d` in its folder), then:

```
bounded-agent attach                       # every project that says how it attaches, then its review
bounded-agent attach my-project            # or one project by name
bounded-agent review <system>              # the review again, later: one confirmation lets it act
```

1. **Attach** finds the system and reads its [agent contract](docs/contracts/agent-contract-v1/README.md),
   or proposes an adapter for an app that has none, which you confirm once. It watches at once, and drafts what Bounded Response knows
   about the system. Your app's own files never change.
2. **Review**, straight after at a terminal, shows the draft and asks one question: **Let Bounded Response
   act?** Until you say yes, it only watches, and refuses every control. `--yes` stops before the review.

The [attach guide](docs/guides/attach.md) walks through each step.

## Every day

| Command | What it does |
| --- | --- |
| `bounded-agent status`, `list` | One line for each attached system: enabled, disabled or not running, its mode, what waits, its stage |
| `bounded-agent requests`, `approve <id>`, `reject <id> [--reason TEXT]` | Answer what waits for you, with the same checks as the dashboard |
| `bounded-agent follow <system>` | Watch one instance's loop as it goes, and answer what starts to wait |
| `bounded-agent dashboard` | The hub: one page for every attached system |
| `bounded-agent undo <id>`, `choose <system>` | Ask for the undo of a control, or choose another option; each then waits for your approval |
| `bounded-agent mode <system>`, `analyze <system>`, `map <system>` | Its mode, an analysis now, a new map: what the dashboard's buttons do |
| `bounded-agent disable <system>`, `enable <system>` | Disable an instance in place (it offers to undo what it left), or enable it |
| `bounded-agent start <system>`, `stop <system>`, `autostart on\|off <system>` | Start or stop one instance; whether it starts when you log in |
| `bounded-agent check <system>` | Check its setup; it says how to fix each problem and prints no secret |
| `bounded-agent detach <system>` | Stop its instance and, after asking, remove its settings |

In the dashboard, **Stage** names the stage of the loop, **Now** says what the instance is doing, and **YOUR
TURN** marks what needs you. **Mode** is **Bounded autonomy**, **Approval only** or **Observe only**; switch
at any time. [commands.md](docs/reference/commands.md) lists every command.

## How it works: one loop

Each attached system has its own instance, which runs one loop. The Detection and Execution agents and the
Policy Gate are trusted code with no model. The Mapper, Investigation and Response agents use a model, with
read-only tools.

```mermaid
flowchart TD
    S[("Your Compose system")] -- "events, health, counters" --> D["Detect: rules and anomalies"]
    D --> I["Investigate: what happened, to what"]
    I --> R["Respond: the least disruptive option"]
    R --> G{"Judge: the Policy Gate"}
    G -- "within the automatic limits" --> X["Act: apply and verify"]
    G -- "needs your approval" --> P["You approve or reject"]
    P -- "approve" --> X
    P -- "reject, with a reason" --> R
    X -- "one control" --> S
    X --> F["Follow up: did it work?"]
    F --> D
```

| Stage | What happens | Read more |
| --- | --- | --- |
| **Attach** | You connect a system; an instance watches it | [attach](docs/parts/attach.md) |
| **Map** | The Mapper agent drafts which flows each business function needs; your review pins it | [mapping](docs/parts/mapping.md) |
| **Detect** | The Detection agent flags unusual activity. A flag is never proof | [detection](docs/parts/detection.md) |
| **Investigate** | The Investigation agent reports what happened, with citations | [investigation](docs/parts/investigation.md) |
| **Respond** | The Response agent proposes the least disruptive option; after a rejection it re-thinks, at most twice | [response](docs/parts/response.md) |
| **Judge** | The Policy Gate says automatic, approval, denied, or a recommendation that is never sent | [policy gate](docs/parts/policy-gate.md) |
| **Act** | The Execution agent applies one control, verifies it, and rolls it back once if that fails | [execution](docs/parts/execution.md) |
| **Follow up** | The Investigation agent finds the activity contained, continuing, or a side effect | [follow-up](docs/parts/follow-up.md) |

[Architecture](docs/architecture.md) shows how the parts fit together.

## What it knows about attacks

Every flag says which MITRE ATT&CK techniques it is consistent with, from a vetted, pinned subset; the Response
agent reads which options counter them (MITRE D3FEND), and trusted code works out plans of the operations a
system declares that counter what was seen, and names what the system doesn't offer. A technique is evidence,
never proof, and a plan it works out waits for your approval
([attack knowledge](docs/parts/attack-knowledge.md), [coverage](docs/systems/coverage.md)).

## What it will and won't do

- It proposes; you approve. One exact flow restriction, or a rate limit on one client for a few minutes, may
  run automatically, and only when both the manifest and the policy you pinned allow it. It never acts on a
  protected target.
- It applies one control at a time, verifies it, and never sends a control again when it lost the answer.
- It never runs a free-form command, never reads beyond what the contract's routes answer, and never changes
  your app's files. Attach runs one command that changes a project: the `docker compose up` it printed,
  after your yes.
- The dashboard and the system's contract are on `127.0.0.1`, and your settings, key and tokens stay in
  `~/.bounded-response-conf`. With a hosted model, each analysis sends the provider the system's events (client
  addresses, account and document names among them), its reviewed baseline and map, and the comparison; your
  tokens, grants, store and journals never leave. `aliases = true` in `overrides.toml` sends aliases instead of
  those names, and a local OpenAI-compatible server sends nothing anywhere
  ([what the model sees](docs/reference/model-inputs.md)).

[Modes and safety](docs/parts/modes-and-safety.md) and the [threat model](docs/reference/threat-model.md)
say more.

## Demos and development

The [demos](docs/guides/demo.md) use the
[bounded-response-docker](https://github.com/andrewhe6/bounded-response-docker) labs: a sign-in app, a
warehouse and a document portal. The offline tests run from a clone with
`.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider`: no model, no Docker, no private settings.
[CHECKLIST.md](CHECKLIST.md) is the plan, and [AGENTS.md](AGENTS.md) the rules for agents and reviewers.
