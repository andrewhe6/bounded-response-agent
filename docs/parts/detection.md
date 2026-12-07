# Detection

The Detection agent looks for unusual activity and raises flags. It is trusted code: no model. It runs on
every scan, uses reviewed rules and learned rates, and hands what it flags to the Investigation agent. A
flag asks for an analysis. It is never proof, and it never allows an action.

> **In the example.** Dana's account gets a fifth failed sign-in from `198.51.100.7` within 60 seconds. The
> standard rule S1 fires at that event, opens an incident with status *Flagged*, and the log says *5 failed
> sign-ins from 198.51.100.7 within 60 seconds*.

```mermaid
flowchart LR
    W["The watch: a scan<br/>every 2 seconds"] --> E["New events"]
    W --> C["Counters"]
    E --> R["Reviewed rules"]
    C --> A["Anomaly detector"]
    R -- "match" --> F["Flag"]
    A -- "outside its rate or limit" --> F
    F --> S{"Already stopped<br/>by a control?"}
    S -- "yes: an echo" --> N["Note it, no analysis"]
    S -- "no" --> Q["Wait until it settles,<br/>then Investigate"]
```

## What it does

- It reads every system in one format, so one rule reads a web app's sign-ins and an SSH host's alike.
- It knows what is normal from two places: the reviewed baseline, and rates it learned from the counters.
- It decides when an analysis is worth a model call, and when none is needed.

## How it works, step by step

1. **Scan.** Every 2 seconds the watch asks the connector for what changed since the last scan: the run, its
   health, its controls, its counters and the new events. It never calls a model.
2. **Put events in one format.** Each event has an ID, a time, a type, a source, an outcome and details. An
   event in another shape is left out, and the log says so.
3. **Match the rules.** A rule pack is tried in order; the first rule that fires names the flag. A rule
   matches fields, may run a named check against the baseline, and may count repeats.
4. **Judge the counters.** Each series' volume over the last minute; its normal rate and peak are learned in a
   warm-up, then judged. A series first seen after the warm-up is learned for as long, then judged too.
5. **Skip echoes, and join what waits.** An echo, or a flag on a unit a waiting request's analysis weighed, by its
   rules and techniques, starts no analysis; if that request is rejected or expires, it is analyzed again (D75).
6. **Let it settle.** At the first scan with no new event, or once no flag came for `[watch] settle_seconds`; a
   rule the manifest lists in `analyze_at_once` doesn't wait. Contract 1.4.0's waiting read flags within a second (D72).
7. **Start one analysis** with the flags and their anomalies; separate activity flagged while one runs gets its own
   beside it (SPEED-4). While the mission is down, flags wait, and the failed service's repair is proposed instead.

## The rules

A rule is reviewed data in the reference's baseline (`detection_rules`) or the manifest (`rules`):

```json
{"id": "R2", "kind": "alert", "title": "an upload on a flow the baseline doesn't approve",
 "match": {"event_type": "network_connection", "source_asset": "gateway"},
 "check": "flow_unapproved",
 "summary": "{detail.process}'s upload to {detail.destination} {outcome_text}"}
```

- `kind` is `alert` (it flags) or `info` (a note).
- `check` names a check: code in a coded connector, or predicates in a manifest (`equals`, `in`, `row`,
  `at_most`, `present`, `not`, `any`, `all`).
- `threshold` counts repeats: `{"count": 5, "seconds": 60, "by": "detail.address"}`, or (`"distinct"`) different values.
- `after` fires only after repeated others: `{"count": 3, "seconds": 600, "match": {"outcome": ["denied",
  "failed"]}, "by": ["detail.user", "detail.address"]}`.
- `{"standard": "repeated_failed_logins"}` includes a standard rule by name. Attach's draft includes each one
  its system's events can feed:

