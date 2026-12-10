# Notifications

How an instance tells a person who isn't watching that something happened (FINAL-03, decision D60): by a webhook, by
email or on the desktop. A notification only tells. It answers nothing, holds no grant or token, and carries no
evidence, secret, raw model trace or scenario label: a request is answered only from a dashboard, the terminal or the
hub (D39).

## What is said

| Kind | When |
| --- | --- |
| `request_waiting` | A request waits for a person: an action's (its gate said approval, or it waits in the inbox), an undo's or a repair's. Once per request |
| `automatic_action` | An automatic action ran, within the pinned policy's limits (contain first's included), with what came of it |
| `verification_failed` | A control, an undo or a repair failed its verification, or was rolled back |
| `escalated` | An incident was escalated to a person (OPT-5c): who escalated it, never why in the model's words |
| `stopped` | The instance stopped cleanly (`bounded-agent stop`, the end of `serve`) |
| `disabled` | The instance was disabled, from wherever |
| `chain_broken` | A record's chain is broken (H4): the watch checks the journals and the decision history every five minutes, with or without a dashboard open. Once per break |
| `not_answering`, `watch_stalled`, `store_unwritable`, `budget_spent` | The watcher watched (FINAL-04): see [the instance's health](#the-instances-health) |
| `test` | `bounded-agent notify <system> test`, or *Send a test* in Controls |

Each notification has its kind, a title, its words, its time in UTC and, when it has one, its incident's ID. The words
come from trusted code: fixed sentences, the catalog's label of an action, and Bounded Response's own identifiers
(`OP-`, `INC-`, `DEC-`, `RBK-`, `RPR-`). A target, an account, an address, an event's field, a reason and the model's
text never go in one, so a real system's evidence never leaves in a notification. Every message ends with the
dashboard's link, which is always on `127.0.0.1`, and says that it answers nothing.

## Setting it up

Add a `[notify]` table to the system's `integrations.toml` in the private folder
(`~/.bounded-response-conf/systems/<system>/`), then start the instance again. [Settings](settings.md#notify) lists
every key; `config/integrations.example.toml` has a commented example.

```toml
[notify]
batch_seconds = 30
per_hour = 12

[notify.webhook]
url = "https://hooks.example.com/bounded-response"
key_file = "secrets/notify-webhook.key"

[notify.email]
host = "smtp.example.com"
sender = "bounded-response@example.com"
recipients = ["ops@example.com"]
user = "bounded-response"
password_file = "secrets/smtp-password.txt"

[notify.desktop]
```

- **Secrets** live in files in the private folder, never in the table: the webhook's signing key (one line of at least
  16 characters, which the receiver holds too) and the mail password. A file outside the private folder is refused.
- **Nothing leaves in plain text**: a webhook is HTTPS, or HTTP to `127.0.0.1`; email uses STARTTLS (or TLS), and
  `security = "none"` only reaches a relay on `127.0.0.1`.
- **Batched and rate-limited**: what happens within `batch_seconds` goes in one message, and a channel sends at most
  `per_hour` messages in any hour. What is held goes in the next message allowed, listed up to ten and counted after
  that. A send that fails is tried again with the next batch, three times at most; `notify <system>` and the
  Controls view say what each channel sent, what failed and why.
- **Try it**: `bounded-agent notify <system> test` sends one test notification through each channel and prints each
  one's real outcome; *Send a test* in Controls does the same.

## A webhook's body

`POST` with `Content-Type: application/json`:

```json
{"source": "bounded-response", "version": "6.0.0", "system": "signin",
 "sent_at": "2026-12-07T21:40:02+00:00", "link": "http://127.0.0.1:8001/",
 "notifications": [{"kind": "request_waiting", "title": "A request waits for a person",
                    "words": "Disable an account waits for a person's approval (OP-3F2A9C1B04D7).",
                    "at": "2026-12-07T21:39:31+00:00", "incident_id": "INC-9A1B2C3D"}],
 "more": 0,
 "note": "This notification answers nothing. Open your dashboard yourself, on this computer, to answer a request: Bounded Response's links are always to 127.0.0.1."}
```

It is signed: `X-Bounded-Signature: t=<unix seconds>,v1=<hex HMAC-SHA256 of "<t>.<body>">` with the key in
`key_file`. A receiver checks it before it trusts the body, and refuses a signature that doesn't match or is more than
five minutes old:

```python
import hashlib, hmac, time

def verified(key: bytes, body: bytes, header: str) -> bool:
    parts = dict(part.split("=", 1) for part in header.split(",") if "=" in part)
    stamp = int(parts.get("t", "0"))
    expected = hmac.new(key, f"{stamp}.".encode() + body, hashlib.sha256).hexdigest()
    return abs(time.time() - stamp) <= 300 and hmac.compare_digest(expected, parts.get("v1", ""))
```

A webhook never follows a redirect: it goes where it was set up to go, and a `3xx` counts as a failure.

## Email and the desktop

An email's subject is `Bounded Response: <system>: <what happened>` (or how many notifications it holds), and its
body lists each one with its time, then the dashboard's link and the same note. A desktop notification shows the first
one and how many more. On Windows it is a toast through Windows PowerShell; on Linux, `notify-send`; on macOS,
`osascript` (expected to work, untested, D86). Each is a fixed command: a notification's words reach it as data, never
as code. Neither can be signed, so the operator opens the dashboard themselves.

## Reports

The email channel can also send a report of each complete UTC period: add `reports = ["daily", "weekly", "monthly"]`
(any of them) to `[notify.email]`. A day runs 00:00 to 24:00 UTC, a week Monday to Sunday, a month the calendar month.
A report says, for its period, how many flags were raised and anomalies seen, how the requests ended (automatically,
approved, rejected, expired unanswered, a recommendation, denied by the Policy Gate), and the model's calls and tokens.
It comes from the day's counts only, the ones [trends](../guides/everyday.md) shows: no rule's name, no target, no
event's text, no secret. A day the instance didn't run counts nothing, and the report says that a zero doesn't prove
that nothing happened.

- **When**: within about five minutes after a period ends, while the instance runs and holds the writer lease. A kind
  starts with the period after the current one, so turning reports on never sends old ones. After a time with no
  instance running, only the latest period that ended is sent.
- **Kept**: the schedule is in the instance's store, so a restart neither skips a period nor sends one twice. A report
  counts against `per_hour` like any message; one the hour holds waits for the next look. One that fails is tried
  again at the next looks, three times at most; `notify <system>` says each kind's last report, or why it failed.
- **By hand**: `bounded-agent notify <system> report daily` (or `weekly`, `monthly`) sends one now, marked as a test,
  of the latest period of its kind that ended; `--current` sends today so far, and says the day isn't over. The
  schedule is unchanged.

## The instance's health

What a person should hear when the watcher itself stops working (FINAL-04). An instance looks at itself every 30
seconds, from a thread of its own, so it notices even when its server's loop is stuck, and says each problem once, and
again only after it cleared:

| Kind | When |
| --- | --- |
| `watch_stalled` | The watch is on, the instance isn't disabled, and it hasn't scanned for ten scans' time (at least a minute) |
| `store_unwritable` | The store is unavailable or failed: what the instance decides won't survive a restart, and nothing runs automatically |
| `budget_spent` | Today's model budget is spent (FINAL-02): no model is called until 00:00 UTC; detection, flags and approvals go on |
| `not_answering` | The instance's last run ended without a clean stop, or it stopped answering |

An instance that stopped can't say so itself. A running instance keeps its local API token in its runtime folder and
removes it at a clean stop, so a token left behind by an instance that doesn't answer means its last run ended without
one. The hub (`bounded-agent dashboard`) looks at every attached system each minute while it runs, and `start` (the
login entry's too) looks before it starts the instance again; either says it once, through the system's own channels.
An instance in a container keeps its runtime folder there: `docker compose ps` says more.

`bounded-agent status` prints each running instance's health below its line: its version and uptime, its last scan and
how long ago, its last analysis, whether its store can be written, its journals' size and each problem; for one that
isn't running, whether its last run ended without a clean stop. The hub's page shows the same. Both read
[`GET /api/health`](api.md), which answers the terminal and the hub with the local API token only.

## Related docs

[Settings](settings.md#notify) · [Threat model](threat-model.md) (T78, T79) · [Commands](commands.md) ·
[Every action in both places](places.md)
