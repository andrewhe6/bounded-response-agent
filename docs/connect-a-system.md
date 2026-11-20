# Connect a Docker system to the agent

From a Compose app to a reviewed, pinned and verified connection, with no Python in the agent
(decisions D19–D23). The agent watches the system, detects unusual activity, compares the
containments its reviewed manifest describes, and applies one only after an operator approves it,
or, for a flow restriction both the manifest and the policy allow, under bounded autonomy.

Everything stays on your computer: the system's contract on `127.0.0.1` or its own Compose network,
the agent's dashboard on `127.0.0.1`, synthetic data only. The agent never gets the Docker socket and
never runs a command the system's reviewed files don't name.

## 1. Serve the agent contract

The [agent contract](contracts/agent-contract-v1/README.md) is a small HTTP interface the agent
pulls: `/ready`, `/capabilities`, `/events`, `/health`, `/controls`, `/metrics`, `/operations/{id}`,
and, under a separate control identity, `POST /controls/{action}` and `POST /probes/{probe}`. Pick
one way to serve it:

- **A Python app** imports the helper, `contract_kit`: describe your actions (exact target, kind,
  reversal, disruption), your probes and counters once; record events and count work as it runs.
  The kit answers every route, checks each answer against the contract, and keeps controls
  idempotent. Vendor it with `python tools/vendor_kit.py <your folder>` from a clone of the agent;
  `--check` verifies the copy later. `tests/notes_system.py` is a complete small example.
- **Any app** adds an adapter container from the [template](../templates/adapter/README.md): it turns
  JSON-lines logs, health URLs and fixed admin calls into the contract, configured by one
  `adapter.json`, with no change to the app.

Controls go over HTTP with a control token, or, if you prefer to keep the control identity inside
your containers, through one fixed program (`contract_kit/exec_control.py`) that the agent runs with
`docker compose exec` in one service you name.

## 2. Provision the identities

Make two random tokens (and the app's own admin token, for an adapter) in a folder outside every
repository: `read.token` and `control.token`. Mount them into the system as Compose secrets
(`AGENT_SECRETS_DIR`), and keep a copy in the agent's private configuration folder, where the
`[contract]` table names them. They are never printed, logged or returned by any route.

## 3. Check the system

```
bounded-agent verify-system --read-url http://127.0.0.1:8775 --read-token-file <private folder>/secrets/<system>/read.token
```

It sends only GETs and checks every read against its schema, the deployment and run binding,
paging, the listener, the read identity, and that no answer carries a token, a secret or a scenario
word. Fix what it reports before going on.

## 4. Draft, review and pin the manifest

```
bounded-agent draft --read-url http://127.0.0.1:8775 --read-token-file <...>/read.token
```

drafts `drafts/<system>/manifest.json`, `reference.json` and `TODO.md` in the private folder from
the system's own answers. A draft observes only. Review it with the TODO list (the format is in
`integrations/contract/manifest.py`; `templates/adapter/manifest.example.json` is a complete
example):

- **Wording**: the title, the mission, each action's label, what it could stop and what it costs.
- **Detection**: rules (in the reference's baseline `detection_rules`), the checks they combine from
  the predicate library, and the counters the anomaly detector learns.
- **Comparison**: the units suspicious activity groups into, what each control stops, what the
  mission and each business function need, and each action's verification probe.
- **Reference**: assets, the baseline of what is approved, behavior guides, and the policy: which
  actions are allowed, which need approval, and (only for a `restrict_flow` action) bounded autonomy.

Then move both files to `manifests/<system>/`, add their SHA-256 digests to `manifests/lock.json`,
and run the offline suite (`tests/test_contract_connector.py` recomputes every pinned digest). An
unpinned or edited manifest observes only and refuses every grant.

## 5. Run one agent for the system

In the private folder's `integrations.toml`, one connector table:

```toml
[contract]
system = "<system>"
read_url = "http://127.0.0.1:8775"
control_url = "http://127.0.0.1:8776"
read_token_file = "secrets/<system>/read.token"
control_token_file = "secrets/<system>/control.token"
# docker_project = "<compose project>"   # optional, read-only container counters (needs the opt-in label)
```

then `bounded-agent check` and `bounded-agent serve --port 8001 --config-dir <folder> --runtime-dir <folder>`. Each system
gets its own agent: its own configuration folder, runtime folder and port. A second agent for the
same system on this computer observes only (the system lock), whatever its runtime folder.

**Or in a container**, on the system's own network: `deploy/compose.agent.yaml` builds the agent
image locally and attaches it to the system's Compose project; set the `[contract]` URLs to the
system's service names (`http://<service>:<port>`). The dashboard is published on `127.0.0.1` only.

## 6. What the agent will and won't do

- It proposes; you approve. A restriction of one exact flow may run without you only when both the
  pinned manifest and the pinned policy allow it, within the policy's budget, while bounded autonomy
  is on; switch to approval-only or observe-only at any time.
- It applies one control, verifies it by its own event, the readback, the probe and the mission,
  rolls it back once if that fails, and never resends a write whose outcome it lost: it asks
  `/operations/{id}`.
- It never reads your system's private data beyond what the contract's routes answer, never runs a
  free-form command, and never applies a container-level control.
