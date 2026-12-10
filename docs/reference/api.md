# API

The local HTTP API of one instance, the hub's, and the MCP tools. They serve the dashboard, the terminal
and the hub; nothing else should need them. A test (`tests/repository/test_docs.py`) checks that this page
names every route.

## Rules

- Every request needs the loopback Host and, when the browser sends one, a same-origin Origin.
- Every `/api/` route but `GET /api/agent` needs a token in `X-Dashboard-Token`: the page's own (a new one
  at each start), or the runtime folder's `agent.token` with `X-Bounded-Source: terminal` or `hub`.
- `/mcp` needs `agent.token` too, as `Authorization: Bearer ...` or in `X-Dashboard-Token`. The page's token
  doesn't open it. The agents call MCP in process and never use this route.
- With operators listed (TRUST-1, D77), every `/api/` route but `GET /api/agent` and the three below also needs who
  it acts for: the page's session cookie (`bra_session_<port>`), the terminal's own operator (with `agent.token` and
  `X-Bounded-Source: terminal`), or the operator the hub names in `X-Bounded-Operator` (with `agent.token` and
  `X-Bounded-Source: hub`). A read needs a viewer; a change needs the role its row in `webapp/routes.py`'s `ROLES`
  names (an approver to answer, an admin to change the mode or a setting). Without it: `401` (`"signin": true` when
  the page should sign in again) or `403`, and `503` when the list can't be read.
- A state change is a `POST` with a small JSON body. Every answer runs the Policy Gate and the review again.
- The page loads nothing from outside: its policy is `script-src 'self'`.

## Routes of an instance

