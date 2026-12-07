# Attach

Attach connects Bounded Response to a system. It finds the system, learns how to read it, drafts what
Bounded Response knows about it, and starts an instance that watches it. Nothing can act until you review
the draft. For the steps you type, see the [attach guide](../guides/attach.md).

> **In the example.** The sign-in app's Compose file has the label
> `bounded-response.attach: "contract:8780"`. `bounded-agent attach --yes --synthetic` finds it, reads the contract on
> that port, drafts a manifest with two actions and a policy that protects `127.0.0.1`, `::1` and `admin`,
> and watches it at once.

```mermaid
flowchart LR
    L["Find the project<br/>(labels, name or folder)"] --> C{"Serves the<br/>agent contract?"}
    C -- "yes" --> K["Check it, read-only"]
    C -- "no" --> A["Write an adapter<br/>and its override"] --> U["Start it once<br/>with your yes"] --> K
    K --> D["Draft the manifest<br/>and reference"]
    D --> S["Start an instance:<br/>watch only"]
    S --> R["Review and pin:<br/>it may act"]
```

## What it does

- It makes one system's instance: settings, tokens, a manifest, a port and a background process.
- It works the same way for every system: your own lab, another team's lab, or an off-the-shelf app.
- It separates two decisions. Attaching lets Bounded Response watch. Reviewing lets it act.

## How it works, step by step

1. **Locate.** Attach lists your Compose projects (`docker compose ls`) and reads one project's
   configuration (`docker compose config`): its services, loopback ports, health checks, networks and
   labels. It drops the rest, including the environment.
2. **Look for the contract.** It sends one `GET /ready` to each loopback port. `200` with a valid answer
   is a contract system. `401` with the contract's error is one that wants a read token first. Then, before
   it writes or starts anything, it asks whether the system's data is synthetic or real, and for a real one
   records its owner's consent, signed (D78): a real system observes only until it earns more
   ([modes and safety](modes-and-safety.md#a-real-systems-standing)).
3. **Write an adapter**, if nothing answers. The adapter is one more container in the project. It reads
   the services' output through Docker's GELF driver, polls their health URLs, and makes only the fixed
   admin calls you approve. Attach proposes each service's log format from its last 50 lines. A control may
   take its target from the request (one client, one account): attach asks its type, format, protected
   targets, bounded numbers and how long it lasts, and its calls put them in fixed places (FIX-4).
4. **Make the tokens**, if they are needed. A read token and a control token, random, kept in the
   system's private folder, and mounted through an override. A system whose reads are open is watched
   with no token and no restart.
5. **Start the project with the override**, after you answer yes. Attach runs exactly the
   `docker compose ... up -d` it printed, and waits for the contract to answer.
6. **Check the system**, read-only: every route against its schema, the run binding, paging, the
   listener, and no secret or scenario word in any answer.
7. **Draft** the manifest and reference from the system's answers, or use the manifest this build ships. The
   draft also proposes a comparison from the system's recent events (FIX-3): units from the fields its activity
   carries, what each control stops from its exact target, and the units those events show as approved.
8. **Run.** It writes the settings, picks a free port from 8001, starts the instance in the background,
   and asks the Mapper agent for a map when a model is set up.
9. **Review**, straight on at a terminal (`bounded-agent review` later). You read the draft and say yes once.
   A drafted comparison is shown as a part of its own, with what it would have proposed on those events, and
   joins the manifest only if you confirm it too.
   That pins the files in the local lock, makes any missing tokens, and restarts the instance once.

## What it reads and what it produces

| It reads | It produces |
| --- | --- |
| `docker compose ls`, `config`, and `logs --tail 50` (a count only) | `~/.bounded-response-conf/systems/<system>/`: `attach.json`, `integrations.toml`, `secrets/`, overrides, `adapter/`, `manifest.json`, `reference.json`, `TODO.md`, `comparison.draft.json` |
| `GET` on the system's contract routes | `~/.bounded-response-runtime/<system>/`: the store, the journals, the log |
| Your answers, or an answers file | An entry in the local lock, once you review; the system's entry in `consent.json` |

## Settings and limits

| What | Value |
| --- | --- |
| A Compose label | `bounded-response.attach: "contract:<port>"` or `"logs:access"`, `"logs:json"`, `"logs:auth"` |
| The instance's port | A free one from 8001; `--port` names one |
| Analyses with no dashboard open | On for an attached system (`[watch] analyze_headless`) |
| Start when you log in | Asked; yes by default |
| Wait for the system to answer | 120 seconds |
| In the project's network | `--container` |

## What it never does

- It never changes your app's files, and never reads your project's environment into a file or the screen.
- It never runs a command that changes a project, except the `up` it printed, after your yes.
- It never uses a remote Docker engine, and never runs from inside a container.
- A label never adds an action, an automatic action or a pin.
- An attached system that isn't reviewed gets nothing but reads.
- It never records a system as real without its owner's agreement, which no default and no `--yes` gives.

## Where to see it

- `bounded-agent list` and `status`: each system, its instance and which lock pins it.
- The dashboard's Connection and Controls: the connection, the pin and the watch.

## Code and tests

| Part | Code |
| --- | --- |
| The guided command | `bounded_agent/attach.py` |
| Finding the system | `bounded_agent/locate.py`, `bounded_agent/compose.py` |
| Tokens, the adapter, the draft | `bounded_agent/identities.py`, `bounded_agent/adapter.py`, `bounded_agent/draft.py` |
| Review and the local lock | `bounded_agent/review.py`, `integrations/contract/local_lock.py` |
| Synthetic or real, and the owner's consent | `bounded_agent/consent_command.py`, `product/consent.py` |
| Instances in the background, login, detach | `bounded_agent/agents.py`, `bounded_agent/autostart.py`, `bounded_agent/detach.py` |
| In a container | `bounded_agent/container.py` |
| Tests | `tests/program/` |

## Related docs

[Attach guide](../guides/attach.md) · [Mapping](mapping.md) ·
[Agent contract](../contracts/agent-contract-v1/README.md) ·
[Adapter template](../../templates/adapter/README.md) · [Glossary](../reference/glossary.md)
