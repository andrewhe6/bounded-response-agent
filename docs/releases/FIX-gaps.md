# FIX: the gaps that were left

Revision 16's FIX tasks that the first round ([FIX-checks.md](FIX-checks.md)) left: FIX-3, FIX-4 and FIX-13 to
FIX-18, built on branch `fix-gaps`, one commit each. Each section says what was wrong, what changed and what checks
it.

## The map's labels (FIX-18, 2026-12-04)

**What was wrong.** A path's label sat at the middle of its path on one line, however long it was. On the
warehouse's map, the restricted flow's label ("helper's archive flow restricted") is about 180 units wide across a
gap of 108 between Workstation 07 and the Gateway, so it ran over both nodes.

**What changed.** `webapp/static/map.js` cuts a label at words into lines that fit beside its path: within the gap
for a level path, its lines stacked upward so the last sits just above the path; about a node's width beside a
vertical or slanted one. Each label has a halo in the panel's color, so a line that crosses it stays readable. Any
connector's map gets the same, since the page knows no system.

**Checks.** `tests/js/dashboard.test.mjs` (the lines and the place of a label, pure), and
`tests/browser/test_dashboard_page.py::test_a_long_path_label_stays_clear_of_the_map_nodes`, which draws the
warehouse's restricted path in Chromium and measures that no line of its label overlaps a node (it fails on the
code before).

## One owner for an undo's proposal (FIX-17, 2026-12-04)

