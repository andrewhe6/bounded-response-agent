# Settings

Every setting, the files that hold them, and the folders and ports Bounded Response uses. Settings are
strict: an unknown key, a wrong type or a value out of range is refused, and `bounded-agent check` says
which. A test (`tests/repository/test_docs.py`) checks that this page names every key and its default.

## Files in the private folder

| File | What it holds |
| --- | --- |
| `overrides.toml` | The model settings. No key |
| The key file it names (`llm_gateway_key.txt`) | The model's API key, on one line |
| `integrations.toml` | The connected system, for a clone; an attached system has its own in `systems/<system>/` |
| `lock.json`, `lock.key` | The local lock, and the key that signs it |
| `consent.json` | The consent record: whether each system's data is synthetic or real, and a real one's owner's consent and its steps, signed with `lock.key` (D78). Written by `attach` and `consent`, removed with its system by `detach` |
| `records.key` | The key that seals the journals' and the decision history's chains (made at the first write) |
| `systems/<system>/secrets/notify-webhook.key`, `smtp-password.txt` | The secrets `[notify]` names, when it sets up a webhook or email with a password (FINAL-03); any file name in the private folder will do |
| `operators.json` | The operators who sign in, their roles and a scrypt hash of each password, never the password; written only by `bounded-agent operator` (TRUST-1). With no one listed, sign-in is off |
| `release/signing-key.pem`, `signing-key.pub` | Person A's release key, encrypted, and its public half, on the computer that makes releases only (TRUST-2) |
| `systems/<system>/` | One attached system: `attach.json`, `integrations.toml`, `secrets/`, overrides, `manifest.json`, `reference.json`, `TODO.md`, `map.json` |
| `drafts/<system>/` | Drafts that aren't pinned |

The private folder is `~/.bounded-response-conf`, and must be outside every repository. Templates are in
`config/`.

## SMTP test emails

SMTP settings live in `systems/<system>/notifications.toml` inside the private folder, outside every repository.
Copy `config/notifications.example.toml` there and replace its example values. FINAL-03 supports test messages,
notifications for actionable requests, and daily, weekly and monthly summaries.
No SMTP listener is started; Bounded Response connects to the mail server you configure.

| Key in `[smtp]` | Meaning | Default |
| --- | --- | --- |
| `enabled` | Opt in to sending | `false`; an absent file also sends nothing |
| `host` | SMTP hostname or IPv4 address, without a URL or port | Required when enabled |
| `security` | Mandatory STARTTLS (`starttls`) or TLS from connection start (`tls`), with certificate checks | `starttls` |
| `port` | Server port, 1–65535 | 587 for STARTTLS; 465 for TLS |
| `sender` | One plain ASCII sender mailbox | Required when enabled |
| `recipients` | 1–20 plain ASCII mailboxes; duplicates removed | Required when enabled |
| `username` | SMTP login; empty only for a relay that needs no authentication | Empty |
| `timeout_seconds` | Socket timeout, 1–30 seconds | 10 |
| `decisions` | Email when a request first becomes actionable | `false` |
| `reports` | Enabled calendar summaries, any of `["daily", "weekly", "monthly"]` | `[]` |

When `username` is set, put the password on one line in `systems/<system>/secrets/smtp_password.txt`, readable by
your user only. Keep it out of commands, source files and version control. Neither file may resolve outside the private
folder or into a repository. Settings are read again on each test and every five seconds by the running instance;
malformed settings prevent sending.

From the terminal, run `bounded-agent notify test <system>`; from the hub, use **Send test email** in the system's
view. With sign-in enabled, the hub requires an admin. Only the configured recipients receive the fixed test message;
the message contains no incident evidence, credentials or approval link. Its dashboard link uses loopback: open it on
the same computer or use your SSH tunnel. The instance must have a dashboard port recorded by an earlier start.

Success means the SMTP server accepted the message for all recipients, not that it reached their inboxes. Partial
acceptance, refusal and interrupted submissions are reported separately. A manual test sends once.

For automatic emails, add `decisions = true` and `reports = ["daily", "weekly", "monthly"]` inside `[smtp]`.
Restart an older running instance with this version once. The background worker needs the instance running and its
writer lease. Reports cover completed UTC days, Monday-to-Sunday weeks, and calendar months. Enrollment establishes a
cursor; the first report is due at the next boundary. After downtime, only the latest completed period of each kind
is scheduled. Counts describe recorded activity, with an explicit limitation about missing monitoring coverage.
Reports include total flags, anomalies, decision outcomes and model calls/tokens. They contain no raw evidence or
rule names. Decision emails contain system, request and incident IDs, expiry and the local dashboard link.

