# USE: everyday use

Revision 16's USE tasks, USE-2 to USE-6, built on branch `use`, one commit each, after decision D76
([0011](../decisions/0011-everyday-use.md)) was recorded. Each section says what was missing, what changed and what
checks it.

## Why isn't it acting? (USE-2, 2026-12-04)

**What was missing.** Each reason an instance didn't act was said somewhere, in its own words: `list` said a manifest
wasn't pinned, `check` that a token wasn't set, the dashboard's bar the mode, the hub that an instance was disabled,
and the log that the system didn't answer. Nothing put them together, and only some named the command that fixes
them.

**What changed.** `product/readiness.py` turns what an instance knows into one list: each reason, the stage it stops
(watching, analyzing, acting, acting automatically), what it is in words, and the one command that fixes it. A
running instance gives it in its overview (`readiness`), from its own state: disabled, the watch switched off, the
system not answering or refusing its identity, no model, the hourly cap reached, the manifest unpinned or edited
since its review, no control token, a manifest with no control, the mode, another instance holding the writer lease,
an operation not reconciled yet, its records edited outside Bounded Response, and bounded autonomy's budget spent.
Where the system doesn't answer, the fix is the command that starts it with Bounded Response's override, as attach
printed it, which `bounded-agent start` hands the instance (`BRA_SYSTEM_START`; only shown, never run). One that
doesn't run is read from its files by `bounded_agent/why.py`; `check <system>` also looks, with the fixed, read-only
`docker compose ls`, whether the project runs and runs with the override that mounts its tokens. `check <system>`
ends with the list, `status` prints it under each system, the hub shows it in each system's view, and the
dashboard's *Controls* show it first, with `bounded-agent check <system>` beside it. Nothing here changes anything.

**Checks.** `tests/core/test_readiness.py` (each reason, its stage and its fix), `tests/program/test_why.py` (the
instance's own list as the mode and the model change, the terminal's headless note, a stopped instance read from its
files, the start command, the tokens-mounted look with a recorded `docker compose ls`, and `check <system>`'s
section), `tests/program/test_hub.py::test_status_says_one_line_per_system`, and the Controls' list in
`tests/js/dashboard.test.mjs`.
