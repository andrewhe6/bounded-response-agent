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
`127.0.0.1` or its own Compose network, the agent's dashboard on `127.0.0.1`. Attach runs only two
fixed, read-only Docker commands (`docker compose ls`, `docker compose config`) on this computer's
engine, and prints every `docker compose up` for you to run. Until you pin a manifest, the agent
sends the system nothing but reads and refuses every control.

## Before you start

- The agent installed and set up: [install.md](install.md) (`bounded-agent setup` passes).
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
  through Docker's GELF logging driver, on loopback; `docker compose logs` keeps working. For plain
  lines, you can add patterns: a regular expression whose named groups become the event's detail,
  the event type it records, and its outcome (allowed, denied, failed, observed, or a group to read
  it from).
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

Run it yourself. For an adapter, it recreates the services whose output the adapter reads; their
data volumes are kept. If the system ships its own identities override instead, point its secrets
folder at the one attach names. Then answer `y` when attach asks whether the project was started.
Or run the command later and continue with `bounded-agent attach <system>`.

## 3. The check and the draft

Attach checks the system against the agent contract, read-only. It reads every route and checks
each answer's schema, the deployment and run binding, paging, the listener and the read identity,
and that no answer carries a token, a secret or a scenario word. **Success looks like** every line
`[ OK ]` (a warning that the run has no events yet is fine). On a failure, it says what to fix;
fix it and run `bounded-agent attach <system>` again.

Unless the system uses a reviewed manifest this agent ships, attach then **drafts** one from the
system's own answers: `manifest.json`, `reference.json` and a `TODO.md` of what a reviewer still
has to decide, all in the system's folder. A draft observes only.

## 4. Review and pin

```
bounded-agent review <system>
```

Do the draft's TODO list first: the review can open the files in your editor. A complete example
is `templates/adapter/manifest.example.json`, and the format is in
`integrations/contract/manifest.py`. The review then walks five parts, each with what it says and
what it lets the agent do:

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
and prints its dashboard link. Each system gets its own agent, settings, runtime folder and port.

| Command | What it does |
| --- | --- |
| `bounded-agent list` | Every attached system: where it is, whether its agent runs and on which port, and which lock pins its manifest |
| `bounded-agent start <system>`, `stop <system>` | One system's agent in the background. Restart it after a review, so it reads the new pin |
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
| `project`, `system`, `read_url` | Which project, the system's short name, which listener serves reads |
| `control_via` (`http` or `exec`), `control_url`, `exec_service`, `exec_program` | How controls reach the system |
| `committed_manifest` | Use the reviewed manifest this agent ships for the system |
| `adapter`, `log_services`, `logs`, `health`, `mission_service`, `mission_requirement`, `business_unit`, `actions`, `probes`, `counters`, `functions` | The adapter (`logs`, `health`, `actions`, `probes` take the template's `adapter.json` shapes) |
| `app_admin_token_file` | The file holding the app's admin token |
| `started` | Whether the project was started with the override |
| `review_now`; then for `review`: `confirm_wording` ... `confirm_policy`, `reviewer` | Review now; confirm each part |
| `remove` (for `detach`) | Remove the system's folders |

## The agent in a container

`bounded-agent attach <project> --container` runs the agent on the project's own network instead
of on this computer. Attach writes the image's build context from the installed agent's files and
a hardened override: the agent is read-only, runs as a non-root user with no capability, has no
Docker socket, and publishes its dashboard on `127.0.0.1`. The override mounts only the model
settings, this system's folder and the local lock. Run the command attach prints. An agent in a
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
