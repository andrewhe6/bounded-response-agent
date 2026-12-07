# Agent contract 1.5.0

What a Docker system serves so that Bounded Response can watch it and, where the pinned policy allows,
control it. This repository owns the contract. A system serves it natively (the document portal does, through `contract_kit`) or through an
adapter container in its own Compose project (the warehouse lab does). Bounded Response's generic
connector (`integrations/contract/`) reads every route below and validates every answer against
its schema in [`schemas/`](schemas/); [`examples/`](examples/) has one valid answer per route.
[mapping.md](mapping.md) maps the warehouse lab's contract 3.1 onto this one.

Bounded Response **only pulls**: it reads the routes and sends controls. Nothing in it listens for a
system.

## Versions

`contract_version` is `MAJOR.MINOR.PATCH`. This document is 1.5.0. A MINOR release adds optional
fields or routes; Bounded Response ignores neither, so it refuses a system whose MAJOR differs from the
one its connector speaks, and reads a newer MINOR only for the fields it knows (every schema here
refuses unknown fields, so a newer MINOR means a newer build).

**What 1.1.0 adds**, every field optional, so a 1.0.0 answer is still a
valid 1.1.0 answer (the examples named `<route>.json` are 1.0.0 answers; `<route>.targeted.json`
show the new shapes):

- *Targeted actions.* An action may take its target from the request instead of naming one
  (`target_type`, `target_format`), with bounded integer `parameters`.
- *Temporary controls.* An action may declare `max_duration_seconds`; its request names
  `duration_seconds`, and the system lifts the control itself when the time is up.