The existing SQLite store keeps delivery state across restarts. One message is attempted per minute, with decision
emails first. Clearly retryable failures get at most three attempts, with five and twenty-five minutes between them.
Authentication failures, partial acceptance and uncertain submission are retained for review without retry. Pending
decision emails are cancelled when their request is no longer actionable. An interrupted send is marked uncertain at
restart. Each message has a stable Message-ID. At most 500 records are retained for up to 90 days; older settled records
yield space first, preserving IDs of currently actionable requests. A queue full of pending records says so and admits
no new messages until space becomes available. Secrets and email bodies are not stored in the delivery queue.

`bounded-agent notify status <system>` and the hub's **Email delivery status** show the newest 20 delivery records and
processing problems. Automated tests use synthetic SMTP responses and synthetic incidents.

## `overrides.toml`

Every key is required but `aliases`.

| Key | Meaning | Range |
| --- | --- | --- |
| `model` | The model's name | 1–120 characters |
| `base_url` | The base URL of OpenAI's API, another gateway, or a local server ([choosing a model](../guides/install.md#choosing-a-model)) | HTTPS, or HTTP on `127.0.0.1` or `localhost` |
| `api_key_file` | The file that holds the key; relative paths resolve beside this file. For a local server that needs no key, setup writes `no-key-for-a-local-server` in it, which the server ignores | — |
| `max_tool_calls` | Tool calls per agent | 1–32 |
| `max_api_rounds` | Model rounds per agent | 2–16 |
| `max_output_tokens` | Output tokens per call | 300–8,000 |
| `aliases` | Optional: the model reads stable aliases (`client-1`, `account-2`, `document-1`) instead of client addresses, account names and document names; trusted code maps its reply back ([what the model sees](model-inputs.md)) | `true` or `false` (the default) |

`mcp_server_url` and `trace_directory` are retired: an old file that still has them loads, and nothing reads
them.

## `integrations.toml`

It holds exactly one connector table, and two optional tables of the core.

### `[contract]`

| Key | Meaning | Default |
| --- | --- | --- |
| `system` | Which system, and which manifest | Required |
| `read_url`, `control_url` | Where it serves reads and controls: loopback, or one Compose service | Required; `control_url` is `read_url` |
| `read_token_file`, `control_token_file` | The token files | None: open reads |
| `manifest` | `"committed"` (this build's) or `"local"` (the attached system's own) | `"committed"` |
| `control_via` | `"http"` or `"exec"` | `"http"` |
| `exec_dir`, `exec_service`, `exec_program` | With `"exec"`: the one program in the one service that sends controls | — |
| `docker_project` | Read this labeled local project's container counters | Off |

### `[warehouse]`

| Key | Meaning | Default |
| --- | --- | --- |
| `read_url` | The lab's read listener, on loopback | `http://127.0.0.1:8765` |
| `lab_dir` | The lab clone's `warehouse/` folder | Required for controls |
| `contract` | The lab contract's MAJOR version | `"3"` |

### `[watch]`

| Key | Meaning | Default | Range |
| --- | --- | --- | --- |
| `scan_seconds` | Seconds between scans | 2 | 2–30 |
| `undo_quiet_seconds` | The quiet period before an undo is proposed | 30 | 10–600 |
| `settle_seconds` | How long no new flag must come before flagged activity has settled (SPEED-2) | 3 | 0–60 |
| `follow_up_seconds` | How long a control settles before its follow-up | 30 | 10–600 |
| `window_minutes` | How much of a run an analysis compares, and an automatic action needs whole | 60 | 5–60 |
| `parallel_analyses` | How many analyses may run at once (SPEED-4): one more starts, in an incident of its own, for separate activity flagged while one runs; `1` keeps one at a time | 2 | 1–3 |
| `analyze_headless` | Analyses with no dashboard open | `false`; `true` for an attached system | `true`, `false` |
| `model_calls_per_hour` | The last hour's model calls (analyses, follow-ups, re-thinks) at which the watch starts no analysis or follow-up (D64) | 60 | 5–1000 |
| `model_calls_per_day` | Today's model calls, every agent's, whoever asked, at which no model is called until 00:00 UTC (FINAL-02, D85) | 100 | 10–10000 |
| `model_tokens_per_day` | Today's model tokens, the same way: a call that would pass it isn't made (FINAL-02, D85) | 1000000 | 100000–100000000 |

