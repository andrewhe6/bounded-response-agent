# Every action in both places

Decision D71 (task DASH-6): every per-system command has a dashboard control, every cross-system one a hub control,
and every view a command, over the same route with the same checks and record. Four stay in the terminal, and the
page shows each one's exact command with the reason. `tests/repository/test_docs.py` fails when a command is missing
here, or a row has no place.

| Command | What it does | Dashboard | Hub | Route |
| --- | --- | --- | --- | --- |
| `setup` | Creates the private folder and asks for the model key | Terminal only: shown with why | Terminal only | none: a key never passes through a browser |
| `check` | The setup and the system check, read-only | System tab: *Check the system* | *Check* | `GET /api/system-check`; hub `POST /api/check` |
| `version` | The version, the folders, the lock's digest | The hub shows it | Footer | hub `GET /api/systems` |
| `demo` | The built-in demo, started; `demo stop` stops it | | *Start the built-in demo*, *Stop the built-in demo* | hub `POST /api/demo` |
| `demo attack` | The built-in demo's attack | Terminal only: a lab operator's action | Shown as its command | none |
| `attach` | Attaches a system | | *Attach a system*: its questions asked on the page; compose runs only with the box ticked | hub `POST /api/attach` |
| `review` | Pins a system's draft and lets Bounded Response act | | *Review: show its five parts*, *Pin and let it act* | hub `POST /api/review` |
| `identities` | A system's tokens and the override that mounts them (attach runs it) | | *Attach a system* | hub `POST /api/attach` |
| `draft` | A manifest from a running system (review drafts it when it has none) | | *Review* | hub `POST /api/review` |
| `verify-system` | Checks a running system against the agent contract, read-only | System tab: *Check the system* | *Check* | `GET /api/system-check` |
| `detach` | Stops its instance and removes its folders, after asking | | *Detach*, with the same two questions | hub `POST /api/detach` |
| `list`, `status` | The attached systems, their instances and stages | | The hub's page | hub `GET /api/systems` |
| `start`, `stop` | Its instance in the background | | *Start its instance*, *Stop its instance* | hub `POST /api/lifecycle` |
| `serve` | Runs an instance in this terminal | Terminal only: shown with why | Terminal only | none |
| `disable`, `enable` | Disables an instance in place, or enables it | System tab: *Disable*, *Enable* | *Disable*, *Enable* | `POST /api/agent/pause` |
| `autostart` | Whether its instance starts at log-in | | *Start at log-in* | hub `POST /api/autostart` |
| `dashboard` | The hub | | The hub itself | |
| `history` | Its decisions, one, or an export (`--export`, `--captures`) | History tab, with *Download the decisions* | | `GET /api/history`, `/api/history/export` |
| `history --reseal` | A new chain, once you looked at what changed | Terminal only: shown with why | | none |
| `requests` | What waits, what expired; `--dismiss`; `--details` | *Your turn*, *Dismiss*, *Dismiss all*, Proposal: *Evidence and all options* | Each system's requests | `GET /api/inbox`, `POST /api/inbox/dismiss`, `GET /api/response` |
| `approve`, `reject` | Answers one request exactly | *Your turn*: *Approve*, *Reject* | *Approve*, *Reject* | `POST /api/response/review`, `/api/inbox/review`, `/api/rollback/review` |
| `undo` | Asks for an undo or a repair | Undo and repair: *Propose* | *Propose its undo* | `POST /api/rollback/request` |
| `choose` | Another eligible option | Proposal: the comparison's *Choose* | *Choose* | `POST /api/response/choose` |
| `follow` | The loop as it goes, and the agents' steps (`--steps`) | The page itself: *Now*, the incident, *What the agents are doing* | | `GET /api/overview` |
| `mode` | Bounded autonomy, Approval only or Observe only | The header's *Mode* | The mode buttons | `POST /api/autonomy` |
| `analyze` | An analysis now | *Analyze now* | *Analyze now* | `POST /api/analysis/start` |
| `map` | Maps the system again; `--show` shows the flows and maps | System tab: *Map again*, the Map panel | *Map again* | `POST /api/map/start`, `GET /api/map` |
| `watch` | Its watch on or off | System tab: *Switch the watch off/on* | *Watch off*, *Watch on* | `POST /api/watch` |
| `relearn` | The counters' rates learned again | System tab: *Learn the rates again* | | `POST /api/detection` |
| `incidents` | The incidents, or one with its timeline, steps and times | Incidents tab | | `GET /api/incidents` |
| `evidence` | The run's events, or one | Evidence tab | | `GET /api/evidence` |
| `audit` | The audit entries | Audit tab | | `GET /api/audit` |
| `usage` | The model use | Model use tab | | `GET /api/model-use` |
| `suggestions` | The policy suggestions | System tab: *Policy suggestions* | | `GET /api/overview` |
| `policy` | Its policy's editable values, or a draft of them (`--set`); only `review` pins it | System tab: *Policy, as a draft* | | `GET /api/policy`, `POST /api/policy` |
