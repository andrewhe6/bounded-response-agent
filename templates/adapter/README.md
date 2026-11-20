# Agent-contract adapter (template)

An adapter lets an app that doesn't speak the [agent contract](../../docs/contracts/agent-contract-v1/README.md)
connect to the bounded response agent without changing the app (decision D19, task O13b). It is
one more service in the app's own Compose project: it reads the app's logs and health, serves the
contract's reads, and applies the contract's controls through fixed calls to the app's admin API.
The agent never reaches the app itself.

## What you need from the app

- **JSON-lines logs** in a volume the adapter can mount read-only: one JSON object per line, with a
  field that says what kind of line it is (`"kind": "login"`).
- **Health URLs** on the project's network that answer 2xx while each service works.
- **An admin API** for each control you want the agent to be able to propose: one call that
  applies it, one that lifts it, and one that reads its state as JSON. A repair (a restart, say)
  needs only the call that performs it. Keep the admin API on the project's internal network,
  behind its own admin token.
- Optionally, **probe calls**: an admin call that exercises one activity once (an export, a
  read with one key) and answers `{"outcome": "allowed" | "denied" | "failed"}`, so the agent can
  verify a control with fresh evidence.

## Steps

1. Copy this folder into your app's repository as `agent-adapter/`.
2. Vendor the contract kit beside `adapter.py`, from a clone of the agent:
   `python tools/vendor_kit.py <your-repo>/agent-adapter`. It copies `contract_kit/` and writes
   `contract_kit/SOURCE.json` with the agent commit and each file's SHA-256;
   `python tools/vendor_kit.py --check <folder>` verifies a copy later.
3. Write `adapter.json` from [`adapter.example.json`](adapter.example.json):
   - `system`, `event_prefix`: the app's short name and its event-ID prefix (2–8 characters).
   - `logs`: for each log file, the field naming a line's kind and, for each kind the agent should
     see, the event type, the reporting asset, the outcome (fixed, or read from a field and mapped
     through `outcomes`), and the `detail` fields to keep (`name: dotted.path`). Lines no rule
     maps are skipped, as are lines the contract can't carry (too long, a nested value). Mark the
     business work (`"business": true`) whose rate the dashboard shows.
   - `counters`: labeled cumulative counters derived from events (the anomaly detector learns
     them), with an optional integer `value_field` (bytes, say).
   - `health` and `mission`: the URLs to poll, and which service's health is the mission.
   - `actions`: each control's name, kind, exact target, disruption (0–9), description, reversal,
     and its fixed `apply`, `lift` and `state` calls. The adapter only ever makes these calls,
     with exactly these URLs and bodies: the agent chooses none of them.
   - `probes`: each probe's name, description and call.
4. Provision the tokens: three random secrets (`read.token`, `control.token`, `app-admin.token`)
   in a folder outside every repository. Point `AGENT_SECRETS_DIR` at it for Compose, and give the
   agent the read and control tokens in its private configuration folder.
5. Add the service: `docker compose -f compose.yaml -f compose.adapter.yaml up -d`. Its ports bind
   to `127.0.0.1` only; it runs read-only, as a non-root user, with every capability dropped.
6. Check it from the agent: `bounded-agent verify-system` (O12a), then write the system's reviewed manifest
   and reference (`bounded-agent draft` drafts them, O13c) and have them reviewed and pinned.

## Rules the template keeps

- No token, admin token or log line is ever printed or put in an answer: the contract kit answers
  only the contract's fields and checks each answer against the schema.
- The agent's identities are separate: the read token can't control, the control token can't read.
- A control names its exact target and the current run; the same operation ID never applies twice.
- The adapter never mounts the Docker socket and runs no command: it only reads files and makes the
  HTTP calls its configuration names.
