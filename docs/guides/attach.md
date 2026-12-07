# Attach a system

`bounded-agent attach` connects Bounded Response to a system in one command. It finds the system,
checks it, drafts what Bounded Response knows about it, and starts an instance that watches it at
once. At a terminal it then goes straight on into the review, which lets Bounded Response act with one
confirmation; `bounded-agent review` runs the review again at any time.

[Attach: how it works](../parts/attach.md) explains what happens inside.

**What you can attach.** A local Docker Compose project with synthetic data, whose owner agreed: your
own lab, another team's Docker lab, or an off-the-shelf app such as Gitea. A real system only with its
owner's consent, which attach records: it then earns its authority step by step
([synthetic or real](#synthetic-or-real)). Never a firewall, account or host a system doesn't declare.

**What stays true throughout.**

- The system's contract is on `127.0.0.1` or its own Compose network, and the dashboard is on `127.0.0.1`.
  What leaves your computer is what an analysis sends the model's provider: the system's events (client
  addresses, account and document names among them), its reviewed baseline and map, and the comparison, unless
  `aliases = true` hides those names or the model runs on this computer
  ([what the model sees](../reference/model-inputs.md)).
- Attach reads your projects with three fixed, read-only Docker commands: `docker compose ls`,
  `docker compose config`, and `docker compose logs --no-color --tail 50 <service>`. Of the logs it
  keeps only a count.
- The one command it runs that changes a project is the `docker compose ... up -d` it prints, and
  only after you answer yes. Attached again while the project still runs with an earlier attach's tokens, it
  takes that system's name and adds `--force-recreate` for the one service its new tokens go to, so the old
  ones are gone. Your app's own files never change.
- Until you pin a manifest, Bounded Response sends the system nothing but reads, and refuses every
  control.

## Before you start

- Install Bounded Response: [install.md](install.md). If setup hasn't run yet, attach runs it first.
- Start the system: `docker compose up -d` in its folder.

## 1. Attach

```
bounded-agent attach [--yes] [--synthetic | --real]
```

You can name the project (`bounded-agent attach gitea-demo`), its folder (`bounded-agent attach
C:\apps\gitea`), or, for a system that serves the agent contract on loopback, its read URL
(`bounded-agent attach http://127.0.0.1:8775`). `--yes` takes every question's default. It stops at
a question that has none, and names its answers-file key; whether the data is synthetic or real has none
outside a shipped manifest, so add `--synthetic` or `--real` ([synthetic or real](#synthetic-or-real)).

**Systems that announce themselves.** A Compose service can say how it attaches, with a label:

```yaml
    labels:
      bounded-response.attach: "contract:8780"   # the agent contract, on this loopback port
      # or "contract:8769 exec:contract-control": the contract, with the control program that runs here
      # or "logs:access", "logs:json", "logs:auth": its output, read through an adapter
```

With no name, attach lists the projects with a labeled service and asks one question: "Attach these
N projects, watching only?" A label never adds an action, automatic actions or a pin. Any other label
value is ignored, with a note. With no labeled project, attach lists every project and asks which one.

**The system serves the agent contract.** Attach says which port answers and for which system. Its
controls go over HTTP, with the control token, unless the service's label names its own control program
(`exec:<program>`), which attach then uses; nothing is asked. For a contract URL that a running project
publishes, attach asks which way they go. If this build ships a reviewed manifest for the system, it asks
whether to use it.

**The system serves no contract.** Attach offers an **adapter**: one more service in the project that
turns the app's output, health checks and admin calls into the contract. It proposes everything it can
find, shows it, and asks one question, **Add this adapter to <project>?** Only what it can't find is
asked: a service whose output no format reads, or a health URL when no health check names one.

- **Which services' output to read**: those whose output a format reads. The override sends each one's
  output to the adapter through Docker's GELF logging driver, on loopback. `docker compose logs` keeps
  working.
- **How each service writes its output.** Attach reads the service's last 50 lines and takes the
  format that reads the most of them, if it reads at least half:
  - **access**: web access lines, as nginx, Apache, gunicorn, uvicorn, Flask and Express write them.
    Each request becomes an `http_request` event. 401, 403 and 407 are *denied*, other 4xx and 5xx
    *failed*, 2xx and 3xx *allowed*. Query strings are never kept.
  - **json**: one JSON object per line: the field that says what happened, the values that become
    events, the field that says how it went, and the fields to keep.
  - **auth**: Linux authentication lines (sshd's Failed password, Invalid user and Accepted). Each
    becomes a standard `login` event.
  - **patterns**: other plain lines, a regular expression per kind of line, which you give.
- **Which health URLs to poll**: the URLs the services' own health checks use. The first one's service
  is the mission, the one that must keep working.
- **Which controls may be proposed**: none at first, so the system is observed only. Each control is a
  fixed call to the app's admin API that applies it, one that lifts it and one that reads whether it is
  on, for one exact target; you add them to the adapter's `adapter.json` later, and `bounded-agent review`
  applies them ([controls from adapter.json](#controls-from-adapterjson)).

A no writes nothing. To change what attach proposes, say yes and edit `adapter.json` afterwards, or
give other answers with `--answers` (the keys are below).

### Synthetic or real

Before it starts or changes anything, attach asks whether the system's data is **synthetic** (a lab, a test copy)
or **real**. A system whose manifest this build ships is synthetic by default and can't be recorded as real; any
other has no default, so `--yes` alone stops there: add `--synthetic` or `--real`
(`bounded-agent attach gitea-demo --yes --synthetic`).

For a real system attach asks who its owner is and whether they agreed that Bounded Response may read what attach
found and propose changes to it. That answer has no default: a person gives it. The owner's consent is recorded,
signed, in the private folder (`consent.json`), and the system then moves up one step at a time (D78):

1. **Observe only, for seven days.** It watches, analyzes and proposes; nothing runs. `bounded-agent status` says
   `real: observing, day 3 of 7`.
2. **`bounded-agent consent <system> review`**, after the seven days, with its manifest pinned: it shows the flags of
   those days, asks whether you reviewed them, which of its actions its owner agreed may change it, and the copy with
   synthetic data each was drilled on ([real systems](real-systems.md)). Approval only from then on, for those actions
   alone.
3. **`bounded-agent consent <system> automatic <kind>`**: its owner opts one kind in (such as `rate_limit`), which
   then runs automatically within limits stricter than any lab's: one at a time, one an hour, two minutes long.

`bounded-agent consent <system> withdraw` is Observe only at once; `consent <system>` shows where it stands, and
`consent <system> record` asks the first question again (a new observation period). A system attached before this
question existed, whose manifest doesn't say its data is synthetic, observes only until you answer it with
`bounded-agent consent <system>`. A real system's evidence reaches a hosted model aliased and redacted, and its
reports and exports are redacted ([what the model sees](../reference/model-inputs.md#what-never-leaves)).

**Success looks like** `Attached <system>'s folder: ~/.bounded-response-conf/systems/<system>`.

## 2. Watch at once, or start with the override

**A system whose reads are open on loopback**, with a manifest attach drafts, is watched at once: no
token, no override, no restart. Its tokens come later, with the review.

**A system that needs a token or the adapter, or that uses a shipped manifest**, restarts once. Attach
makes the read and control tokens in the private folder (never shown), writes the override, and
prints the command, for example:

```
docker compose -p gitea-demo -f C:\apps\gitea\compose.yaml -f ~/.bounded-response-conf/systems/gitea/compose.adapter.yaml up -d --build
```

It asks `Run it now? [Y/n]`. Press Enter, and attach runs exactly that command, shows its output and
waits until the system answers. Answer `n` to run it yourself; continue with
`bounded-agent attach <system>`.

**Success looks like** Compose's `Started` (or `Running`) lines, then the check.

## 3. The check and the draft

Attach checks the system against the agent contract, read-only. **Success looks like** every line
`[ OK ]`; a warning that the run has no events yet is fine. On a failure, fix what it says and run
`bounded-agent attach <system>` again.

Then attach drafts a manifest and a reference from the system's own answers, with a `TODO.md` of what
you still have to decide, in the system's folder. The draft proposes:

- a rule for each kind of event when it is **refused**, and one for a service that reports itself
  unavailable;
- the system's counters, for the anomaly detector to learn;
- each control's wording, by its kind and target;
- for a targeted control: its target's type and format, its parameters, its durations, and where its
  target comes from in an event;
- a policy where every control needs your approval, and that never acts on the targets the system
  always refuses or, for an address, on loopback.

A draft observes only. With a model set up, attach also asks the Mapper agent for the system's map,
once. With none, the instance maps the system the first time it starts with a model.

## 4. Let it act: review and pin

At a terminal, attach goes on into the review once the instance runs and the Mapper agent has started; with
several projects, it attaches every one first, then reviews each in turn. `--yes` and a script stop before the
review, and so does a project you start yourself. Run it again, or later, with:

```
bounded-agent review <system> [--parts]
```

The review starts with the draft's TODO list, one line an item (`TODO.md` in the system's folder has each in
full); `--edit` opens the files in your editor first. Remove a rule that
would flag ordinary work, and fix any wording.

**The comparison is the one part the draft leaves to you.** It says what activity groups into units,
what each control stops and what the mission needs. Without it, Bounded Response still flags and
analyzes, but proposes only continued monitoring and the targeted controls whose target the evidence
names. A control with one exact target needs it. `templates/adapter/manifest.example.json` is a
complete example.

Before the question, the review asks what a drafted policy lacks:

- **the targets Bounded Response never acts on**, per target type;
- for each temporary rate limit on an address, **"May Bounded Response limit one client on its own,
  for at most 5 minutes?"** A yes allows it at most three times a client in 15 minutes.

Then it shows the five parts, one line each (`--details` shows every line), the Mapper agent's map when
there is one, and the saved options:

| Part | What you check |
| --- | --- |
| Wording | The title, the mission, and each action's label, what it could stop and what it costs |
| Detection | The rules, the checks they combine, and the counters the anomaly detector learns |
| Comparison | The units, what each control stops and needs, the mission, the business functions, and each control's verification probe |
| Reference | The assets, the baseline of what is approved, and the behavior guides |
| Policy | Which actions are allowed, which need approval, the protected targets, and what may run automatically |

It asks one question: **Let Bounded Response act? [y/N]** (`--parts` confirms each part in turn).
Nothing is written or pinned until you say yes. Then it:

1. writes the files as you confirmed them, and pins their digests in the **local lock**, with your
   name (this computer's user name, or the one `--reviewer` gives) and the time, signed with the key that
   setup made;
2. for a system watched without tokens, makes them and restarts your project once, after your yes;
3. restarts the instance once, so it reads the pin.

Edit a file afterwards, or the lock by hand, and the system observes only until you review it again.
**Success looks like** `Pinned <system> in the local lock, reviewed by <you>`, then `Restarted the
instance for <system>`.

## 5. Run, watch, stop

Attach starts the instance in the background, on a free loopback port from 8001. After the review, it
prints the dashboard's link and opens it. [commands.md](../reference/commands.md) lists every command; the
ones you use every day are in the [README](../../README.md#every-day), and
[answering requests](../parts/answering-requests.md) explains approvals.

## 6. Detach

```
bounded-agent detach <system>
```

It lists the controls still in effect and offers the undo of each lasting one. Then it stops the
instance and, after asking, removes the system's folder, its runtime folder, its entry in the local
lock, and the login entry if no other system wants it. It changes nothing in the system: if you
started the project with an override, start it without the override to remove the adapter or the
tokens (detach prints that command).

## Scripts: answers instead of questions

Every question has a key, so a script can answer with `--answers <file.json>`. A question the file
doesn't answer takes its default, or stops and names the key it needs. A secret is never in the file:
give a file that holds it, as `<key>_file`.

| Key | Question |
| --- | --- |
| `attach_labeled` | Attach the labeled projects, watching only |
| `project`, `system`, `read_url` | Which project, the system's short name, which listener serves reads |
| `control_via` (`http` or `exec`), `control_url`, `exec_service`, `exec_program` | How controls reach the system. A Compose project's go over HTTP unless its label names a program or these keys say otherwise; asked only for a contract URL that a running project publishes (attach finds it with its two read-only commands): `exec` runs a program in one of its services, as the warehouse lab's adapter does with `contract-control` |
| `committed_manifest` | Use the reviewed manifest this build ships for the system |
| `system_data` (`synthetic` or `real`), `owner`, `owner_agrees` | Whether its data is synthetic or real (`--synthetic` and `--real` give it); for a real one, its owner and whether they agreed, which `--yes` never gives |
| `model_provider` (`openai`, `gateway` or `none`), `base_url`, `model`, `api_key_file` | Setup's questions, when attach runs it first |
| `adapter`, `log_services`, `logs`, `health`, `mission_service`, `mission_requirement`, `business_unit`, `actions`, `probes`, `counters`, `functions` | The adapter (`logs`, `health`, `actions` and `probes` take the template's `adapter.json` shapes) |
| `log_format_<service>` (`access`, `json`, `auth` or `patterns`); for `json`: `json_kind_field_<service>`, `json_kinds_<service>`, `json_outcome_field_<service>`, `json_detail_<service>` | How each service writes its output, when `logs` isn't given |
| `target_from.<action>` | Where a targeted action's target comes from in an event, such as `detail.address`: a field the system's recent events carry. Asked only when neither a standard `login` event nor the field named for its type (`detail.destination` for a destination) says; a script without it is told every key it needs at once |
| `app_admin_token_file` | The file that holds the app's admin token |
| `run_up` | Run the printed `docker compose ... up -d` (a script runs it only when this is `true`) |
| `started` | Whether the project was started with the override, when attach didn't run it |
| `autostart` | Start the instance when you log in |
| `review_now`; then for `review`: `protected.<target type>`, `autonomy.<action>`, `comparison`, `act` (or `confirm_wording` to `confirm_policy` with `--parts`), `reviewer`, `restart` | Review now; the protected targets; a five-minute automatic limit; the drafted comparison (no unless you say yes); the confirmation; who reviewed; restart the project with its tokens |
| `remove` (for `detach`) | Remove the system's folders |
| `flags_reviewed`, `changes`, `drill_system`, `owner_agrees` (for `consent ... review`); `owner_agrees` (for `consent ... automatic`) | The observation period's flags reviewed; the actions its owner agreed may change it (a comma list, or `none`); the attached copy with synthetic data they were drilled on; their agreement |

## Add an event source or a control

Every system's events reach the same agents in one format, and every action passes the same Policy
Gate. So you add a system by describing it, not by changing Bounded Response.

**An event source** is anything whose events should be watched.

- *It already logs.* Attach it, and let the adapter read its output. Declare no control and the
  system is observed only.
- *You can change its code.* Serve the agent contract with `contract_kit`: describe the system once
  in a `ContractSystem`, and record each event with
  `contract.record(event_type, source_asset, outcome, **detail)`.
- Use a **standard event type** where one fits. A sign-in is `login` with `user` and `address`. A
  manifest then includes the standard rule by name (`{"standard": "repeated_failed_logins"}`).

**A control** is what lets Bounded Response change something.

- Declare each action in the contract's `/capabilities` and in the manifest. An action with an exact
  target is an `Action`. One whose target comes from the evidence is a `TargetedAction`: a target
  type, a format, the event path to find targets at (`target_from`), bounded integer parameters and,
  for a temporary control, a longest duration that the system enforces itself.
- Refuse what must never happen in the system itself (a protected account, its own health checker),
  and declare the targets it always refuses (`protected_targets`). Attach's draft then protects them.
- Set the policy's limits: the protected targets, what may run automatically, the hard limits and the
  repeat cap. [policy-gate.md](../parts/policy-gate.md) explains them.
- Review and pin. Until then the system is observed only.

A system the contract can't describe needs a Python connector of its own:
[connectors.md](../reference/connectors.md).

## Recipes for well-known apps

Bounded Response ships reviewed recipes for nginx, Apache httpd, Gitea, Keycloak and WordPress
([recipes/](../../recipes/README.md), USE-4, D76). When a service's image is one a recipe names (`nginx:1.27`,
`quay.io/keycloak/keycloak:26.0`), attach reads its last lines, counts how many the recipe's format reads, and says
that it uses the recipe: the adapter then reads the service as the recipe says, polls its health URL when its own
health check names none, and the draft gets the recipe's rules and its protected targets (its health checker's
loopback address, an admin account). The review names each recipe it used.

- **What wins.** A Compose label (`logs:<format>`) wins, then your answers (`log_format_<service>` in an answers
  file), then a recipe, then attach's guess from the service's own lines.
- **The wrong app.** A recipe matches by image only. One whose format reads none of a service's last lines (with at
  least five) isn't used, and attach says so (threat-model T43).
- **Observed only.** A recipe offers no admin call: the app is observed until its `adapter.json` names one (below).
- **Reviewed data.** Each recipe's digest is pinned in `bounded_agent/recipes.py`; one whose bytes changed isn't
  used.

## Controls from adapter.json

An app attached through the adapter starts with no control. To add one, edit
`~/.bounded-response-conf/systems/<system>/adapter/adapter.json` and add an entry to `actions`: a fixed call
to the app's admin API that applies the control, one that lifts it, and one that reads whether it is on,
for one exact target. For example:

```json
{
  "name": "disable_account", "kind": "disable_account", "target": "editor-17", "disruption": 3,
  "description": "Disable one editor account.", "reversal": "enable_account",
  "apply": {"method": "POST", "url": "http://web:8080/admin/users/editor-17/disable"},
  "lift": {"method": "POST", "url": "http://web:8080/admin/users/editor-17/enable"},
  "state": {"method": "GET", "url": "http://web:8080/admin/users/editor-17", "field": "disabled", "equals": true}
}
```

`kind` is one of `restrict_flow`, `block_destination`, `revoke_credential`, `disable_account`,
`isolate_host`, `failover`, `degrade` or `repair` (a repair has no `reversal`, `lift` or `state`). The URLs are
on the project's own network. `templates/adapter/adapter.example.json` is a complete example.

Then run `bounded-agent review <system>`. It sees that `adapter.json` changed since the adapter was built,
and before the review:

1. checks the file against the adapter, and stops with what is wrong, changing nothing;
2. asks for the app's admin token (never shown) when an admin call needs one and none is kept;
3. writes the override again, prints its `docker compose ... up -d --build`, and runs it only after you
   answer yes;
4. drafts the actions the rebuilt adapter now declares into the manifest: a new one needs your approval,
   one you reviewed keeps your wording and rank, and one you removed leaves the policy.

The review then goes on as usual, and nothing can act until you say yes.

## In a container

`bounded-agent attach <project> --container` runs the instance on the project's own network instead
of on this computer. Attach writes the image's build context and a hardened override: read-only,
non-root, no capability, no Docker socket, and the dashboard published on `127.0.0.1`. Run the command
it prints yourself; attach doesn't run that one. An instance in a container sends controls over HTTP
only, and reads no container counters.

## By hand

- **Serve the contract natively.** Vendor the kit with `python dev/vendor_kit.py <your folder>` from a
  clone. `tests/support/notes_system.py` is a small complete example, and the
  [agent contract](../contracts/agent-contract-v1/README.md) is the interface.
- **Or write an adapter** from the [template](../../templates/adapter/README.md).
- **Commit a reviewed manifest to this repository**, for a system every install should know:
  `manifests/<system>/` with its digests in `manifests/lock.json`, in a pull request that runs the
  offline suite.

## If something goes wrong

**Why isn't it acting?** `bounded-agent check <system>`, `bounded-agent status`, the hub and the dashboard's
*Controls* list what keeps the instance from watching, analyzing or acting (USE-2), each with the one command that
fixes it: the system not answering (with the command that starts it with the override), its tokens not mounted, its
manifest not pinned or edited since, the mode, disabled, the hourly cap reached, today's model budget spent, no model,
or records edited outside Bounded Response.

- **Attach finds no project.** Start the system first (`docker compose up -d`), or give its folder.
- **The check fails.** `bounded-agent check <system>` says what to fix. Run
  `bounded-agent attach <system>` again; it continues where it stopped.
- **Only monitoring is proposed.** The manifest has no comparison yet, and no targeted control fits
  what was flagged (step 4).
- **The instance observes only.** The manifest isn't pinned, or a pinned file changed. Review it
  again. `bounded-agent status` and the dashboard's Controls say which.
