# CODE: checks that find mistakes first, record

The CODE area of [the checklist](https://github.com/andrewhe6/bounded-response-agent/blob/b74ae3de4034555f140cf1765f1b2cd47aa19d94/CHECKLIST.md#code-checks-that-find-mistakes-first), built on the `code`
branch from `main` at `ff1bacd` on 2026-12-01 and 2026-12-02: one commit per task, and one per module CODE-4 split.
Nothing behaves differently, but for the one fault the suite on Linux found (below): every test passes unchanged, or
changes with the reason in its commit. Each check is a development tool, pinned in `requirements.txt` and the `test`
extra and never in the wheel, and none is a workflow (D12): the release gate (`dev/release_check.py`, D62) runs them.
No model was called.

## Each check, before and after

| Check | Before, on `ff1bacd` | After |
| --- | --- | --- |
| The offline suite, Windows | 2585 passed | 2655 passed, under coverage.py too |
| Ruff | Passed | Passed |
| The type checker, `python -m mypy` (CODE-1) | None; with its configuration, 1382 errors in 66 of 130 files | No error in 150 files |
| Branch coverage, `python dev/branch_coverage.py` (CODE-2) | None; measured at CODE-1, the deciding code ran 178 of its 200 branches | Every deciding line and branch runs or carries its reason (196 of 196 branches); in all, 90% of lines and 84% of branches |
| The suite on Linux, `python dev/linux_suite.py` (CODE-3) | Never run; a trial as root found 7 failures and 2 files not collected | 2614 passed, 21 skipped (Windows PowerShell's one, Node's twenty) |
| The largest modules (CODE-4) | Six of 676 to 1079 lines | None over 524 lines; 20 new modules of 38 to 295 |
| `dev/lock.py --check` and the setup check's requirements | Passed | Passed, with mypy and coverage.py installed beside the lock |

Not run here: the whole release gate, whose audit and wheel install read the package index; and the labs, which this
area doesn't change. The lab apps that vendor the contract kit (the portal, the range, the sign-in app and the
warehouse's adapter) keep their copies until their next release, which takes the typed kit.

## Types (CODE-1)

`python -m mypy`, mypy 2.4.1, configured in `pyproject.toml`: basic for the code the wheel ships (`product`,
`webapp`, `bounded_agent`, `integrations`, `contract_kit`, `templates` and `server.py`), strict for the trusted code
that decides (`product/gate.py`, `grants.py`, `autonomy.py`, `operations.py` and `chain.py`). It leaves out only the
vendored copies whose bytes a `SOURCE.json` hashes (the demo's sign-in app and the warehouse's contract), `dev/`
and `tests/`. `tests/repository/test_types.py` keeps that configuration from being loosened, and the release gate
runs it after ruff.

| | Errors | Where |
| --- | --- | --- |
| Before, on `ff1bacd` with the configuration alone | 1382 in 66 of 130 files | About 1040 in the dashboard's twelve stages, which use what the others define; 37 in four of the five deciding modules under strict (the chains had none); 44 in the contract kit; the rest across the product, the connectors and the command |
| After | None: `Success: no issues found in 130 source files` | |

How they were answered:

- **The dashboard's stages** (`Analysis`, `Review`, `Inbox` and the rest) are each a class the dashboard composes
  with `State`. Each now names `Stage` as its base: `State` for the type checker and a plain class at run time, so
  nothing at run time changes. `State` declares what one stage reads of another, the attributes a stage sets when it
  starts and the methods another stage or the dashboard defines, for the type checker only, which holds each to
  the same signature as its definition. The dashboard lists `State` last among its bases; no name is defined twice,
  so every lookup finds what it found before.
- **The deciding modules** take typed locals where a value's type was checked on a second read
  (`policy.get("limits")`), the store's own type in the operations journal, and `sys.platform` for its file lock,
  so each platform's branch is checked.
- **The contract kit** is typed where it is written. The four lab apps that vendor it (the portal, the range, the
  sign-in app and the warehouse's adapter) keep the copies they have, which their `SOURCE.json` still matches; each
  takes the typed kit when it is next released.
- Elsewhere: typed locals and annotations, a `Location.compose_parts()` for what only a Compose location has, and
  `actions.registered()` for the warehouse's lookups by name.

What it found: no failure a test or a run could reach. The watch's two callbacks were annotated with the wrong
signatures (the undo proposal takes the control's key; the follow-up returns a line as well as a yes or no);
`IncidentLog.list` hid the built-in `list` in its own annotations; four variables were reused for values of another
type; and a few paths that can't happen (a temporary control without a state, a running instance without a dashboard
link) now say so instead of failing on `None`.

The offline suite: 2585 passed before, 2589 after (four new tests: the configuration's three and the gate's type
step). Ruff passed.

## Coverage (CODE-2)

`python dev/branch_coverage.py`, coverage.py 7.18.0 with branch coverage, configured in `pyproject.toml`: it runs
the offline suite under coverage.py and reports each area's lines and branches, then holds the trusted code that
decides to every line and branch run, or left out with `# pragma: no cover` and the reason beside it; it fails
otherwise, and on a pragma without a reason. `--report` reports the last run again; `--html` writes the pages. The
data and the reports stay in `build/coverage/`, which git ignores. It runs coverage.py as `python -m coverage`: in
`dev/`, the techniques' `dev/coverage.py` would stand in for the package. The release gate now runs the suite once,
under coverage.py, and then this report. Under Python 3.14 the suite takes about as long under coverage.py as
without it (178 seconds, against 167).

By area, no percentage to meet (lines, then branches):

| Area | Before (at CODE-1) | After |
| --- | --- | --- |
| `product` | 93% of 6479, 86% of 2410 | 94% of 6469, 87% of 2406 |
| `webapp` | 91% of 2743, 87% of 848 | the same |
| `bounded_agent` | 85% of 4497, 79% of 1436 | the same |
| `integrations/contract` | 86% of 2371, 75% of 790 | the same |
| `integrations/warehouse` | 94% of 2487, 88% of 796 | the same |
| `contract_kit` | 93% of 694, 87% of 274 | the same |
| `templates` (the adapter) | 80% of 261, 81% of 86 | the same |
| `server.py` | 68% of 62, 80% of 10 | the same |
| In all | 90% of 19594, 84% of 6650 | 90% of 19584, 84% of 6646 |

The trusted code that decides:

| Module | Before (at CODE-1): lines, branches | After |
| --- | --- | --- |
| `product/gate.py` | 138 of 150, 78 of 86 | every one |
| `product/grants.py` | 108 of 123, 16 of 18 | every one |
| `product/autonomy.py` | 105 of 108, 15 of 16 | every one |
| `product/operations.py` | 133 of 144, 26 of 30 | every one, and the system lock's two platform branches left out with their reason: a run measures one platform's (Windows here; the suite on Linux, CODE-3, runs the other) |
| `product/chain.py` | 132 of 149, 43 of 50 | every one |

What the suite hadn't run, now each in `tests/core/test_deciding_branches.py`, and none lets anything more run:
limits of another shape refused; a target or a range that isn't an address matching nothing; the gate denying
without the reviewed policy or its allowance, past the hard limit on a duration, and with parameters or a duration
for an action with an exact target; a history entry with an unreadable time not counted; each grant check that
fails issuing no grant, an expired proposal getting none, an unreadable grant never consumed, a held grant of
another kind never available, and a repair only under its own grant; an unreadable review date refusing autonomy
and an unreadable ledger entry skipped; the system lock failing closed, and closed even when it can't unlock; no
journal without a store; a records key that can't be read or made, and one another process made first; and each
way a journal's head, a line, or the decision history's chain can break.

The offline suite under coverage.py: 2626 passed. Ruff and mypy passed.

## The suite on Linux (CODE-3)

`python dev/linux_suite.py` copies the tree as git sees it (the tracked files and the new ones git doesn't ignore,
with LF endings), builds a throwaway image `FROM python:3.14` that installs the release's lock against its hashes and
then requirements.txt's development pins within the lock's versions (the only step that reads the network), runs the
suite there with `--network none` as an ordinary user (uid 1000), and removes the image. Words after `--` go to
pytest. The release gate runs it with `--linux`.

| Run | Result |
| --- | --- |
| Before: a trial in `python:3.14-slim`, as root, on `ff1bacd` | 2206 passed, 7 failed, and 2 files not collected: the image has no git, which the docs' tests use |
| The first run of `dev/linux_suite.py` (Python 3.14.10, uid 1000) | 2605 passed, 7 failed, 21 skipped |
| After | 2614 passed, 21 skipped in 92 seconds |

What differed, and how it was answered:

- **Five warehouse tests passed on Windows for a reason that wasn't theirs.** Their "the reviewed reference changed"
  fault replaced a version, `0.6.0-reviewed`, that the reference no longer holds (it names `0.9.0-reviewed`), and
  wrote the text back. On Windows that write turned every line ending into CRLF, which changed the digest, so the
  grant and the proposal were refused as the tests expect; on Linux the bytes stayed the same and nothing was
  refused. The product was right on both: a reference whose digest changes is refused. The tests now change the
  version itself (`change_reference` in `tests/support/warehouse_lab.py`) and write the bytes as they are, so they
  test the same thing on both.
- **`stop` waited out its whole wait on Linux and macOS for an instance the same command had started.** A process
  that ends stays a zombie until its parent reaps it, and the signal `stop`'s wait sends still reaches it; so when
  attach went on into the review and the review restarted the instance it had started, `stop` waited the full 20
  seconds. `agents.exited` now reaps a process of its own (`waitpid`, without blocking); another command's is reaped
  by its own parent, as before. On Windows nothing changed.
- **The new script itself** wasn't in [layout.md](../reference/layout.md) yet.

The rest ran the same: the local API token's 0600 mode and the other file modes, as an ordinary user; paths; the
installers' tests under `sh`; and line endings, since the copy is LF as git stores it. Of the 21 tests skipped on
Linux, one needs Windows PowerShell and twenty need Node, which the image doesn't have; on Windows none is skipped.

## Smaller modules (CODE-4)

Each of the six modules is split along its jobs, one commit each, with [layout.md](../reference/layout.md) naming the
new modules in the same commit. The code moved as it was, and each original module imports back what it and its
callers use, so every import and attribute they name works as before. A name a test replaces stays where the code that
reads it is: `response.load_settings`, `load_api_key` and `AsyncOpenAI`; `investigation.CONFIG_PATH` and `RunBudget`;
`terminal.connect`; the store's schema version, default path and limits; the watch's `monotonic`. Where a class is
split, its jobs are mixins it lists as its bases, and a state class declares, for the type checker only, what one
part reads of another, as the dashboard's `State` does since CODE-1; no name is defined twice, so every lookup finds
what it found before.

| Module | Lines before | After | Its jobs, now each in a module of its own |
| --- | --- | --- | --- |
| `product/watch.py` | 1065 | 114 | `watch_scan.py` (241: the scan), `watch_settle.py` (179: settling), `watch_retries.py` (100: tries again), `watch_activity.py` (295: the activity line, the log, the status, the incidents' timeline), `watch_ledger.py` (38: the call ledger), `watch_state.py` (232: the timings and words, and the state the parts share, with what survives a restart). The 260-line tick is now its three phases as methods, `_read`, `_take` and `_settle`, their code as it was |
| `product/response.py` | 1079 | 468 | `response_shape.py` (134: what a reply may hold), `response_options.py` (165: trusted code's own picks and words), `response_rethink.py` (84: re-thinks), `response_check.py` (295: the check of a reply) |
| `bounded_agent/terminal.py` | 799 | 524 | `terminal_client.py` (75: reaching an instance), `terminal_requests.py` (234: what waits, an answer and its outcome, an undo asked for) |
| `product/agent_store.py` | 789 | 441 | `store_rows.py` (115: the tables' migrations, a row's values), `store_operations.py` (192: the writer lease, the operations journal, what the watch keeps), `store_chain.py` (107: the decision history's chain) |
| `product/investigation.py` | 741 | 457 | `model_calls.py` (116: a model call's bounds, which every agent keeps), `investigation_report.py` (216: the report's schema and check) |
| `product/comparison.py` | 676 | 458 | `comparison_units.py` (92: the units), `comparison_predictions.py` (116: the predictions), `comparison_state.py` (80: what every part reads) |

Two tests changed, each for where code now is: `test_parity` reads the POSTs the terminal sends from
`terminal_requests.py` too, and the store's value-size test sets `MAX_VALUE_BYTES` in `store_rows.py`, where a row's
value is written. The offline suite passed after each split: 2639, 2641, 2642, 2646, 2649 and 2655 tests, the count
growing with the docs' and terms' tests of each new module. Ruff and mypy passed after each.
