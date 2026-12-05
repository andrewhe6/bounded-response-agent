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
   another one refuses to start on it. Before a migration the store is copied beside itself
   (`agent.sqlite3.schema-<n>.bak`, the newest three kept), and a copy that fails leaves it as it was (RUN-2). The
   store records which version last wrote it: a store from a newer version is refused calmly, naming that version,
   and left as it is.
2. **Write.** Incidents, the cursor, the ledgers and the operations are written as they happen. A control is
   recorded before it is sent.
3. **Recover.** At start, unsettled operations are reconciled ([execution](execution.md#after-a-crash)), the
   cursor continues, and its verified controls count again only once the system confirms them.
4. **Fail safe.** If the store can't be opened or written (a full disk, a read-only runtime folder), the instance
   runs without persistence, says so, and sends nothing. A store another program holds (a database browser, a
   backup or sync tool) refuses only the call that met it, past a five-second wait: what it was writing isn't
   kept, nothing that needed it is sent, the instance says so, and the next write tries again (RUN-5). A journal
   that can't be written stops the analysis or the control that needed it, before anything is offered or sent.

## What it reads and what it produces

| File | What is in it |
| --- | --- |
| `agent.sqlite3` | The mode and settings, the watch's cursor, what was offered for undo, verified controls, model and automatic-action ledgers, incidents, their timelines and their stage times (SPEED-1: each stage's span, bounded, and in each decision's record), learned counter rates, the operations journal, the writer lease, flow graphs, action requests, the [decision history](#the-decision-history) with the newest captures, and what is carried over from earlier in the run (answered units, approved changes and counts) |
| `reports.jsonl` | Accepted Investigation reports, one a line |
| `audit.jsonl` | Proposals, approvals, authorizations, execution steps, mode and watch switches, dismissals, revocations, reconciliations |
| `agent.json`, `agent.token`, `agent.log` | The instance's process, its local API token (removed at stop), and its output |

| Reviewed data | Where |
| --- | --- |
| Shipped manifests, references, maps | `manifests/<system>/`, pinned in `manifests/lock.json` |
| The warehouse reference and policy | `reference/warehouse_reference.json`, its policy digest pinned in `integrations/warehouse/grant.py` |
| An attached system's | `~/.bounded-response-conf/systems/<system>/`, pinned in `~/.bounded-response-conf/lock.json` |

## Settings and limits

Each limit RUN-1 made a setting is in `[storage]` ([settings](../reference/settings.md#storage)); `bounded-agent
status` and the dashboard's Connection view show each part's size.

| What | Limit |
| --- | --- |
| Incidents kept | 200 and 90 days once closed (`[storage]`), each with 200 timeline entries and 160 steps; an open one is never pruned |
| Action requests | 500 and 90 days once settled (`[storage]`); one that still waits is never pruned |
| Settled operations | 500 |
| Of one run: Bounded Response's own events, the undos it offered | The newest 5,000 (`[storage]`) |
| `reports.jsonl`, `audit.jsonl` | Rotated at 10 MB, the newest 5 rotated files kept (`[storage]`): see [below](#records-that-show-an-edit) |
| `agent.log` | Rotated at 5 MB, while the instance runs and at its start; `agent.1.log` to `agent.3.log` kept (`[storage]`) |
| Model ledger; automatic-action ledger | 2 days; 7 days |
| Flow graphs | The newest 4 runs |
| Decisions | 1,000 (200 of continued monitoring), at most 180 days; never one that still counts against its option |
| Kept captures | The newest 50 decisions', each 256 KiB compressed |
| Flags marked expected; each day's counts | The newest 500, on the decision history's chain (USE-5); 400 days, never pruned with the records they count (USE-6) |
| A JSON value | 256 KiB |
| Folders | `BRA_RUNTIME_DIR`, `BRA_RUNTIME_ROOT`, `BRA_CONFIG_DIR` ([settings](../reference/settings.md)) |

## The decision history

Each decision has one record, written by trusted code before the Policy Gate judges it: what the evidence held
(units, flags and anomalies), every option with its checked fields, the proposal and who chose it. Each later
step settles the record: the gate's and the automatic checks' answer, yours with its reason, the outcome, the
follow-up's finding, an undo, and whether the same activity came back within an hour. Records outlive a run and
a restart. A value that looks like a secret is never kept.

`bounded-agent history <system>` lists them, and `--export FILE` writes them as JSONL. `detach` offers a copy
before it removes the runtime folder. [Decision history](decision-history.md) says what they are used for.

## Records that show an edit

Each line of `audit.jsonl` and `reports.jsonl` carries the digest of the line before it, and each journal's head
(`audit.head`, `reports.head`: how many lines are chained, and the last one's digest) is sealed with a key in the
private folder (`records.key`, made once, for you alone). The decision history keeps a chain in the store too: every
record saved, every later step and every record pruned adds an entry with the digest of the record as it then is.
So a line or a record that is edited, added or removed shows, and where:

- `bounded-agent check <system>` checks both and says where a chain breaks; `status` and the dashboard's header
  say so too, and `history --export` says whether the history's chain holds.
- **A break in the decision history counts as an unreadable history** (D49): nothing runs automatically until a
  person looks. Once you have, `bounded-agent history <system> --reseal` begins a new chain with the records as
  they are, and the audit records it.
- Lines written before the chain began are counted, never a break. Without the private folder (a test), the chain
  is kept and said to be unsigned.
- **A journal rotates by size** (RUN-1): `audit.jsonl` moves aside as `audit.000001.jsonl` with its head, and the
  new file's chain begins with the last digest of the one before. Only the newest rotated files stay; the sealed
  head says which file it is and the oldest one kept, so the check reads every kept file, finds one removed or
  replaced by hand, and says how many older ones rotation removed.

The limit, said plainly: someone who can write both the runtime folder and the private folder can rewrite a chain
and seal it again.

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

- The dashboard's Connection view: the store's state, the writer lease and the operations.
- `bounded-agent check <system>` opens the store read-only, and so does `bounded-agent history <system>`.

## Code and tests

| Part | Code |
| --- | --- |
| The store | `product/agent_store.py` |
| Operations, lease, lock | `product/operations.py` |
| Journals | `product/runtime_store.py` |
| Sizes, the log's rotation | `product/storage.py` |
| Chains and seals | `product/chain.py` |
| Folders | `product/paths.py` |
| The reviewed reference | `product/reference_store.py` |
| Manifests and locks | `integrations/contract/manifest.py`, `local_lock.py` |
| Tests | `tests/core/test_agent_store.py`, `test_storage.py`, `test_operations.py`, `test_records_chain.py` |

## Related docs

[Execution](execution.md) · [Modes and safety](modes-and-safety.md) ·
[Settings](../reference/settings.md)