`hourly_model_calls` is retired: an old file that still has it loads, with a warning, and the value is ignored;
`model_calls_per_hour` is what bounds the watch now. `model_calls_per_day` and `model_tokens_per_day` bound every model
call of the system's day, the watch's and a person's ([decision 0002](../decisions/0002-autonomy-policy.md), its
seventh amendment); `bounded-agent usage <system>`, `status`, `check` and the dashboard's *Model use* show today's use.
A change takes effect when the instance starts again.

### `[detection]`

| Key | Meaning | Default | Range |
| --- | --- | --- | --- |
| `warmup_seconds` | Normal work to learn before judging counters | 120 | 30–3600 |
| `spike_sigma` | A spike's deviations above the mean | 4.0 | 2–10 |
| `spike_ratio` | A spike's multiple of the mean | 3.0 | 1.5–20 |

### `[storage]`

What an instance keeps in its runtime folder (RUN-1). `bounded-agent status` and the dashboard's Connection view
show each part's size.

| Key | Meaning | Default | Range |
| --- | --- | --- | --- |
| `incidents_kept` | Incidents kept, with their timelines and steps; an open one is never pruned | 200 | 20–2000 |
| `incident_days` | Days a closed incident is kept | 90 | 1–3650 |
| `requests_kept` | Action requests kept; one that still waits, or was approved and isn't settled, is never pruned | 500 | 50–5000 |
| `request_days` | Days a settled request is kept | 90 | 1–3650 |
| `seen_events_kept` | Of one run, the newest of Bounded Response's own control and probe events, and of the undos it offered | 5000 | 500–100000 |
| `journal_megabytes` | `reports.jsonl` and `audit.jsonl` rotate at this size: the next file's chain begins where the last one ends | 10 | 1–1024 |
| `journal_files` | Rotated journal files kept; older ones are removed, and the head says how many | 5 | 1–100 |
| `log_megabytes` | `agent.log` rotates at this size, while the instance runs and at its start | 5 | 1–1024 |
| `log_files` | Rotated logs kept (`agent.1.log` the newest) | 3 | 1–100 |

