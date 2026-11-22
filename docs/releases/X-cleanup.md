# Section X: clean up the repository, verification record

Section X (decision D42) changes words, files and folders. X1 to X7 change no behavior; X8 fixes the bugs that
they and a review of every doc found, and does ([found and fixed](#found-and-fixed), decision D45). It was
built on the branch `cleanup`, from `main` at `caee620` (section Q's merge), on 2026-11-22. The choices were
Person A's, made before it was built.

## What changed

| Task | Change |
| --- | --- |
| X1, X2 | One [glossary](../reference/glossary.md), and its words in the docs, the command, the dashboard, the hub, the installers, the model's instructions and the comments |
| X3 | One [index](../README.md), one doc for each part of the loop, reference pages, and `AGENTS.md` with the rules alone |
| X4 | Dead code removed; `tools/` is `dev/` |
| X5 | LF line endings everywhere; ruff as a development-only linter |
| X6 | Tests in folders by area, shared helpers in `tests/support/` |

## What stayed the same in X1 to X7

- **Every name code, a file, a route, a store or another repository uses.** JSON keys (`candidates`,
  `alternatives`, `paused`), stored values, routes, settings, modules, the command and the package.
- **Every test.** 1,613 passed before, and the same 1,613 pass after, with only their imports, paths and
  expected wording changed. One assertion went with the function it checked (`pausing.state_text`). New tests
  were added: the docs and the words.
- **Every rule, limit, target, tier and review date** in the reviewed data. A comparison of each JSON file
  before and after shows changes only in `instructions`, `title`, `summary`, `label`, `uncertainties`,
  `constraints`, `limitations` and `reviewed_on`.
- **`contract_kit/` and the vendored lab files**, byte for byte.

## Offline verification

| Check | Result |
| --- | --- |
| Offline suite on `caee620`, before | 1,613 passed, 93 seconds |
| After LF line endings (X5) | 1,613 passed |
| After dead code and `dev/` (X4) | 1,613 passed |
| After tests in folders (X6) | 1,613 passed, 90 seconds |
| After the words in the program (X2) | 1,613 passed |
| After the docs, with two new test files (X3) | 1,874 passed: the same 1,613, and 261 new checks of the docs and the words |
| The code's structure, before and after | Compared as syntax trees with sentences and docstrings left out: no difference in any module but the removals X4 names, the pinned policy digest, and `terminal.stage_words`, which shows a disabled instance's stage as *disabled*, and the `list` table, whose column is now *INSTANCE* |
| `ruff check .` | All checks passed |
| The dashboard's JavaScript tests | 14 passed |
| The wheel, built from a copy of the tree and installed | `tests/program/test_install.py` |
| After the long-run fix (X8a) | 1,895 passed: 21 new tests, none changed |
| After the other fixes (X8b to X8d) | 1,900 passed: 5 more. One expectation changed: the setup check no longer has a line for the MCP URL |
| After the fixes the live run found (X8e) | 1,903 passed: 3 more |

## Words that retired

The glossary lists them: [retired words](../reference/glossary.md#retired-words).
`tests/repository/test_terms.py` keeps them out of the docs, the command, the dashboard and the hub.

## `AGENTS.md`, rule by rule

Every rule of the old file is in the new one, with the same meaning and the glossary's words. Three lines
differ in substance, each on purpose:

| Rule | Before | After |
| --- | --- | --- |
| What execution may change | "the synthetic reporting simulation, the local Docker lab, or another ..." | The reporting simulation is gone since the MVP (D10), so it isn't named |
| Exceptions to two-person review | Sections M, N, O and Q17–Q28 | The same, and section X (D25's note for it) |
| Implementation preferences | — | One more: use the glossary's words |

The module table moved to [layout.md](../reference/layout.md), which a test keeps complete.

## Found and fixed

X1 to X7 listed what they found and fixed none of it, because the docs followed the code. X8 fixes it, with
what a review of every doc against the code found after them. Gaps in functionality, which aren't bugs, are
in the [checklist](../../CHECKLIST.md#z-reliability-and-safety-gaps).

**A long run (D45).** Found live: the sign-in app's run held 2,914 events, more than the 1,024 it keeps, so
each new sign-in pushed an old one out, and every analysis stopped with `stale_evidence` after one model call.
Reproduced offline, it was wider than that:

| On a run | Before | Now |
| --- | --- | --- |
| Longer than the system's log | Each analysis was stale, or the Response agent refused incomplete evidence | Analyzed. With part of the window held, the request says so and needs approval |
| Older than 60 minutes | A control was proposed, declined as automatic, and every approval refused (*evidence changed*) | Automatic within the limits, or approved |
| Whose control event left the log | Its undo was refused (`inconclusive_evidence_incomplete`), and the control no longer counted as Bounded Response's own | Undone, when the system still names that event as the control's last change |
| Longer than 1,100 events held | The capture held the oldest ones, and was always incomplete | The capture holds the newest ones |

An event that the system couldn't record, a missing sequence or a captured event that changed still refuses
every control. The rule is in [investigation.md](../parts/investigation.md#on-a-long-run), the decision in
[0002](../decisions/0002-autonomy-policy.md) (seventh amendment), the threat is T45, and the tests are
`tests/contract/test_long_runs.py`. No existing test changed. With it, a request within the automatic limits
that a check declined says which check, in the terminal, the inbox and the hub: they gave the gate's reason.

**The rest.**

| Found | Fixed |
| --- | --- |
| `requests` said *No instance is running.* when the only instance was disabled, and `approve` said its ID was answered, replaced or expired | Each names the instance's state, and nothing after it |
| `POL-WH-RESPONSE` said that analyses run only while a dashboard is open, so an operator is always watching | The sentence says what `analyze_headless` changes. Pinned again ([0002](../decisions/0002-autonomy-policy.md), eighth amendment) |
| `overrides.toml` had to hold `trace_directory` and `mcp_server_url`, which nothing used | Both are retired: an old file that has them loads, and setup no longer writes them |
| The lab's `warehouse/README.md` (line 49) links to `docs/warehouse-integration.md`, which moved | A short page there leads to `docs/systems/warehouse.md`, until the lab's README follows |
| The Proposal card said *all six options* for every system | *All options* |
| `check` said *model calls per stage* | *per agent in an analysis* |
| A drafted control's label kept the system's period (*disable one demo account.*) | The draft drops it |
| `bounded-agent follow ... > file` wrote nothing until it ended, and a character the file's encoding lacks would stop it | Each line is written as it is printed, such a character escaped |
| A refusal of a plan's step didn't say which targets were possible | It names them |
| A request on the Proposal card that expired, that the system changed under, or that was withdrawn stayed `approval` in the store until a restart (found in the live run below) | Its record says *expired* or *cleared*, and why, as the inbox's do |

**Docs that didn't match the code**, corrected:

- *Response*: a pick that the checks refuse gets no correction (only a citation does), and a manifest with no
  comparison still offers targeted controls. The *attach guide* said the same.
- *Agent contract*: `dropped_events` counts events that the system no longer holds too, as `contract_kit`
  reports it. The text said only those it could not record. No schema changed.
- *Warehouse lab*: the connector's whole-run limit wasn't written down.

Every other guide, part doc, reference page, system page and README was read against the code and stands.
`docs/guides/demo.md` names the lab's `warehouse-v3.2.0` tag, which the lab's open release (O15d) will publish.

## Live run

On 2026-11-22, on the sign-in app, with the wheel that `install/install.ps1` built from this branch: 11 of
25 model calls (Person A's cap). The app was already attached and pinned, so the upgrade was checked, not a
first attach.

| Step | Outcome |
| --- | --- |
| Install over the running 4.0.0 | Passed. The installer stopped the instance, installed and started it again; the store (schema 6), the local lock's pin and the tokens were kept; `bounded-agent check signin`: every line `[ OK ]` |
| Eight failed sign-ins from `198.51.100.7`, first try | Flagged (S1) and analyzed twice; both stopped with `stale_evidence` (the long run above, fixed since). **2 calls** |
| The same, after `signin.py reset` | Flagged; *needs_review*; `rate_limit_logins` on `198.51.100.7` proposed; *automatic*, all 15 checks passed; applied and verified; the follow-up found it contained, and the incident closed. **4 calls** |
| Three more clients, seven failures each | `disable_account` on `dana` proposed and judged to need approval; the next flags moved it to the inbox and were analyzed while it waited. The Response agent's reply in that analysis was refused by its checks (a step at a target the evidence doesn't name), as designed. **5 calls** |
| `requests`, `status`, `list` | Named the request, why it needs a person, its evidence and its expiry |
| `disable signin`, `enable signin` | The request expired with the reason; `status` and `list` said disabled; `enable` went on and said nothing was lost |

**Not checked live:** a first attach and review with the new wheel, a mapping, an approval, a rejection with
its re-think, and an undo. The request waited for Person A, who didn't answer it in this session, so it was
left to expire. Each is covered offline (`tests/systems/test_loop.py`, `tests/webapp/test_rethink.py`,
`tests/program/test_mapping_attach.py`, `tests/program/test_review.py`).

### The fixes (X8e)

The same day, on the same app and install, without resetting its run: 15 more model calls, so **26 in all. That
is one over the cap of 25**, which Person A then raised to 30. The overrun: after an analysis whose reply the
checks refused, the instance was disabled to stop its retry; enabled again, it went on from the flag it had
kept, as it should, and analyzed it.

| Step | Outcome |
| --- | --- |
| Install over the running instance, twice | Passed. The `overrides.toml` with both retired keys loads; `check signin`: every line `[ OK ]`, *per agent in an analysis* |
| Eight failed sign-ins from `198.51.100.7`, on a run about 70 minutes old (844 events) | Flagged and analyzed, with the whole window held; *automatic*, every check passed; applied and verified; the follow-up found it contained. **4 calls** |
| The same from `198.51.100.30`, on a run of 1,420 events, with the app's log full and each sign-in pushing one out | The first analysis stopped: the model's reply didn't compare every other option, twice. The retry wasn't stale: whole window, `rate_limit_logins` proposed, within the automatic limits, and waiting because `198.51.100.7` was still in the hour's evidence. `requests` gave that reason. **6 calls** |
| The same from `198.51.100.31`, after a restart at event 1,789 | The first analysis stopped: the reply cited neither the policy nor the baseline, twice. The next proposed a plan of the model's own, which needs approval the first time. **5 calls** |
| `requests` while the instance was disabled | *signin: disabled, so nothing waits*, and nothing after it |
| `follow signin --no-ask > file` | Each line written as it came |
| Both requests | Expired with no decision: the audit journal has no answer to either. The second's record says *expired*, and why (fixed after the first, whose record still said `approval`) |

**Not checked live:** an approval and an undo on a long run (both waited for Person A, and no answer reached the
instance), and a window only part of which is held (the app's log reached back more than an hour).
`tests/contract/test_long_runs.py` covers each.

Found, and in the checklist: a refused reply leaves no proposal (Z1a; two of these five analyses), and a
client already limited and contained keeps the next one from being limited automatically for the rest of the
hour (Z5f).
