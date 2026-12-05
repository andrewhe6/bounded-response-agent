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

## Recipes for well-known apps (USE-4, 2026-12-04)

**What was missing.** Attaching a well-known app meant answering what attach couldn't guess: how to read each
service's lines, which rules fit, which health URL to poll and what never to act on. Every person attaching nginx or
Gitea answered the same questions, and could answer them differently.

**What changed.** Decision D76 first ([0011](../decisions/0011-everyday-use.md)). Five reviewed recipes ship in the
wheel ([recipes/](../../recipes/README.md)): nginx, Apache httpd, Gitea, Keycloak and WordPress. Each names the images
it matches (a repository, without a registry or a tag), how the adapter reads the app's output, its health URL, the
standard rules its events feed, its own rules and the targets to protect (its health checker's loopback address, an
admin account). Each file's SHA-256 is pinned in `bounded_agent/recipes.py`, and a recipe whose bytes changed isn't
used. Attach uses one for a service whose image it matches and says so: a Compose label wins, then a person's answers,
then a recipe, then attach's guess from the service's own lines. It doesn't use one whose format reads none of the
service's last lines, with at least five (threat-model T43, new). The draft gets the recipe's rules and protected
targets, and the review names each recipe it used. A recipe adds no action, no automatic action and no pin, and offers
no admin call: the app is observed until its `adapter.json` names one (FIX-4).