The decision history keeps its own limits ([storage](../parts/storage.md#settings-and-limits)): a record that still
counts against its option (D49) is never pruned.

### `[notify]`

Notifications that only notify (FINAL-03, D60): who hears that something happened, and how often. No table, no
notification. [Notifications](notifications.md) says what each one says and how a receiver checks a webhook's.

| Key | Meaning | Default | Range |
| --- | --- | --- | --- |
| `batch_seconds` | What happens within this many seconds goes in one message | 30 | 5–600 |
| `per_hour` | Messages a channel sends in any hour; what is held goes in the next one allowed | 12 | 1–120 |
| `events` | What to notify of: `request_waiting`, `automatic_action`, `verification_failed`, `escalated`, `stopped`, `disabled`, `chain_broken`, and FINAL-04's `not_answering`, `watch_stalled`, `store_unwritable`, `budget_spent` | All of them | A list of those |

And one table for each channel, each optional:

| Table | Keys |
| --- | --- |
| `[notify.webhook]` | `url`: HTTPS, or HTTP on `127.0.0.1` only; no credentials in it. `key_file`: the file in the private folder that holds the signing key, one line of at least 16 characters, which the receiver holds too |
| `[notify.email]` | `host`; `port` (587 for `starttls`, 465 for `tls`, 25 for `none`); `security`: `starttls` (the default), `tls`, or `none` only for a relay on `127.0.0.1`; `sender`; `recipients` (one to ten addresses); `user` and `password_file` (a file in the private folder) together, or neither |
| `[notify.desktop]` | Empty, or `on = true` or `false`: a desktop notification on the computer the instance runs on (Windows, Linux with `notify-send`; macOS expected to work, untested) |

A change takes effect when the instance starts again.

### `[forward]`

Records out (FINAL-06): where the audit journal and each closed incident's report go. No table, nothing is sent.
[Records out](records-out.md) says what a line holds and how a receiver checks its chain.

| Key | Meaning | Default | Range |
| --- | --- | --- | --- |
| `records` | What leaves: `audit`, `incidents` | Both | A list of those |
| `every_seconds` | How often the watch sends what is new | 60 | 10–3600 |
| `batch` | Lines in one batch; a round sends at most ten batches to each destination | 100 | 1–500 |

And at least one destination, each at most once:

| Table | Keys |
| --- | --- |
| `[forward.webhook]` | `url`: HTTPS, or HTTP on `127.0.0.1` only; no credentials in it. `shape`: `jsonl` (the default, signed), `splunk_hec` (a URL ending `/services/collector/event`) or `elastic_bulk` (a URL ending `/<index>/_bulk`). `key_file`: the file in the private folder that holds the signing key, Splunk's token or Elastic's API key |
| `[forward.file]` | `path`: an absolute path to a JSON-lines file on this computer, created for this user alone |
| `[forward.syslog]` | `host`; `transport`: `tcp` (the default) or `udp` to a collector on `127.0.0.1` only, or `tls` anywhere; `port` (514, or 6514 for `tls`); `facility`: `local0` (the default) to `local7`; `ca_file`, for `tls` only: the certificates to trust instead of the system's |

A change takes effect when the instance starts again.

## Environment variables

| Variable | Meaning |
| --- | --- |
| `BRA_CONFIG_DIR` | The private folder |
| `BRA_RUNTIME_DIR` | One instance's runtime folder |
| `BRA_RUNTIME_ROOT` | The folder above the attached systems' runtime folders |
| `BRA_SYSTEM` | The attached system an instance runs for; `bounded-agent serve <system>` sets it |
| `BRA_SYSTEM_START` | The command that starts the attached system with Bounded Response's override, as attach printed it; `bounded-agent start` and `serve <system>` set it, and the instance only shows it where the system doesn't answer (USE-2), never runs it |
| `BRA_LOGIN_HOME` | Another home for the login entry |
| `BRA_IN_CONTAINER` | Set in the container image: every Docker command is refused |
| `BRA_AGENT_LOG` | Set by `bounded-agent start`: the instance writes `agent.log` itself and keeps it within `[storage]` |
| `BRA_NOTIFY_TITLE`, `BRA_NOTIFY_BODY` | Set only for the desktop notification's own process on Windows (FINAL-03): its title and words, read as data by a fixed script |
| `BRA_WHEEL`, `BRA_RELEASE`, `BRA_NO_SETUP` | The installer's: a wheel to install, not checked; a folder or URL with a release's files, checked as the release is (TRUST-2); skip setup |

## Folders

| Folder | Default |
| --- | --- |
| Private folder | `~/.bounded-response-conf` |
| Runtime folder | `~/.bounded-response-runtime/<system>`; `runtime/` in a clone |
| System locks | `<temp>/bounded-response-agent/locks` |

## Ports

All on `127.0.0.1`.

| Port | What |
| --- | --- |
| 8000 | The dashboard from a clone, or a free port from 8000 to 8099 with `dev/demo.py` |
| 8001–8099 | Each attached system's dashboard: a free one |
| 8100–8199 | The hub: a free one |
| 8765, 8766, 8767, 8769 | The warehouse lab: reads, controls, console, adapter |
| 8775, 8776, 8777 | The document portal: reads, controls, console |
| 8780, 8782 | The sign-in app: contract, web app |
| 8785, 8787 | The range: contract, console (8786 is kept for a web front) |

## Compose labels

| Label | Meaning |
| --- | --- |
| `bounded-response.attach` | How a service attaches: `contract:<port>` or `logs:<access, json or auth>` |
| `bounded-response.agent: read` | Container counters may be read for this project |

## Related docs

[Commands](commands.md) · [Install](../guides/install.md#where-the-files-are) ·
[Storage](../parts/storage.md) · [Connectors](connectors.md)

Manual report test: `bounded-agent notify report <system> daily|weekly|monthly` sends one email labeled TEST
for the most recently completed UTC period, using the scheduled report format. It reads activity without
changing the store or schedule, sends once without automatic retry, and is not listed in delivery status.
SMTP must be enabled; the selected cadence need not be enabled in the automatic schedule.

Use `bounded-agent notify report <system> daily --current` to email the current UTC day so far.
The TEST email states its snapshot time and that the period is incomplete. `--current` applies only to daily reports.
