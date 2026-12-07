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
{"source": "bounded-response", "version": "5.0.0", "system": "signin",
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

## The instance's health

FINAL-04 adds what a person should hear when the watcher itself stops working: [Commands](commands.md) (`status`) and
[API](api.md) (`/api/health`) describe it.

## Related docs

[Settings](settings.md#notify) · [Threat model](threat-model.md) (T78, T79) · [Commands](commands.md) ·
[Every action in both places](places.md)
