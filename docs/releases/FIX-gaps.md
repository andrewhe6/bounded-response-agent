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
