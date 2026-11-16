# MVP: live verification record

Plan task M6 ([CHECKLIST.md](../../CHECKLIST.md#m-mvp), decision D13). This page records the live
checks of 2026-11-16 with their real outcomes, including what went wrong. It holds identifiers
and outcomes only: no model text, traces, credentials, tokens, gateway address or personal paths.

## What ran

| Item | Value |
| --- | --- |
| Agent | Branch `mvp` at `c6ed8d0` (M5) for the matrix and the autonomy fallback. The restart check ran with the launcher fix that became `165714f` (see [Problems found](#problems-found)). The fresh clones were at `165714f` |
| Lab | `bounded-response-docker` branch `mvp` at `dcedd75`: contract 3.0.0, before its tag. The console ran on `LAB_CONSOLE_PORT=8768`, because another program holds 8767 on this laptop |
| Reference | `0.6.0-reviewed`; policy `POL-WH-RESPONSE`, pinned digest `20da1cdb0fc81b05133cd29df0351d9e4750a5af6d247cef363e59142e8dc88b` |
| Model | `gpt-6-luna` through the team's OpenAI-compatible gateway, for Monitor and Decision |
| Platform | Windows 11, Docker Desktop 29.7.2, Compose 5.3.1, Python 3.14.7 |
| Watch limits | `[watch] hourly_model_calls = 30` added to the private `integrations.toml` for these checks, then the file was restored byte for byte (same SHA-256 before and after) |

The checks drove the real dashboard, started with `tools/demo.py up`, against the running lab.
Attacks were started with the lab's own CLI (`demo.py attack …`), as an operator would. A driver
script, not committed, played the operator: it kept the dashboard polled, approved proposals,
undos and repairs through the same routes the console uses, and switched autonomy through
`POST /api/autonomy`. Each row started from a new lab run.

## The demo matrix, live

| Row | Trigger | Outcome | Authorization | Undo or repair | Model calls | Seconds |
| --- | --- | --- | --- | --- | --- | --- |
| MX-01 | Nothing for 40 s | No flag, no analysis | — | — | 0 | 40 |
| MX-02 | `exfil` | `restrict_network_flow`, verified | **Policy** (bounded autonomy) | `allow_network_flow` proposed after the quiet period, approved, restored | 2 | 63 |
| MX-03 | `burst` | `restrict_network_flow`, verified | **Policy** | Undo approved, restored | 2 | 67 |
| MX-02 off | `exfil`, autonomy switched off | `restrict_network_flow` proposed, approved, verified | Human | Undo approved, restored | 2 | 60 |
| MX-04 | `covered-burst` | `continue_monitoring` | — | — | 1 | 17 |
| MX-05 | `stager` | `block_one_destination` proposed, approved, verified | Human | `unblock_one_destination` approved, restored | 2 | 60 |
| MX-06 | `drop` | `disable_account` proposed, approved, verified | Human | `enable_account` approved, restored | 2 | 62 |
| MX-07 | `compromise` | `activate_backup` with `plan_next: isolate_workstation`, approved, verified; the watch's one more analysis (`plan_continued`) proposed `isolate_workstation`, approved, verified | Human, twice | `reconnect_workstation`, then `restore_primary`, each approved, restored | 5 | 184 |
| MX-08 | `tamper` | The outside block was flagged and analyzed; after the quiet period the agent proposed lifting it | — | `unblock_one_destination` (origin outside) approved, restored | 2 | 41 |
| MX-09 | Fault armed, then `exfil` | `restrict_network_flow` under policy; the fault took the order service down, so the Executor rolled back | **Policy** | `restart_order_service` proposed at once, approved, restored | 2 | 44 |

Every row matched the matrix. The autonomy ledger holds the three policy authorizations (MX-02,
MX-03, MX-09), each followed by its outcome: verified, verified, rolled back.

## Further live checks

- **A failed gate check falls back to approval.** Right after MX-09 the autonomy budget (three
  per 900 seconds) was spent. Another `exfil` came back as a `restrict_network_flow` proposal for
  approval, nothing executed, and the gate gave its reason: "the budget of 3 autonomous actions
  per 900 seconds is used up". 2 model calls; the check ran twice, 4 calls in all.
- **A restart re-analyzes nothing.** With that proposal waiting, the dashboard was stopped and
  started again while the lab kept its run (event 7 before and after). The hourly model ledger
  survived (24 calls before and after), no analysis started, and the log said
  "resumed lab run … after a restart, from event 7: what came before is not analyzed again". The
  waiting proposal didn't survive: proposals and grants live only in memory, by design.
- **Fresh clones of both `mvp` branches.** In a scratch settings folder: `tools/demo.py setup`
  created the virtual environment, installed the pins and copied both templates (56 s; the
  checker then failed only the key file and `lab_dir`, which a new user fills in). The fresh
  agent clone passed the offline suite (982 tests); the fresh lab clone passed `verify.py
  --in-process` (18 groups) and its root tests. `tools/demo.py up` built and started the lab from
  the fresh lab clone and the dashboard from the fresh agent clone in 14 s; the lab's `verify.py`
  in Docker passed all 18 groups; `status` and `down` worked.
- **Screenshots.** Headless Chrome rendered the dashboard after a `stager` attack (map, incident
  at Detected, the R1, R3 and R2 flags in the log) and the lab console (attacks, scenarios,
  traffic, fault, the business counters, the journal and the event feed). They aren't committed.

**Model budget.** 24 model calls in all: 20 for the matrix and 4 for the fallback check, within
decision D13's 60.

## Problems found

| # | Problem | Status |
| --- | --- | --- |
| 1 | Running `tools/demo.py up` a second time, to restart only the dashboard, rebuilt the lab and recreated its containers, which started a new lab run mid-demo. The first restart check was inconclusive because of it | Fixed in `165714f`: `up` leaves a running lab alone. The restart check was repeated and passed |
| 2 | The driver read the autonomy gate's answer from a wrong field, so its own log showed the authorization as unknown | A harness error, not the agent's: the autonomy ledger and the audit trail confirm the policy authorizations |
| 3 | Once an analysis has started, the map stops highlighting the incident's flagged path, though the incident stays at Detected | Open, cosmetic |
| 4 | A proposal waiting at a dashboard restart is gone after it, and the resumed watch doesn't analyze that activity again | By design (proposals and grants aren't stored); **Analyze now** starts a new analysis |

## Not verified

- macOS and Linux: the launcher and the README cover them, but every live check ran on Windows.
- `tools/demo.py up` opening the browser: the checks used `--no-browser`; the console link it
  would open was fetched and checked without being displayed.

## Releases

The lab's `mvp` pull request merges, `warehouse-v3.0.0` is tagged on its merge commit with a
Release, the agent's `SOURCE.json` files record the published tag, and then the agent's pull
request is ready for review. `v1.0.0` is tagged on the agent after that pull request merges.
