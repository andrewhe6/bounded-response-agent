# Modes and safety

You decide how far Bounded Response may go, at any time. Three modes, one switch to disable an instance, and
a set of limits that no mode changes.

> **In the example.** In **Bounded autonomy**, the rate limit runs automatically. Switched to
> **Approval only**, the same proposal waits for you. In **Observe only**, it is shown, and nothing runs.

```mermaid
flowchart LR
    B["Bounded autonomy"] --- A["Approval only"] --- O["Observe only"] --- D["Disabled"]
    B -. "automatic within<br/>the policy's limits" .-> X["Controls"]
    A -. "only after<br/>your approval" .-> X
    O -. "never" .-> X
    D -. "no scan, no analysis,<br/>no control" .-> X
```

## What it does

- It sets what may run automatically, what waits for you, and what never runs.
- It lets you stop an instance at any time, and go on later.
- It withdraws authority that no longer holds.

## The modes

| Mode | What runs | Value in settings |
| --- | --- | --- |
| **Bounded autonomy** (the default) | Automatic actions within the policy's limits; everything else waits for you | `bounded_autonomy` |
| **Approval only** | Everything waits for you | `approval_only` |
| **Observe only** | Nothing: it watches, analyzes and proposes, and every grant is refused | `observe_only` |

- A switch that allows less applies at once. One that allows more applies only once it is recorded. The audit
  says where it came from: the dashboard, the terminal or the hub.
- The mode is checked again just before a control is sent (the **mode check**).
- **Observe only** also clears held grants and the inbox, and the waiting proposal no longer applies.
- Without a working store, no write can be recorded, so nothing is sent.

## A real system's standing

A system's standing caps the mode (D78). Synthetic data allows every mode. A real system earns its authority one
recorded step at a time, each with its owner's agreement, and the mode in force is the lower of yours and its cap:

| Standing | Mode at most | How it gets here |
| --- | --- | --- |
| **Not recorded** | Observe only | Its manifest doesn't say `"data": "synthetic"` and nobody answered `bounded-agent consent <system>` |
| **Real: observing, day 3 of 7** | Observe only | Attach (or `consent <system> record`) recorded its owner's consent |
| **Real: every control waits for approval** | Approval only | After seven days, `consent <system> review`: its manifest pinned, its flags reviewed, the actions its owner agreed may change it named |
| **Real: automatic only for rate_limit** | Bounded autonomy, for that kind | `consent <system> automatic <kind>`: its owner opted that kind in |
| **Real: consent withdrawn** | Observe only | `consent <system> withdraw` |

- Only the actions its owner agreed to may run on a real system: the Policy Gate denies any other, and the grants
  refuse it. An opted-in kind runs automatically one at a time, at most one an hour, ten minutes apart and two
  minutes long, whatever the policy allows, and contain first never runs.
- You can always switch down. A switch above the cap is refused with its reason, and the readiness list names the
  next step.
- A consent record that is edited, copied or can't be read, or a missing lock key, is Observe only.
- A real system's evidence reaches a hosted model aliased and redacted, and its reports and exports are redacted
  ([what the model sees](../reference/model-inputs.md)).

### Each kind of real system

Every kind takes the same steps (D79, [the real-systems guide](../guides/real-systems.md)). Before its review can agree
to an action, that action ran on a copy with synthetic data, attached as its own system with the same actions, and
was undone or ended there (the *drill*); the review names the copy. A control the system no longer shows in effect,
when nothing lifted it, is named on the incident and counted as not in effect, never applied again by itself.

| Kind | What Bounded Response reaches | What it may change | Its drill |
| --- | --- | --- | --- |
| Your own Compose app on this computer | The app's contract or the adapter attach generates | The actions its manifest declares and its owner agreed to | A copy of the project with synthetic data |
| A Linux host without containers | The host helper on its loopback, with the instance on the host | One client refused for a while through one nftables set; never an address in session, protected or special | A disposable virtual machine |
| A remote Docker host | The instance installed on the host, its pages through an SSH tunnel; never a remote engine | As for a Compose app, on the host | A virtual machine with a lab system |
| Kubernetes | The helper in one namespace, through `kubectl port-forward` | One listed workload isolated by a NetworkPolicy for a while, one listed deployment scaled to zero, each with its undo | A local cluster (kind) |

