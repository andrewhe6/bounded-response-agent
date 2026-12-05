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

## Quiet what is known to be normal (USE-5, 2026-12-04)

**What was missing.** A flag that is normal (a load test, a nightly export) came back at every run, and the only way
to quiet it was to edit the reviewed baseline by hand, with nothing to say what exactly to add or what it would hide.

**What changed.** Decision D76 first ([0011](../decisions/0011-everyday-use.md)). A rule may now carry `except`: up to
20 exact matches the reviewed baseline expects, never flagged by that rule and never counted toward its threshold
(`product/detection/rules.py`; a standard rule's entry may carry its own). An operator marks a flag of the run's
evidence as expected from an incident's drawer (*Mark a flag as expected*) or with `bounded-agent expected <system>
<event-id> --reason TEXT`. The mark (`product/expected.py`) keeps the event's ID, its rule, the fields that name its
flow, client or account, the reason, and who and where from; the store keeps it in a new table (schema 10) on the
decision history's chain, and the audit journal records it. It changes nothing else: the flag stays in the
history and every count, and no option, rank, tier, check, grant or analysis changes. The marks lead the Policy
view and `bounded-agent suggestions <system>` (and `expected <system>`) to suggest, for each rule and each exact set
of fields its marked flags share, the `except` entry to add, with how many flags in the analysis window it would
have left out; one that names no client, account or flow, or would cover a protected target, is listed as refused,
with why. Only a person adds one to the reviewed baseline and pins it with `bounded-agent review` (threat-model
T53, new). The task wrote the command as `expected <flag>`; it takes the system first, as `undo <system>
[<event-id>]` does, since an event ID is only unique within one system.

**Checks.** `tests/core/test_expected.py` (an exception quiets exactly what it names, and a standard rule's never
counts toward its threshold; a malformed one is refused; a mark keeps no secret or label; suggestions are exact, count
what they would have left out, and refuse a protected target or a whole rule; marks on the chain, an edited one
breaking it until a reseal), `tests/webapp/test_expected_flags.py` (the sign-in app in process: a flag marked from
the page changes nothing else and suggests its exception; only a flag of the evidence, with a reason; the terminal's
mark, list and suggestions), and the drawer's and the Policy view's models in `tests/js/dashboard.test.mjs`.

## Trends (USE-6, 2026-12-04)

**What was missing.** What happened over days was only in the records themselves, and RUN-1 prunes them: nothing
said how many flags a rule raised this week, how requests ended, or how long a person took to answer.

**What changed.** The store keeps each day's counts (`daily_counts`, schema 11, 400 days), which trusted code adds
to as things happen and RUN-1's pruning leaves in place: a flag by its rule and an anomaly by its series (the watch),
a request by how it ended (ran automatically, approved, rejected, expired unanswered, a recommendation, denied by the
Policy Gate) with the time from its incident's flag to the proposal and from the request to its answer (the decision
history's hooks), a follow-up by its finding, a flag marked expected by its rule, and each model call with its
tokens (an analysis's or a mapping's budget now tells its spender, `RunBudget(on_spend=...)`). `product/trends.py`
turns them into one view: per day and in total, with the rules whose flags are mostly marked expected named.
`GET /api/trends?days=N` serves it; the dashboard has a *Trends* view under Records, the hub a *The last 7 days*
group in each system's view, and `bounded-agent trends <system> [--days N]` prints it: the same numbers in each.
They hold counts and times only, never a secret, a label or an event's text. MODEL-2 isn't merged, so there is no
daily model budget to set them against; the view says so and names the hourly cap.

**Checks.** `tests/core/test_trends.py` (the day's counts add up and the oldest go; the view's days, totals, averages
and mostly-expected rules; the terminal's lines; a budget tells its spender each call, and a failing count stops
nothing), `tests/webapp/test_daily_trends.py` (the sign-in app in process: a flag, model calls and a rejected request
counted, the route, the terminal and the hub alike; pruning the records leaves the counts), and the view's model in
`tests/js/dashboard.test.mjs`.
