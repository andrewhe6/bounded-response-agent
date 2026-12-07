# CLAUDE.md

@AGENTS.md

## Notes for Claude Code

[AGENTS.md](AGENTS.md), imported above, holds the project's rules. These notes only add what a Claude
Code session needs to work here; where they seem to differ, AGENTS.md wins.

### Before a task

- Read the area of [CHECKLIST.md](CHECKLIST.md) that the branch works on (its tasks are named by area,
  such as `RUN-1`), and the docs the task touches ([docs/README.md](docs/README.md) is the index). Read the
  checklist by heading or line range, not whole. What is built, and where each old task ID went, is in
  [docs/releases/README.md](docs/releases/README.md).
- Write with the words of [docs/reference/glossary.md](docs/reference/glossary.md).
- The checklist is the plan of record. Tick a task's boxes in the commit that completes it, and add
  an evidence link (pull request, release or doc) on the task line.
- Ask before anything outward-facing: pushing, opening or merging a pull request, tagging, creating a
  release, live model calls. Approval for one of them doesn't carry over to the next task.

### Commands

The examples are for Windows PowerShell; on bash use `.venv/bin/python`.
[docs/reference/commands.md](docs/reference/commands.md) lists every `bounded-agent` command.

| What | Command |
| --- | --- |
| Offline suite (about 3 minutes, nothing deselected) | `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider` |
| One test file | `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider tests\core\test_autonomy.py` |
| The linter | `.venv\Scripts\python.exe -m ruff check .` |
| The type checker (CODE-1): strict for the gate, the grants, the automatic checks, the operations journal, the chains and a system's standing | `.venv\Scripts\python.exe -m mypy` (its configuration is in `pyproject.toml`, held by `tests\repository\test_types.py`) |
| Branch coverage of the suite (CODE-2): by area, and every deciding line and branch run or explained | `.venv\Scripts\python.exe dev\branch_coverage.py` (runs the suite under coverage.py); `--report` reports the last run, `--html` writes pages; all in the ignored `build\coverage\` |
| The suite on Linux (CODE-3), with Docker | `.venv\Scripts\python.exe dev\linux_suite.py` (a throwaway `python:3.14` image, no network for the suite, uid 1000); words after `--` go to pytest |
| The release gate (SHIP-3, D62): every local check a release needs, stopping at the first failure | `.venv\Scripts\python.exe dev\release_check.py` (the suite once, under coverage.py, and its coverage; ruff; the types; the lock, its audit, the wheel installed in a scratch folder); `--linux` adds the suite on Linux; `--browser` the browser checks, which must run (DASH-1); `--labs ..\bounded-response-docker` adds each lab's tests and `verify.py` in process and `--local`; `--docker` adds each lab in Docker as its own project, taken down after (where another program holds 8767, set `$env:LAB_CONSOLE_PORT = "8768"` first) |
| The `bounded-agent` command in the clone | `.venv\Scripts\python.exe -m pip install -e .`, then `bounded-agent ...` |
| Setup check from a clone, without or with the lab | `.venv\Scripts\python.exe dev\check_setup.py --no-lab` |
| Warehouse lab and an instance together | `.venv\Scripts\python.exe dev\demo.py up`, then `status` and `down`; `up --fresh` gives the instance a new runtime folder, so no earlier run's decisions carry over |
| The dashboard preview, for working on the page (DASH-12): the vendored warehouse lab in process, scripted agents, no Docker or model | `.venv\Scripts\python.exe dev\preview.py` (the page on 8790, its lab console on 8791; a static change shows on reload, a Python one needs a restart), `... stop` |
| Attach, then let it act | `bounded-agent attach --yes`, `bounded-agent review <system>` |
| Build the release wheel, from a copy of the tree | as `tests/program/test_install.py` does: `setuptools.build_meta.build_wheel` in the copy (it writes beside its sources); `powershell -ExecutionPolicy ByPass -File install\install.ps1 <wheel>` installs it with uv, and with no wheel named it builds and installs this clone; `uv tool uninstall bounded-response-agent` removes it |
| A vendored copy of the contract kit | `.venv\Scripts\python.exe dev\vendor_kit.py --check <folder>` |
| The skills' digests (D66): check them, or write them and the pin after a reviewed edit | `.venv\Scripts\python.exe dev\skills.py`, `... --write` |
| The vetted ATT&CK and D3FEND subset, and each system's technique coverage | `.venv\Scripts\python.exe dev\attack_knowledge.py --check` (`--refresh` trims it again, then pin `SOURCE_SHA256`); `.venv\Scripts\python.exe dev\coverage.py` |
| The dependency lock (H3): write it (reads the index), check it offline, audit it (reads the advisory database; a vulnerability with a fix holds a release) | `.venv\Scripts\python.exe dev\lock.py`, `... --check`, `... --audit`; a clone installs it with `uv pip install --python .venv\Scripts\python.exe --require-hashes -r config\requirements.lock` |
| A release's files (TRUST-3): the wheel, the installers, the lock, the bill of materials and `SHA256SUMS`, from one commit | `.venv\Scripts\python.exe dev\release_assets.py v<version> --sign` (into the ignored `build\release\`; it uploads nothing); `dev\sbom.py --check` reads the lock into the bill of materials; [releasing.md](docs/reference/releasing.md) |
| The release key (TRUST-2, D77): Person A makes and pins it at a terminal (a passphrase prompt); check the pins, verify a release | `.venv\Scripts\python.exe dev\release_sign.py --new-key`, then `--pin` (Person A's steps); `... --check`; `... --verify <folder>`. The key stays in the private folder; never print or copy it |
| The scorecard (fake models, or live with a cap) | `.venv\Scripts\python.exe dev\scorecard.py`, `... --live --cap N --rows MX-02,PRT-05`; `--injection` for the prompt-injection rows (H1), `--aliases` with the model reading aliases (H2b) |
| Stage times (SPEED-1): each stage's median and slowest on the vendored labs, scripted or live | `.venv\Scripts\python.exe dev\timing.py`, `... --runs 5 --delay 2.5`, `... --live --cap N --scenarios MX-02,SGN-01` |
| The resilience runs (live only) | `.venv\Scripts\python.exe dev\resilience.py --fault before\|after\|lost <system>` |
| The warehouse lab's own checks, from `bounded-response-docker\warehouse` | `python verify.py --in-process`, `python verify.py --local`, and in Docker `docker compose exec orders python verify.py` (with `--profile agent-contract` on `up`, it checks the adapter's reads too) |
| The portal's, from `bounded-response-docker\portal` | `python verify.py --in-process` (both identity modes; `--capture` rewrites its examples), `python verify.py --local`, and in Docker `docker compose exec portal-api python verify.py` |
| The sign-in app's and the SSH host's, from `bounded-response-docker\signin` and `\authlog` | `python verify.py --in-process`, `python verify.py --local`, and in Docker `docker compose exec signin python verify.py` (or `bastion`) |
| The range's, from `bounded-response-docker\range` | `python verify.py --in-process`, `python verify.py --local`, and in Docker `docker compose exec range python verify.py` (its control checks need the identities attach provisions); `docker compose exec range python range_app.py console` prints its console's link |

Node is optional: when it is installed, the suite also checks the dashboard's ES modules and runs
the tests in `tests/js/`. Playwright is too (DASH-1): with it and its Chromium
(`.venv\Scripts\python.exe -m playwright install chromium`), the suite drives the dashboard and the hub in
`tests/browser/`; `dev\release_check.py --browser` requires them.

### Where things are

- [docs/reference/layout.md](docs/reference/layout.md) names every module. Generic code is in
  `product/`; everything that knows the warehouse lab is in `integrations/warehouse/`, next to its
  vendored contract. The reviewed reference, baseline and policy are in `reference/`, and their digests
  are pinned in code: an edit to the policy needs the pinned digest updated in the same commit, with a
  test that recomputes it. Shipped manifests are pinned in `manifests/lock.json` the same way.
- The lab is a separate clone of `bounded-response-docker`, pinned at a `warehouse-v*` tag. The tests
  run a vendored copy (`tests/fixtures/warehouse_lab/`, with `SOURCE.json` hashes) in process, so they
  need neither Docker nor the clone. Never edit a vendored file or `contract_kit/` for wording: their
  bytes are hashed, and the lab vendors the kit.
- Private settings and the model key live outside the repository, in the private folder
  (`~/.bounded-response-conf/`, or the folder `BRA_CONFIG_DIR` names). Never print, copy or commit them;
  `dev/check_setup.py` checks them without printing the key. Tests never read them.
- Runtime state (`runtime/agent.sqlite3`, the JSONL journals, or the folder `BRA_RUNTIME_DIR` names) is
  ignored by git and never committed. An attached system's instance keeps it in
  `~/.bounded-response-runtime/<system>/` (or under `BRA_RUNTIME_ROOT`), and its settings, tokens and
  local manifest in `~/.bounded-response-conf/systems/<system>/`.

### Working habits that fit this repository

- Run the whole offline suite before every commit and report the count; run the lab's `verify.py`
  in all three modes for any lab change. There is no CI to catch what is skipped (D12): never add a
  workflow.
- Keep model-visible text honest about what the program can do; scenario names, labels and expected
  answers stay out of evidence, prompts and traces.
- Write commit messages and pull request descriptions without AI-tool attribution lines.
- Live model calls need the user's explicit go-ahead and a cap; record each live check, its model
  usage and its real outcome under `docs/releases/`.
