# Records out

How an instance sends its own records where an organization keeps its records (FINAL-06): its audit journal, every
line in order, and each incident once it closes, as the report `bounded-agent report <system>` gives (USE-3). They go
to a webhook (signed JSON lines, Splunk's HTTP Event Collector or Elastic's bulk API), a JSON-lines file on this
computer, or syslog (RFC 5424). Nothing is sent until the system's `[forward]` table says where.

## What leaves, and what never does

| Type | What it holds | When |
| --- | --- | --- |
| `audit` | One audit journal record: its ID, time, event, subject and details, and its place in the journal's own chain (`journal.prev`, `journal.digest`, H4) | Each line, in the journal's order |
| `incident` | The incident's report: what was flagged, the functions it touched, what the Investigation agent found, each decision with its Policy Gate outcome and who answered, what ran and was verified, the follow-up, what is still in effect and the timeline | Once, when the incident closes |
| `gap` | Words saying that audit records were removed by rotation before they could be sent, or that a closed incident was pruned first | In place of what is gone |

Never a secret, a grant, a raw model trace, a capture, a prompt or a scenario label. An audit record's every text passes
the decision history's filters: a value that looks like a secret, or names a scenario or its answer, becomes
`[removed]`, and a key that would hold a token, a grant's value or a trace is dropped. A report is built from Bounded
Response's own records only, with the same filters.

A real system's records (any not known to be synthetic, D78) leave redacted: every secret, token and email address
becomes a mark (`[redacted-secret]`, `[redacted-email]`) that can't be mapped back, and the line says
`"redacted": true`. [Model inputs](model-inputs.md) says what redaction doesn't catch.

## Setting it up

