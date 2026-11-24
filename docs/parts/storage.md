# Storage

Each instance keeps its state in its own runtime folder: a SQLite store and two journals. A restart
continues where it stopped. Grants are never stored.

> **In the example.** After the rate limit, the store holds the incident, the operation, the request and the
> learned rates. Stop the instance and start it again: it goes on from the same event and analyzes nothing
> twice.

```mermaid
flowchart LR
    I["Instance"] --> DB[("agent.sqlite3")]
    I --> J1["reports.jsonl"]
    I --> J2["audit.jsonl"]
    R["Reviewed data:<br/>manifest, reference, map"] --> I
    L["Locks: lock.json"] --> I
    M["Memory only: grants"] -.-> I
```

## What it does

- It remembers what must survive a restart, and nothing that gives authority.
- It lets one instance write for one system.
- It keeps reviewed data apart from what the program writes.

## How it works, step by step

1. **Open.** The store is SQLite, with migrations. A runtime folder belongs to one connector and one system;
   another one refuses to start on it. A store newer than the build is refused.
2. **Write.** Incidents, the cursor, the ledgers and the operations are written as they happen. A control is
   recorded before it is sent.
3. **Recover.** At start, unsettled operations are reconciled ([execution](execution.md#after-a-crash)), the
   cursor continues, and its verified controls count again only once the system confirms them.
4. **Fail safe.** If the store can't be opened or written, the instance runs without persistence, says so,
   and sends nothing.

## What it reads and what it produces

| File | What is in it |
| --- | --- |
| `agent.sqlite3` | The mode and settings, the watch's cursor, what was offered for undo, verified controls, model and automatic-action ledgers, incidents and timelines, learned counter rates, the operations journal, the writer lease, flow graphs, action requests, and what is carried over from earlier in the run (answered units, approved changes and counts) |
| `reports.jsonl` | Accepted Investigation reports, one a line |
| `audit.jsonl` | Proposals, approvals, authorizations, execution steps, mode and watch switches, dismissals, revocations, reconciliations |
| `agent.json`, `agent.token`, `agent.log` | The instance's process, its local API token (removed at stop), and its output |

| Reviewed data | Where |
| --- | --- |
| Shipped manifests, references, maps | `manifests/<system>/`, pinned in `manifests/lock.json` |
| The warehouse reference and policy | `reference/warehouse_reference.json`, its policy digest pinned in `integrations/warehouse/grant.py` |
| An attached system's | `~/.bounded-response-conf/systems/<system>/`, pinned in `~/.bounded-response-conf/lock.json` |

## Settings and limits

| What | Limit |
| --- | --- |
| Incidents kept | 200, each with 200 timeline entries |
| Settled operations; action requests | 500; 500 |
| Model ledger; automatic-action ledger | 2 days; 7 days |
| Flow graphs | The newest 4 runs |
| A JSON value | 256 KiB |
| Folders | `BRA_RUNTIME_DIR`, `BRA_RUNTIME_ROOT`, `BRA_CONFIG_DIR` ([settings](../reference/settings.md)) |

## One writer

- **The writer lease** (30 seconds, renewed while the instance runs) is named for the system. Another
  instance on the same store observes only.
- **The system lock** keeps a second instance for the same system on this computer out, whatever its runtime
  folder. The operating system releases it if the process ends.

## What it never does

- It never stores a grant, a secret, a raw model trace or a scenario label.
- It never commits: `runtime/` is ignored by Git, and an attached system's folder is outside every
  repository.

## Where to see it

- The System tab: the store's state, the writer lease and the operations.
- `bounded-agent check <system>` opens the store read-only.

## Code and tests

| Part | Code |
| --- | --- |
| The store | `product/agent_store.py` |
| Operations, lease, lock | `product/operations.py` |
| Journals | `product/runtime_store.py` |
| Folders | `product/paths.py` |
| The reviewed reference | `product/reference_store.py` |
| Manifests and locks | `integrations/contract/manifest.py`, `local_lock.py` |
| Tests | `tests/core/test_agent_store.py`, `test_storage.py`, `test_operations.py` |

## Related docs

[Execution](execution.md) · [Modes and safety](modes-and-safety.md) ·
[Settings](../reference/settings.md)
