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

The docs follow the code. These are for a later task:

1. `POL-WH-RESPONSE` says that analyses run only while the dashboard is open. That is true from a clone, and
   not for an attached system (`analyze_headless`). It is a reviewed policy's text, so only its words changed.
2. `overrides.toml` requires `trace_directory`, which nothing reads.
3. `product/approvals.py` and the page call the request's record `approval_request`; the glossary's word is
   request. It is a JSON key, so it stays.
4. The lab repository links to `docs/warehouse-integration.md` in `warehouse/README.md` (line 49). That page
   is now `docs/systems/warehouse.md`. The lab's README should follow at its next release.

## Live run

Not run yet. It is planned within 25 model calls, with the wheel built from this branch, on the sign-in app:
attach by its label, review, an automatic rate limit and its follow-up, a rejection with a re-think, an
undo, and disable and enable.