**What was wrong.** When a follow-up found a side effect, it proposed its control's undo itself, from inside its own
analysis. That analysis was still running, so the proposal was refused as busy ("Another undo or repair is pending
or running"), and the log said so; two seconds later, once the analysis ended, the quiet period proposed the same
undo.

**What changed.** The watch alone proposes undos. A follow-up that finds a side effect marks its control's undo as
due and says so ("Bounded Response proposes its undo next"); the watch proposes it at its next scan with nothing
running, without waiting for the quiet period, even when it was offered once before, and says why ("the follow-up
found a side effect of ..."). An undo of that control already waiting for approval is left as it is. The quiet
period already never offers an undo while an analysis runs, a follow-up's included. Nothing runs without the
operator's exact approval, as before.

**Checks.** `tests/webapp/test_follow_up.py::test_a_side_effect_has_its_undo_proposed_by_the_watch_with_no_refusal_logged`
(the sign-in app in process: the side effect, then the undo proposed at the next scan, and no refusal in the log),
and two tests in `tests/warehouse/test_warehouse_watch.py` (the quiet period waits while the follow-up runs; a due
undo goes without the quiet period).

## A rejection while another stage runs (FIX-14, 2026-12-04)

**What was wrong.** Found on the range on 2026-12-01: a request rejected from the inbox while another analysis ran
closed with no re-think, and its incident said "no model call is left for this analysis, or no model is set up".
The inbox checked the budget of whichever analysis ran last before it checked whether another stage ran, and one
line stood for every reason. Since DASH-11 the rejection was taken at once and ran once the running step ended, but
at a running analysis's boundary it still ran, and still found that analysis running. And a request moved to the
inbox lost its own analysis's budget, which the next analysis's start had already cleared.

**What changed.** A request keeps its analysis's budget when it moves to the inbox. A rejection from the inbox waits
for any running analysis to end (an approval still goes at its boundary, SPEED-4), within the request's lifetime;
the watch starts nothing new meanwhile, as for any answer that waits. The re-think then spends the rejected
request's own analysis's budget, with its own report. When there is none, the incident says which reason holds:
the instance is disabled, no model is set up, its analysis's report wasn't kept, its analysis has no model call
left, its capture wasn't kept, or the system changed since it was proposed. With DASH-3, a request can be answered
only once its own incident is decided, as before.

**Checks.** `tests/webapp/test_inbox.py`: a rejection while another analysis runs is queued, still waits at that
analysis's boundary, and once it ends re-thinks on its own analysis's budget although the last analysis's is spent;
each reason is said as it is; a request whose analysis has no call left says so on the incident.

## Activity flagged while an undo waits (FIX-16, 2026-12-04)

**What was wrong.** Found in the demo's first rehearsal: when Bounded Response proposed an undo with no incident open,
the undo opened an incident of its own ("Restore the system: ..."), and activity flagged while it waited joined
that incident, under its title. And any new control withdrew the waiting undo unanswered, whatever it held.

**What changed.** Activity flagged while a restore incident is open opens an incident of its own; the restore
incident stays open beside it, with its title, and every later step of its undo or repair (approved, restored,
rejected, expired or withdrawn) is recorded on it, and closes it. The board lists it among the open incidents, with
its undo under Your turn. A waiting undo now stays offered while a new control on another target runs; once that
control is verified, the undo is checked again against what the system offers, and withdrawn, saying why, when the
new control needs it or hides it, or the system no longer offers it. An undo of a control on the same target, and
a repair, are withdrawn when the new control runs, as before. Its approval still checks the system again before
anything is sent.

**Checks.** `tests/webapp/test_undo.py`: on the sign-in app, an undo waits on its own incident, new activity is
flagged, analyzed and approved on another account; it opens its own incident, the undo stays offered, and its
approval closes its own incident as restored while the activity's stays open; which waiting undo a new control
keeps. `tests/webapp/test_dashboard_watch.py`: on the warehouse, an undo of the flow restriction is withdrawn once
`disable_account` runs, because the connector says the new control needs it or hides it.

## Its own control events read as activity (FIX-15, 2026-12-04)

**What was wrong.** Found in the demo's rehearsals: the watch left Bounded Response's own control events and the
Execution agent's probes out of its scan (FIX-2), but the next analysis's capture held them like any event. So the
proposal cards' "consistent with" techniques counted its own `control_changed` events as R5, a control changed
outside Bounded Response (T1685), the comparison made units of its probes (an undo's probe ran the helper's upload
once, and restricting the helper's flow again looked supported by it), and the agents read them as activity. And the
warehouse connector's executor named no events, so after each of its writes the watch left the whole window out.

**What changed.**

- A capture carries the events of this run that the executor named as its own (`carried.own`, product/carried.py),
  frozen and bound by its digest like what else it carries; only the named ones, never a window a write nobody named
  left out. A capture without them binds the digest it always did.
- The techniques the Investigation and Response agents are given, and the cards show, leave them out; so do the
  comparison's units and flagged targets (the declarative engine, the contract connector's targeted options and the
  warehouse's flows), and the grant checks compute the same comparison from what the capture froze. The system's own
  counts of requests and receipts are as before.
- The agents' listing of events names them (`made_by_bounded_response`), with a limitation that says they are no
  activity.
- The warehouse connector's executor now names the events of each write and probe from the `event_sequence` the lab
  answers with, as the contract connector's does: after its writes the watch leaves only those out and reads the
  rest. A write whose events can't be named leaves the window out, as before.

A system that names someone else's event as Bounded Response's own is threat-model T60.

**Checks.** `tests/webapp/test_dashboard_watch.py::test_its_own_control_events_are_no_activity_to_the_next_analysis`
(on the warehouse: the restriction's control event is carried, T1685 isn't among the techniques seen, and the
listing names it) and the undo-probe test, whose next analysis no longer finds the restriction supported by the
undo's own probe; `tests/contract/test_carried.py` (what is frozen and bound, the engine's units without its own
events, and the sign-in app's next capture naming its own control event to the model).

## Flags on another unit of an answered activity (FIX-13, 2026-12-04)

**What was wrong.** Found live in the FIX checks ([record](FIX-checks.md#what-the-checks-found)): S2 flagged carol's
sign-ins from one address after another while `block_client -> 198.51.100.20` waited; each flag named carol and a
new address rather than the request's target, so each started an analysis that proposed the same block again,
about three model calls a minute. A broader join was tried then and reverted: nothing said what a joined flag is
owed if its request isn't approved.

**The decision first.** Person A chose, on 2026-12-04, before it was built: a joined flag is analyzed again,
together with the others, if its request is rejected or expires. Recorded as
[D75](../decisions/0010-fix-gaps.md), amending D64, with threat-model T61.

**What changed.**

- A request remembers the units its analysis weighed: its target and every target its comparison's targeted
  options named. A flag on one of them, by a rule and techniques that analysis covered, joins the request with no
  model call; a flag on units it never weighed is analyzed as before.
- The request lists what joined it (how many, by which rules, on which units) on the dashboard's card and in the
  inbox, in `bounded-agent requests` and on the hub, and says that a rejection or an expiry analyzes them again.
- A rejection (from any place) or an expiry re-raises the joined flags as one analysis together: they never join
  again, the hourly cap still bounds it, and after a rejection that analysis's Response agent is shown the rejected
  option as a re-think is and may not pick it again. An approval drops them: its control's follow-up covers what goes
  on after it.
- What it costs, said in D75 and T61: an automatic action a joined unit might have had waits for the person's answer
  or the request's expiry; contain first still answers a named rule's flag at once.
- Tests that used the same client at another account as new activity now use another client, since D75 joins the
  former.

**Checks.** `tests/webapp/test_one_activity.py`: the same client at another account joins the waiting request,
which lists it on the page's data, the overview and the terminal; another client at another account is analyzed; a
rejection re-raises the joined flags as one analysis whose Response agent gets the rejected option; an expiry
re-raises them; an approval drops them. `tests/js/dashboard.test.mjs`: the card and the inbox carry the joined line.

## Targeted controls through an adapter (FIX-4, 2026-12-04)

**What was wrong.** An app attached through the adapter template could offer only controls with one exact target,
fixed in `adapter.json`: no rate limit on whichever client the evidence names, nothing aimed at what a flag names,
so Bounded Response could only propose monitoring or a fixed control for it.

**What changed.**

- The template's adapter (`templates/adapter/adapter.py`) serves a **targeted** action, as the contract kit's
  `TargetedAction` (agent contract 1.1.0 and 1.2.0, no new version): `target_type`, `target_format`,
  `target_description`, `protected_targets`, bounded integer `parameters` and, for a temporary one,
  `max_duration_seconds`. Its apply, lift and state calls write `{target}` exactly once (in the URL's path,
  URL-encoded, or as one value of the body) and `{name}` for each parameter as one value of the body; the adapter
  refuses any other shape at start, and the kit checks the target's format, the protected targets and the bounds
  before any call reaches the app.
- A temporary control is lifted by the adapter's own clock (each poll runs the kit's sweep), whether an instance
  runs or not. The adapter's volume lists what is under a temporary control, so a control left in effect when the
  adapter stopped is lifted at its next start, before the new run; one the app refuses to lift stays listed.
- `bounded-agent attach` asks, for a control, whether the request names its target, and then for its type, format,
  protected targets, numbers and duration, and says where `{target}` and `{name}` go; the template checks the
  result before it is written. The adapter's own state reads of a targeted control are left out of a service's
  access lines, as its fixed ones are.
- The example configuration and the template's README show one (`rate_limit_logins` on a client address).

**Checks.** `tests/contract/test_adapter_template.py`: the target and parameters reach only their fixed places, a
protected or malformed target, a parameter out of bounds and a duration past its limit never reach the app, the
lift, the adapter's own clock and the next start lift a temporary control, every malformed call is refused at
start, and the contract's system check (`bounded-agent verify-system`'s checks) passes the adapter with its
targeted, temporary control. `tests/program/test_attach_adapter.py`: a targeted, temporary control typed at the
terminal, accepted by the template, and its state reads left out of the access log.

## A drafted comparison (FIX-3, 2026-12-04)

**What was wrong.** Attach's draft had no comparison, so after the review Bounded Response proposed only monitoring
and the controls whose target the evidence names: a control with one exact target (a flow restriction, a key
revocation, a destination block) was never proposed until someone wrote the comparison by hand.

**What changed.**

- The draft proposes one from what the system declares (`bounded_agent/draft_comparison.py`), using the recent
  events it already reads. Each control's exact target, split at `/`, `>`, commas and spaces, names values; the
  event fields that hold them in the recent allowed events are the units' first fields, and the event types that
  carry them their sources (at most four), the most flow-like first: the type whose events show the most parts of
  the controls' targets, a control the draft can't place included. The other fields those event types share
  follow, the most flow-like type's first, never one that tells nearly every event apart (at most six fields in
  all). A control stops the unit
  whose fields hold every part of its target; one whose target the events don't show, show in two fields, or whose
  kind acts on a service rather than on activity (`degrade`, `failover`, `repair`) stops nothing listed, and the
  draft says why. The mission is the system healthy, each function the capabilities list works while it is, and a
  counter whose labels name a unit field makes an approved unit suspicious again when it spikes. The units the
  recent events show (at most 50) are its approved units.
- It is written beside the draft as `comparison.draft.json`, with what it would have proposed on those events: for
  each unit, the least disruptive control that stops it. The reviewer's TODO list says whether one was drafted.
- `bounded-agent review` shows it as a part of its own and asks (`comparison`, default no; the hub has a box to tick).
  Only once the person confirms it does it go into the manifest (the comparison and each control's `stops`) and the
  reference (the baseline's `approved_units`), which are then checked and pinned with the rest; the drafted file is
  then removed. Declined, it stays out and is offered again at the next review.
- The review's comparison part now names the units' fields (it listed the units' configuration keys before).

**Checks.** `tests/program/test_drafted_comparison.py`: the notes system's routine activity drafts units, what each
control stops and why the others stop nothing, the mission, the functions, the anomaly and the approved units, and
what it would have proposed; with no activity nothing is drafted and a stale draft goes; once applied and pinned, a
helper the recent events never showed is suspicious and the destination's block is the one control that stops it;
the review shows it and adds it only when confirmed, and pins it with the manifest.

## Live checks (2026-12-04)

Run on the `fix-gaps` branch from the clone (`python -m bounded_agent`, the clone installed in its own `.venv`), with
the model the private settings name, within a cap of 60 model calls Person A set. Every request these checks raised
was left for a person: none was approved or rejected here, and each expired or was taken down with its lab. The labs
ran from `bounded-response-docker` at `main` (62ff785) and were taken down after.

### Model use

| Where | Calls | What for |
| --- | --- | --- |
| The sign-in app, its ambient sign-ins off, its instance in Approval only for the check | 8 | FIX-13 |
| The warehouse demo (`dev/demo.py up --fresh`) | 6 | FIX-15, FIX-16, FIX-18 |
| The portal, drafted from its live events | 0 | FIX-3 (the draft and the comparison call no model) |
| **In all** | **14 of 60** | |

### The checks

| Check | Outcome |
| --- | --- |
| FIX-13: the same client at another account while its request waits | Eight failed sign-ins as dana from `198.51.100.7` gave `block_client -> 198.51.100.7`, waiting (2 calls). Eight more as erin from the same client **joined** it with no model call; `bounded-agent requests` listed "1 flagged event(s) joined it since, by S1, on 198.51.100.7, erin" and said a rejection or an expiry analyzes them again |
| FIX-13: a rule the waiting analysis didn't cover | One failed sign-in as dana from each of five clients raised S2, which the analysis hadn't covered, so it was analyzed (2 calls), as D75 says |
| FIX-13: the request expires | At its expiry the incident said "the 1 flagged event(s) that joined block_client -> 198.51.100.7 are analyzed again together: it was not answered in time", and one analysis ran. Its first Response call hung about nine minutes and ended `model_unavailable`; the flag was kept and tried again 30 s later, and that analysis ended with trusted code's `rate_limit_logins -> 198.51.100.7` (4 calls) |
| FIX-15: its own control events | After the automatic `restrict_network_flow`, the watch said "Bounded Response's own 14 control and probe event(s) are left out". The next analysis's listing named those 14 events in `made_by_bounded_response`, and its proposal's techniques were the flags' own (T1036.005, T1078, T1041, T1048, T1567, T1005, T1119, T1030): no T1685 from its own `control_changed` |
| FIX-16: activity while an undo waits | `exfil`'s restriction ran automatically and was verified, its follow-up found it contained, and its undo was offered after 72 quiet seconds. `stager`, sent while that undo waited, opened an incident of its own beside the restore incident, under its own title, and the undo stayed offered until it expired unanswered |
| FIX-18: the map's labels | On the live dashboard, "helper's archive flow restricted" sat in three lines between Workstation 07 and the Gateway, clear of both |
| FIX-3: the portal, drafted from its live events | The drafted comparison put `block_partner_destination` and `revoke_reporting_key` on the same event fields as the shipped manifest (`detail.destination`, `detail.key`). `restrict_helper_flow` stopped nothing listed, because no recent event showed `share-helper`, and `set_read_only` stopped nothing, because it is a `degrade`. Applied and pinned in a scratch lock, it found nothing suspicious in the routine work; after `attack rogue-upload`, the helper's uploads were the one suspicious unit and the destination block was the one control that stopped them |

Not checked live: FIX-4 (no app was attached through an adapter in this round; its checks are the offline suite's and
the system check's), FIX-14, FIX-17 and FIX-13's rejection path, which need a person's rejection or approval.

### What the checks found

- **The draft dropped the field that told a flow apart** (FIX-3, fixed here). On the portal, the units' six fields
  were filled from the sign-in-like `document_access` events first, so `sync_upload`'s `process` was left out, and
  the helper's rogue uploads would have looked like the approved sync. The draft now ranks the event types by how
  many parts of the controls' targets their events show (a control it can't place included) and takes the most
  flow-like type's shared fields first; the units then carried `process`, and the check above passed.
- **A drafted comparison is heavier than a written one where the draft can't place a target.** The shipped portal
  manifest would restrict the helper's flow (rank 1); the drafted one, which never saw `share-helper`, proposed the
  destination block (rank 3). The review shows which controls stop nothing listed and why, so a reviewer can add the
  rest.
- The Response agent's reply was refused twice for its shape (more than eight open questions on the warehouse; a
  plan step's target that the evidence doesn't name on the sign-in app), and trusted code proposed instead (D46).
  This is the model's output, not a FIX regression.
- The clone's old `runtime/` folder still fails its records' seal check (`dev/check_setup.py`), as the demo's
  rehearsals found; `dev/demo.py up --fresh` avoided it.
