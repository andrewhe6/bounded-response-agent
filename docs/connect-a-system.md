# Attach the agent to a Docker system

`bounded-agent attach` connects the agent to a system in one command: it finds the system, checks
it, drafts what the agent knows about it and starts one agent for it, watching at once (decisions
D19–D27, D38). `bounded-agent review` then lets the agent act with one confirmation. The agent
watches the system, flags unusual activity, compares the controls its reviewed manifest describes,
and applies one only after you approve it, or, where both the manifest and the policy allow it,
on its own within the policy's limits (a flow restriction, or a rate limit on one client for a few
minutes).

**What you can attach.** A local Docker Compose project with synthetic data, whose owner agreed:
your own lab, another team's Docker lab, or an off-the-shelf app (Gitea, say). Never a real
system, account, firewall or host.

**What stays true throughout.** Everything stays on your computer: the system's contract on
`127.0.0.1` or its own Compose network, the agent's dashboard on `127.0.0.1`. Attach reads your
projects with three fixed, read-only Docker commands (`docker compose ls`, `docker compose config`,
and `docker compose logs --no-color --tail 50 <service>` to propose a log format, of which it keeps
only a count) on this computer's engine. The one command it runs that changes a project is the
`docker compose ... up -d` it prints, which starts the project with the agent's override, and only
once you answer yes. Your app's own files are never changed. Until you pin a manifest, the agent sends the system
nothing but reads and refuses every control.

## Before you start

- The agent installed: [install.md](install.md). If `bounded-agent setup` hasn't run yet, attach
  runs it first.
- The system running in Docker (`docker compose up -d` in its folder), so attach can find it.

## 1. Attach

```
bounded-agent attach [--yes]
```

Name the project (`bounded-agent attach gitea-demo`), its folder (`bounded-agent attach
C:\apps\gitea`), or, for a system that serves the agent contract on loopback, its read URL
(`bounded-agent attach http://127.0.0.1:8775`). `--yes` takes every question's default and stops,
naming its answers-file key, at a question that has none.

**Systems that announce themselves.** A Compose service may say how it attaches with a label:

```yaml
    labels:
      bounded-response.attach: "contract:8780"   # the agent contract, on this loopback port it publishes
      # or "logs:access", "logs:json", "logs:auth": its output, read through the adapter
```

With no argument, attach lists the projects with a labeled service and asks one question, "Attach
these N projects, watching only?" (`--yes` takes it), then attaches each. A label never adds an
action, autonomy or a pin: a labeled system's manifest is drafted, even when this agent ships one,
and a labeled adapter gets no admin call. Any other label value is ignored, with a note. With no
labeled project, attach lists every project and asks which one.

Attach reads the project's configuration: its services, the ports they publish on loopback, their
health checks and networks. It never keeps or prints the project's environment. Then it looks for
the agent contract with one `GET /ready` on each loopback port. What happens next depends on what
it finds.