- *Observed-only systems.* A system may declare no actions; Bounded Response then only watches it.
- *Standard events.* A `login` event has a fixed shape, so one rule reads every source that
  reports one (see [Standard events](#standard-events)).
- *A `rate_limit` kind*, and the error `invalid_parameters`.

**What 1.2.0 adds**, optional too, so a 1.1.0 answer is still a valid
1.2.0 answer (`capabilities.protected.json` shows the new field):

- *Declared protected targets.* A targeted action may list `protected_targets`: at most 20 targets,
  each in its `target_format`, that the system always refuses (a health checker's address, an
  administrator's account). The system refuses them as it refuses any target it won't take (`422
  invalid_target`); listing them lets Bounded Response's draft protect them without you typing them.
  A reversal lists none: lifting a control needs only a well-formed target.

**What 1.3.0 adds**, optional too, so a 1.2.0 answer is still a valid 1.3.0 answer: four kinds, each for a
targeted action with a reversal, that always need a person's approval (decision D52):

- *`block_client`*: refuse every request from one client, for a while (D3FEND's inbound traffic filtering).
- *`end_sessions`*: end one account's open sessions and hold its sign-ins for a while (session termination).
- *`reset_credential`*: one account must set a new password before it signs in again, until it does or the
  reset is lifted (password rotation).
- *`quarantine_file`*: put one document out of reach until it is released (content quarantine).
- *A control the system ends by its own act*: when a person does what a control asked (sets a new password),
  the system lifts it and records a `control_changed` event with `in_effect` false, the operation that applied
  it and a short `reason` (`contract_kit`'s `end`), as an expiry does with `"reason": "expired"`.

**What 1.4.0 adds**, optional too, so a 1.3.0 answer is still a valid 1.4.0 answer (decision D72):

- *A read of `/events` that waits.* `GET /events?after=N&wait=S` (S a whole number of seconds, 0 to 5) answers as
  soon as the system records an event after `N`, or after S seconds with none, so Bounded Response reads new
  events within a second instead of at its next scan. `wait=0`, or no `wait`, answers at once, as before. The
  answer is the same page as without it. Bounded Response sends `wait` only to a system whose `/ready` says 1.4.0
  or a later 1.x, asks for 3 seconds at most, and between those reads still scans every route at its own pace;
  an older system is scanned as before. `contract_kit` (1.4.0) waits on its own event log and releases its lock
  meanwhile; a system with its own `/events` may instead check for new events a few times a second until its
  wait is up.

**What 1.5.0 adds**, optional too, so a 1.4.0 answer is still a valid 1.5.0 answer (decision D74,
[0009](../../decisions/0009-permanent-changes.md)): a change with no undo, said so before it is sent.

- *Permanent actions.* A forward action of kind `purge` (delete something for good) or `rotate_credential` (issue a
  new credential and destroy the old one) has no reversal and gives `permanent_reason`: why it can't be undone, at
  most 200 characters, shown to the operator and to the agents as data. It is never temporary.
- *Its reversible step first.* It may name `requires`: a reversible forward action of the same target (or, for a
  targeted action, the same target type and format) that must be in effect on the request's target. Until it is,
  the system answers `refused` with the reason `required_step_not_in_effect`, and nothing changes. `contract_kit`
  checks it before the switch runs.
- A permanent action with one exact target may have no state, as a repair has none; one with a state shows it in
  `/controls`, with no reversal to lift it. Bounded Response never runs one automatically, never as its own pick,
  ranks it last, and asks the operator for one more acknowledgement (D74).

## Listeners, identities and limits

- **Where.** Reads and controls are served on `127.0.0.1` or on an internal Compose network that
  an instance's container joins. Never on a published non-loopback address. Reads and controls may share
  one listener or use two; the system's manifest names both URLs.
- **Read identity.** If `/ready` says `"read_identity": "bearer"`, every read needs
  `Authorization: Bearer <read token>`. A loopback-only system may leave reads open
  (`"none"`).
- **Control identity.** Every `POST` needs `Authorization: Bearer <control token>`. The control
  token is a different secret from the read token: a read token is refused on a control route
  (403) and a control token on a read route (403). Both are operator-provisioned files: the system
  (or its adapter) mounts them as Compose secrets, and Bounded Response reads them from its private
  folder at dispatch, never printing them.
- **No secret and no scenario in any answer.** No token, password, key, raw exception text,
  scenario name, attack name or expected answer appears in any route's answer, header or error.
- **Sizes.** An answer is at most 256 KiB. An events page holds at most 100 events, a `detail`
  at most 16 fields, a string at most 200 characters unless its schema says otherwise, `/metrics`
  at most 64 series of at most 6 labels, an action at most 4 parameters, and `/controls` at most
  64 targets per targeted action.
- **Errors.** Any failure answers `{"error": "<code>", "message": "<short, safe>"}`
  ([`error.schema.json`](schemas/error.schema.json)) with status 400 (`invalid_request`), 401
  (`unauthorized`), 403 (`forbidden`), 404 (`not_found`), 409 (`operation_conflict`,
  `stale_run`), 422 (`invalid_target`, `unknown_action`, `invalid_parameters`) or 503
  (`unavailable`, `no_run`).

## Identity of a system and a run

- `system`: a short lowercase name (`portal`, `warehouse`), the connector's table name.
- `deployment_id`: this installation of the system. It survives a reset and changes only when the
  system is installed afresh. Bounded Response's writer lease and system lock are named for it.
- `run_id`: the current run. A reset starts a new run: event sequences restart at 1 and every
  control is lifted. Every read answer names the deployment and the run it describes; Bounded Response
  binds evidence, proposals and grants to both, and a control names the run it was approved for.

## Reads

| Route | Schema | What it answers |
| --- | --- | --- |
| `GET /ready` | `ready` | The contract version, the system, the deployment, the current run (or `null` before the first), whether it is ready, and the read identity |
| `GET /capabilities` | `capabilities` | The actions with their exact targets, kinds, reversals and disruption; the probes; the event types; the counters; the business functions; the limits |
| `GET /events?after=N&limit=M&wait=S` | `events` | Events with `sequence > N`, oldest first, at most `M` (1–100, default 100), with retention and gap fields; with `wait` (1.4.0, 0–5 s), once one exists or S seconds are up |
| `GET /health` | `health` | Whether the mission requirement is met, each service's availability, the business count, the telemetry's own health |
| `GET /controls` | `controls` | Each control action's state: its exact target, whether it is in effect, and the event that last changed it |
| `GET /metrics` | `metrics` | Labeled cumulative counters, at most 64 series |
| `GET /operations/{operation_id}` | `operation` | What became of one control operation, by the ID Bounded Response sent with it |

**Capabilities are information.** They say what exists, never who may run it: an action's tier
comes from Bounded Response's reviewed policy, and an action the system's pinned manifest doesn't list
doesn't exist for Bounded Response. An action's `kind` is one of `restrict_flow`, `block_destination`,
`revoke_credential`, `disable_account`, `isolate_host`, `rate_limit` (limit how often one target
may do something), `failover`, `degrade`, `repair`, `block_client`, `end_sessions`, `reset_credential`,
`quarantine_file` (1.3.0) or `reversal` (a reversal also names what it
`reverses`). An action may run automatically only if its kind is one the code allows (`restrict_flow`, and
`rate_limit` on one eligible target for a limited time), and only when the code, the pinned manifest and
the pinned policy all allow it. A system may list
no actions at all: Bounded Response then observes it only.

**Targeted actions (1.1.0).** An action with a `target_type` (such as `client` or `account`) takes
its target from the request: its `target` describes what it may take, and a request names one
target in its `target_format`: `ip_address` (an IPv4 or IPv6 address, written as Python's
`ipaddress` writes it) or `identifier` (a letter or digit, then up to 63 letters, digits, `.`,
`_`, `@` or `-`). The system refuses a target it won't take (a protected account, an address
outside its test range) as `422 invalid_target`, whatever Bounded Response's policy says, and since 1.2.0
may list the ones it always refuses as `protected_targets` (each in the target format; the
`contract_kit` helper refuses them before the system's own check). Its
`parameters` map each name to `{"type": "integer", "minimum", "maximum", "description"}`; a request
names every one, within its bounds. Its reversal names the same target and no parameters.

**Temporary controls (1.1.0).** An action with `max_duration_seconds` is temporary: its request
names `duration_seconds` (1 to that maximum), the answer, `/controls` and `/operations/{id}` give
`expires_at`, and the system lifts the control itself when the time is up, with or without an
instance, recording a `control_changed` event with `"reason": "expired"`. No other request names a
duration.

**Events.** Each event has an `event_id` (a short prefix and the zero-padded sequence, such as
`prt-000042`), its `sequence`, a UTC `timestamp`, an `event_type` the capabilities list, the
`source_asset` that reported it, an `outcome` (`observed`, `allowed`, `denied`, `failed` or
`changed`) and a flat `detail` of at most 16 fields (strings, integers, booleans or null). A
control's effect is an event of type `control_changed` whose detail names the `action`, the
`target`, the `operation_id` and `in_effect`, and for a temporary control `expires_at`; a
temporary control's end is one too, naming the operation that applied it, with `"reason":
"expired"` and `in_effect` false. `first_retained` is the oldest sequence the system
still holds: when it is above `after + 1`, events were lost, and Bounded Response says so instead of
guessing. `truncated` is true when more events follow this page. `dropped_events` counts the run's
events that the system no longer holds (as `contract_kit` counts them) or could not record. A count
other than 0 and `first_retained - 1` means that some were never recorded, and Bounded Response then
refuses every control.

### Standard events

A standard event type (1.1.0) has one meaning and one shape whatever system reports it, so Bounded
Response's detection rules for it work on every source. A system that reports one keeps to its shape;
`bounded-agent verify-system` checks it.

| `event_type` | What it is | `outcome` | `detail` (at least) |
| --- | --- | --- | --- |
| `login` | One attempt to sign in | `allowed` (signed in), `denied` (refused: a wrong password, an unknown or locked account, a limit) or `failed` (the system couldn't decide) | `user` (the name tried, a string, or null when there was none) and `address` (the client's address as the system saw it, a string); optionally `method` (`password`, `key`, `token` or another short word) |

`contract_kit` refuses to record a standard event that breaks its shape (`standard_problem`).

**Health.** `healthy` is the mission requirement as the system measures it (`mission.met`);
`business.count` is a cumulative count of the system's business work (downloads, orders), whose
rate the dashboard shows; it may move with every bit of ambient work, so Bounded Response's evidence
neither shows nor binds it; `telemetry.healthy` is false when the system's own event recording is
impaired, which makes Bounded Response's evidence incomplete.

## Controls

Every control route needs the control identity.

| Route | Schemas | What it does |
| --- | --- | --- |
| `POST /controls/{action}` | `control-request` → `control-result` | Applies one capability action to its exact target, for the run named |
| `POST /probes/{probe}` | `probe-request` → `probe-result` | Exercises one capability probe once, so Bounded Response can verify a control's effect; it changes no control |

- **Target.** The request names the action's exact target from `/capabilities`, or, for a
  targeted action, one target in its format that the system accepts; any other target is refused
  (`422 invalid_target`) and nothing changes.
- **Parameters and duration (1.1.0).** A targeted action's request names each of its parameters
  within its bounds, and a temporary control's request names its duration within its maximum;
  anything else, including parameters or a duration where none belongs, is refused (`422
  invalid_parameters`) and nothing changes.
- **Run binding.** The request names the run it was approved for; another run is refused
  (`409 stale_run`) and nothing changes.
- **Idempotent on `operation_id`.** Bounded Response gives every control and probe a fresh
  `operation_id` (`OP-` and 12 hexadecimal digits). The same request with the same ID returns the
  first answer again and has no second effect. The same ID with a different action, target,
  parameters, duration or run is refused (`409 operation_conflict`). `GET /operations/{operation_id}` answers what the
  operation did, so an instance that lost an answer (a timeout, a restart) reconciles instead of
  resending: `applied` (with `in_effect` now), `refused`, `pending`, or `not_found` when the system
  never received it.
- **Statuses.** `applied` (the control now holds), `already_in_effect` (it held already: nothing
  changed, and a temporary control keeps its end), `refused` (with a `reason`: nothing changed). A
  reversal is a control like any other. A permanent action (1.5.0) has no reversal: once applied it stays, and its
  `requires` step must hold first (`refused`, `required_step_not_in_effect`).
- **Effect.** A control changes only its target. Each applied control and reversal records a
  `control_changed` event, which the result names (`control_event_id`).
- **Scoped identity.** The control identity reaches only the actions `/capabilities` lists: a
  system serves no other control to it.

## What Bounded Response does with it

Its contract connector, configured by the system's manifest, turns
these reads into one consistent capture bound by a digest, its detection rules and its anomaly
detector's counters; compares the manifest's actions for the least disruptive one that stops every
suspicious unit; and, after a grant, sends one control and verifies it with `/controls`, the
control event, a probe and `/health`, and rolls it back once if verification fails. It never resends
a control whose outcome it doesn't know: it asks `/operations/{operation_id}`.

## Checking a system

`bounded-agent verify-system` checks a running system against this contract, read-only: every read
against its schema, paging and the deployment binding, loopback-only listeners, and no secret or
scenario name in any answer; since 1.1.0, also that every targeted action names a target format and
that the standard events it reports keep their shape; since 1.2.0, that each protected target is in
its action's format and that `/controls` holds none of them (read-only, the check sees that the
system never applied one; it sends no control to see the refusal).
