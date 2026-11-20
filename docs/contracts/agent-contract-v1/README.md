# Agent contract 1.0.0

What a Docker system serves so the bounded response agent can watch it and, with authority the
agent's reviewed policy gives, contain it (decision D19). The agent repository owns this contract.
A system serves it natively (the document portal does, through `contract_kit`) or through an
adapter container in its own Compose project (the warehouse lab does). The agent's generic
connector (`integrations/contract/`) reads every route below and validates every answer against
its schema in [`schemas/`](schemas/); [`examples/`](examples/) has one valid answer per route.
[mapping.md](mapping.md) maps the warehouse lab's contract 3.1 onto this one.

The agent **only pulls**: it reads the routes and sends controls. Nothing on the agent listens for a
system.

## Versions

`contract_version` is `MAJOR.MINOR.PATCH`. This document is 1.0.0. A MINOR release adds optional
fields or routes; the agent ignores neither, so it refuses a system whose MAJOR differs from the
one its connector speaks, and reads a newer MINOR only for the fields it knows (every schema here
refuses unknown fields, so a newer MINOR means a newer agent build).

## Listeners, identities and limits

- **Where.** Reads and controls are served on `127.0.0.1` or on an internal Compose network the
  agent's container joins. Never on a published non-loopback address. Reads and controls may share
  one listener or use two; the system's manifest names both URLs.
- **Read identity.** If `/ready` says `"read_identity": "bearer"`, every read needs
  `Authorization: Bearer <read token>`. A loopback-only system may leave reads open
  (`"none"`).
- **Control identity.** Every `POST` needs `Authorization: Bearer <control token>`. The control
  token is a different secret from the read token: a read token is refused on a control route
  (403) and a control token on a read route (403). Both are operator-provisioned files: the system
  (or its adapter) mounts them as Compose secrets, and the agent reads them from its private
  configuration folder at dispatch, never printing them.
- **No secret and no scenario in any answer.** No token, password, key, raw exception text,
  scenario name, attack name or expected answer appears in any route's answer, header or error.
- **Sizes.** An answer is at most 256 KiB. An events page holds at most 100 events, a `detail`
  at most 16 fields, a string at most 200 characters unless its schema says otherwise, `/metrics`
  at most 64 series of at most 6 labels.
- **Errors.** Any failure answers `{"error": "<code>", "message": "<short, safe>"}`
  ([`error.schema.json`](schemas/error.schema.json)) with status 400 (`invalid_request`), 401
  (`unauthorized`), 403 (`forbidden`), 404 (`not_found`), 409 (`operation_conflict`,
  `stale_run`), 422 (`invalid_target`, `unknown_action`) or 503 (`unavailable`, `no_run`).

## Identity of a system and a run

- `system`: a short lowercase name (`portal`, `warehouse`), the connector's table name.
- `deployment_id`: this installation of the system. It survives a reset and changes only when the
  system is installed afresh. The agent's writer lease and system lock are named for it.
- `run_id`: the current run. A reset starts a new run: event sequences restart at 1 and every
  control is lifted. Every read answer names the deployment and the run it describes; the agent
  binds evidence, proposals and grants to both, and a control names the run it was approved for.

## Reads

| Route | Schema | What it answers |
| --- | --- | --- |
| `GET /ready` | `ready` | The contract version, the system, the deployment, the current run (or `null` before the first), whether it is ready, and the read identity |
| `GET /capabilities` | `capabilities` | The actions with their exact targets, kinds, reversals and disruption; the probes; the event types; the counters; the business functions; the limits |
| `GET /events?after=N&limit=M` | `events` | Events with `sequence > N`, oldest first, at most `M` (1–100, default 100), with retention and gap fields |
| `GET /health` | `health` | Whether the mission requirement is met, each service's availability, the business count, the telemetry's own health |
| `GET /controls` | `controls` | Each control action's state: its exact target, whether it is in effect, and the event that last changed it |
| `GET /metrics` | `metrics` | Labeled cumulative counters, at most 64 series |
| `GET /operations/{operation_id}` | `operation` | What became of one control operation, by the ID the agent sent with it |

