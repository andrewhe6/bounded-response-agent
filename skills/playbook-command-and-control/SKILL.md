---
name: playbook-command-and-control
description: What to weigh when reviewed rules tag command and control (a host talking to an outside controller, or fetching tools from it).
---
## Playbook: command and control

Reviewed rules tagged techniques that talk to an outside controller over ordinary protocols, or fetch tools from
it. A tag is evidence to weigh, never proof, and this playbook says what to weigh, never what to pick.

### For the Investigation agent

- Look for regularity: the same destination at steady intervals, small requests, a process with no reason to
  reach it. Cite a few representative events, never every repeat.
- A download of a tool or a script, followed by its start, is two facts, tied by host and time.
- Weigh the routine causes: update checks, telemetry and monitoring, which the baseline may list by destination.
- Under missing_evidence: what the traffic carried, and whether other hosts reach the same destination.

### For the Response agent

- Blocking the destination cuts every host's use of it; isolating the host cuts all of that host's work. Weigh
  which the facts call for.
- A destination an approved function also uses: the flow review shows what blocking it costs.
- What a fetched tool already did on the host stays done: say so under leaves_open.
