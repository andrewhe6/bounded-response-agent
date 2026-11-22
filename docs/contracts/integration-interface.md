# Generic integration interface (P0.4)

**Status: implemented, 2026-11-18 (plan task N2, decision D15).** The interface as built is the
`Connector` protocol in `product/integration.py`, described in [../connectors.md](../connectors.md);
where this draft and the code differ, the code and that page win. The draft's eight methods map onto
the protocol as its docstring says: `describe` stays; `capture` and `is_current` belong to the
capture (`Evidence`); `preconditions` run inside the grant checks and the executor; `execute`,
`verify` and `reversal` are the executor's; and `lookup` reconciles an operation a stopped server
left unsettled, read-only (N7). The rest of this page is the original draft, kept for the orders
platform's later implementation. Draft text: P4.1 implements this as Python protocols in
`product/integration.py`. With it, the core (Investigation, Response, the policy gate, the execution
coordinator and verification bookkeeping) never branches on which application it is looking at.
Each integration implements it in-process during development, or behind the adapter service in
deployment (P4.5). The warehouse lab is the first implementation and the orders platform the second.

## Rules every implementation follows

- **No authority.** No method issues, reads or holds grants, and none sees the model. The core
  calls `execute` only after the policy gate has issued and consumed a grant.
- **No secrets cross the interface.** Credentials stay inside the implementation, which in deployment
  is the adapter service. Results carry validated fields and bounded identifiers only, never raw
  response bodies, exception text or headers.
- **Expected conditions are results, not exceptions.** Rejections, timeouts and stale evidence come
  back as typed values. Exceptions are reserved for the error classes below.
- **One attempt.** `execute` sends at most one request and never retries. After a timeout, the core
  calls `lookup` and never `execute` again for the same operation.
- **Fail closed.** If an implementation can't establish a fact (an unreadable route, a mismatched
  shape, a changed deployment), it reports that the fact isn't established. It never substitutes a
  default.

## Types

```python
Tier = Literal["observe", "autonomous", "approval_required", "forbidden"]

@dataclass(frozen=True)
class Description:
    integration_id: str            # "warehouse" | "orders"
    deployment_id: str | None      # warehouse run_id, orders deployment_id; None if not ready
    contract_version: str          # "1" (warehouse, by shape) | "1.0.0" (orders)
    compatible: bool               # False -> observe-only, with `status` shown on the dashboard
    capabilities: tuple[str, ...]  # actions the app supports; information only, never a tier
    status: str                    # short operator-facing reason, no secrets

@dataclass(frozen=True)
class Window:
    minutes: int                   # 1-60 review window
    end: datetime | None = None    # fixed window end; None means "now" at capture

@dataclass(frozen=True)
class Completeness:
    complete: bool                 # every flag below clean and every read succeeded
    truncated: bool
    dropped: int
    gap: bool

@dataclass(frozen=True)
class Snapshot:
    integration_id: str
    deployment_id: str
    contract_version: str
    captured_at: datetime
    window: Window
    cursor_start: int              # first sequence included (1 for a full warehouse read)
    cursor_end: int                # sequence the capture is consistent at
    events: tuple[Mapping, ...]    # validated events
    state: Mapping[str, Mapping]   # validated state reads, e.g. {"health": ..., "rules": ...}
    completeness: Completeness
    digest: str                    # SHA-256, see "Digest"

@dataclass(frozen=True)
class CheckResult:
    check_id: str                  # registered precondition ID, e.g. "PRE-ORD-EPISODE-UNRETRIED"
    passed: bool
    detail: str                    # bounded, no secrets

@dataclass(frozen=True)
class Operation:
    operation_id: str              # "op-" + 32 hex, written to the execution row before dispatch
    integration_id: str
    deployment_id: str
    action: str
    target: str
    parameters: Mapping[str, Any]  # integration-specific, e.g. failure_episode, expected_state
    authorization_source: Literal["human", "policy"]
    snapshot_digest: str

@dataclass(frozen=True)
class Dispatch:
    outcome: Literal["accepted", "rejected", "no_response"]
    http_status: int | None
    code: str | None               # classified rejection, e.g. "state_conflict", "stale_run"

@dataclass(frozen=True)
class Lookup:
    outcome: Literal["applied", "rejected", "not_found", "unknown"]
    evidence: tuple[str, ...]      # event IDs or the operation record ID used to decide

@dataclass(frozen=True)
class Verification:
    control_effect: Literal["took_effect", "not_in_effect", "unknown"]
    business_effect: Literal["met", "not_met", "unknown", "not_applicable"]
    verdict: str                   # from the integration's verdict list
    evidence: tuple[str, ...]
```

