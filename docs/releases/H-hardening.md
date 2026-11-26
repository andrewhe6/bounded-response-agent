# Section H: hardening, verification record

Bounded Response's own defenses, measured and said plainly: what reaches the model, an install that gets the same
dependencies every time, records that show an edit, and how a model handles evidence written to steer it. Built on
the branch `hardening` from the branch `range` (section L's pull request, agent #24) on 2026-11-25. Person A made the
choices before it was built (decision D53) and approves it alone; live checks stay within 30 model calls.

## The same install every time (H3)

| What | Built |
| --- | --- |
| The lock | `config/requirements.lock`: every runtime dependency of the four pins (33 packages), each with its SHA-256 hashes, resolved for every platform (`uv pip compile --universal --generate-hashes`), written by `dev/lock.py` and carried in the wheel |
| The installers | Take the lock out of the wheel they install, install with it as constraints (the same versions), then reinstall each locked package with `uv pip install --require-hashes` into the program's own environment (the same bytes). A mismatch uninstalls and stops: nothing is installed |
| The container image | Installs the lock with `pip install --require-hashes` |
| A clone | `requirements.txt` constrains its dependencies to the lock; `dev/lock.py --check` says when the environment differs |
| `bounded-agent version`, `check` | `version` names the lock's digest; `check` warns when what is installed isn't the lock's |
| The audit | `dev/lock.py --audit`: pip-audit 2.10.1 (dev-only, pinned beside ruff) on the lock's exact versions with their hashes |

**Found while building.** `uv tool install --constraints` reads a constraints file's versions but not its hashes:
with every hash of one package replaced by zeros, it installed, with uv's cache and without. `uv pip install
--require-hashes` refused the same lock (`Computed: sha256:2f6d...`). So the installers check the hashes in a second
step, and that step was checked against a tampered lock in a scratch tool folder, which it refused.

**This clone's environment had drifted.** Twelve of its 33 runtime packages were older than a fresh resolution
(pydantic 2.13.5 against 2.14.4, among them): exactly the difference H3 removes. It was installed from the lock with
hashes, and the offline suite passed on it (2379).

**Audit, 2026-11-25:** `No known vulnerabilities found` in the 33 locked packages.