Add a `[forward]` table to the system's `integrations.toml` in the private folder
(`~/.bounded-response-conf/systems/<system>/`), then start the instance again. [Settings](settings.md#forward) lists
every key; `config/integrations.example.toml` has a commented example.

```toml
[forward]
records = ["audit", "incidents"]
every_seconds = 60
batch = 100

[forward.webhook]
url = "https://splunk.example.com:8088/services/collector/event"
shape = "splunk_hec"
key_file = "secrets/splunk-hec.token"
```

- **Where**: one webhook, one file and one syslog collector at most, each with its own cursor.
- **Secrets** live in files in the private folder: the signing key of a `jsonl` webhook (which the receiver holds too),
  Splunk's token or Elastic's API key. A file outside the private folder is refused.
- **Nothing leaves in plain text**: a webhook is HTTPS, or HTTP to `127.0.0.1`; syslog over TCP or UDP reaches a
  collector on `127.0.0.1` only, and TLS anywhere.
- **When**: the watch starts a round before a scan, at most every `every_seconds`, with or without a dashboard open,
  in the instance that holds the writer lease. Each batch is sent on a thread of its own, so a slow destination never
  holds a scan. A round sends at most ten batches of `batch` lines to each destination; a backlog goes on next round.

## A line

Every destination takes the same lines, one record each:

```json
{"source": "bounded-response", "version": "6.0.0", "system": "signin", "stream": "9c1e4b07", "seq": 42,
 "type": "audit", "at": "2026-12-07T21:39:31+00:00", "redacted": false, "repeat": false,
 "record": {"audit_id": "AUD-3F2A9C1B04D7", "created_at": "2026-12-07T21:39:31+00:00",
            "event_type": "response_proposed", "subject_id": "DEC-6B0E2D", "details": "..."},
 "journal": {"prev": "5d41...", "digest": "7c2a..."},
 "prev": "e3b0...", "digest": "a91f...", "sent_at": "2026-12-07T21:40:02+00:00"}
```

- `stream` is made once for each destination, and `seq` counts its lines from 1.
- `prev` and `digest` are the destination's own chain: `digest` is the SHA-256 of `prev`, a newline and the line's
  canonical JSON without `digest`, `repeat` and `sent_at` (keys sorted, no spaces, UTF-8). The first line's `prev` is
  64 zeros.
- An audit line's `journal.digest` is the line's place in the local journal's chain (H4), which
  `bounded-agent check <system>` verifies on this computer.

## Checking what arrived

A receiver keeps one line per `stream` and `seq`, and checks them in `seq` order: a line edited, taken out or put in
between shows.

```python
import hashlib, json

def check(lines: list[dict]) -> str | None:
    prev = None
    for line in sorted(lines, key=lambda each: each["seq"]):
        body = {key: value for key, value in line.items() if key not in ("digest", "repeat", "sent_at")}
        canonical = json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
        if hashlib.sha256(line["prev"].encode() + b"\n" + canonical).hexdigest() != line["digest"]:
            return f"seq {line['seq']} was edited"
        if prev is not None and line["prev"] != prev:
            return f"a line before seq {line['seq']} is missing"
        prev = line["digest"]
    return None
```

The limit, said plainly: the chain shows what changed after a line left. Someone who can write this computer's runtime
and private folders can rewrite a journal and its seal before it leaves (the [threat model](threat-model.md), T50).

## At least once, never twice without saying so

Each destination's cursor (the last audit line and incident it took, its `seq` and its chain) is kept in the store.
Before a batch is sent, its end is written there too. A batch that fails, or that a stopped server left unsettled,
goes again from the same cursor with the same `seq`s and digests, marked `"repeat": true`; anything newer follows it.
So a restart neither loses a record nor sends one twice without saying so, and a receiver that keeps one line per
`stream` and `seq` holds each record once. Records that rotation removed before they could be sent
([`[storage]`](settings.md#storage) `journal_files`) are said in a `gap` line, never skipped silently. With no store
that can be written, nothing is sent until there is one, and `status` says so.

A new store (a new runtime folder) starts a new `stream` at `seq` 1.

## Each destination's shape

| Destination | What it gets |
| --- | --- |
| Webhook, `shape = "jsonl"` | `POST`, `Content-Type: application/x-ndjson`, one line each, signed as a notification is: `X-Bounded-Signature: t=<unix seconds>,v1=<hex HMAC-SHA256 of "<t>.<body>">` ([checking it](notifications.md#a-webhooks-body)) |
| Webhook, `shape = "splunk_hec"` | `POST` to `/services/collector/event` with `Authorization: Splunk <token>`: one event each, `{"time", "host": <system>, "source": "bounded-response", "sourcetype": "bounded-response:<type>", "event": <the line>}` |
| Webhook, `shape = "elastic_bulk"` | `POST` to `/<index>/_bulk` with `Authorization: ApiKey <key>`: an `index` action with `_id` `<stream>-<seq>` (so a repeat overwrites its own document), then the line with `@timestamp`. An answer with `"errors": true` counts as a failure |
| File | The lines appended to the file, created for this user alone, and flushed to disk after each batch |
| Syslog | RFC 5424 messages: `<PRI>1 <time> - bounded-response - <type> [bra@32473 system=... stream=... seq=...]`, then the line in UTF-8. Facility `local0` to `local7`, severity informational (a `gap` is a warning). TCP and TLS frame each message by its length (RFC 6587); UDP sends one datagram each (RFC 5426), says nothing of delivery, and sends a line longer than 8 KiB as its stub: its chain, with `"cut": true`. Use TCP or TLS where every record must arrive |

A webhook never follows a redirect: a `3xx` counts as a failure.

## Where to see it

`bounded-agent status` prints, below each running instance, how many lines each destination took, a batch in flight
and the last error; the hub shows the same, and [`GET /api/health`](api.md) answers it as `forward`. A view shows a
destination's kind and host (a file by its name), never its path, query or key.

## Related docs

[Settings](settings.md#forward) · [Threat model](threat-model.md) (T80, T81) · [Notifications](notifications.md) ·
[Model inputs](model-inputs.md)