**Checks.** `tests/program/test_recipes.py` (each recipe pinned, and a changed one not used; images matched by their
repository; a malformed recipe refused; each recipe reads its app's synthetic sample lines and its rules flag the
attack; attach uses the recipe its image matches and says so; a label or an answer wins; a recipe that reads none of
the lines isn't used; the recipes ship in the wheel; the draft gets the rules and protected targets), the review's
line in `tests/program/test_review.py`, and the live check below.

## Live checks (2026-12-04)

Run on the `use` branch from the clone (`python -m bounded_agent`, the clone installed in its own `.venv`), with the
model the private settings name, within a cap of 60 model calls Person A set. Two well-known apps from their official
images, nginx 1.27 and Gitea 1.22, ran from [dev/recipe_apps/](../../dev/recipe_apps/README.md) with no data of their
own and their ports on loopback, and each was attached with `bounded-agent attach <project> --yes`. Neither was pinned,
and neither offers a control, so nothing could be sent; no request was raised, so none waited for a person. The traffic
came from this computer only. Both projects were taken down and detached after.

### Model use

| Where | Calls | Tokens | What for |
| --- | --- | --- | --- |
| nginx, `recipe-nginx` (its second attach, below) | 2 | 11,298 | One analysis of the recipe's own rule's flag |
| Gitea, `recipe-gitea` | 4 | 41,338 | Two analyses of S1's flags, the second after the fixes below |
| The Mapper agent, asked by each attach | 0 | 0 | The drafts have no comparison model, so there were no flows to name |
| **In all** | **6 of 60** | | |

### The checks

| Check | Outcome |
| --- | --- |
| Attach names the recipe | nginx: "Recipe for web: recipe nginx (nginx): its log format and health URL, rules R3, protected client 127.0.0.1, ::1". Gitea: "Recipe for gitea: recipe gitea (Gitea): its log format and health URL, protected client 127.0.0.1, ::1; account admin, gitea_admin". The system check passed for both, each "Actions: none: Bounded Response observes this system only" |
| nginx: requests for files a site never serves | Six requests for `/.env`, `/.git/config` and `/.aws/credentials`, each a 404, were read as six `http_request` events, and the recipe's own rule (R3 in the draft) flagged the third, tagged T1595.003. The analysis (2 calls) assessed it `needs_review` and proposed continued monitoring, the only option an observed app has |
| Gitea: failed sign-ins | Twelve failed sign-ins as users that don't exist were read from Gitea's own lines as `login` events, denied, and S1 flagged them, tagged T1110. The analysis (2 calls) assessed them as consistent with password spraying (`needs_review`, medium confidence) and proposed continued monitoring. Eight more, after the fixes, gave a second incident (2 calls) |
| The review names the recipe | `bounded-agent review recipe_nginx`, answered no: "Recipe: web is read as the reviewed nginx recipe says; its rules and protected targets are in the draft, and it offers no admin call." Nothing was pinned |
| The report (USE-3) and trends (USE-6) | After the fixes, `bounded-agent report recipe_gitea` gave the second incident's flags, the Investigation agent's finding with its observations and hypotheses, and its decision; `bounded-agent trends` counted each instance's flags by rule and its model calls and tokens |

Not checked live: Apache httpd, Keycloak and WordPress (their checks are the offline suite's, on synthetic sample
lines), and T43 (a recipe on the wrong app), which the offline suite checks.

### What the checks found

- **nginx's health page read as "unavailable"** (fixed here). The adapter parsed every answer as JSON, so nginx's
  default page at the recipe's health URL, a 200, became status 0: the service was "down", the mission unmet, and the
  watch held the flag until the system recovered, which it never did. The adapter template now takes a 2xx whose body isn't
  JSON as up for a health poll only; an admin call, a control's state read or a probe still reads it as no answer,
  so a proxy's page never reads as a control applied or lifted (`tests/contract/test_adapter_template.py`); nginx was detached and attached again with it, and its flag
  was analyzed within two seconds of settling. Gitea's health URL answers JSON, so it was never affected.
- **Nothing said why the flag waited** (fixed here). `status`, `check` and the System tab listed the unpinned manifest
  and the missing control, but not the unmet mission that held the flag. The readiness list (USE-2) now has that reason,
  "reports its mission unmet: flagged activity waits until it recovers" (`tests/core/test_readiness.py`).
- **The report left out the Investigation agent's finding** (fixed here). The instance read the reports journal with a
  limit above the journal's largest read, which refused it, so every report said "No Investigation report". It reads
  the most a journal read returns now (`tests/program/test_report_command.py`).
- **A decision to keep monitoring had no incident** (fixed here). It was recorded with the open incident, which a
  monitoring decision's analysis no longer had, so its report said "No decision". A decision now records the incident
  its analysis answers, as its request already did (`tests/webapp/test_history.py`). The first Gitea incident's
  record, written before the fix, still has none.
- **The review's `--details` hint printed once a recipe** (fixed here, found by the offline suite): the line moved into
  the recipes' loop, so a review with no recipe lost it.
- Both apps see this computer as the Docker gateway (`172.20.0.1`, `172.21.0.1`), not a client of its own, as GRADE-4
  expects; a control on a client would have named the gateway.

## The review before the merge (2026-12-04)

A review of the whole branch found five more, fixed before the merge:

- **A suggested exception broke the reviewed reference** (USE-5). The rule pack took a rule's `except`, but the
  reference check didn't, so a baseline with the suggested change failed to load. It takes it now, with the same
  bounds (`tests/core/test_expected.py`).
- **The adapter's change above went too far**: as first written, a control's state read that answered a page would
  have read as "not in place", and an undo as verified. Only a health poll takes such an answer now (above).
- **A flag could be marked expected twice**, and each mark counted toward the suggestion and the trends. A second mark
  of the same flag is refused (`tests/webapp/test_expected_flags.py`).
- **A suggestion could cover more than was marked.** Past an exception's eight fields it kept the first eight in
  order and dropped the rest; it is refused instead, with why. It also listed the oldest marks and reasons, not the
  newest (`tests/core/test_expected.py`).
- **The hub checked a stopped instance's records every two seconds**, reading every journal. The check runs again only
  once a file in its runtime folder changed (`tests/program/test_why.py`).

Left as they are: a model call with no usage data adds decision 0002's 25,000-token stand-in to the day's tokens, as
it does to the analysis's budget, so the trends count what a daily budget would; and an event time with no zone,
which the agent contract's schema doesn't allow (`Z` or `+00:00` only).
