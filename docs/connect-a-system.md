# Attach the agent to a Docker system

`bounded-agent attach` connects the agent to a system in one guided command: it finds the system,
gives the agent its identities, checks the system, drafts what the agent knows about it, has you
review and pin that, and starts one agent for it (decisions D19–D27). The agent then watches the
system, flags unusual activity, compares the containments its reviewed manifest describes, and
applies one only after you approve it, or, for a flow restriction both the manifest and the
policy allow, under bounded autonomy.

**What you can attach.** A local Docker Compose project with synthetic data, whose owner agreed:
your own lab, another team's Docker lab, or an off-the-shelf app (Gitea, say). Never a real
system, account, firewall or host.

**What stays true throughout.** Everything stays on your computer: the system's contract on
`127.0.0.1` or its own Compose network, the agent's dashboard on `127.0.0.1`. Attach reads your
projects with two fixed, read-only Docker commands (`docker compose ls`, `docker compose config`)
on this computer's engine. The one command it runs that changes a project is the `docker compose
... up -d` it prints, which starts the project with the agent's override, and only once you answer
yes. Your app's own files are never changed. Until you pin a manifest, the agent sends the system
nothing but reads and refuses every control.

## Before you start

- The agent installed: [install.md](install.md). If `bounded-agent setup` hasn't run yet, attach
  runs it first.
- The system running in Docker (`docker compose up -d` in its folder), so attach can find it.

## 1. Attach

```
bounded-agent attach
```

With no argument it lists this computer's Compose projects and asks which one. You can also name
the project (`bounded-agent attach gitea-demo`), its folder (`bounded-agent attach C:\apps\gitea`),
or, for a system that serves the agent contract on loopback, its read URL (`bounded-agent attach
http://127.0.0.1:8775`).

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
- **how each of them writes its output**, one of:
  - **access** (the default): web access lines, as nginx, Apache, gunicorn, uvicorn, Flask and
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

## 2. Start the system with the agent's override

Attach makes the agent's read and control tokens in that folder (never shown), and writes the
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
- each control's wording, by its kind and exact target (what it could stop, what it costs).

A draft observes only.

## 4. Review and pin

```
bounded-agent review <system>
```

Attach offers it at once. Read the draft's TODO list first; the review can open the files in
your editor. Remove a starter rule that would flag ordinary work, add what matters to your system,
and fix any wording. A complete example is `templates/adapter/manifest.example.json`, and the format
is in `integrations/contract/manifest.py`.

**The comparison is the one part the draft leaves to you.** It says what activity groups into
units, what each control stops and what the mission needs. Without it the agent still flags and
analyzes, but proposes only continued monitoring; add it (the example shows one) to have the
agent compare and propose your controls.

The review walks five parts, each with what it says and what it lets the agent do:

| Part | What you check |
| --- | --- |
| Wording | The title, the mission, each action's label, what it could stop and what it costs: what the dashboard and the model read |
| Detection | The rules (`rules`, and the baseline's `detection_rules`), the checks they combine and the counters the anomaly detector learns. A flag starts an analysis; it is never proof |
| Comparison | What activity groups into units, what each control stops and needs, the mission and the business functions, and each control's verification probe. Without it the agent can only propose monitoring |
| Reference | The assets, the baseline of what is approved, and the behavior guides |
| Policy | Which actions are allowed and which need approval; bounded autonomy only for a flow restriction both the manifest and the policy list |

Nothing is pinned until you confirm all five. Confirming records the files' digests, your name and
the time in the **local lock** in your private folder, signed with a key only `setup` and the
review make. Edit a file afterwards, or the lock by hand, and the system observes only until you
review it again. **Success looks like** `Pinned <system> in the local lock, reviewed by <you>`.

## 5. Run, watch, stop

Attach ends by starting the system's agent in the background on a free loopback port from 8001,
prints its dashboard link and opens it in your browser. Each system gets its own agent, settings,
runtime folder and port.

| Command | What it does |
| --- | --- |
| `bounded-agent list` | Every attached system: where it is, whether its agent runs and on which port, and which lock pins its manifest |
| `bounded-agent start <system>`, `stop <system>` | One system's agent in the background. Restart it after a review, so it reads the new pin. `stop --all` stops every one, as the installer does before an upgrade |
| `bounded-agent check <system>` | That agent's setup; it prints no secret |
| `bounded-agent serve <system>` | The same agent in this terminal, until Ctrl+C |

The dashboard's System tab shows the connection, the watch and which lock pins the manifest.

## 6. Detach

```
bounded-agent detach <system>
```

It stops the agent and, after asking, removes the system's folder (its settings, tokens, manifest,
overrides) and its runtime folder, and removes its entry from the local lock. It changes nothing in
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
  (`tools/vendor_kit.py <folder>` vendors it): describe the system once in a `ContractSystem`, and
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
  `python tools/vendor_kit.py <your folder>` from a clone of the agent; `tests/notes_system.py` is a
  complete small example. The [agent contract](contracts/agent-contract-v1/README.md) is the
  interface.
- **Or write an adapter.** Follow the [template](../templates/adapter/README.md).
- **Commit a reviewed manifest to this repository** instead of pinning it locally, for a system
  every install should know: `manifests/<system>/` with its digests in `manifests/lock.json`, in a
  pull request that runs the offline suite (`tests/test_contract_connector.py` recomputes every
  digest).

## What the agent will and won't do

- It proposes; you approve. A restriction of one exact flow may run without you only when both the
  pinned manifest and the pinned policy allow it, within the policy's budget, while bounded autonomy
  is on. Switch to approval-only or observe-only at any time.
- It applies one control, verifies it by its own event, the readback, the probe and the mission,
  rolls it back once if that fails, and never resends a write whose outcome it lost: it asks
  `/operations/{id}`.
- It never reads your system's private data beyond what the contract's routes answer, never runs a
  free-form command, and never applies a container-level control.
