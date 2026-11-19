# v2: live verification record

Plan task N11 ([CHECKLIST.md](../../CHECKLIST.md#n-product), decisions D14–D17). This page records
the live checks of 2026-11-18 with their real outcomes, including what went wrong. It holds
identifiers and outcomes only: no model text, traces, credentials, tokens, gateway address or
personal paths.

## What ran

| Item | Value |
| --- | --- |
| Agent | Branch `product` at `f06f58b` (N10), with the two fixes these checks led to (see [Problems found](#problems-found)), committed as N11 |
| Lab | `bounded-response-docker` `main` at `a3ec880`, tag `warehouse-v3.1.0` (contract 3.1.0). The console ran on `LAB_CONSOLE_PORT=8768`, because another program holds 8767 on this laptop |
| Reference | `0.7.0-reviewed`; policy `POL-WH-RESPONSE`, pinned digest `9578e52a7023f6cfe381c11f1232b0a0786e1093d699fca6f20ad8682ad7487a` |
| Model | `gpt-6-luna` through the team's OpenAI-compatible gateway, for Monitor and Decision |
| Platform | Windows 11, Docker Desktop (Linux containers), Compose 5.3.1, Python 3.14.7 |
| Settings | The defaults. For the headless check only, `analyze_headless = true` was added under `[watch]` in the private `integrations.toml`, then the file was restored byte for byte (the same SHA-256 before and after) |

The setup checker passed every check first. The agent ran as `python server.py --port 8000`
against the running lab. Attacks were started with the lab's own CLI (`demo.py attack …`), as an
operator would. A driver script, not committed, played the operator: it kept a dashboard polled
(except where a check needed none), approved proposals, undos and repairs through the same routes
the dashboard uses, and switched modes through `POST /api/autonomy`. Each row started from a new
lab run (`demo.py reset`).

**Warm-up.** With the dashboard polled and only ordinary traffic, the anomaly detector learned 6
series over 24 scans in 120 seconds. Nothing was flagged during the warm-up or in the 40 seconds
after it.

## The demo matrix, live

| Row | Trigger | What the watch flagged | Outcome | Authorization | Undo or repair | Model calls |
| --- | --- | --- | --- | --- | --- | --- |
| MX-01 | Nothing for 40 s, after the warm-up | Nothing | No analysis, no incident | — | — | 0 |
| MX-02 | `exfil` | R1, R2; A1: the helper's archive flow, first seen, 3.0 MiB a minute | `restrict_network_flow`, verified | **Policy** | `allow_network_flow` approved, restored | 2 |
| MX-03 | `burst` | R1, R2 ×3; A1, 8.9 MiB a minute | `restrict_network_flow`, verified | **Policy** | Undo approved, restored | 2 |
| MX-04 | `covered-burst` | R1, R2 ×3; A1 | `continue_monitoring` | — | — | 2 |
| MX-05 | `stager` | R1, R3, R2 ×2; A1 ×2: archive-sync's uploads and its bulk export | `block_one_destination` proposed, approved, verified | Human | `unblock_one_destination` approved, restored | 2 |
| MX-06 | `drop` | R1, R2; A1: the drop site | `disable_account` proposed, approved, verified | Human | `enable_account` approved, restored | 2 |
| MX-07 | `compromise` | R1 ×3, R2 ×3, R3; A1 ×4 | `activate_backup` with `plan_next: isolate_workstation`, approved, verified; the plan's one more analysis proposed `isolate_workstation`, approved, verified. When lane A's orders moved off workstation-07, the detector noted it (A3, never analyzed) | Human, twice | `reconnect_workstation`, then `restore_primary`, each approved, restored | 4 |
| MX-08 | `tamper` | R5 | `continue_monitoring` | — | `unblock_one_destination` (origin outside) approved, restored | 2 |
| MX-09 | Fault armed, then `exfil` | R1, R2; A1 | `restrict_network_flow` under policy; the fault took the order service down, so the Executor rolled back | **Policy** | `restart_order_service` proposed at once, approved, restored | 2 |
| MX-10 | `siphon` | No rule; A4: `inventory-reconciler`'s archive uploads at 6.0 MiB a minute, over the reviewed limit L1 of 1.0 MiB | `block_one_destination` proposed, approved, verified; Monitor's report and Decision's proposal both cited the anomaly | Human | `unblock_one_destination` approved, restored | 2 |

Every row's action and tier matched the answer key. In every analysis after an attack, Monitor's
report and Decision's proposal cited the run's alert anomalies by their `ANOM-` IDs, which the
server checked against the capture. The autonomy ledger holds the three policy authorizations
(MX-02, MX-03, MX-09), each followed by its outcome: verified, verified, rolled back.

## The product's checks, live

| Check | What was done | Outcome | Model calls |
| --- | --- | --- | --- |
| Observe-only | Mode switched to `observe_only`, then `exfil` | Analyzed and proposed (`restrict_network_flow`); autonomy declined ("the agent observes only"); no approval requested; an approval attempt got 409 with the reason; nothing was sent. Switched back to bounded autonomy, which was recorded first | 2 |
| Restart in the middle of an execution | Approval-only, `exfil`, the restriction approved; the server was killed as soon as the journal showed the write dispatched, then started again | The new server found the writer lease held by the stopped one and observed only until it lapsed (about 17 seconds later); then it reconciled `OP-5AC0D4675B8A` through the read-only lookup: **applied** (the lab's control event `evt-000008`), never verified. The run held exactly one control event for it: **nothing was resent**. The restriction then counted as a control outside the agent, and its undo (origin outside) was approved and restored | 2 |
| A second instance | A second server on port 8001 over the same store | Port 8001: writes refused, "Another agent instance holds the writer lease"; port 8000: writes allowed. The second server was stopped | 0 |
| Headless, off (the default) | No dashboard polled for 20 seconds, then `exfil`, watched for 45 seconds without a poll | Flagged (an incident at Detected); no analysis started | 0 |
| Headless, on | `analyze_headless = true`, the server restarted, still no dashboard | The waiting flags were analyzed: Monitor, then Decision, which proposed `restrict_network_flow` (approval-only, so it waited) | 2 |
| Observe-only wording, after its fix | As the observe-only check | The log said "kept for the record, since the agent observes only", and the status "Observing only: … nothing runs" | 2 |

**Model calls: 28 of the 40 authorized** (the agent's own ledger for the hour).

## Problems found

1. **A new run's first scan wasn't judged.** The detector took the first scan of a new run as its
   starting point, so activity that starts a run (the lab's CLI resets a run without room before an
   attack) would have been invisible to it. Found while preparing these checks and fixed before the
   matrix ran: a new run's counters start from zero after the old run's last scan, so its first
   scan is judged over that interval; after a restart, with no earlier scan, the first scan is still
   only a starting point. A test covers both.
2. **Observe-only said "awaiting your approval".** The log line and the status line read as if the
   operator could approve, though every approval is refused in observe-only. Fixed (the wording in
   the last check above) and rechecked live, which cost 2 calls.
3. **MX-04 cost 2 calls, not 1.** Monitor rated the covered burst `needs_review` this time: its
   evidence now includes an A1 anomaly for the helper's first-seen flow. The application's checks
   skip Decision's model only when Monitor says routine, so the model ran, and it proposed
   `continue_monitoring`, the expected answer. Not a defect; noted because the MVP record shows 1.
4. **The real agent store was migrated before these checks.** A one-off import check during N7
   opened `runtime/agent.sqlite3`, migrating it to schema 3 and leaving a lapsed lease row; the live
   server would have migrated it at its first start anyway. The tests can't open it.

## Not checked live

- The dashboard's look: no browser ran in these checks. The page loaded, and its modules parse and
  pass their Node tests offline.
- The detector's relearn route and the `bra` command (not installed with `pip install -e .`); both
  are covered by offline tests.
