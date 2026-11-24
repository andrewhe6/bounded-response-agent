# Section Z: reliability and safety gaps, verification record

Section Z closes the gaps that section X's review of every doc against the code found. It was built on the branch
`reliability`, from `main` at `a1bfabd` (section X's merge), on 2026-11-23 and 2026-11-24. Person A made the choices
before it was built (decisions D46 to D48). Agent pull request #21.

## What changed

| Task | Change |
| --- | --- |
| Z1a | A reply of the Response agent that can't be used is answered by trusted code, for approval |
| Z1b | A model that can't be reached keeps the flags and is tried again after a growing pause, until they leave the window |
| Z1c | Declined: with no model, nothing is proposed, and a line says why |
| Z1d | What expired unanswered, an undo included, is listed until it is dismissed |
| Z2 | Everything a dashboard does works from the terminal; the hub switches the mode, chooses, analyzes, maps and asks for an undo |
| Z3 | `/mcp` needs the instance's local API token |
| Z4 | The undo of each control in effect, its own or applied outside, a temporary one early included |
| Z5a | The warehouse connector judges the window, as the contract connector does |
| Z5b, Z5e | `[watch] window_minutes`; event IDs of six to twelve digits, the manifests pinned again |
| Z5c, Z5f | The run's approved changes and counts, and activity already answered, carried over and frozen into the capture |
| Z5d | Options reviewed against the whole run's flows |

No action, limit, target, tier, rule or review date changed.

## Found and fixed on the way

| Found | Fixed |
| --- | --- |
| The option an operator chose, and the fixed order after a rejection, skipped the Policy Gate, so a protected target wasn't denied there | Each is its own request, judged like any other; an approval on the card runs the gate again |
| Both kept the replaced option's values, gate result and operation ID, so a choice between targeted options could not be granted, and its repeat was not counted | Each has its own values and its own operation ID |
| A proposed undo or repair never expired: it stayed on the card, past its time, until an approval was refused | It expires, and is listed |
| Two controls of one targeted action were told apart by the action alone, so the older one, or one that ran out, showed as applied outside | Each target's own event is kept |
| An analysis asked for over fewer minutes than the window could act by itself on them | It never does |
| An event dated before the window but recorded inside it was left out of the window unnoticed | The window is incomplete, and nothing is eligible |
| A follow-up's contained finding is about its target alone, and another client flagged meanwhile got no analysis | Those flags are given back |
| A follow-up whose evidence couldn't be captured had no events, so it was contained | It is unchecked, and the incident stays open |
| Switching the watch wasn't audited | It is, and off applies only once recorded |
| `bounded-agent watch on` said that the watch was off until the next scan (found live) | It says that scanning goes on |

## Offline verification

| Check | Result |
| --- | --- |
| Offline suite on `main` (`a1bfabd`), before | 1,903 passed |
| After Z3 | 1,919 passed |
| After Z1a, Z1b, Z1d | 1,940, 1,951, 1,962 passed |
| After Z4, Z2 | 1,984, 2,010 passed |
| After Z5b and Z5e, Z5d, Z5c and Z5f, Z5a | 2,022, 2,025, 2,052, 2,069 passed |
| After the follow-up fixes of the review | 2,072 passed |
| After the fix the live run found, and this record | 2,073 passed |
| After the checklist cleanup and decision 0005 | 2,074 passed |
| `ruff check .` | All checks passed |
| The warehouse lab's `verify.py` (no lab change), from its branch `attach` | Passed in process, with `--local` and in Docker |
| The warehouse connector reading the lab in Docker (no model, no control) | The run whole, the scan complete, the capture current with what is carried over |

Tests whose expectation changed, each on purpose: a refused reply is answered by trusted code (`test_gate.py`,
`test_options.py`, `test_warehouse_analysis.py`); a model that can't be reached is tried again, and one that answers
badly is tried once more and then says so (`test_warehouse_watch.py`); an undo of a control someone else changed since
is listed as theirs (`test_long_runs.py`); two audit entries also name their source (`test_anomaly.py`,
`test_autonomy.py`); and a fake capture takes what is carried over (`test_dashboard_watch.py`).

## Live verification

The sign-in app in Docker (the lab's branch `attach`; its `verify.py` passed), attached on 2026-11-22 from its draft, and
this branch's wheel, built and installed with `install/install.ps1`. Model `gpt-6-luna`. Cap 15 calls, 15 used.

| Step | Calls | Outcome |
| --- | --- | --- |
| The app's own `verify.py` made 5 failed sign-ins from 198.51.100.6 | 3 | Flagged (S1), analyzed, limited automatically, verified |
| Follow-up | 1 | Contained |
| `/mcp` over HTTP with no token, a wrong one, the page's, and another origin; then with the local API token | 0 | 403 each; then 200, with audit entries |
| The limit ran out; 8 failed sign-ins from 198.51.100.44 | 3 | Limited automatically: the comparison left out 198.51.100.6 as answered (Z5f). Before section Z this waited for approval |
| Follow-up | 1 | Contained |
| `undo signin`, `undo signin sgn-000108`: the limit lifted early | 0 | Proposed, approved exactly (`bounded-agent approve`, typed by the coding agent on Person A's answer; the audit has it), restored and verified |
| Its follow-up | 1 | Ran; the incident had already closed as restored, so its finding is only in the log |
| The hub's page and list; the mode to Approval only and back from the hub; the watch off and on from the terminal | 0 | Each applied, audited with its source |
| 7 failed sign-ins as carol from each of three clients | 3 | The Response agent's reply was refused (it cited neither the policy nor the baseline, after one correction), and **trusted code proposed** disabling carol, the one option that stops all three, for approval (Z1a) |
| More flags while that waited | 3 | The request moved to the inbox; the Response agent proposed the same, for approval |
| `choose signin`, then the limit on one client | 0 | The other options listed; the chosen one is its own request, with its own values, waiting; a target the evidence doesn't name was refused |
| The instance stopped and started | 0 | Two requests listed as expired unanswered, then dismissed |

Not checked live: an outage of the model (tested offline with a client that fails), a control applied outside, a run longer
than an hour on the warehouse, and the mapping from the terminal.
