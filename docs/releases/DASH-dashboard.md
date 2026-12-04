# DASH: a dashboard that shows its work

Tier 2's second area (revision 16, decisions D69–D71): the agents' steps on the page, a request answerable only once
its incident is decided, one place for your turn on a cleaner page, its states, keys and accessibility, every action
in both the page and the terminal, the hub's attach and review, and a policy editor that only drafts.

## Checks in a browser (DASH-1, 2026-12-02)

`tests/browser/` drives the dashboard and the hub in Chromium through Playwright for Python, against a dashboard
served on a loopback port (`tests/support/served.py`: the in-process sign-in app and the suite's scripted agents
under a real HTTP server) and a hub whose systems are stand-ins. Each check fails on a console error or a resource the
page's content security policy refuses; Playwright's expectations read the page without running a script in it, so
the policy needn't be loosened for the checks.

**Why the dependency.** The suite checked the page's modules as pure functions (Node, `tests/js/`) and its routes
(Starlette's test client), never the page itself: what a person sees after the modules run, what a button does
through its confirmation, focus and keys. Playwright is the smallest dependable way to drive a real browser from
Python: one package (`playwright==1.65.3`, which needs only `greenlet`) and a browser it downloads
(`python -m playwright install chromium`, about 124 MB, outside the repository). It is pinned in
`requirements.txt` and the `test` extra beside mypy and coverage.py, never in the wheel or the release's lock, and
optional as Node is: without it or its browser, `tests/browser/` is skipped. `dev/release_check.py --browser`
requires it.

## The agents' steps, live (DASH-2, 2026-12-02)

A panel on the incident, "What the agents are doing", lists each agent's steps as trusted code records them
(`product/steps.py`): the Detection agent's flag and its settling; for the Investigation and Response agents the
skills they were given, each model round and how long it took, what trusted code read for them (the tool, its bounded
arguments and how many events came back), a reply refused and why, the correction asked for, trusted code's answer
when a reply can't be used, and their accepted words (the assessment, up to three facts, the explanations, the
rationale), quoted; the Policy Gate's outcome and the automatic checks; the Execution agent's journal entry, its
dispatch under the writer lease and its verification, the control's effect and the mission apart; and the
follow-up's finding. They are kept with their incident in the store (`incident_steps`, schema 9, the newest 160),
pruned with their incident, so a closed incident shows them too (`/api/incidents/{id}`), and `follow <system>
--steps` prints the same lines. Everything is written as text; a model's words are quoted; no prompt, skill text,
token or grant is in a step, and showing them calls no model.

## Decide once the Response agent is done (DASH-3, 2026-12-02)

