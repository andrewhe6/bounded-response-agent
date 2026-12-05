# Agent-contract adapter (template)

An adapter lets an app that doesn't speak the [agent contract](../../docs/contracts/agent-contract-v1/README.md)
connect to Bounded Response without changing the app. It is
one more service in the app's own Compose project: it reads the app's logs and health, serves the
contract's reads, and applies the contract's controls through fixed calls to the app's admin API.
Bounded Response never reaches the app itself.

`bounded-agent attach` writes all of this for you from the project's `docker compose config`:
it asks which services' output to read, which health URLs to poll and which admin calls Bounded
Response may propose, and writes the adapter and its override into the private folder. The
steps below are the same work by hand.

## What you need from the app

- **Logs**, in one of two places:
  - a **log file** in a volume the adapter can mount read-only (`"path"`), or
  - a **service's own output** (`"gelf": "<service>"`): the override sets that service's Docker
    logging driver to GELF, sent to the adapter's UDP port on `127.0.0.1` (the adapter publishes
    it there); `docker compose logs` keeps working through Docker's dual logging.

  Each line is a JSON object with a field that says what kind of line it is (`"kind": "login"`),
  or a plain line one of the log's reviewed `patterns` matches: `{"regex": "...", "kind": "..."}`,
  whose named groups become the record (digits become numbers) and whose `kind` its kind.
- **Health URLs** on the project's network that answer 2xx while each service works.
- **An admin API** for each control you want Bounded Response to be able to propose: one call that
  applies it, one that lifts it, and one that reads its state as JSON. A repair (a restart, say)
  needs only the call that performs it. Keep the admin API on the project's internal network,
  behind its own admin token.
- Optionally, **probe calls**: an admin call that exercises one activity once (an export, a
  read with one key) and answers `{"outcome": "allowed" | "denied" | "failed"}`, so Bounded Response can
  verify a control with fresh evidence.

## Steps

1. Copy this folder into your app's repository as `agent-adapter/`.
2. Vendor the contract kit beside `adapter.py`, from a clone of Bounded Response:
   `python dev/vendor_kit.py <your-repo>/agent-adapter`. It copies `contract_kit/` and writes
   `contract_kit/SOURCE.json` with the commit and each file's SHA-256;
   `python dev/vendor_kit.py --check <folder>` verifies a copy later.
3. Write `adapter.json` from [`adapter.example.json`](adapter.example.json):
   - `system`, `event_prefix`: the app's short name and its event-ID prefix (2–8 characters).
   - `listen`: the container's read and control ports, and `gelf`, its UDP port for services' output.
   - `logs`: for each log (a file's `path`, or a service's output, `gelf`), its line `patterns` if its
     lines are plain text, the field naming a line's kind and, for each kind Bounded Response should
     see, the event type, the reporting asset, the outcome (fixed, or read from a field and mapped
     through `outcomes`, whose `"*"` entry, if any, takes every other value), and the `detail`
     fields to keep (`name: dotted.path`). Lines no rule
     maps are skipped, as are lines the contract can't carry (too long, a nested value). Mark the
     business work (`"business": true`) whose rate the dashboard shows.
   - `counters`: labeled cumulative counters derived from events (the anomaly detector learns
     them), with an optional integer `value_field` (bytes, say).
   - `health` and `mission`: the URLs to poll, and which service's health is the mission.
   - `actions`: each control's name, kind, exact target, disruption (0–9), description, reversal,
     and its fixed `apply`, `lift` and `state` calls (GET, POST, PUT, PATCH or DELETE, with the
     app's admin token as a bearer token). The adapter only ever makes these calls, with exactly
     these URLs and bodies: Bounded Response chooses none of them.
   - A **targeted** action (`rate_limit_logins` in the example) takes its target from the request instead of
     one fixed `target`: `target_type` and `target_format` (`ip_address` or `identifier`), a
     `target_description`, the `protected_targets` it must never act on, its bounded integer `parameters`
     (`{"name": [minimum, maximum, "description"]}`, at most four) and, for a temporary one,
     `max_duration_seconds`. Its calls write `{target}` exactly once, in the URL's path or as one value of the
     body, and `{name}` for each parameter as one value of the body; the contract kit checks the target's
     format, the protected targets and the bounds before any call. The adapter lifts a temporary control
     itself when its time is up, whether Bounded Response runs or not, and on its next start if it stopped
     first (its volume lists what is in effect).
   - `probes`: each probe's name, description and call.
4. Provision the tokens: three random secrets (`read.token`, `control.token`, `app-admin.token`)
   in a folder outside every repository. Point `AGENT_SECRETS_DIR` at it for Compose, and give Bounded
   Response the read and control tokens in its private folder.
5. Add the service: `docker compose -f compose.yaml -f compose.adapter.yaml up -d`. Its ports bind
   to `127.0.0.1` only; it runs read-only, as a non-root user, with every capability dropped.
6. Check it with `bounded-agent verify-system`, then write the system's reviewed manifest
   and reference (`bounded-agent draft` drafts them) and have them reviewed and pinned.

## Rules the template keeps

- No token, admin token or log line is ever printed or put in an answer: the contract kit answers
  only the contract's fields and checks each answer against the schema.
- The tokens are separate: the read token can't control, the control token can't read.
- A control names its exact target and the current run; the same operation ID never applies twice. A
  targeted control's target only fills its one fixed place, URL-encoded; nothing else in a call varies.
- The adapter never mounts the Docker socket and runs no command: it only reads files and makes the
  HTTP calls its configuration names.
