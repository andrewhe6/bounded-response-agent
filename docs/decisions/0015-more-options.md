# 0015: More options

**Status: accepted, 2026-12-07 (decisions D80 to D82), when Person A (D56) merged area OPT's pull request (#45).** Person A answered the area's questions on 2026-12-06 before it was built: decision D74 accepted as written
([0009](0009-permanent-changes.md)); container-level controls drafted here first, then built; the core's own options
run on the pick; the new flow rate limits may run automatically within D33's limits. Task OPT-6 in
[CHECKLIST.md](https://github.com/andrewhe6/bounded-response-agent/blob/b35d2a705d98d3aac5260431ddcf1127fb929958/CHECKLIST.md) records what was built against them.

## D80. Container-level controls

Amends D21 and D26; builds what D31 allowed (O11). Bounded Response may change a local Docker Compose project's
containers through a fixed catalog of three operations and their undos, and nothing else:

| Operation | What runs | Its undo |
| --- | --- | --- |
| `disconnect_service` | `docker network disconnect <network> <container>` | `reconnect_service`: `docker network connect <network> <container>` |
| `pause_service` | `docker pause <container>` | `unpause_service`: `docker unpause <container>` |
| `restart_service` | `docker restart --time 10 <container>` | none: a repair, ranked after the system's own repair |

- **Opted in, per service.** Only a service of a project attached on this computer whose Compose file labels it
  `bounded-response.container: control`, and only the services and networks the system's pinned manifest names in
  its `container_controls`, which may narrow the catalog with `operations` (the range, one service, offers only the
  restart: pausing or disconnecting it would cut off its own contract). `docker ps` must find exactly one container
  by the project's and service's Compose labels, and `docker inspect` must show them and the opt-in label before and
  after anything runs.
- **This computer only.** The `docker` command runs on the host that runs the instance, against the local engine:
  never from a container, never through a mounted socket, never with `DOCKER_HOST`, a remote context or an SSH
  context (the same refusal as D21's reads). An instance that runs in a container has none of these controls.
- **A fixed argument list.** Each command is a list of arguments, never a shell, with only the container's and
  network's exact names from the manifest, each checked against `^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}$`.
- **Always after approval.** None is ever automatic, contain first or trusted code's own pick (D46), whatever a
  policy says: the code's `AUTONOMY_ELIGIBLE` can't name one, and the Policy Gate never grants one automatically.
  Each needs a one-use grant like any control, and is written to the operations journal before it runs.
- **Verified by readback.** `docker inspect` shows the network detached, the container paused or running again,
  and the system's own health read decides whether the mission still holds; a failed verification undoes once, as
  any control. After a restart of the instance, an unsettled operation is reconciled by the same readback, never sent
  again.
- **Never on a real system in this build.** A system not recorded as synthetic (D78) has no container-level
  controls, whatever its manifest says.

`AGENTS.md`'s safety boundaries name these controls, and the threat model adds T33: a container-level control aimed
at the wrong project or service.

## D81. Flow rate limits may run automatically

Amends D33. A rate limit on **one exact flow** (the warehouse's `rate_limit_flow`, the portal's
`rate_limit_partner_sync`) joins D33's rate limit on one client as a kind that may run automatically: when the code,
the pinned manifest and the pinned policy all list it, for at most 300 seconds, lifted by the system itself, never at
a protected target. On a real system it stays off until its owner opts into it (D78).

## D82. Choices that change nothing

Amends D31 and D34. Besides continued monitoring, the comparison offers the core's own options, each of a kind
(OPT-1): **observe** (gather evidence, watch closer, wait with a deadline) and **escalate**. None changes anything in
the system, so none is an action request the Policy Gate judges, needs a grant or waits for approval: the Response
agent's pick, or the operator's choice, runs at once, within the limits the pinned policy's `observe_limits` sets,
and is recorded in the incident and the decision history. A policy that doesn't list one doesn't offer it.

| Option | What it does | Its limits (the widest any policy may set) |
| --- | --- | --- |
| Gather evidence | The analysis runs again on a wider window and deeper reads, and, where the project carries D21's read label, its container runtime | Once per incident; window and paging at most doubled; within the model budget |
| Watch closer | The flagged units' rule thresholds are lowered for a time; the watch scans at its shortest interval | At most 30 minutes, thresholds at most halved, a scan at least every 2 seconds; it ends by itself |
| Wait with a deadline | The decision waits until a deadline or new evidence, then the analysis runs again | At most 60 minutes |
| Escalate | The incident is marked for a person, with the reason; Bounded Response stops proposing for it until a person clears it | None; with OUT-1, a notification says so |

They are observe options on a real system too: they read more, never change more.