| Rule | Name | It flags | Consistent with |
| --- | --- | --- | --- |
| S1 | `repeated_failed_logins` | Five failed sign-ins from one address within 60 seconds | T1110 |
| S2 | `success_after_failures` | A sign-in that succeeds after three failures of the same account or address within 10 minutes | T1110, T1078 |
| S3 | `one_account_many_addresses` | One account's failed sign-ins from four addresses within 5 minutes, which S1 can't see | T1110 |
| S4 | `repeated_refused_requests` | Twenty refused or failed web requests (`http_request`) from one client within 60 seconds | T1595.003, T1190, T1110 |
- `except` (D76): exact matches never flagged, added in the review ([why](../guides/everyday.md#flags-marked-expected)).
- `techniques` lists the ATT&CK techniques a match is consistent with, from the
  [vetted subset](../../reference/attack/NOTICE.md), or `[]` for none: `"techniques": ["T1041", "T1567"]`. A
  standard rule carries its own (S1: `T1110`, Brute Force). A counted series in the manifest
  (`counters.scope`) and a reviewed limit (`metric_limits`) list theirs the same way, and an anomaly carries
  them.

Without a readable baseline nothing counts as approved, so more is flagged, not less.

### Techniques are evidence

A tag says what was flagged is consistent with a technique: never proof of intent, and never authority. It
changes no flag, action, tier or grant. The log, the incident, the Evidence view and the decision record carry
it. [Technique coverage](../systems/coverage.md) shows what each shipped system's rules can see.

## The anomaly detector

| Kind | It flags |
| --- | --- |
| A1 | A series the warm-up never saw, when the connector says new ones matter (flagged on each run, never learned) |
| A2 | A spike over the last minute: above the learned mean by `spike_sigma` deviations, at least `spike_ratio` times it, above a floor, and above the highest rate its learning saw |
| A3 | A steady series that stopped (a note, never analyzed) |
| A4 | A reviewed limit (`metric_limits`) exceeded over the last minute, during the warm-up too |

Denied and failed outcomes are a control's own effect and are never judged.

## What it reads and what it produces

| It reads | It produces |
| --- | --- |
| The connector's scan; the baseline's rules and limits; its learned rates in the store | Flags with rule and event IDs, anomalies with `ANOM-` IDs, an incident, and log lines |

## Settings and limits

| Setting | Default | Range |
| --- | --- | --- |
| `[watch] scan_seconds` | 2 | 2–30 |
| `[watch] undo_quiet_seconds` | 30 | 10–600 |
| `[watch] analyze_headless` | off from a clone, on for an attached system | on or off |
| `[watch] window_minutes` | 60: what an analysis compares | 5–60 |
| `[watch] model_calls_per_hour`; `model_calls_per_day`, `model_tokens_per_day` | 60: what the watch's analyses and follow-ups may start within; 100 and 1,000,000: every agent's calls and tokens in a UTC day | 5–1000; 10–10000, 100000–100000000 |
| `[detection] warmup_seconds` | 120, and at least 6 scans | 30–3600 |
| `[detection] spike_sigma` | 4.0 | 2–10 |
| `[detection] spike_ratio` | 3.0 | 1.5–20 |

A refused analysis is retried every 30 seconds, and one that failed as
[Investigation](investigation.md#when-an-analysis-fails) says. Flags wait while the hourly or daily model budget is
spent, and the status says so. The detector keeps at most 512 series and 40 recent anomalies.

## What it never does

- It never calls a model, proves intent, or grants anything.
- It never analyzes activity that a control already stopped, or its own probes.
- It never flags Bounded Response's own control and probe events: the executor names them, and the scan after a
  write leaves only those out, so whatever else happened is flagged as usual (an unnamed write: the whole window).
  The next capture carries the named ones, which its techniques and units leave out (FIX-15).
- It never invents a missing fact: an unreadable system is *down*, and the log says what to fix.

## Where to see it

- The dashboard's terminal on the System panel (FLAG lines naming their incident, the scans folded into one line), its
  Evidence (each event with its rule, each anomaly), and its Controls (the detector's state, *Learn the rates again*).
- `bounded-agent follow <system>`; `watch <system>` switches it, and `relearn <system>` learns the rates again.

## Code and tests

| Part | Code |
| --- | --- |
| The watch | `product/watch.py`, `webapp/watch_wiring.py` |
| Rules and predicates | `product/detection/rules.py`, `predicates.py` |
| Anomalies | `product/detection/anomaly.py` |
| The common event format | `product/events.py` |
| Incidents | `product/incidents.py` |
| Tests | `tests/core/test_detection_rules.py`, `test_detection_repeats.py`, `test_anomaly.py`, `test_incidents.py`; `tests/webapp/test_dashboard_watch.py`, `test_one_activity.py` |

## Related docs

[Investigation](investigation.md) · [Connectors](../reference/connectors.md) · [Settings](../reference/settings.md) · [Glossary](../reference/glossary.md)