## Methods

```python
class Integration(Protocol):
    async def describe(self) -> Description: ...
    async def capture(self, window: Window) -> Snapshot: ...
    async def is_current(self, snapshot: Snapshot) -> bool: ...
    async def preconditions(self, action: str, target: str,
                            snapshot: Snapshot) -> tuple[CheckResult, ...]: ...
    async def execute(self, operation: Operation) -> Dispatch: ...
    async def lookup(self, operation: Operation, before: Snapshot) -> Lookup: ...
    async def verify(self, operation: Operation, before: Snapshot) -> Verification: ...
    def reversal(self, operation: Operation) -> Operation | None: ...
```

| Method | Contract |
| --- | --- |
| `describe` | Read readiness and the contract version (or envelope shape). Never raises for an incompatible app: it returns `compatible=False` with a status. |
| `capture` | A consistent, bound snapshot (algorithm below). A read failure raises `IntegrationUnavailable`. Incomplete history produces a snapshot with `complete=False`, which can inform a report but can never authorize a write. |
| `is_current` | Re-read the cursor and state. `True` only if the deployment, `cursor_end` and every state read equal the snapshot's. Any read failure returns `False`. |
| `preconditions` | The integration's deterministic checks for one action and target, each with a registered ID the policy names ([0002](../decisions/0002-autonomy-policy.md)). Unregistered actions return one failing check. The gate requires every check the policy lists to pass. |
| `execute` | Send the one exact capability for `operation`, with its `operation_id` wherever the app supports one. Returns `accepted`, `rejected` with a classified code, or `no_response`. |
| `lookup` | Decide whether `operation` was applied, from the app's record or from events after `before.cursor_end` plus a read-back. `unknown` means the lookup itself couldn't decide, and the core keeps the execution in `outcome_unknown`. The plan sketched `lookup(operation_id)`; it takes the operation and its pre-dispatch snapshot because the warehouse keeps no operation records. |
| `verify` | Fresh evidence after `before.cursor_end`, judged on two separate questions: did the control take effect, and was the business requirement met. Never inferred from a `200`. |
| `reversal` | The reviewed reversal operation for `operation`, or `None` (retry, monitoring). A reversal is a new operation with its own authorization and verification. |

Errors are `IntegrationUnavailable`, `InconsistentCapture` (code `inconsistent_capture`),
`ContractMismatch` and `DeploymentChanged`. The core treats all four as no authority: it shows a status
and makes no write.

## Consistent capture

This generalizes today's `WarehouseEvidence.capture` and `is_current`:

1. Read the cursor: the event stream up to its newest sequence.
2. Read every state route.
3. Re-read the cursor.
4. If the cursor or the deployment changed between steps 1 and 3, start again. After three failed
   attempts, raise `InconsistentCapture`.
5. Validate every response against the vendored contract. A shape mismatch raises
   `ContractMismatch`; a failed read raises `IntegrationUnavailable`.
6. Set the completeness flags. A gap, truncation or dropped events make the snapshot incomplete.

**Digest.** SHA-256 over canonical JSON (`sort_keys=True`, `separators=(",", ":")`,
`ensure_ascii=False`) of the integration ID, deployment, contract version, window, cursor range,
events, state reads, and the digest of the reference data in use. Proposals, grants and execution
rows bind this digest. `is_current` immediately before dispatch closes the gap between proposal and
write.

