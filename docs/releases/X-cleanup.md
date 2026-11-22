# Section X: clean up the repository, verification record

Section X (decision D42) changes words, files and folders, not behavior. It was built on the branch
`cleanup`, from `main` at `caee620` (section Q's merge), on 2026-11-22. The choices were Person A's, made
before it was built.

## What changed

| Task | Change |
| --- | --- |
| X1, X2 | One [glossary](../reference/glossary.md), and its words in the docs, the command, the dashboard, the hub, the installers, the model's instructions and the comments |
| X3 | One [index](../README.md), one doc for each part of the loop, reference pages, and `AGENTS.md` with the rules alone |
| X4 | Dead code removed; `tools/` is `dev/` |
| X5 | LF line endings everywhere; ruff as a development-only linter |
| X6 | Tests in folders by area, shared helpers in `tests/support/` |

## What stayed the same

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

## Seen, and left as they are

The docs follow the code, and this section fixes no behavior. These are for a later task:

1. **A run longer than what the system retains can't be analyzed.** Found live: the sign-in app's run held
   2,914 events, more than the 1,024 it keeps, so each new sign-in dropped an old one. The capture's
   `first_retained` moved, `extends` (`integrations/contract/evidence.py`) called the evidence stale, and
   every analysis stopped with `stale_evidence` after one model call. A new run (`signin.py reset`) ended it.
   An instance that runs for hours on a busy system reaches this.
2. **`bounded-agent requests` says "No instance is running."** when the only instance is disabled, after the
   line that says it is disabled (`bounded_agent/terminal.py`, `requests`).
3. `POL-WH-RESPONSE` says that analyses run only while the dashboard is open. That is true from a clone, and
   not for an attached system (`analyze_headless`). It is a reviewed policy's text, so only its words changed.
4. `overrides.toml` requires `trace_directory`, which nothing reads.
5. The lab repository links to `docs/warehouse-integration.md` in `warehouse/README.md` (line 49). That page
   is now `docs/systems/warehouse.md`. The lab's README should follow at its next release.

## Live run

On 2026-11-22, on the sign-in app, with the wheel that `install/install.ps1` built from this branch: 11 of
25 model calls (Person A's cap). The app was already attached and pinned, so the upgrade was checked, not a
first attach.

| Step | Outcome |
| --- | --- |
| Install over the running 4.0.0 | Passed. The installer stopped the instance, installed and started it again; the store (schema 6), the local lock's pin and the tokens were kept; `bounded-agent check signin`: every line `[ OK ]` |
| Eight failed sign-ins from `198.51.100.7`, first try | Flagged (S1) and analyzed twice; both stopped with `stale_evidence` (finding 1 above). **2 calls** |
| The same, after `signin.py reset` | Flagged; *needs_review*; `rate_limit_logins` on `198.51.100.7` proposed; *automatic*, all 15 checks passed; applied and verified; the follow-up found it contained, and the incident closed. **4 calls** |
| Three more clients, seven failures each | `disable_account` on `dana` proposed and judged to need approval; the next flags moved it to the inbox and were analyzed while it waited. The Response agent's reply in that analysis was refused by its checks (a step at a target the evidence doesn't name), as designed. **5 calls** |
| `requests`, `status`, `list` | Named the request, why it needs a person, its evidence and its expiry |
| `disable signin`, `enable signin` | The request expired with the reason; `status` and `list` said disabled; `enable` went on and said nothing was lost |

**Not checked live:** a first attach and review with the new wheel, a mapping, an approval, a rejection with
its re-think, and an undo. The request waited for Person A, who didn't answer it in this session, so it was
left to expire. Each is covered offline (`tests/systems/test_loop.py`, `tests/webapp/test_rethink.py`,
`tests/program/test_mapping_attach.py`, `tests/program/test_review.py`).
