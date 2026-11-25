# Section T: attack knowledge, verification record

Bounded Response reads a vetted subset of MITRE ATT&CK and D3FEND, tags what it flags with the techniques it is
consistent with, says what each option counters, and works out plans of the operations a system declares that
counter what was seen. Built on the branch `techniques`, from `main` at `1e07f57` (section U's merge), on
2026-11-24, with the lab's part on the lab branch `techniques` (from the lab's `connect`, with its `attach` merged
in). Person A made the choices before it was built (decisions D50 to D52) and approves it alone.

## What changed

| Task | Change |
| --- | --- |
| T1 | ATT&CK Enterprise 20.1 (48 techniques) and D3FEND 1.6.0 (116, and D3FEND's own mapping), trimmed by `dev/attack_knowledge.py` into `reference/attack/` and pinned by the digest of its `SOURCE.json`; each action kind's D3FEND techniques, and reviewed additions |
| T2 | Every rule, counted series and limit of the warehouse, the portal and the sign-in app lists its techniques, or none; the log line, the incident, the Evidence tab and the decision record carry them; [coverage](../systems/coverage.md); the warehouse's reference 0.9.0 |
| T7 | Standard rules S2 (a sign-in that works after failures), S3 (one account from many addresses) and S4 (one client's refused web requests) |
| T3 | The read-only tool `get_technique`; the Investigation agent reads the tagged techniques and may name hypotheses, kept apart from tags |
| T4 | Each action's `d3fend`; beside the comparison, what each option counters, in part or leaves open; the card's *Techniques* column |
| T8 | Plans trusted code works out (lighter steps together, each target, a further step), proposed only as the Response agent's own option, which always waits for you the first time; recommendations naming D3FEND; the inbox, terminal and hub say what a request counters |
| T9 | Agent contract 1.3.0: `block_client`, `end_sessions`, `reset_credential`, `quarantine_file`, each targeted, reversible and approval-only; the kit's `end` for a control a system ends itself; signin 1.1.0 and portal 1.1.0 |
| T5 | Warehouse 3.3.0's `masquerade` (MX-11), portal 1.1.0's `tainted-upload` (PRT-08) and `path-probe` (PRT-09), the sign-in app's `attack --succeed` and `spread`; the sign-in app's rows in the scorecard (SGN-01 to SGN-03) |
| T6 | Threats T28, T29, T48 and T49; the part doc [attack knowledge](../parts/attack-knowledge.md); the action catalog, the demo script and guide, `AGENTS.md`'s safety boundary; this record |

No tier, automatic limit, review date or Policy Gate check changed for an existing action, and trusted code's own
pick (D46) reads no technique.

## Settled while building

| The plan said | Built, and why |
| --- | --- |
| Ending sessions and a reset have no reversal | Each has one: `end_sessions` holds sign-ins for a while and is lifted, a reset is cancelled or ends when the person sets new credentials. Every control can still be undone (D47) |
| Tags count from the rules | And from counted series and reviewed limits, so an anomaly carries them too |
| D3FEND's mapping says what counters what | Its inferred mapping is broad and misses what an action plainly does (a rate limit and brute force). Reviewed additions, each with why, fill that in, and are shown as reviewed |
| A tag per flag | A rule lists what it is consistent with; S1 names the parent T1110, and the Investigation agent may narrow it as a hypothesis |
| The contract kit as it was | `end()`: a system ends a control by its own act with a `control_changed` event and a reason, as an expiry does |
| A recommendation's shape is checked | Found live: one malformed recommendation cost a whole reply. Its operation is made a name, its why cut, a wrong D3FEND ID dropped |
| Y10, citations trusted code knows | Found live again here; done: trusted code adds the policy and baseline it checked, and the trace says so |
| No contract answer names a secret | The sign-in app's first change-of-password event was named for a password, which the system check refuses; it is `credential_change` |

## Offline verification

| Check | Result |
| --- | --- |
| Offline suite on `main` (`1e07f57`), before | 2,210 passed (with T1's tests) |
| After T2, T7, T3, T4 and T8, T9a, T9 and T5 | 2,218, 2,224, 2,230, 2,241, 2,248, 2,255 passed |
| After T6 and the live run's fixes | 2,257 passed, nothing deselected |
| `ruff check .`; the dashboard's Node tests | All checks passed; 24 passed |
| The scorecard, every row, scripted models | Every row right in both arms, the sign-in app's three included |
| `dev/attack_knowledge.py --check` and `--compare` | Intact; the copy is what the named releases give |

## The labs' checks

| App | `--in-process` | `--local` | Docker |
| --- | --- | --- | --- |
| signin 1.1.0 | All checks passed | All checks passed | All checks passed, with provisioned identities |
| portal 1.1.0 | All portal checks passed (examples recaptured) | All portal checks passed | All portal checks passed, with provisioned identities |
| warehouse 3.3.0 | Passed, `masquerade` included | Passed | Passed, the agent-contract profile included |

The Docker runs used Compose projects of their own and identities made for the run, so no running demo project
and no private folder was touched.

## Live verification

Cap 60 calls, 46 used, model as configured in the private settings. Every run was in process, on the vendored labs:
nothing in Docker and no attached system was reached.

| Run | Calls | Outcome |
| --- | --- | --- |
| The scorecard: SGN-01 to SGN-03, MX-11, PRT-08, PRT-09 | 22 | 11 of 12 picks right. MX-11 and PRT-09: the Response reply was refused for one malformed recommendation. SGN-03 and one arm of SGN-01 and SGN-02: trusted code answered after a reply left out the policy and baseline citations; SGN-02's arm then picked a rate limit, which leaves the account's use open |
| A traced run of MX-11 and SGN-03 | 5 | Found both causes |
| The fixes: recommendations normalized; trusted code cites the policy and baseline it checked (Y10) | 0 | |
| The scorecard again: SGN-02, SGN-03, MX-11, PRT-09 | 17 | 8 of 8 right, no reply refused. MX-11 and PRT-09: continued monitoring, with executable allowlisting and inbound traffic filtering named as missing |
| A traced run of SGN-02 | 2 | The model proposed PLAN-1, which trusted code worked out: `block_client 198.51.100.7`, then `end_sessions dana`, as its own option; the Policy Gate made it wait for a person |

Not checked live: an approval of a worked-out plan's later step, and the new kinds on the Docker sign-in app with an
attached instance. Both run offline (`tests/systems/test_signin_kinds.py`).
