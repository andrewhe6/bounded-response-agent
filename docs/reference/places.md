# Every action in both places

Decision D71 (task DASH-6): every per-system command has a dashboard control, every cross-system one a hub control,
and every view a command, over the same route with the same checks and record. Five stay in the terminal, and the
page shows each one's exact command with the reason. `tests/repository/test_docs.py` fails when a command is missing
here, or a row has no place.

A place is named by its view in the sidebar (DASH-10). On a system's dashboard: *System panel* (DASH-12, the view once named *Now*: the incidents, with
*Needs your decision* first, the map and the terminal; an incident opens in its drawer), the bar above it with the mode
and what waits for you, the records (*History*, *Evidence*, *Audit*) and the settings (*Controls*, *Policy*, *Flows*,
*Model use*, *Connection*). On the hub, one attached system at a time: its view, picked in the sidebar, then
*Attach a system* and *Built-in demo*.

| Command | What it does | Dashboard | Hub | Route |
| --- | --- | --- | --- | --- |
| `setup` | Creates the private folder and asks for the model key | Terminal only: shown with why | Terminal only | none: a key never passes through a browser |
| `check` | The setup and the system check, read-only; and what keeps the instance from acting (USE-2) | Controls: *What keeps it from acting* and *Check the system* | A system's view: *Check* | `GET /api/system-check`; hub `POST /api/check` |
| `version` | The version, the folders, the lock's digest, what the installer checked | The hub shows it | The sidebar's foot | hub `GET /api/systems` |
| `demo` | The built-in demo, started; `demo stop` stops it | | Built-in demo: *Start the built-in demo*, *Stop the built-in demo* | hub `POST /api/demo` |
| `demo attack` | The built-in demo's attack | Terminal only: a lab operator's action | Shown as its command | none |
| `attach` | Attaches a system | | *Attach a system*: its questions asked on the page; compose runs only with the box ticked | hub `POST /api/attach` |
| `review` | Pins a system's draft and lets Bounded Response act | | *Review: show its five parts*, *Pin and let it act* | hub `POST /api/review` |
| `identities` | A system's tokens and the override that mounts them (attach runs it) | | *Attach a system* | hub `POST /api/attach` |
| `draft` | A manifest from a running system (review drafts it when it has none) | | *Review* | hub `POST /api/review` |
| `verify-system` | Checks a running system against the agent contract, read-only | Controls: *Check the system* | A system's view: *Check* | `GET /api/system-check` |
| `detach` | Stops its instance and removes its folders, after asking | | *Detach*, with the same two questions | hub `POST /api/detach` |
| `list`, `status` | The attached systems, their instances and stages, and what keeps each from acting (USE-2); each instance's health, or that its last run ended without a clean stop (FINAL-04) | | The sidebar: each system, with what waits there; a system's view: *What keeps it from acting* | hub `GET /api/systems`, `GET /api/health` |
| `start`, `stop` | Its instance in the background | | *Start its instance*, *Stop its instance* | hub `POST /api/lifecycle` |
| `serve` | Runs an instance in this terminal | Terminal only: shown with why | Terminal only | none |
| `disable`, `enable` | Disables an instance in place, or enables it | Controls: *Disable*, *Enable* | A system's view: *Disable*, *Enable* | `POST /api/agent/pause` |
| `autostart` | Whether its instance starts at log-in | | *Start at log-in* | hub `POST /api/autostart` |
| `consent` | Synthetic or real, its owner's consent, and each step a real system earns (REAL-1) | Terminal only: shown with why (Controls: *What keeps it from acting* names the next step) | Terminal only | none: the owner's consent is a person's statement, signed with the private folder's key at the terminal, as a review pins |
| `operator` | The operators who sign in, and their roles (TRUST-1) | Terminal only: shown with why | Terminal only | none: a password is set only at a terminal; the pages sign in and out (`POST /api/sign-in`, `/api/sign-out`) |
| `dashboard` | The hub | | The hub itself | |
| `notify test <system>` | Sends a fixed test email through private SMTP settings | | A system's view: *Send test email* (admin) | hub `POST /api/notify/test` |
| `notify status <system>` | Shows recent delivery outcomes and problems | | A system's view: *Email delivery status* | hub `POST /api/notify/status` |
| `history` | Its decisions, one, or an export (`--export`, `--captures`) | History, with *Download the decisions*; a decision's record in its incident's drawer | | `GET /api/history`, `/api/history/export` |
| `history --reseal` | A new chain, once you looked at what changed | Terminal only: shown with why | | none |
| `requests` | What waits, what expired; `--dismiss`; `--details` | System panel: *Needs your decision*, *Dismiss*, *Dismiss all*, a request's *Details* | A system's view: *Waiting for you* | `GET /api/inbox`, `POST /api/inbox/dismiss`, `GET /api/response` |
| `approve`, `reject` | Answers one request exactly | System panel: *Needs your decision*: *Approve*, *Reject* | *Approve*, *Reject* | `POST /api/response/review`, `/api/inbox/review`, `/api/rollback/review` |
| `undo` | Asks for an undo or a repair | System panel: *In effect*, *Propose* | A system's view: *Propose its undo* | `POST /api/rollback/request` |
| `observe` | What changes nothing is in force: end a watch closer or a wait, clear an escalation (OPT-5) | The bar under the header: *End now*, *Analyze now*, *Clear* | A system's view: *Observing* | `POST /api/observe` |
| `choose` | Another eligible option | A request's *Details*: the comparison's *Choose* | A system's view: *Choose* | `POST /api/response/choose` |
| `follow` | The loop as it goes, and the agents' steps (`--steps`) | System panel: the bar, the terminal, an incident's drawer and *What the agents are doing* | | `GET /api/overview` |
| `mode` | Bounded autonomy, Approval only or Observe only | The bar's *Mode* | A system's view: *Mode* | `POST /api/autonomy` |
| `analyze` | An analysis now | Controls: *Analyze now* (and the bar's, when flags wait) | A system's view: *Analyze now* | `POST /api/analysis/start` |
| `map` | Maps the system again; `--show` shows the flows and maps | Flows: *Map again*; the map on Now | A system's view: *Map again* | `POST /api/map/start`, `GET /api/map` |
| `watch` | Its watch on or off | Controls: *Switch the watch off/on* | A system's view: *Watch off*, *Watch on* | `POST /api/watch` |
| `relearn` | The counters' rates learned again | Controls: *Learn the rates again* | | `POST /api/detection` |
| `notify` | The notification channels, or a test through each (FINAL-03) | Controls: *Notifications*, *Send a test* | | `GET /api/notify`, `POST /api/notify/test` |
| `incidents` | The incidents, or one with its timeline, steps and times | System panel: *Incidents*; History; an incident's drawer | | `GET /api/incidents` |
| `report` | An incident's report, as Markdown or JSON (USE-3) | An incident's drawer: *Report (Markdown)*, *Report (JSON)* | | `GET /api/incidents/{incident_id}/report` |
| `trends` | Over days: flags by rule and series, how requests ended, the times, the follow-ups, the model's use (USE-6) | Trends | A system's view: *The last 7 days* | `GET /api/trends` |
| `evidence` | The run's events, or one | Evidence | | `GET /api/evidence` |
| `audit` | The audit entries | Audit | | `GET /api/audit` |
| `usage` | The model use | Model use | | `GET /api/model-use` |
| `suggestions` | The policy suggestions, and the baseline additions flags marked expected suggest (USE-5) | Policy: *Policy suggestions* | | `GET /api/overview` |
| `expected` | Mark a flag as expected, or list the marks and what they suggest (USE-5) | An incident's drawer: *Mark a flag as expected*; Policy: *Baseline additions from flags marked expected* | | `POST /api/expected`, `GET /api/expected` |
| `policy` | Its policy's editable values, or a draft of them (`--set`); only `review` pins it | Policy: *Policy, as a draft* | | `GET /api/policy`, `POST /api/policy` |