## Warehouse v1 mapping

| Method | Warehouse lab v1 ([contract](warehouse-v1/README.md)) |
| --- | --- |
| `describe` | `GET /ready`; v1 has no version field, so the adapter checks the exact key sets of `/health`, `/rules` and `/events`. `deployment_id` is the `run_id`. |
| `capture` | Cursor read: `GET /events?limit=100&after=0` (plus `&run_id=` once bound). State reads: `/health`, `/rules`. Complete only when not truncated, nothing dropped, and events gapless from `evt-000001` to `latest_sequence` (rule C3). Because `/events` is a tail, a run with more than 100 events can never be complete. |
| `is_current` | Today's `WarehouseEvidence.is_current`: events, health and rules unchanged, and the reference catalog digest unchanged |
| `preconditions` | `PRE-WH-RUN-BOUND` (C1), `PRE-WH-READY` (C2), `PRE-WH-COMPLETE-HISTORY` (C3), `PRE-WH-PROBE-BUDGET` (C8), `PRE-WH-MISSION-HEALTHY` (C9), `PRE-WH-COMPLETED-REQUEST`, `PRE-WH-NO-COVERING-CHANGE`, `PRE-WH-NOT-ALREADY-IN-STATE`, `PRE-WH-MISSION-DEPENDENCY` (C12), and for undo `PRE-REVERSES-OWN-VERIFIED` |
| `execute` | `POST /control` with the run-bound body. R1 transport: the fixed `docker compose exec` program; from `warehouse-v1.1.0`, HTTP with the adapter identity (P4.6). The lab has no operation ID: `operation_id` lives only in the agent's execution row. |
| `lookup` | Rule C11: exactly one matching `control_changed` after the cursor plus a matching `/rules` read-back means `applied`. No event and unchanged state means `not_found`. A foreign control, a changed run or an incomplete read means `unknown`. |
| `verify` | Response verification contract §2. One probe step (`helper`) through the scoped probe capability, then the control check (denied request, no receipt) and the mission check (2 accepted orders, `processed_orders` +2, healthy) separately. Verdicts are those in contract §3. |
| `reversal` | `block_one_destination` → `unblock_one_destination` (approval required). `continue_monitoring` has none. |

## Orders v1 mapping

| Method | Orders management API v1 ([draft](orders-v1/README.md)) |
| --- | --- |
| `describe` | `GET /v1/ready` and `/v1/capabilities`; compatible when the major `contract_version` matches the vendored contract |
| `capture` | Cursor: page `GET /v1/events` from the stored cursor until `has_more` is `false`. State reads: `/v1/health`, `/v1/integrations`, `/v1/jobs?state=failed`. Complete only when `gap` is `false` throughout. |
| `is_current` | Same deployment, same `latest_seq`, and equal state reads |
| `preconditions` | `PRE-ORD-JOB-FAILED`, `PRE-ORD-RETRYABLE-CATEGORY`, `PRE-ORD-DEPENDENCY-RECOVERED`, `PRE-ORD-EPISODE-UNRETRIED`, `PRE-ORD-NOT-CLAIMED`, `PRE-ORD-INTEGRATION-STATE`, and for resume `PRE-REVERSES-OWN-VERIFIED` |
| `execute` | The matching `POST /v1/controls/*`, carrying `operation_id` and `deployment_id` |
| `lookup` | `GET /v1/operations/{operation_id}`, called only after the client timeout. `200` gives `applied` or `rejected`; `404` gives `not_found`; anything else gives `unknown`. |
| `verify` | Retry: the job is `completed` with exactly one receipt for its key, within 60 s. Pause: `sends_total` flat for 30 s, API ready, jobs queued. Resume: `active` and sends rising when there is a backlog. |
| `reversal` | Pause → resume (approval required). Retry has none. |

Common checks that every write needs, such as a current snapshot, autonomy settings and budgets, are
the core's, not the integration's; [0002](../decisions/0002-autonomy-policy.md) lists them. P6.1
tests the core against fakes of this interface.