**The system serves the agent contract.** A system built with the agent's `contract_kit` does this
natively, like the lab's document portal; so does one with an adapter already. Attach says which
port answers and for which system, then asks two things: how the agent sends controls (over HTTP
with its control token, or through the system's own control program), and, if this agent ships a
reviewed manifest for that system, whether to use it.

**The system serves no contract.** Attach offers an **adapter**: one more service in the project
that turns the app's output, health checks and admin calls into the contract. No file of the
app's changes. It asks:

- **which services' output to read.** The override sends each one's output to the adapter
  through Docker's GELF logging driver, on loopback; `docker compose logs` keeps working.
- **how each of them writes its output.** Attach reads the service's last 50 lines and proposes the
  format that reads the most of them, if it reads at least half ("42 of 50 lines read as web access
  lines"); nothing it read is kept or shown. One of:
  - **access**: web access lines, as nginx, Apache, gunicorn, uvicorn, Flask and
    Express write them. Each request becomes an `http_request` event with its client, user,
    method, path and status; 401, 403 and 407 are *denied*, other 4xx and 5xx *failed*, 2xx and
    3xx *allowed*. The path keeps no query string, which can carry a token. Requests for the
    health URLs and the controls' state, which the adapter makes itself (and the service's own
    health checks on the same paths), are left out. The agent learns the request rate
    (`http_requests`), and each allowed request counts as business.
  - **json**: one JSON object per line. You name the field that says what happened (such as
    `event`), which of its values become events (such as `login,upload`), the field that says how
    it went, if any (`ok`, `success`, `denied`, `forbidden`, `failed`, `error` and the like are
    understood; anything else is recorded as observed), and the fields each event keeps.
  - **auth**: Linux authentication lines (sshd's Failed password, Invalid user and Accepted), each a
    standard `login` event, so the same repeated-failed-login rule reads them.
  - **patterns**: other plain lines. For each kind that matters, a regular expression whose named
    groups become the event's detail, the event type it records, and its outcome (allowed, denied,
    failed, observed, or a group to read it from).
- **which health URLs to poll.** Attach proposes the URLs the services' own health checks use. The
  service that must keep working is the mission.
- **which controls the agent may propose.** Each is a fixed call to the app's admin API that
  applies it, one that lifts it, and one that reads whether it is on, for one exact target: one
  account, one flow, one host. If you add any, attach asks for the app's admin token without
  showing it. With none, the agent only observes the system.

**Success looks like** `Attached <system>'s folder: ~/.bounded-response-conf/systems/<system>`,
then the identities step.

## 2. Watch at once, or start with the agent's override

**A system whose reads are open on loopback** (one `GET /events` without a token answers), with a
manifest attach drafts, is watched at once: no token, no override, nothing started or restarted in
your project. Its settings name no token file yet; `list` and `check` say "watching; not yet
allowed to act (bounded-agent review <system>)". The review makes its tokens (step 4).

**A system that needs a token to be read, one that needs the adapter, or one using a manifest this
agent ships** gets its tokens now. Attach makes the agent's read and control tokens in that folder
(never shown), and writes the
Compose override that gives them to the system: the identities override, or, for an adapter, the
adapter's override, which adds the adapter service, its secrets, and the GELF logging of the
services it reads. Then it prints the command, for example:

```
docker compose -p gitea-demo -f C:\apps\gitea\compose.yaml -f ~/.bounded-response-conf/systems/gitea/compose.adapter.yaml up -d --build
```

and asks `Run it now? [Y/n]`. Press Enter, and attach runs exactly that command on this
computer's Docker, shows its output, and waits until the system answers the contract. For an
adapter, it builds the adapter's image and recreates the services whose output the adapter reads;
their data volumes are kept. Answer `n` to run it yourself (or later): attach then asks whether
the project was started, and otherwise stops; continue with `bounded-agent attach <system>`. If
the system ships its own identities override instead, point its secrets folder at the one attach
names.

**Success looks like** Compose's `Started` (or `Running`) lines, then the check.

## 3. The check and the draft

Attach checks the system against the agent contract, read-only. It reads every route and checks
each answer's schema, the deployment and run binding, paging, the listener and the read identity,
and that no answer carries a token, a secret or a scenario word. **Success looks like** every line
`[ OK ]` (a warning that the run has no events yet is fine). On a failure, it says what to fix;
fix it and run `bounded-agent attach <system>` again.

Unless the system uses a reviewed manifest this agent ships, attach then **drafts** one from the
system's own answers: `manifest.json`, `reference.json` and a `TODO.md` of what a reviewer still
has to decide, all in the system's folder. The draft is a starting point to check, not a blank to
fill in. From what the system says it reports, it proposes:

- a detection rule for each kind of event when it is **refused** (a denied sign-in, a 401 or 403
  request), and one for a service that **reports itself unavailable**;
- the system's counters, for the anomaly detector to learn (a refused or failed request is
  ignored there: the rules already answer it);
