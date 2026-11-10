# Threat model (P0.6)

**Status: draft for review, 2026-11-09.** Scope: a single-operator local release (R1–R3) with the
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
| T10 | **Cost runaway** | A loop that keeps calling the model | Polling makes no model calls. Run, hourly and monthly caps reserved before each call. Hard stop | Budget exhausted or autonomy disabled (Det) |
| T11 | **Lost audit or connectivity** | The disk is full, or the management network drops | No new write without a writable audit store. In-flight operations stay visible. Degraded status. Cursors resume | Audit storage unavailable (Det); management network lost (Live) |

**Coverage today.** The warehouse path already tests T1, T2, T4 and T9: label hygiene, citation
rejection, one-use grants, simultaneous claims and stale-evidence denial (`tests/test_warehouse_*`).
T5, T6, T10 and T11 have no coverage until P5 and P6 build the durable store, coordinator and
budgets.