**Capabilities are information.** They say what exists, never who may run it: an action's tier
comes from the agent's reviewed policy, and an action the system's pinned manifest doesn't list
doesn't exist for the agent. An action's `kind` is one of `restrict_flow`, `block_destination`,
`revoke_credential`, `disable_account`, `isolate_host`, `failover`, `degrade`, `repair` or
`reversal` (a reversal also names what it `reverses`). Bounded autonomy is possible only for the
`restrict_flow` kind, and only when the agent's code, the pinned manifest and the pinned policy all
allow it (decision D23).

**Events.** Each event has an `event_id` (a short prefix and the zero-padded sequence, such as
`prt-000042`), its `sequence`, a UTC `timestamp`, an `event_type` the capabilities list, the
`source_asset` that reported it, an `outcome` (`observed`, `allowed`, `denied`, `failed` or
`changed`) and a flat `detail` of at most 16 fields (strings, integers, booleans or null). A
control's effect is an event of type `control_changed` whose detail names the `action`, the
`target`, the `operation_id` and `in_effect`. `first_retained` is the oldest sequence the system
still holds: when it is above `after + 1`, events were lost, and the agent says so instead of
guessing. `truncated` is true when more events follow this page. `dropped_events` counts events
the system could not record.

**Health.** `healthy` is the mission requirement as the system measures it (`mission.met`);
`business.count` is a cumulative count of the system's business work (downloads, orders), whose
rate the dashboard shows; it may move with every bit of ambient work, so the agent's evidence
neither shows nor binds it; `telemetry.healthy` is false when the system's own event recording is
impaired, which makes the agent's evidence incomplete.

## Controls

Every control route needs the control identity.

| Route | Schemas | What it does |
| --- | --- | --- |
| `POST /controls/{action}` | `control-request` → `control-result` | Applies one capability action to its exact target, for the run named |
| `POST /probes/{probe}` | `probe-request` → `probe-result` | Exercises one capability probe once, so the agent can verify a control's effect; it changes no control |

- **Exact target.** The request names the action's exact target from `/capabilities`; any other
  target is refused (`422 invalid_target`) and nothing changes.
- **Run binding.** The request names the run it was approved for; another run is refused
  (`409 stale_run`) and nothing changes.
- **Idempotent on `operation_id`.** The agent gives every control and probe a fresh
  `operation_id` (`OP-` and 12 hexadecimal digits). The same request with the same ID returns the
  first answer again and has no second effect. The same ID with a different action, target or run
  is refused (`409 operation_conflict`). `GET /operations/{operation_id}` answers what the
  operation did, so an agent that lost an answer (a timeout, a restart) reconciles instead of
  resending: `applied` (with `in_effect` now), `refused`, `pending`, or `not_found` when the system
  never received it.
- **Statuses.** `applied` (the control now holds), `already_in_effect` (it held already: nothing
  changed), `refused` (with a `reason`: nothing changed). A reversal is a control like any other.
- **Effect.** A control changes only its target. Each applied control and reversal records a
  `control_changed` event, which the result names (`control_event_id`).

## What the agent does with it

The agent's contract connector, configured by the system's reviewed manifest (decision D20), turns
these reads into one consistent capture bound by a digest, its detection rules and its anomaly
detector's counters; compares the manifest's actions for the least disruptive one that stops every
suspicious unit; and, after a grant, sends one control and verifies it with `/controls`, the
control event, a probe and `/health`, rolling it back once if verification fails. It never resends
a control whose outcome it doesn't know: it asks `/operations/{operation_id}`.

## Checking a system

`bounded-agent verify-system` (O12a) checks a running system against this contract, read-only: every read
against its schema, paging and the deployment binding, loopback-only listeners, and no secret or
scenario name in any answer.