| Route | What it answers or does |
| --- | --- |
| `GET /`, `/static/{path:path}`, `/favicon.ico` | The dashboard's page and its files; with operators listed and no session, the sign-in page at the same address |
| `POST /api/sign-in`, `/api/sign-out`, `GET /api/me` | Sign in (`{"name", "password"}`: a session cookie, `401` when they don't match, `429` with `Retry-After` after too many failures), sign out, and who is signed in (TRUST-1). The page's token only |
| `GET /api/agent` | The version and the system; no token |
| `POST /api/agent/pause` | Disables (`{"paused": true}`) or enables the instance |
| `GET /api/overview` | One picture of everything the page shows: the stage, the mode, the proposal, the inbox, the log, and `readiness`: what keeps the instance from watching, analyzing or acting, each with the one command that fixes it (USE-2) |
| `GET /api/controls` | The controls this instance applied that are still in effect |
| `GET /api/history`, `/api/history/{decision_id}` | The decisions, newest first (`?action=`, `?before=ID`, `?limit=`, at most 50), and one with its whole record |
| `GET /api/history/export` | Every decision as JSONL, oldest first, as a download (`?captures=1` adds each kept capture) |
| `GET /api/system-check` | The connector's live system check, read-only: each check's status, detail and fix |
| `GET /api/policy`, `POST /api/policy` | The pinned policy's editable values and its draft; a new draft, checked against the code's limits (DASH-8). Only a review pins it |
| `GET /api/incidents`, `/api/incidents/{incident_id}` | The incidents, and one with its timeline |
| `GET /api/incidents/{incident_id}/report` (`?format=md` or `json`) | The incident's report as a download, from Bounded Response's own records, with no secret, raw model reply or label (USE-3) |
| `POST /api/expected`, `GET /api/expected` | Mark one flag of the run's evidence as expected (`{"event_id", "reason"}`), or list the marks and the baseline additions they suggest; a mark changes nothing by itself (USE-5) |
| `GET /api/trends` (`?days=N`, 1 to 90) | Each day's counts, and their totals: what the Trends view, the hub and `trends` show (USE-6) |
| `GET /api/evidence` | The run's events with their rules, and the anomalies |
| `GET /api/audit` | The audit journal |
| `GET /api/model-use` | Today's model use against the system's daily budget (`today`), the model ledger, and the ledger of automatic actions |
| `GET /api/investigation`, `POST /api/analysis/start` | The Investigation agent's state; start an analysis |
| `GET /api/response`, `POST /api/response/review`, `/api/response/choose` | The proposal, with `no_undo` (why its change can't be undone, or null); approve or reject it, with `acknowledged: true` to approve a change with no undo (D74); choose another option |
| `POST /api/observe` | End a watch closer or a wait, or clear an escalation (OPT-5): `end` is `end_closer`, `end_wait` or `clear_escalation`, with an optional `incident` |
| `GET /api/inbox`, `POST /api/inbox/review`, `/api/inbox/dismiss` | The inbox (each request with its `no_undo`), and what expired unanswered; answer a request in it (`acknowledged: true` for a change with no undo); take an expired one off the list |
| `GET /api/executor`, `POST /api/executor/start` | The Execution agent's state; run an approved control |
| `GET /api/rollback`, `POST /api/rollback/request`, `/api/rollback/review` | Undo and repair: what could be proposed; ask for it; answer it |
| `GET /api/watch`, `POST /api/watch` | The watch's state; switch it on or off |
| `GET /api/autonomy`, `POST /api/autonomy` | The mode, the budget and the cooldown; change the mode |
| `GET /api/detection`, `POST /api/detection` | The anomaly detector; learn the rates again |
| `GET /api/map`, `POST /api/map/start` | The flow graph, the pinned map and the drift; map again |
| `GET /api/notify`, `POST /api/notify/test` | The notification channels, by kind and host, with what each sent and what failed, and each email report's last; one test notification through each (`{}`), answered with each channel's outcome: `200` when one went, `409` with no channel, `502` when none went (FINAL-03) |
| `POST /api/notify/report` | One report by email now, marked as a test: `{"kind": "daily"\|"weekly"\|"monthly", "current": false}` (`current`: today so far, daily only). `200` once it went, `409` with no email channel, `429` when the hour's messages are spent, `502` when it failed, `503` when the day's counts can't be read; the schedule is unchanged |
| `GET /api/health` | The instance's own health, for the terminal and the hub, with the local API token only: its version and uptime, its last scan and how long ago, its last analysis, today's model budget, whether its store can be written, its journals' sizes, its records' chains, its notification channels, and the problems among them (FINAL-04); and `forward`, how far each destination of its records took them (FINAL-06) |
| `/mcp` | The MCP server, on loopback, with the local API token |

## Routes of the hub

| Route | What it does |
| --- | --- |
| `GET /`, `/static/{name}` | The page; with operators listed and no session, the sign-in page at the same address |
| `POST /api/sign-in`, `/api/sign-out`, `GET /api/me` | Sign in, sign out, who is signed in, as an instance's (TRUST-1). The hub checks the role each change needs (`ROLES` in `bounded_agent/hub.py`) and names its operator to the instance in `X-Bounded-Operator` |
| `GET /api/systems` | Every attached system: its state, mode, stage and what waits |
| `POST /api/answer` | Approve or reject one request; a change with no undo needs `acknowledged: true` |
| `POST /api/dismiss` | Take one expired request off its list |
| `POST /api/choose` | Choose another option of the proposal that waits |
| `POST /api/observe` | End one instance's watch closer or wait, or clear an escalation |
| `POST /api/undo` | Ask for one undo or repair |
| `POST /api/analyze`, `/api/map` | Start an analysis; map again |
| `POST /api/mode` | Switch one instance's mode |
| `POST /api/pause` | Disable or enable one instance |
| `POST /api/watch` | Switch one instance's watch on or off |
| `POST /api/lifecycle` | Start or stop one instance in the background (`start`, `stop`) |
| `POST /api/autostart` | Whether one instance starts at log-in |
| `POST /api/detach` | Detach one system, with the page's answers to detach's two questions |
| `POST /api/demo` | Start or stop the built-in demo |
| `POST /api/check` | The system check, read-only: its lines as the terminal prints them |
| `POST /api/notify/status`, `/api/notify/test` | One running instance's notification channels, as `notify <system>` prints them (a viewer); one test notification through each (an approver) |
| `POST /api/attach` | `attach`, with the page's answers; it returns what attach said and the next question it needs (DASH-7) |
| `POST /api/review` | `review <system>`, with the page's answers: its five parts, and with `act` the one confirmation that pins it |

The hub has its own token, and reaches each instance with that instance's token, which never comes to the
page. Each request is one fixed request to that instance's own route, with the same checks and record.

## MCP tools

The MCP server offers the agents' read tools, and the control tools that only trusted code calls.

| Tools | For |
| --- | --- |
| `get_system_capture`, `get_system_events`, `get_system_environment`, `get_system_reference_catalog`, `get_system_reference_asset`, `get_system_reference_baseline`, `get_system_behavior_guide` | Reading one capture (contract systems; the warehouse's are named `get_warehouse_*`) |
| `get_response_policy`, `get_investigation_findings`, `get_mission_dependencies`, `verify_system_state`, `analyze_mission_impact`, `simulate_response`, `get_audit_log` | The policy, the report, the mission and the comparison |
| `get_map_context`, `get_flow_graph`, `get_flow_item` | The Mapper agent's capture |
| `get_decision_precedents` | The past decisions closest to one comparison, from a view trusted code made for the Response agent |
| `get_technique` | One vetted ATT&CK technique and the D3FEND techniques that counter it, or one D3FEND technique (section T). Knowledge, never proof or authority |
| `request_operator_approval` | Records that a proposal awaits you; it never grants anything |
| `apply_control`, `rollback_action`, `restart_service` (contract systems); `block_network_flow`, `disable_account`, `isolate_endpoint`, `activate_backup_system`, `rollback_action`, `restart_service` (warehouse) | Controls. Each needs a grant that only the server holds; without it a call is denied |

Every read tool is bound to one capture, and answers `stale_evidence` once the system has moved on.

## Related docs

[Answering requests](../parts/answering-requests.md) · [Connectors](connectors.md) ·
[Threat model](threat-model.md)
