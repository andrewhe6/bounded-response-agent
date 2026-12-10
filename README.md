# Bounded Response

An educational security program for Docker Compose systems. It watches a system every few seconds and
flags unusual activity. A model analyzes what was flagged and proposes the least disruptive answer. It
applies a control only after you approve it, or automatically where the policy you reviewed allows it.

Attach it to your own Docker lab, another team's lab, or an off-the-shelf app with synthetic data. A real system
only with its owner's consent, recorded when you attach it: it then observes only for a week, needs your approval
for each change its owner agreed to after a review, and acts on its own only for a kind its owner opted into.
Never a firewall, account or host that a system doesn't declare.
Real-system support is **experimental**: it is tested offline only, never on a copy of a real system or on a real
system ([real systems](docs/guides/real-systems.md)).

To reproduce the warehouse demo from scratch, follow the [user guide](GUIDE.md); to maintain or extend Bounded
Response, read the [software design](DESIGN.md). Every term is in the [glossary](docs/reference/glossary.md), and
every doc in the [index](docs/README.md).

## Install

You need **Docker Desktop** (or Docker Engine with Compose v2). Start your system first (`docker compose up -d`
in its folder), so the installer can go straight on to attach it. Then, on **Windows**, in PowerShell:

```powershell
irm https://github.com/andrewhe6/bounded-response-agent/releases/latest/download/install.ps1 | iex
```

**macOS and Linux:**

```sh
curl -LsSf https://github.com/andrewhe6/bounded-response-agent/releases/latest/download/install.sh | sh
```

