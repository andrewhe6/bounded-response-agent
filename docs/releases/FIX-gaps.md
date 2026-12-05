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
