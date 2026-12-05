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

## Incident reports (USE-3, 2026-12-04)

**What was missing.** An incident's story was spread over its drawer, the decision history, the audit journal and
the reports journal. Nothing wrote it out for a ticket or a colleague.

**What changed.** `product/report.py` builds one incident's report from Bounded Response's own records: its flagged
events, flag counts, anomalies and techniques; the business functions the pinned map ties to the flagged units (or
says there is no pinned map); what the Investigation agent found, from its structured report; each decision's options,
the chosen one with its Policy Gate outcome and what the automatic checks said; who approved or rejected it, from
which place and why; what the Execution agent did and verified; the follow-up's finding; and what is still in effect,
with the command that undoes it. It holds no capture, prompt, raw model reply, grant or token, and every text passes
the decision history's filters, so a value that looks like a secret or names a scenario or its answer reads
`[removed]` (threat-model T44, new). `GET /api/incidents/{id}/report?format=md|json` serves it as a download; an
incident's drawer has *Report (Markdown)* and *Report (JSON)* with its command beside them; `bounded-agent report
<system> [<incident>] [--json] [--output FILE]` prints or writes the same report, the newest incident's when none is
named.

**Checks.** `tests/core/test_report.py` (every part the task names, from a synthetic incident; a secret and a label
replaced; a control whose time ran out no longer in effect; the Markdown), `tests/program/test_report_command.py`
(the sign-in app in process: a request rejected from the terminal with its reason, then the page's downloads and the
command's output, which match), and the drawer's links in `tests/js/dashboard.test.mjs`.