The script brings the rest ([uv](https://docs.astral.sh/uv/), Python 3.14 and the program, in folders of their
own) and needs no administrator rights. It is checked on Windows and Linux; macOS is expected to work, but untested.
To read the code first, or to run what is on `main`, install from a
clone; [install.md](docs/guides/install.md) has that, a release's files and manual installs, how to upgrade and
uninstall, and what to do when something goes wrong.

### Try it first, with no Docker

```
bounded-agent demo                         # a synthetic sign-in app on loopback, attached, with its dashboard
bounded-agent demo attack                  # failed sign-ins from a test client: watch what it does
bounded-agent demo stop                    # stop it and remove what it wrote
```

The demo runs a copy of the labs' sign-in app in a process of its own, on 127.0.0.1 only, with synthetic
accounts, and attaches to it with the manifest this build ships, reviewed and pinned. With a model, the whole
loop runs: the analysis, the automatic rate limit its policy allows, and the follow-up. With none, the flag.

### What it asks

```mermaid
flowchart LR
    A["Run the installer"] --> B["setup: a model<br/>and its key"]
    B --> C["attach: it watches<br/>and maps your system"]
    C --> D["review: one yes<br/>lets it act"]
```

One sitting. For a system that says how it attaches, four answers, and Enter takes the default of each:

1. **Which model?** OpenAI with `gpt-6-luna`; another OpenAI-compatible gateway, or a local server that keeps the
   evidence on this computer; or none for now (it watches and flags, but analyzes nothing).
   [Choosing a model](docs/guides/install.md#choosing-a-model) says what each choice sends where.
2. **The key**, pasted and never shown, or a yes to the `OPENAI_API_KEY` your shell has. A local server needs none
   unless you say so.
3. **Attach?** One yes attaches the running projects that say how they attach (with none, you pick one). An
   app that serves no contract is proposed an adapter, which you confirm once.
4. **Let Bounded Response act?** The review's one question, after the targets it never acts on and the
   five-minute automatic limit, each with its default. Until you say yes it only watches, and refuses every
   control. After your yes it restarts your project once with its tokens, when you confirm.

**Success looks like** `bounded-response-agent 6.0.0`, `5 check(s) passed.`, `Setup OK.`, and at the end
`Pinned <system> in the local lock` and the dashboard's link.

### The first run, as it appears

The sign-in app from the [labs](https://github.com/andrewhe6/bounded-response-docker), with OpenAI. What you type
is on the right.

```
Which model should Bounded Response use for its analyses?
  1. openai: OpenAI's API (https://api.openai.com/v1): you need an OpenAI API key
  2. gateway: another OpenAI-compatible gateway that serves the Responses API, or a local server on this computer that does: you give its URL
  3. none: none for now: Bounded Response watches and flags but analyzes nothing; run setup again to add one
Choose 1-3 [openai]:                                                                   ← Enter
The model's API key (not shown):                                                       ← paste it
5 check(s) passed.
Setup OK.
1 Compose project(s) say how they attach (signin-demo). Attach Bounded Response to it
now, watching only until you review? [Y/n]:                                            ← Enter
[ OK ] GET /ready: matches its schema                       (and the contract's other checks)
Drafted the manifest and reference in ~/.bounded-response-conf/systems/signin: 5 actions, 0 probes. ...
The instance for signin runs: http://127.0.0.1:8001
Start this instance when you log in? [Y/n]:                                            ← Enter
The Mapper agent maps signin now, from what it already holds (up to 4 model calls); ...

Review signin's draft: until you say yes, Bounded Response only watches it.
Before you say yes, check:
  1. Title, mission and wording
  2. Actions
  ...
The accounts Bounded Response never acts on (comma-separated) [admin]:                 ← Enter
The clients Bounded Response never acts on (comma-separated) [127.0.0.1, ::1]:         ← Enter
May Bounded Response limit one client on its own (rate_limit_logins), for at most
5 minute(s)? [Y/n]:                                                                    ← Enter, or n

Wording: Signin (draft): People can sign in to the demo app. 5 control(s): rate_limit_logins, ...
Detection: 5 rule(s) (S1, S2, S3, R1, R2), 0 check(s), counters learned: logins.
Comparison: none yet: Bounded Response proposes only continued monitoring and the controls whose ...
Reference: 1 asset(s), baseline BASE-SIGNIN (what is approved), 1 behavior guide(s).
Policy: rate_limit_logins may run on its own within the automatic limits; 4 control(s) need your
approval; never acted on: account admin; client 127.0.0.1, ::1; ...
(bounded-agent review signin --details shows every line of each part.)

Map (drafted by the Mapper agent; until you pin it, it only adds caution):
  ...

Let Bounded Response act on signin? [y/N]:                                             ← y
Pinned signin in the local lock, reviewed by <you>: ...
Restart signin-demo with its tokens now? [Y/n]:                                        ← Enter
Restarted the instance for signin: http://127.0.0.1:8001
Dashboard: http://127.0.0.1:8001
```

The map appears when the Mapper agent finishes within the review's minute; otherwise `bounded-agent review
signin` pins it later.

## Attach another system

Start it, then:

```
bounded-agent attach                       # every project that says how it attaches, then its review
bounded-agent attach my-project            # or one project by name, its folder, or a contract URL
bounded-agent review <system>              # the review again, later: one confirmation lets it act
```

1. **Attach** finds the system and reads its [agent contract](docs/contracts/agent-contract-v1/README.md), or
   proposes an adapter for an app that has none, which you confirm once. It watches at once, and drafts what
   Bounded Response knows about the system. Your app's own files never change.
2. **Review**, straight after at a terminal, shows the draft and asks one question: **Let Bounded Response
   act?** `--yes` takes every default and stops before the review.

For nginx, Apache httpd, Gitea, Keycloak and WordPress, attach uses a reviewed recipe that says how to read the app's
lines, which rules fit and what never to act on; it says when it does, and a Compose label still wins. The [attach
guide](docs/guides/attach.md) walks through each step.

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
| `bounded-agent check <system>` | Check its setup and say why it isn't watching, analyzing or acting, each with the one command that fixes it; it prints no secret |
| `bounded-agent report <system> [<incident>]` | An incident's report, in Markdown or `--json`: what was flagged, what each agent found, who decided and what ran |
| `bounded-agent expected <system> <event-id> --reason TEXT`, `suggestions <system>` | Mark a flag as normal; it changes nothing until you add the baseline exception it suggests and review it |
| `bounded-agent trends <system> [--days N]` | Over days: flags by rule, how requests ended, how long answers took, and the model's calls and tokens |
| `bounded-agent detach <system>` | Stop its instance and, after asking, remove its settings |

In the dashboard, **Stage** names the stage of the loop, the bar at the top says what the instance is doing, and **YOUR
TURN** marks what needs you. **Mode** is **Bounded autonomy**, **Approval only** or **Observe only**; switch
at any time. [commands.md](docs/reference/commands.md) lists every command.

The dashboard of [the range](docs/guides/range.md) after a brute force, with a request waiting for you, and the
hub. Synthetic data, with scripted Investigation and Response agents in place of a model:

![The dashboard: what needs your decision, the stage of the loop, and the terminal of what each agent did](docs/images/dashboard.png)

![A request waiting for your decision: what it does, to what, for how long, what it stops and leaves open, and why it waits for you](docs/images/request.png)

![The hub: each attached system, what waits in it, its health and its mode](docs/images/hub.png)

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
  those names, and a local server that runs the model sends nothing off this computer
  ([what the model sees](docs/reference/model-inputs.md)).
- The model you choose changes how well the evidence is weighed, never what may run: another model may propose a
  worse option, and the Policy Gate's limits hold whatever it says.

[Modes and safety](docs/parts/modes-and-safety.md) and the [threat model](docs/reference/threat-model.md)
say more.

## Demos and development

The [demos](docs/guides/demo.md) use the
[bounded-response-docker](https://github.com/andrewhe6/bounded-response-docker) labs: a sign-in app, a
warehouse and a document portal. The offline tests run from a clone with
`.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider`: no model, no Docker, no private settings.
[AGENTS.md](AGENTS.md) holds the rules for agents and reviewers, each
[release](https://github.com/andrewhe6/bounded-response-agent/releases) says what changed and what was checked, and
[SECURITY.md](SECURITY.md) says how to report a vulnerability privately.
