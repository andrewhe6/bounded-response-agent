# CODE: checks that find mistakes first, record

The CODE area of [the checklist](../../CHECKLIST.md#code-checks-that-find-mistakes-first), built on the `code`
branch from `main` at `ff1bacd` on 2026-12-01, one commit per task. Nothing behaves differently: every test passes
unchanged, or changes with the reason in its commit. Each check is a development tool, pinned in
`requirements.txt` and the `test` extra and never in the wheel, and none is a workflow (D12): the release gate
(`dev/release_check.py`, D62) runs them.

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