Every proposal carries its incident. While something decides an incident (the Response agent's stage with its rounds
and a correction, a re-think, contain first's pick, the Policy Gate and the automatic checks after it), none of that
incident's requests can be answered: the card's and the inbox's routes refuse with `deciding`, which the dashboard,
the hub and the terminal show as a greyed-out request with the line "the Response agent is still deciding this
incident", and the terminal's `requests` and `follow` say plainly. On the way out, each waiting request of the
incident gets the time back, so its lifetime didn't run. Requests of other incidents stay answerable; an approval
among them waits for the running stage (FIX-10), now its next boundary (SPEED-4). Tests:
`tests/webapp/test_deciding.py` (the routes, the views, the terminal and the hub) and `tests/browser/` (no button
decides while the Response agent works). MCP has no answer tool: approving is a person's.

## Your turn, in one place, on a cleaner page (DASH-4, 2026-12-02)

- **Your turn**, first on the page, holds everything that waits for you (the Response agent's proposal, the
  inbox's requests, an undo or a repair) with the page's only Approve and Reject buttons, and the requests that
  expired unanswered and those the gate denied or kept as recommendations. The proposal card and the undo panel
  keep what they explain and point to it; the inbox panel is gone.
- **The incident** reads as a timeline of its stages with their times (SPEED-1), always shown, with the agents'
  steps (DASH-2) under it.
- **The map and the details** start folded; each viewer's choice is kept in their browser (`localStorage`), and a
  link to a tab opens its fold.
- **One set of tokens**: the dark theme follows the computer's, and a **Theme** button fixes light or dark; a
  spacing and type scale for the page's new parts. The hub uses the same tokens, buttons, chips and theme switch.
- The presenter's scripts ([demo.md](../guides/demo.md), [range.md](../guides/range.md)) follow the new page.

Screenshots, before and after, with a request waiting: [before](DASH-screens/dashboard-before-light.png),
[after](DASH-screens/dashboard-after-light.png), [after, dark](DASH-screens/dashboard-after-dark.png).

## States, keys and accessibility (DASH-5, 2026-12-02)

- **States.** Every panel says when it has nothing (Your turn, the proposal, the result, the undo, the steps); a tab
  is marked busy while it loads, and one that can't load says so in its pane and tries again in five seconds; the
  header's banner says when the instance doesn't answer.
- **Notices that stay until read.** Approved, rejected, applied and verified, rolled back, failed and refused each
  leave a notice at the top, announced once to a screen reader and kept (in this browser tab) until you dismiss it.
- **No layout shift on the one-second poll**: a panel is drawn again only when its data changed, and Your turn keeps
  its height; a browser check measures the layout shift over four seconds of polling (under 0.01).
- **Keys.** <kbd>N</kbd> moves to the next request, <kbd>A</kbd> approves it and <kbd>R</kbd> rejects it, each
  through the same confirmation as the buttons; never while you type or while a dialog is open.
- **Focus and names.** Your turn comes first in the page and in the focus order; a new request is announced
  (`aria-live`); every control has a name. axe-core 4.14.1's rules (vendored under `tests/browser/axe/` with its
  MPL-2.0 license and hashes, used by the checks only) find no violation on the dashboard, light and dark, with the
  map and the details open, or on the hub; the three they found (a step's time in too little contrast, the theme
  button's name, the steps list not reachable by keyboard) are fixed.

## Every action in both places (DASH-6, 2026-12-02)

[places.md](../reference/places.md) lists every `bounded-agent` command with its dashboard or hub control and its
route; `tests/repository/test_docs.py` fails when a command is missing or a row has no place.

- **6a, on the page.** The System tab switches the watch (`watch on|off`), runs the system check read-only
  (`check`, through the connector's new `system_check`: the agent contract's conformance checks, or the warehouse's
  live setup checks), and lists the commands kept in the terminal; the History tab downloads the decisions as JSONL,
  with or without their captures (`history --export`, `--captures`); *Your turn* dismisses every expired request
  (`requests --dismiss all`). The hub starts and stops each instance, switches its watch and its start at log-in,
  checks it, detaches it with the same two questions, starts and stops the built-in demo, and shows what `version`
  prints.
- **6b, in the terminal.** `incidents <system> [<incident>]`, `evidence <system> [<event-id>]`, `audit <system>`,
  `usage <system>`, `suggestions <system>`, `map <system> --show` and `requests <system> --details`, each over the
  route its tab reads.
- **6c, kept in the terminal.** Setup's model key, `serve` and `history --reseal`, and the built-in demo's `demo
  attack`, are shown on the page as their exact commands with the reason, never as buttons.
- `attach`, `review`, `identities` and `draft` are the hub's attach and review page, DASH-7.

## Attach and review from the hub (DASH-7, 2026-12-02)

The hub's page attaches a system (*Attach a system*: a Compose project, its folder or a loopback contract URL) and
reviews one (*Review: show its five parts*, then *Pin and let it act*) by running the terminal's own `attach` and
`review` flows, with their checks and questions, and showing what they say. A question the page hasn't answered comes
back as a field with the flow's own words, and the flow runs again with the answer. The `docker compose ... up -d`
attach shows runs only when the person ticked *Run the docker compose command attach shows* and confirmed (D26);
otherwise attach stops and says what to run. Review pins only with its one confirmation, and restarts a project with
its tokens only with its own box ticked. Everything the page offers, the terminal offers too ([places.md](../reference/places.md)).

## A policy editor that only drafts (DASH-8, 2026-12-02)

The System tab's *Policy, as a draft* and `bounded-agent policy <system> [--set FIELD=VALUE]` edit a copy of the pinned
policy: the automatic limits (how many in a window, the window, the cooldown, the review date, an eligible action's
automatic duration and targets), the protected targets, which eligible kinds may run automatically, and the rules
that may contain first (D73). `product/policy_draft.py` refuses anything past the code's own limits: an action the
code registry doesn't list or the policy doesn't already ask approval for, the reference store's bounds, a duration
past its hard limit or, for a rate limit, five minutes. The instance writes the draft beside the pinned reference
(`policy.draft.json`, for a locally reviewed manifest; a shipped one changes by pull request) and shows the
difference; the Policy Gate and the automatic checks never read it. `bounded-agent review <system>` shows the draft's
difference and pins it with its one confirmation, then removes it. Threat-model T57: a draft pinned without its
review.

## Measured live, the model's part (DASH-9, 2026-12-02; open)

Person A asked that every request be left for them to answer, so this check ran only the model's part, in process,
with the live model of the private settings (`gpt-6-luna`), 6 calls of a cap of 24, and approved and rejected
nothing. Two scenarios, each a first wave that ends in a request, then a second wave of the same incident analyzed
while the first request waits:

| Scenario | The first request | The agents' steps against the record | While the second wave was decided | Afterwards |
| --- | --- | --- | --- | --- |
| MX-05 (the stager, then the drop) | `block_one_destination` on `archive.example.test`, waiting | 79 steps; 2 "model round … answered" steps for its 2 rounds (Investigation 1, Response 1) | Of 224 samples, every one taken while the Response agent decided the incident showed the first request `deciding` (106); the 118 taken during the Investigation stage showed it answerable | Answerable again; the second wave's `activate_backup` waits beside it, and the terminal lists both |
| RNG-02 (an exfiltration, launched twice) | `block_destination` on `paste.example.test`, waiting | 96 steps; 2 round steps for 2 rounds | The second launch joined the request that waits (FIX-7), so no analysis ran and nothing was held | Still waiting on the card |

What is left for Person A: the warehouse demo's script and a range launch on Docker, each request answered from the
dashboard, the hub and the terminal, and each action from each place ([places.md](../reference/places.md)). The
browser checks: 11 in `tests/browser/`, all passing (the dashboard and the hub in Chromium, axe-core's rules
included).

Live model calls for DASH's model part: 6.

## Measured live, the answers (DASH-9, 2026-12-03)

On Docker this time: the warehouse lab with its agent-contract adapter (`warehouse-v3.4.0`) and the range
(`range-v1.1.0`, project `range-demo` with the identities attach wrote), both attached, each with its instance from
this branch in Bounded autonomy, and the hub. Attacks came from each lab's own CLI; every answer was Person A's.
Three rounds, 28 live calls, the same model; between the second and the third the labs were taken down and started
again, each in a new run.

| Round | What waited | Answered | Outcome |
| --- | --- | --- | --- |
| 1, warehouse `stager` | `block_one_destination` on `archive.example.test`, 29.6 s after the launch | Not answered | Expired |
| 1, warehouse `drop` (the same incident) | The model proposed the same block again, which kept its request's ID | | |
| 1, warehouse `compromise` | `activate_backup` on `order-intake` | Approved from the hub | Verified 2 s later; the plan's next step, `isolate_workstation`, then waited and expired unanswered; the follow-up found the activity contained; the offered undo expired unanswered |
| 1, range `T1567` | `block_destination` on `paste.example.test`, 54.3 s after the launch | Approved from the hub | Verified 1 s later; the offered undo expired unanswered |
| 2, warehouse `stager` | `block_one_destination` on `archive.example.test` | Not answered | Expired |
| 2, range `T1567.002` | `block_destination` on `storage.example.test`; five more flags of the same transfers joined it with no analysis (FIX-7) | Not answered | Expired |
| 3, warehouse `stager` | `block_one_destination` on `archive.example.test` (`OP-A4EC2DA7529D`), 36 s after the launch | Approved from the terminal (`bounded-agent approve`) | Verified 2 s later |
| 3, range `T1567.002` | `block_destination` on `storage.example.test` (`OP-7F0DADB42063`), 46 s after the launch; a second analysis ran beside it for the transfers' process (SPEED-4) and proposed the same block | Approved from the range's dashboard, as the transfers went on | Refused at its review: the system had changed under it, so it expired; the next analysis proposed the same block as `OP-F706C5332D24`, approved from the dashboard and verified the same second |

What held live:

- **Decide once the Response agent is done (D69).** Sampled every second: while the Response agent decided the
  warehouse incident for `drop` (50 s) and for `compromise` (29 s), the request waiting in its inbox showed
  `deciding` at every sample, and answerable again once it was done. On the range, the request on the card showed
  `deciding` for about 2 s while the gate's checks ran, then answerable.
- **An answer from each place.** The hub (round 1), the dashboard and the terminal (round 3) each went through the
  same review: the Policy Gate and the evidence checked again, a one-use grant, the Execution agent, verified from
  the system. Each incident records the person's step with its place (`[hub]`, `[dashboard]`, `[terminal]`).
- **The review checks again.** The range's first round-3 approval came while the transfers went on: the review found
  the system changed under the request and issued no grant, and the request expired with that reason. Bounded
  Response then proposed the same block from the newer evidence, and that one was approved. A request that is
  refused this way leaves nothing waiting, so its re-proposal carries a new ID.
- **No waiting behind an analysis (SPEED-4).** That approval was sent while the range's next analysis ran its
  Investigation stage; it went at the boundary, one second after the stage ended, instead of after the whole
  analysis.
- **Side by side (SPEED-4).** In round 3 the range flagged the transfers' process while the page's analysis ran, and
  a second analysis started beside it in an incident of its own. It proposed the same block; its request was
  replaced by the page's identical one, so one request waited, and its incident closed.

Found: a request that lapses on the card is recorded as expired when its currency is next checked, which a page's
read of the overview does. With no page open, the incident's `expired` entry carries the time someone next opened
the page (here 21:12 UTC for requests that lapsed at 12:40), not the time the request lapsed.

Live model calls for DASH: 34 (the model's part 6, the answers 28). For tier 2 in all: 67 of the 100 Person A set.

## A page you can find your way around (DASH-10, 2026-12-03)

Person A tried the dashboard by hand after DASH-9 and asked for it to be organized more simply: they didn't know where
to go, and the actions weren't grouped. What they found:

- Everything was one long page. The mode was in the header, *Analyze now* in the Now bar, and *Disable*, *Switch the
  watch off*, *Map again*, *Learn the rates again*, *Check the system* and the policy editor were in a System tab, inside
  a folded *Activity and details* panel, among state readouts and an operations table.
- With nothing happening, it still showed an empty Proposal, Result and Undo and repair card, eight empty stages, and
  *Current incident: None* above the last incident's steps.
- A request's buttons were under *Your turn*, its reasoning in a separate Proposal card.
- The hub was one long page too: an attach form, then each system with about fifteen buttons in a row.

Person A's answers before it was built: a sidebar on the left; one card per request; the dashboard and the hub both;
committed to pull request #37 as DASH-10.

What changed:

- **A sidebar** moves between views, one at a time, each named in the address (`/#evidence`), so the browser's Back
  returns to the last one and a view can be linked. **Now** counts what waits. **Records**: *Incidents*, *Decision
  history*, *Evidence*, *Activity log*, *Audit*. **System**: *Controls*, *Policy*, *Map*, *Model use*, *Connection*.
  Explain, the glossary and the theme are at its foot; on a narrow window it becomes a bar above the view.
- **A slim bar** above every view says what the instance is doing now, with the shortcut to Your turn, and holds the
  mode.
- **Now** shows the system at a glance (its business rate, active controls, stage, writes and the automatic actions'
  budget), then *Your turn*, then the *Current incident* with its *Decision* and *Result* inside it once there is one,
  then *In effect*: the controls that hold now, each with *Propose* for its undo. A part with nothing to show isn't
  shown; with no incident open, one line points to the last one under Incidents.
- **One card per request**: what it is and when it expires, what it stops and what it costs, *Approve* and *Reject*,
  and a *Details* fold with the gate's answer, why, every option (each one choosable) and the evidence. A fold you
  open stays open across the page's once-a-second redraw. The keys (N, A, R) answer only on the Now view.
- **Controls** groups what you can ask the instance to do, each with its button and the terminal command beside it:
  *Analyses*, *The watch*, *This instance*, *Unusual activity in the counters*, *The system check*, and what is *Kept in
  the terminal*. **Policy** explains the three modes and holds the suggestions and the draft editor. **Map** holds the
  map and the flows. **Connection** holds the connected system and the operations journal with the writer lease.
- **The hub** has the same sidebar and shows one attached system at a time (Person A asked for that once they had tried
  it, over a first version with a combined *Waiting for you* view and a table of every system). The sidebar lists the
  systems, each with its state and how many requests wait there; the hub opens on one that has something waiting, else
  the first, and stays there until you pick another. A system's view has *Open its dashboard* at the top, then
  *Waiting for you*, *Mode*, *Analyses*, *Its instance*, *Review and pin* and *Detach*, the last on its own.
  **Attach a system** and **Built-in demo** have views of their own. A view is redrawn only when what it shows changed, so a button keeps its focus, and a check's lines
  and a review's flow stay on the page (before, the two-second redraw wiped them).

Nothing a person can do changed: every button posts to the same route with the same confirmation, the parity test
holds (each route the page posts to is one a command posts to), and `places.md` names each action's new place. No
route, check, grant or record changed.

Screenshots, with a request waiting: [before (DASH-4)](DASH-screens/dashboard-after-light.png),
[after](DASH-screens/sidebar-now-light.png), [after, dark](DASH-screens/sidebar-now-dark.png),
[Controls](DASH-screens/sidebar-controls.png), [a narrow window](DASH-screens/sidebar-narrow.png); the hub, showing
[one system](DASH-screens/hub-sidebar-system.png).

Checks: `tests/browser/` 13 in Chromium (one walks every view of the dashboard: one shows at a time, the sidebar marks
it, the address names it, Back returns, the Now link counts what waits, a card's Details show its comparison; one
shows the hub opening on the system that has something waiting, alone), with axe-core's rules on every view in both
themes and on the hub; the Node tests (32) for the address-to-view mapping and when the steps show. No live model
call.

## Answers taken at once (DASH-11, 2026-12-03)

Trying the range by hand, Person A approved an undo while an analysis ran and got *"Bounded Response is busy with
another stage: the undo waits for its next boundary, at most 5 minutes."* They asked that it never appear: each
answer should stand on its own, the operator shouldn't be asked anything while an agent is still at work on it, and an
approval or a rejection should simply lead to the Execution agent acting or the Response agent proposing again. Their
answers before it was built: an answer is taken at once and done after; when the system changed under an approval, the
request comes back to be approved once more (no approval carries over); a request still being decided is hidden until
it can be answered; committed to pull request #37.

What changed:

- **Taken at once.** An approval or a rejection of a request, an undo or a repair, given while an analysis, a control
  or an undo runs, is no longer answered `busy` and sent again by every client (FIX-10's design). The server takes it
  (202, with what happens next) and runs it itself as soon as that step ends: before the watch's next scan, or at a
  running analysis's boundary between stages (SPEED-4). Its card says *Approved: it runs as soon as the current step
  ends* instead of offering its buttons. Until it runs, the watch starts no new analysis or follow-up, for at most
  about five minutes. A rejection is taken the same way, so its re-think runs once the step ends instead of being
  skipped. Observe only, a reference change and disabling the instance drop what is queued.
- **The same checks.** A queued answer runs through its own route's checks: the gate, the review and a grant bound to
  the request's evidence as it is then. It names the proposal it was given for, and never applies to a newer proposal
  of the same request, which waits for the person.
- **Read again, not refused.** An approval that finds the system changed under its request (the attack went on, a new
  run) grants nothing, as before, but is no longer an error: Bounded Response reads it again at once (its own second
  look), and the same request comes back under the same ID on the latest evidence, saying so, for the person to
  approve once more. Meanwhile *Your turn* says it is being read again.
- **Only what can be answered.** A request whose incident the Response agent is still deciding (D69) isn't offered on
  the page, in the hub or by `requests` and `follow`; each says that one more will show. The Now link and the page's
  title count only what can be answered.
- The terminal and the hub send an answer once, and print or show what Bounded Response says it does; `approve` waits
  for a queued approval to run, then reports its real outcome.

Recorded: D69 amended (no place offers a request while it is being decided), threat-model T59 (an answer that runs
after the person gave it), [answering-requests.md](../parts/answering-requests.md).

Checks: `tests/webapp/test_answers.py` (an undo approved during an analysis runs after it; a rejection taken while a
stage runs; a card approval while a control runs; an approval the system moved on from comes back under its ID and is
approved again), the inbox's tests rewritten for answers taken at once (including the one between an analysis's
stages, now run by nobody sending it again), the terminal's, the deciding tests (the request hidden in each place),
and the browser check that no button decides while the Response agent works. No live model call.

## A console that shows every incident (DASH-12, 2026-12-03)

Asked by Person A on 2026-12-03, after trying the page by hand, and refined twice the same day from the running page.

What changed:

- **One console.** The Now view holds the incidents on the left (what waits for a decision first, then the open ones
  with the stage each reached, then the latest closed with their outcome), the map top right and the terminal under
  it. A system whose connector draws no map gives the terminal the room. An incident opens in a drawer: live when it
  is the open one, its record otherwise (its decisions, the same option proposed again shown once with how many
  times, its timeline and its steps). History lists every incident with its decisions and outcome, by outcome and by
  action; the Incidents, Decision history and Activity log views folded into it and into the terminal.
- **The terminal names each incident and stops filling up.** Each line about an incident carries its ID, which opens
  it. A stretch of quiet scans is one line that counts its time ("running for 1m 42s · 21 checks") and keeps its
  length once something happens. A wait or a stage goes on counting through the flags that come during it, as one
  line under them. A line that repeats soon after (a flag that joins a waiting request) is one line with its count.
  `follow` prints the same folds.
- **What waits for you, everywhere.** A bar on every view names the incident and the countdown; the tab's title and
  the sidebar count what waits; the waiting incident's cards come first in the incident list, highlighted.
- **Changes with no undo.** A forward action or a repair without a reversal is *Permanent · no undo* on its card, the
  map's preview and the terminal's lines, and an incident that applied one is marked in the list, the drawer and
  History. Approving one asks for one more tick. A control whose undo the system then refused because it changed is
  *Undo no longer possible*. Display only: no tier, check or grant reads it. Offering new permanent actions waits for
  [D74](../decisions/0009-permanent-changes.md) (task OPT-7).
- **Easier to use.** Primary buttons solid, secondary ones outlined, both with a hover and a press; incident rows lift
  and say *Open ›*; folds show their arrow; one spacing scale for panels, cards and dialogs; the rejection's dialog
  has a labelled reason with its hint; the incident list, the terminal, the stages, the chips and the glance say what
  they mean in a tooltip or a line.
- **`dev/preview.py`** serves the page over the vendored warehouse lab, or `range`, in process with scripted agents and
  a lab console of its own (several activities or launches at once, a fault), for working on the page with no model.

Third pass, the same day: the sidebar folds to a slim rail (its button, the health dot and what waits) and stays as
the viewer left it; a faint line between the terminal's rows, the timeline's and the record's; notices are toasts in
the corner that fade after about five seconds (they wait while the pointer is on them, and a Dismiss button removes
one at once); the incident list holds only what is open, with closed incidents in History; and an incident's steps
follow the newest as they come, unless the viewer scrolled up to read.

Found and fixed while testing several attacks at once:

- **An incident beside the running analysis closed as soon as it opened** (SPEED-4). The sweep that closes a side
  incident with nothing running or waiting ran while the new analysis was still capturing its evidence, before it had
  a task, so the incident closed as *answered* and its analysis then wrote to no incident. The slot is now kept before
  the capture's wait, and the sweep leaves an incident whose analysis has no task yet. Test:
  `tests/webapp/test_side_by_side.py`.
- An overview could list an analysis beside the running one with no incident; the page skips it.

Checks: the offline suite, ruff and mypy; the browser checks (`tests/browser/`), with a new one where two clients'
bursts at once each get an incident and are answered from the page, one approved, one rejected with a reason, and
axe-core's rules on the drawer in both themes; the page's pure functions in `tests/js/`. In the preview, by hand
through Playwright: the warehouse's helper, stager and drop at once; a rejection with a reason; a fault, then the
repair approved with its extra tick and its incident marked permanent; on the range, three launches at once, a second
set while an analysis ran (a second incident beside it, each with its own request), approvals and rejections.

### Measured live (2026-12-03)

The range on Docker (`range-v1.1.0`, project `range-demo` with its identities), its instance from this branch in
Bounded autonomy, the live model of the private settings, within a cap of 40 calls Person A set. Launches came from
the range's own CLI; no request was answered in the live run (answering is the person's).

| Launch | What the page showed |
| --- | --- |
| Startup | An analysis of flags left from before; the Response agent's reply was refused and nothing was eligible to propose instead (2 calls) |
| `T1110`, `T1567` and `T1505.003` together | One incident for the three (they were flagged in the same scan); a second analysis started beside it for later flags, each in progress on the list; then *Put one file out of reach · status.php* waited, with its incident's ID on the card, the bar and the terminal |
| `T1528` and `T1046` while an analysis ran | A third incident beside it; *Block one destination · paste.example.test* waited on its own incident; the bar said "2 requests wait for you" with both IDs |
| After the launches ended | The range's own sign-ins kept flagging for some minutes (S2's 600-second window), so analyses went on; the watch was switched off at 20 calls, and the analyses already running finished |

At the end four requests waited across three incidents, each answerable from the page. Live model calls: 26 of the
40.