- each control's wording, by its kind and target (what it could stop, what it costs);
- for a control whose target the request names (contract 1.1.0): its target's type and format, its
  parameters from their minimum, a temporary one's longest and usual duration (300 seconds), and
  where its target comes from in an event (a sign-in's address for a client, its user for an
  account; otherwise attach asks, answers-file key `target_from.<action>`);
- a policy where every control needs your approval and which never acts on the targets the system
  declares it refuses (`protected_targets`, contract 1.2.0) or, for an address, on loopback.

A draft observes only. With a model set up, attach also asks the Mapper for the system's map, once;
with none, the agent maps it the first time it starts with one.

## 4. Let it act: review and pin

```
bounded-agent review <system> [--parts]
```

Read the draft's TODO list first; the review can open the files in your editor. Remove a starter rule that would flag ordinary work, add what matters to your system,
and fix any wording. A complete example is `templates/adapter/manifest.example.json`, and the format
is in `integrations/contract/manifest.py`.

**The comparison is the one part the draft leaves to you.** It says what activity groups into
units, what each control stops and what the mission needs. Without it the agent still flags and
analyzes, but proposes only continued monitoring; add it (the example shows one) to have the
agent compare and propose your controls.

Before the question, the review asks what a drafted policy lacks: **the targets the agent never
acts on**, per target type (filled in from the draft, editable as a comma-separated list), and, for
each temporary rate limit on an address, **"May the agent limit one client on its own, for at most
5 minutes?"** A yes lets it apply that limit on its own to a client outside the protected ones,
for at most five minutes, at most three times a client in 15 minutes; a no leaves every control
needing your approval. Then it shows five parts at once, each with what it says and what it lets
the agent do, then the Mapper's map when there is one (waiting up to 60 seconds for a mapping in
progress) and the options the agent made itself:

