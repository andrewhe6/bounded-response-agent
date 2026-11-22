# CLAUDE.md

@AGENTS.md

## Notes for Claude Code

[AGENTS.md](AGENTS.md), imported above, holds the project's rules. These notes only add what a Claude
Code session needs to work here; where they seem to differ, AGENTS.md wins.

### Before a task

- Read the section of [CHECKLIST.md](CHECKLIST.md) (revision 12) that the branch works on, and the
  docs the task touches. Read the checklist by heading or line range, not whole.
- The checklist is the plan of record. Tick a task's boxes in the commit that completes it, and add
  an evidence link (pull request, release or doc) on the task line.
- Ask before anything outward-facing: pushing, opening or merging a pull request, tagging, creating a
  release, live model calls. Approval for one of them doesn't carry over to the next task.

### Commands

The examples are for Windows PowerShell; on bash use `.venv/bin/python`.

| What | Command |
| --- | --- |
| Offline suite (about 2–3 minutes, nothing deselected) | `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider` |
| One test file | `.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider tests\core\test_autonomy.py` |
| Setup checker, without or with the lab | `.venv\Scripts\python.exe dev\check_setup.py --no-lab` |
| The `bounded-agent` command, once `pip install -e .` ran (or installed as a program, `docs/install.md`) | `bounded-agent version`, `bounded-agent setup`, `bounded-agent check [<system>] --no-lab`, `bounded-agent serve [<system>]`; attach a system: `bounded-agent attach [<project> \| <folder> \| <url>]` (guided; `--answers <file>` for scripts, `--container`), then `bounded-agent review <system>`, `list`, `start <system>`, `stop <system>` (or `stop --all`), `detach <system>`; its steps alone: `identities`, `verify-system`, `draft`; any contract system: `bounded-agent verify-system --read-url <url>` (read-only), `bounded-agent draft --read-url <url>` (never pinned) |
| Build the release wheel, from a copy of the tree | as `tests/program/test_install.py` does: `setuptools.build_meta.build_wheel` in the copy (it writes beside its sources); `powershell -ExecutionPolicy ByPass -File install\install.ps1 <wheel>` (or `sh install/install.sh <wheel>`) installs it with uv, as a release's installer does, and with no wheel named it builds and installs this clone; `uv tool uninstall bounded-response-agent` removes it |
| Q5's resilience harness (live runs only) | `.venv\Scripts\python.exe dev\resilience.py --fault before\|after\|lost <system>` |
| Lab and dashboard together | `.venv\Scripts\python.exe dev\demo.py up`, then `status` and `down` |
| The lab's own checks, from `bounded-response-docker\warehouse` | `python verify.py --in-process`, `python verify.py --local`, and in Docker `docker compose exec orders python verify.py` (with `--profile agent-contract` on `up`, it checks the adapter's reads too) |
| The portal's checks, from `bounded-response-docker\portal` | `python verify.py --in-process` (both identity modes; `--capture` rewrites its examples), `python verify.py --local`, and in Docker `docker compose exec portal-api python verify.py` |
| A vendored copy of the contract kit | `.venv\Scripts\python.exe dev\vendor_kit.py --check <folder>` |
| One command to attach, one confirmation to act (Q17–Q22) | `bounded-agent attach --yes` (labeled projects, or `attach <project> --yes`), `bounded-agent review <system>` (`--parts` for the walk); answer from the terminal: `requests`, `approve <id>`, `reject <id> --reason TEXT`, `undo <id>`, `follow <system>`; `status`, `dashboard` (every system on one page), `disable`/`enable <system>`, `autostart on\|off <system>`, `start --at-login` |
| The sign-in app's and the SSH host's checks, from `bounded-response-docker\signin` and `\authlog` | `python verify.py --in-process`, `python verify.py --local`, and in Docker `docker compose exec signin python verify.py` (or `bastion`) |

Node is optional: when it is installed, the suite also checks the dashboard's ES modules and runs
the tests in `tests/js/`.

### Where things are

- Generic code is in `product/`; everything that knows the warehouse lab is in
  `integrations/warehouse/`, next to its vendored contract. `webapp/` is the dashboard and MCP
  server, and AGENTS.md's layout table names every module. The reviewed reference,
  baseline and policy are in `reference/`, and their digests are pinned in code: an edit to the
  policy needs the pinned digest updated in the same commit, with a test that recomputes it.
- The lab is a separate clone of `bounded-response-docker`, pinned at a `warehouse-v*` tag. The
  agent's tests run a vendored copy (`tests/fixtures/warehouse_lab/`, with `SOURCE.json` hashes) in
  process, so they need neither Docker nor the clone.
- Private settings and the model key live outside the repository, in `~/.bounded-response-conf/`
  (or the folder `BRA_CONFIG_DIR` names). Never print, copy or commit them; `dev/check_setup.py`
  checks them without printing the key. Tests never read them.
- Runtime state (`runtime/agent.sqlite3`, the JSONL journals, or the folder `BRA_RUNTIME_DIR` names) is
  ignored by git and never committed. An attached system's agent keeps it in
  `~/.bounded-response-runtime/<system>/` (or under `BRA_RUNTIME_ROOT`), and its settings, tokens and
  local manifest in `~/.bounded-response-conf/systems/<system>/`.

### Working habits that fit this repository

- Run the whole offline suite before every commit and report the count; run the lab's `verify.py`
  in all three modes for any lab change. There is no CI to catch what is skipped (D12): never add a
  workflow.
- Keep model-visible text honest about what the agent can do; scenario names, labels and expected
  answers stay out of evidence, prompts and traces.
- Write commit messages and pull request descriptions without AI-tool attribution lines.
- Live model calls need the user's explicit go-ahead and a cap; record each live check, its model
  usage and its real outcome under `docs/releases/`.
