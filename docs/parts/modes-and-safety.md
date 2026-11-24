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

- It never changes a real system: only local Docker labs and Compose projects with synthetic data.
- A model never issues a grant, changes a policy, reaches a credential or chooses a command.
- A credential never reaches a model, a browser, a log or a file that is committed.
- No route of an instance answers evidence or an audit entry without a token, `/mcp` included.
- It never claims success from a `200` or a tool call alone.
- It never runs an arbitrary command, URL, SQL statement or container operation.
- The dashboard, the hub and a system's contract stay on `127.0.0.1` or a project's own network.

## Where to see it

- The dashboard's header: **Mode**, **Scope and limits**, **Writes** and **Stage**.
- `bounded-agent status`.

## Code and tests

| Part | Code |
| --- | --- |
| Modes and the automatic checks | `product/autonomy.py`, `webapp/autonomy_wiring.py` |
| Disable and enable | `webapp/pause.py`, `bounded_agent/pausing.py` |
| Grants | `product/grants.py` |
| Threats and their tests | [threat-model.md](../reference/threat-model.md) |
| Tests | `tests/core/test_autonomy.py`, `tests/webapp/test_pause.py`, `tests/program/test_agents_per_system.py` |

## Related docs

[Policy Gate](policy-gate.md) · [Execution](execution.md) ·
[Threat model](../reference/threat-model.md) · [AGENTS.md](../../AGENTS.md#safety-boundaries)