| Part | What you check |
| --- | --- |
| Wording | The title, the mission, each action's label, what it could stop and what it costs: what the dashboard and the model read |
| Detection | The rules (`rules`, and the baseline's `detection_rules`), the checks they combine and the counters the anomaly detector learns. A flag starts an analysis; it is never proof |
| Comparison | What activity groups into units, what each control stops and needs, the mission and the business functions, and each control's verification probe. Without it the agent can only propose monitoring |
| Reference | The assets, the baseline of what is approved, and the behavior guides |
| Policy | Which actions are allowed and which need approval, the targets never acted on, and what may run on its own: a flow restriction or a temporary rate limit that both the manifest and the policy list, within the policy's limits |

and asks one question: **Let the agent act? [y/N]** (`--parts` confirms each part in turn
instead). Nothing is written or pinned until you say yes. Then it writes the files as you
confirmed them and records their digests (the map's too), your name and the time in the **local
lock** in your private folder, signed with a key only `setup` and the review make. For a system
watched without tokens, it makes them, prints the `docker compose ... up -d` that restarts your
project with them, runs it after your yes, and names them in the system's settings. Then it
restarts the system's agent once, so it reads the pin. Edit a file afterwards, or the lock by hand,
and the system observes only until you review it again. A map the Mapper drafts after the pin is
reviewed alone by running the review again. **Success looks like** `Pinned <system> in the local
lock, reviewed by <you>`, then `Restarted the agent for <system>`.

## 5. Run, watch, stop

Attach ends by starting the system's agent in the background on a free loopback port from 8001,
prints its dashboard link and opens it in your browser. Each system gets its own agent, settings,
runtime folder and port.

| Command | What it does |
| --- | --- |
| `bounded-agent status`, `list` | Every attached system: enabled, paused or not running, its mode, what waits, its dashboard and the loop's step; `list` adds where it is and which lock pins its manifest |
| `bounded-agent requests`, `approve <id>`, `reject <id> [--reason TEXT]`, `undo <id>` | What waits for you in each running agent, answered with the same checks as the dashboard |
| `bounded-agent follow <system>` | One agent's loop as it goes; it asks "approve, reject or leave it" when a request starts waiting |
| `bounded-agent dashboard` | One page for every attached system: what waits, Pause and Resume, a link to each one's dashboard |
| `bounded-agent disable <system>`, `enable <system>` | Pause an agent in place (no scan, analysis or control; it first offers to undo each lasting control it left), or resume it from where it left off |
| `bounded-agent autostart on\|off <system>` | Whether its agent starts when you log in (attach asks; yes by default) |
| `bounded-agent start <system>`, `stop <system>` | One system's agent in the background. `stop --all` stops every one and `start --again` starts the same ones again, as the installer does around an upgrade |
| `bounded-agent check <system>` | That agent's setup; it prints no secret |
| `bounded-agent serve <system>` | The same agent in this terminal, until Ctrl+C |

The dashboard's System tab shows the connection, the watch and which lock pins the manifest.

## 6. Detach

```
bounded-agent detach <system>
```

It lists the controls the agent left in effect and offers the undo of each lasting one (approved
right there), stops the agent and, after asking, removes the system's folder (its settings, tokens,
manifest, overrides) and its runtime folder, its entry from the local lock, and the login entry if
no other system wants it. It changes nothing in
the system itself: if you started the project with the agent's override, start it without the
override to remove the adapter or the tokens (detach prints that command).

## Scripts: answers instead of questions

Every question has a key, so a script can answer them with `--answers <file.json>`. A question the
file doesn't answer takes its default, or stops and names the key it needs. A secret is never in
the file itself: give a file that holds it, as `<key>_file`.

| Key | Question |
| --- | --- |
| `attach_labeled` | Attach the projects whose labels say how they attach, watching only (attach with no location) |
| `project`, `system`, `read_url` | Which project, the system's short name, which listener serves reads |
| `control_via` (`http` or `exec`), `control_url`, `exec_service`, `exec_program` | How controls reach the system |
| `committed_manifest` | Use the reviewed manifest this agent ships for the system |
| `model_provider` (`openai`, `gateway` or `none`), `base_url`, `model`, `api_key_file` | Setup's questions, when attach runs it first |
| `adapter`, `log_services`, `logs`, `health`, `mission_service`, `mission_requirement`, `business_unit`, `actions`, `probes`, `counters`, `functions` | The adapter (`logs`, `health`, `actions`, `probes` take the template's `adapter.json` shapes) |
| `log_format_<service>` (`access`, `json`, `auth` or `patterns`); for `json`: `json_kind_field_<service>`, `json_kinds_<service>`, `json_outcome_field_<service>`, `json_detail_<service>` | How each service writes its output, when `logs` isn't given (attach proposes the format its last 50 lines read as) |
| `target_from.<action>` | Where a targeted action's target comes from in an event (such as `detail.address`), when the system's standard events don't say |
| `app_admin_token_file` | The file holding the app's admin token |
| `run_up` | Run the printed `docker compose ... up -d` (a script runs it only when this is `true`) |
| `started` | Whether the project was started with the override, when attach didn't run it |
| `review_now`; then for `review`: `protected.<target type>`, `autonomy.<action>`, `act` (or, with `--parts`, `confirm_wording` ... `confirm_policy`), `reviewer`, `restart` | Review now; the targets never acted on; a five-minute limit the agent may apply on its own; the one confirmation (or each part's); who reviewed; restart the project with the agent's identities |
| `remove` (for `detach`) | Remove the system's folders |

## Add an event source or a response connector

The agent attaches to a system the way a device plugs into USB-C (revision 9, D32): every system's
events reach the same Detection, Investigation and Response agents in one format, and every action
they want goes through one policy gate. So adding a system means describing it, not changing the
agent.

**An event source** is anything whose events the agent should watch.

- *It already logs.* Attach it (`bounded-agent attach <project>`): the generated adapter reads a
  service's output through Docker's GELF driver as web access lines (`access`), JSON lines
  (`json`), Linux authentication lines (`auth`: sshd's Failed, Invalid user and Accepted lines), or
  your own patterns. Declare no admin call and the system is observed only.
- *You can change its code.* Serve the agent contract with `contract_kit`
  (`dev/vendor_kit.py <folder>` vendors it): describe the system once in a `ContractSystem`, and
  record each event with `contract.record(event_type, source_asset, outcome, **detail)`.
- Use a **standard event type** where one fits: a sign-in is `login` with `user` and `address`
  (and optionally `method`). A manifest then includes the standard rule by name
  (`{"standard": "repeated_failed_logins"}`) and the system is watched like every other source that
  reports sign-ins; attach's draft does this for you. Other rules are reviewed data too: a rule may
  count repeats (`"threshold": {"count": 5, "seconds": 60, "by": "detail.address"}`).

**A response connector** is what lets the agent change something, always through the policy gate.

- Declare each operation the system will accept, in its contract's `/capabilities` and in the
  reviewed manifest. An operation with an exact target is an `Action`; one whose target comes from
  the evidence is a `TargetedAction` (contract 1.1.0): a target type (`client`, `account`), a format
  (`ip_address`, `identifier`), the event path the agent finds targets at (`target_from`, such as
  `detail.address`), bounded integer parameters and, for a temporary control, a longest duration,
  which the system enforces itself, agent or not.
- Refuse what the system must never do, in the system itself (`eligible`: a protected account, its
  own health checker), whatever the agent asks, and declare the targets it always refuses
  (`protected_targets`, contract 1.2.0): attach's draft then protects them in the policy for you.
  The control identity reaches only the declared operations.
- Write the policy's limits (`limits` in the reviewed reference's policy, decision 0002's fifth
  amendment): which targets are protected, what may run automatically (eligible targets, the longest
  duration, parameter bounds), the hard limits and the repeat cap, and how far a plan may go. An
  operation no connector declares is a recommendation, saved for a person and never sent.
- Review and pin the manifest and reference (`bounded-agent review <system>`, or the committed lock
  for this repository's manifests). Until then the system is observed only.

A system the contract can't describe gets a Python connector of its own
([connectors.md](connectors.md)); the core still needs no change.

## The agent in a container

`bounded-agent attach <project> --container` runs the agent on the project's own network instead
of on this computer. Attach writes the image's build context from the installed agent's files and
a hardened override: the agent is read-only, runs as a non-root user with no capability, has no
Docker socket, and publishes its dashboard on `127.0.0.1`. The override mounts only the model
settings, this system's folder and the local lock. Run the command attach prints for the agent's
container yourself: attach doesn't run that one. An agent in a
container sends controls over HTTP only, and reads no container counters.

## By hand

The steps attach automates, for a system you build yourself:

- **Serve the contract natively.** A Python app imports the agent's `contract_kit`: describe your
  actions (exact target, kind, reversal, disruption), probes and counters once, and record events
  as you work. The kit answers every route and keeps controls idempotent. Vendor it with
  `python dev/vendor_kit.py <your folder>` from a clone of the agent; `tests/support/notes_system.py` is a
  complete small example. The [agent contract](contracts/agent-contract-v1/README.md) is the
  interface.
- **Or write an adapter.** Follow the [template](../templates/adapter/README.md).
- **Commit a reviewed manifest to this repository** instead of pinning it locally, for a system
  every install should know: `manifests/<system>/` with its digests in `manifests/lock.json`, in a
  pull request that runs the offline suite (`tests/contract/test_contract_connector.py` recomputes every
  digest).

## What the agent will and won't do

- It proposes; you approve, from the dashboard, the terminal or the hub. A restriction of one exact
  flow, or a rate limit on one client that the system lifts itself, may run without you only when
  both the pinned manifest and the pinned policy allow it, within the policy's limits, while bounded
  autonomy is on. Switch to approval-only or observe-only, or `disable` the agent, at any time.
- After each control or undo it analyzes what the action did; when you reject a proposal, it thinks
  again at most twice, weighing your reason as a note, never as an instruction.
- It applies one control, verifies it by its own event, the readback, the probe and the mission,
  rolls it back once if that fails, and never resends a write whose outcome it lost: it asks
  `/operations/{id}`.
- It never reads your system's private data beyond what the contract's routes answer, never runs a
  free-form command, and never applies a container-level control.
