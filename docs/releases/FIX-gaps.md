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