## Disabled

`bounded-agent disable <system>` (or Disable on the dashboard or the hub) stops an instance in place: no
scan, analysis, mapping, follow-up or control, and every grant refused. What waits expires. Before it stops,
it lists the controls still in effect and offers the undo of each lasting one. It stays disabled after a
restart. `bounded-agent enable <system>` goes on from where it left off, and says what it missed.

## How it works, step by step: what must be true before a control

1. The manifest and reference are pinned, and their bytes match.
2. The mode allows it, and the instance isn't disabled.
3. The Policy Gate says automatic (and every automatic check passes) or you approved the exact request.
4. The evidence is current and has no gap, the mission is healthy, and the control isn't in effect. An
   automatic action also needs the [whole window](investigation.md#on-a-long-run) of evidence.
5. The instance holds the writer lease and the system lock, and nothing is unsettled.
6. A one-use grant matches the proposal, the target, the run and both digests.

Any one missing means nothing is sent, with the reason shown.

## Revocation

Before every scan and poll, the instance checks the authority that still waits. If the pinned files changed
under it, or you switched to **Observe only** or disabled it, the held grant is cleared, the request expires,
and the proposal no longer applies. The log and an audit entry say why.

## What it reads and what it produces

| It reads | It produces |
| --- | --- |
| The mode and the disabled setting, in the store | An audit entry for each change |
| The pinned policy's `autonomy` limits | The budget and cooldown shown in *Scope and limits* |

## Settings and limits

| What | Where |
| --- | --- |
| Mode | The dashboard's header, `bounded-agent mode`, the hub; kept in the store |
| Disabled, enabled | `bounded-agent disable` and `enable`, the dashboard, the hub |
| Budget and cooldown of automatic actions | The policy ([action catalog](../reference/action-catalog.md#the-limits-on-automatic-actions)) |
| Analyses with no dashboard open | `[watch] analyze_headless` |

## What it never does

These hold in every mode:

- It never changes a real system without its owner's recorded consent, or beyond its standing and the actions its
  owner agreed to.
- A model never issues a grant, changes a policy, reaches a credential or chooses a command.
- A credential never reaches a model, a browser, a log or a file that is committed.
- No route of an instance answers evidence or an audit entry without a token, `/mcp` included.
- It never claims success from a `200` or a tool call alone.
- It never runs an arbitrary command, URL, SQL statement or container operation.
- The dashboard, the hub and a system's contract stay on `127.0.0.1` or a project's own network.

## Where to see it

- The dashboard's header: **Mode**, **Scope and limits**, **Writes** and **Stage**; a mode the standing doesn't
  allow is greyed, with its reason.
- `bounded-agent status`, and `bounded-agent consent <system>` for a system's standing.

## Code and tests

| Part | Code |
| --- | --- |
| Modes and the automatic checks | `product/autonomy.py`, `webapp/autonomy_wiring.py` |
| Disable and enable | `webapp/pause.py`, `bounded_agent/pausing.py` |
| Grants | `product/grants.py` |
| A system's standing | `product/consent.py`, `bounded_agent/consent_command.py` |
| A control the system dropped | `product/watch_scan.py` |
| The helpers for a host and a namespace | `templates/host/host_helper.py`, `templates/kubernetes/k8s_helper.py` |
| Threats and their tests | [threat-model.md](../reference/threat-model.md) |
| Tests | `tests/core/test_autonomy.py`, `tests/webapp/test_pause.py`, `tests/program/test_agents_per_system.py`, `tests/core/test_consent.py`, `tests/webapp/test_real_standing.py`, `tests/program/test_consent_command.py`, `tests/webapp/test_dropped_control.py`, `tests/program/test_host_helper.py`, `tests/program/test_k8s_helper.py` |

## Related docs

[Policy Gate](policy-gate.md) · [Execution](execution.md) ·
[Threat model](../reference/threat-model.md) · [AGENTS.md](../../AGENTS.md#safety-boundaries)
