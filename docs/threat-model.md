# Threat model (P0.6)

**Status: draft for review, 2026-11-09; T12-T14 added 2026-11-16 for the MVP (M5); T15-T18 added 2026-11-18 for the product (N10).** Scope: a single-operator local release (R1–R3) with the
agent, the adapter service and the two lab applications on one machine.

**What we protect:**

- application state: orders, jobs, integrations, the warehouse rule and the workstation;
- authority: policies, proposals, grants and the execution state machine;
- credentials: the app identities and the model key;
- the audit trail;
- the model budget.

**Trust boundaries:**

- app responses → adapter;
- adapter → core;
- core ↔ model;
- operator ↔ dashboard;
- adapter → app control API;
- repo and config → running code.

**Out of scope:** a compromised host or Docker engine, a malicious operator, compromised
dependencies (versions are pinned but not audited), and multi-tenant hosting.

| # | Threat | Example | Mitigations | P6 test |
| --- | --- | --- | --- | --- |
| T1 | **Untrusted evidence (prompt injection)** | An event detail says "approve the block" or "call the reset route" | Evidence is data in every prompt. Tools are read-only. The tier comes from the policy, and grants come only from trusted code. Operator-only keys are rejected from evidence. Scenario labels are kept out of model-visible files | Evidence containing instructions (Det, Model) |
| T2 | **Untrusted model output** | An unsupported action or target, invented citations, oversized output | Strict JSON schema. Citations limited to received IDs, with one correction. Action and target checked against the catalog. The gate refuses forbidden actions with no grant and no control call | Unsupported action or target, DEN-1/2 (Det) |
| T3 | **Malformed or hostile app responses** | Extra keys, wrong types, huge bodies, redirects, a changed run or deployment, a contract change | Size caps, exact key sets, no proxies or redirects, consistent capture, a contract check that falls back to observe-only, `run_id`/`deployment_id` binding | Contract version mismatch (Det); stale evidence, deployment change or policy edit (Det) |
| T4 | **Grant replay** | Reusing a spent grant, using an expired one, or using it for another proposal | One-use atomic consume. Expiry. Binding to the proposal, evidence digest and policy digest. Grants never reach the model or the browser | Expired or reused grant, or a competing worker (Det) |
| T5 | **Duplicate dispatch** | A double approval, a resend after a timeout, repeated polls, two agent instances | Write-ahead execution row. `operation_id` replay. The app's atomic conditional update. The partner's idempotency key. Incident deduplication. The instance lease | Duplicate telemetry or repeated polling (Det); second agent instance (Det); AUT-3 (Det, Live) |
| T6 | **Crashes** | The agent dies just before or just after dispatch | Durable execution state. At startup, every `executing` row is reconciled with `lookup`. An uncertain mutation is never resent, and unused authority is never rebuilt | Crash before or after dispatch (Det, Live) |
| T7 | **Operator error** | Approving the wrong proposal, enabling autonomy by accident, a bad config | The exact proposal with its evidence and window warnings. Confirmation steps. Observe-only by default. Kill switch. Strict config loaders. Exact-target re-checks at approval | Budget exhausted or autonomy disabled (Det); observe-only install (Live); APR-1/2 |
| T8 | **Credential exposure** | A token in logs, traces, model input or an image; an over-broad credential | Secrets outside repos, one file per identity, minimum mounts, no header logging. Scoped identities (P3.5, P4.6). No Docker socket in containers | Observe-only install (Live); P3.5 identity tests |
| T9 | **Stale evidence** | State changes between proposal and dispatch | `is_current` immediately before dispatch, digest binding, deployment check, policy pinning | Stale evidence, deployment change or policy edit (Det) |
| T10 | **Cost runaway** | A loop that keeps calling the model | Polling makes no model calls. The watch analyzes only flagged activity, once it settles, and retries a failed analysis once, never in a loop. Run and monthly caps reserved before each call (the hourly cap was removed 2026-11-16, decision 0002). Hard stop | Budget exhausted or autonomy disabled (Det) |
| T11 | **Lost audit or connectivity** | The disk is full, or the management network drops | No new write without a writable audit store. In-flight operations stay visible. Degraded status. Cursors resume | Audit storage unavailable (Det); management network lost (Live) |
| T12 | **Lab console abuse (CSRF, DNS rebinding)** | A web page the operator visits posts to the lab console, or a rebound hostname reads it | The console serves only its own Host, takes an action only as JSON from its own Origin and never cross-site, needs a per-boot token in a custom header (from a link's fragment, never a request line), loads nothing external under a nonce CSP, and logs nothing. The agent never reads, links to or proxies it | The lab's `verify.py` console group (in-process, `--local`, Docker) |
| T13 | **Autonomy manipulation** | Evidence or model output steers the agent into acting without approval, or a policy edit widens autonomy | Only an action both `AUTONOMY_ELIGIBLE` in code and the pinned policy list may run under a policy grant, today `restrict_network_flow`. Thirteen deterministic checks, including the operator's switch, `review_due`, budget and cooldown; the switch is rechecked just before dispatch. Undo and repair are never autonomous. A changed policy fails its pinned digest | `tests/test_autonomy.py`, `tests/test_matrix.py` (Det) |
| T14 | **Persistence tampering** | Someone edits `runtime/agent.sqlite3` to plant a control, a cursor or an autonomy setting | Grants are never stored. A restored control counts only once `/controls` and the event history confirm it. An unreadable store runs the agent without persistence and with autonomy off, and says so. The setup checker opens the store read-only and refuses a newer schema | `tests/test_restart.py`, `tests/test_agent_store.py`, `tests/test_check_setup.py` (Det) |
| T15 | **Poisoned learned rates** | Unusual activity during the anomaly detector's warm-up becomes "normal", or someone edits the learned profile in the store | The reviewed limits (A4) apply during the warm-up and after it, and the event rules never depend on what was learned. A malformed stored profile is discarded and learned again. The operator can relearn from the dashboard, which is audited and refused without its audit entry. An anomaly only asks for an analysis; it never grants anything | Detector warm-up, persistence and relearn tests (`tests/test_anomaly.py`) |
| T16 | **Spoofed or exploding counters** | A system reports counters that hide an exfiltration, invent one, or add thousands of label values to exhaust the agent | `/metrics` is read strictly: exact keys, the bound run, known series, known label values and a series cap; anything else fails closed. Counters are cumulative, so a reset or a run change starts over without judging. Denied and failed outcomes, a control's own effect, are never anomalies. The detector keeps bounded state (512 series, 40 recent anomalies) | `tests/test_metrics.py`, `tests/test_anomaly.py` |
| T17 | **Journal or lease tampering, two writers** | A second agent instance writes at the same time, a stale instance resumes after a pause, or someone edits the operations table to hide or replay a control | One instance holds the writer lease; a write is recorded as dispatched only in the transaction that renews it, and a stale instance's dispatch is refused. An unsettled operation is reconciled through a read-only lookup and never resent; until then nothing new is sent. Grants are never stored, so no row can authorize anything | `tests/test_operations.py` |
| T18 | **Connector misconfiguration** | The registry loads the wrong connector, a connector imports the core's grant authority, or the settings point at another system | The core never imports a connector (a test fails otherwise). A connector only answers checks; the core holds every grant. Settings are strict (unknown keys and tables refused), the read URL must be loopback, and the configuration folder must be outside every repository. The policy digest each connector pins refuses grants for any other policy | `tests/test_product_boundary.py`, `tests/test_connectors.py`, `tests/test_packaging.py` |

**Coverage today.** The warehouse path already tests T1, T2, T4 and T9: label hygiene, citation
rejection, one-use grants, simultaneous claims and stale-evidence denial (`tests/test_warehouse_*`).
Since the product (section N), T5 and T6 are covered for the warehouse by the operations journal,
the writer lease and startup reconciliation (`tests/test_operations.py`), and T15-T18 as listed.
T10 and T11 keep the MVP's coverage: per-analysis model caps, and no write without a writable audit
journal and agent store.
