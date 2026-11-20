# November 2026 baseline (P0.1)

Recorded on 2026-11-09, Pacific/Honolulu: first on Person B's Windows laptop,
then on Person A's Windows laptop.
Reference: `message (1).txt`, proposal revision 2 dated 2026-11-09;
SHA-256 `197ec847b4975276380ec589373a68b2ec151928a0bac0cf0b7ab6b6f5255846`.
The proposal is reference material, not execution authority.

**Status: results recorded for both laptops.** Offline, privacy and Docker
checks passed on both. Person A reviewed Person B's sections; see Person A's
review below. Person B reviews Person A's sections on this document's pull
request, and P0.1 is complete when it merges. P1.1 has not begun. See
[repository decisions](../decisions/0001-repositories.md) for the other gate.

## Git snapshot on Person B's laptop

The working directory had no tracked changes before inspection. Two existing
untracked files, `COMBINED_PRODUCT_PLAN.md` and `COMBINED_PRODUCT_PLAN.txt`, were
preserved. No fetch, branch change, tag, commit, push, merge, or stash operation
was performed. `git stash list` and the local tag inventory were empty.

| Local branch | Full tip |
| --- | --- |
| `main` | `1bf40d686eb59bd4d2a4aaca338c89a6020bc9f0` |
| `rainem-bigChanges` (current branch and HEAD) | `199902542725499ffb92dcbf1ee580e6ee5e84ce` |
| `andrew-proposal` | `d8a4149b290132c2d9e26d62d0f07edc869c6c16` |
| `dev-andrewh6-tools` | `ff8fab4d81370c815fd6dcc24a70d8862257787b` |
| `dev-rainem-branch1` | `a3b02f6133e01fe8bea58ddbd5fa1b410df94289` |
| `dev-rainem-sandboxing` | `2f760e8608f692ee7ee0bbbb6846a30614764bd1` |
| `dev-rainem-tools_continuation` | `ff8fab4d81370c815fd6dcc24a70d8862257787b` |

Both fetch and push URLs are:

- `origin`: `https://github.com/rainemendoza/bounded-response-agent.git`
- `upstream`: `https://github.com/andrewhe6/bounded-response-agent.git`

`git ls-remote --symref <remote> HEAD refs/heads/main refs/heads/rainem-bigChanges`
verified the following live remote tips without updating local refs. Cached
remote-tracking refs had these same values at inspection time.

| Remote ref | Full tip |
| --- | --- |
| `origin/main` and `origin/HEAD` | `3a25884fbe2ac1cd2f415109b8ac97ae1666e1b4` |
| `origin/rainem-bigChanges` | Not advertised by the query |
| `upstream/main` and `upstream/HEAD` | `f15ef336693febf8b5109d211603ad6ea492f9c5` |
| `upstream/rainem-bigChanges` | `199902542725499ffb92dcbf1ee580e6ee5e84ce` |

The proposal's `main = f15ef33` describes upstream, not local `main` or origin.
Person B selected upstream as the eventual P1.1 target. Local `main` does not
contain upstream PR #2; this matters when reviewing P1.1's legacy preservation
and merge inventory. This document does not authorize those operations.

## Person B's laptop: verified results

| Item | Observed result |
| --- | --- |
| Source tested | Working tree at `199902542725499ffb92dcbf1ee580e6ee5e84ce`, with no tracked changes |
| Host Python | Existing `.venv`, CPython **3.14.5**, MSC v.1944, 64-bit AMD64 |
| Host OS | Python reports `Windows-11-10.0.26200-SP0`; registry reports display version **25H2**, build **26200.9711**, Home edition (legacy registry product label is Windows 10 Home) |
| pytest | **9.1.1** |
| Complete offline suite | **414 passed in 32.73s**, exit **0**; no deselection, skips, or xfails reported |
| Docker Desktop | **4.77.0 (228796)**; installed executable product version `4.77.0.228796`, also confirmed by the running server |
| Docker CLI / Engine | **29.5.3 / 29.5.3**, context `desktop-linux`, Linux amd64 server |
| Docker Compose | **v5.1.4** |
| Docker host kernel | `6.6.87.2-microsoft-standard-WSL2` |
| Lab container Python | **3.14.10**, GCC 14.2.0; glibc 2.41 |
| Docker `verify.py` | **PASS**, exit **0**, all eight printed check groups |

Successful offline command, run from the repository root in a process with
`PYTHONDONTWRITEBYTECODE=1`, empty `PYTEST_ADDOPTS`, and empty `OPENAI_API_KEY`:

```powershell
.\.venv\Scripts\python.exe -u -B -m pytest -q -p no:cacheprovider --basetemp $p0Temp -o faulthandler_timeout=60
```

`$p0Temp` was a new GUID-named directory under the Windows temporary directory,
not an existing pytest directory. No `-k`, `-m`, or test selection was used.
The timeout option emits diagnostics; it does not skip or terminate tests.
An earlier sandboxed attempt produced no result and was interrupted; it is not
counted as a completed suite. The successful complete run used host permissions.
No dependency was installed or changed, and no live model call was made.

### Privacy test

`tests/test_warehouse_evidence.py::test_no_credential_or_personal_data_in_shared_material`
**passed**. Its environment-derived whole-word patterns on this laptop were
`\braine\b` and `\bRAINEM\b`, case insensitive. A separate read-only scan using
the test's own `files()` and `text()` helpers found **no matches** in `warehouse/`
or `tests/warehouse_evaluation/`. There is consequently no failing file here.
The proposal's failure on the other laptop is **not reproduced or independently
verified**. Its exact pattern, file, and line remain pending. The test is unchanged.
Person A's review below traces where the earlier failure came from.

### Docker safety check and verification

Initially the Docker Linux engine was unavailable and port 8765 refused
connections; no successful verification was inferred from that state. Person B
then started Docker Desktop and explicitly confirmed that the lab run was
disposable. Inspection showed all four existing `warehouse-demo` containers
stopped with exit 255. They were started using:

```powershell
docker compose -f environments/docker_demo/compose.yaml start --wait --wait-timeout 90
```

All four became healthy. Nothing was rebuilt, recreated, or removed. Before
verification, the files inside `orders` matched the checkout byte-for-byte:

| File | SHA-256 (host and container) |
| --- | --- |
| `service.py` | `fe4575bb9c3ab83a098b079fb1da42420c0247b69aa6ae7190ac4647c3ce506d` |
| `demo.py` | `3a4830ff735f225d63d91405eb7b8a16677335335ad5563a3105b75e8612b1f7` |
| `verify.py` | `f0e47627be7cdea6c855876c28c87e9e81d654f76a10a7e08817f8fc1ae5ff9a` |

```powershell
docker compose -f environments/docker_demo/compose.yaml exec -T orders python verify.py
```

The script exercises readiness, normal orders, evidence stability and bounds,
scoped block/reversal, isolation/reset/stale writes, benign bulk, independent
verification failure/recovery, and event/step limits. It **mutates and resets**
lab state, including events, counts, controls, and faults. It is not read-only.
After success, read-back confirmed run `a1266ebdf688f20c729b6ee6` was healthy,
had zero processed orders, completed steps, retained/dropped events and sequence,
and `blocked: false`. The four containers were left running; no shutdown or
volume removal was performed.

## Person A's laptop: verified results

Collected on 2026-11-09 by Person A, on Person A's laptop, using the procedure in
the appendix. Deviations are noted where they occur.

### Git snapshot on Person A's laptop

The working directory had no tracked changes. No fetch, branch change, tag,
commit, push, merge, or stash operation was performed, and there are no local
tags. The only remote, `origin` (fetch and push), is
`https://github.com/andrewhe6/bounded-response-agent.git`, the repository
Person B's laptop calls `upstream`.

| Local branch | Full tip | Tracks |
| --- | --- | --- |
| `main` | `f15ef336693febf8b5109d211603ad6ea492f9c5` | `origin/main` |
| `rainem-bigChanges` (current branch and HEAD) | `199902542725499ffb92dcbf1ee580e6ee5e84ce` | `origin/rainem-bigChanges` |
| `andrew-dev` | `45639c397102a9749cf9e358bea6105a168e656b` | `origin/andrew-dev` |
| `andrew-proposal` | `d8a4149b290132c2d9e26d62d0f07edc869c6c16` | `origin/andrew-proposal` |
| `andrew-warehouse-adapter` | `cb271399e73e9ff8d6c5928b3ba701ff3901e7ca` | none (local only) |
| `dev-andrewh6-tools` | `ff8fab4d81370c815fd6dcc24a70d8862257787b` | `origin/dev-andrewh6-tools` |
| `dev-rainem-branch1` | `a3b02f6133e01fe8bea58ddbd5fa1b410df94289` | `origin/dev-rainem-branch1` |

Two stashes exist; both were kept:

| Stash | Commit | Message |
| --- | --- | --- |
| `stash@{0}` | `371f2f9d8db050478b2b6064ea1fa310545bf14e` | On andrew-warehouse-adapter: warehouse adapter, Investigation, dashboard, draft baseline (undone 2026-11-03) |
| `stash@{1}` | `8677a58737eacae6ffd133c4ec226bbe93a3662a` | WIP on dev-rainem-branch1: a3b02f6 MCP 101 assignment |

`git ls-remote` verified these live tips without updating local refs. The cached
`origin` refs had the same values; the fork is not a remote on this laptop.

| Remote ref | Full tip |
| --- | --- |
| `andrewhe6/bounded-response-agent` `main` and `HEAD` | `f15ef336693febf8b5109d211603ad6ea492f9c5` |
| `andrewhe6/bounded-response-agent` `rainem-bigChanges` | `199902542725499ffb92dcbf1ee580e6ee5e84ce` |
| `rainemendoza/bounded-response-agent` `main` and `HEAD` | `3a25884fbe2ac1cd2f415109b8ac97ae1666e1b4` |

### Results

| Item | Observed result |
| --- | --- |
| Source tested | Working tree at `199902542725499ffb92dcbf1ee580e6ee5e84ce`, with no tracked changes |
| Host Python | Existing `.venv`, CPython **3.14.7**, MSC v.1944, 64-bit AMD64 |
| Host OS | Python reports `Windows-11-10.0.26200-SP0`; registry reports display version **25H2**, build **26200.9711**, Home edition (legacy registry product label is Windows 10 Home) |
| pytest | **9.1.1** |
| Complete offline suite | **414 passed in 29.56s**, exit **0**; no deselection, skips, or xfails reported |
| Docker Desktop | **4.86.0 (236216)**, a per-user install under `%LOCALAPPDATA%\Programs\DockerDesktop` |
| Docker CLI / Engine | **29.7.2 / 29.7.2**, context `desktop-linux`, Linux amd64 server |
| Docker Compose | **v5.3.1** |
| Docker host kernel | `6.18.33.2-microsoft-standard-WSL2` |
| Lab container Python | **3.14.10**, GCC 14.2.0; glibc 2.41 |
| Docker `verify.py` | **PASS**, exit **0**, all eight printed check groups |

The offline suite used Person B's command and environment settings above, with
a new GUID-named `--basetemp` directory. The Docker engine was stopped during the
run, so the suite needs no Docker. No dependency was installed or changed, and no
live model call was made.

### Privacy test

`test_no_credential_or_personal_data_in_shared_material` **passed** in the full
run. Its environment-derived patterns on this laptop were `\bandre\b` and
`\bALHE6\b`, case insensitive; `USER` is unset. The read-only scan from the
appendix found **no matches** in `warehouse/` or `tests/warehouse_evaluation/`.
The test is unchanged.

### Docker check and verification

Before the run, Docker Desktop was installed but its engine was stopped, and no
`warehouse-demo` containers or volumes existed. Four `warehouse-demo-*` images
from an earlier build were present. Person B's procedure stops when the
containers don't exist. Person A instead confirmed that the run was disposable
and approved building the lab from this checkout:

```powershell
docker desktop start --timeout 240
docker compose -f environments/docker_demo/compose.yaml config --quiet
docker compose -f environments/docker_demo/compose.yaml build
docker compose -f environments/docker_demo/compose.yaml up -d --wait --wait-timeout 90
```

All four services became healthy. Before verification, the files inside
`orders` matched the checkout byte-for-byte, with the same hashes Person B
recorded:

| File | SHA-256 (host and container, both laptops) |
| --- | --- |
| `service.py` | `fe4575bb9c3ab83a098b079fb1da42420c0247b69aa6ae7190ac4647c3ce506d` |
| `demo.py` | `3a4830ff735f225d63d91405eb7b8a16677335335ad5563a3105b75e8612b1f7` |
| `verify.py` | `f0e47627be7cdea6c855876c28c87e9e81d654f76a10a7e08817f8fc1ae5ff9a` |

`docker compose -f environments/docker_demo/compose.yaml exec -T orders python verify.py`
printed the following and exited **0**:

```text
PASS: all four service readiness routes
PASS: normal run processes six orders and emits evidence
PASS: distinguishable process/network evidence, receipts, stable IDs, no verdict labels
PASS: scoped block logs denial, preserves orders, reversal restores delivery
PASS: isolation observable; reset clears counts/events/controls/fault arm; stale writes rejected
PASS: benign bulk has run/process/asset/destination-scoped authorization and nine receipts
PASS: separate post-response fault visible; reversal preserves fault; explicit clear restores orders
PASS: bounded reads and step budget; final state reset
```

After success, read-back confirmed run `b87c21c55d09bb1d2458e3f6` was healthy,
had zero processed orders, completed steps, retained/dropped events and sequence,
and `blocked: false`. The four containers were left running; no shutdown or
volume removal was performed.

## Person A's review of this baseline

Person A reviewed Person B's sections on 2026-11-09 and agrees with them. Read-only
Git and GitHub checks add these findings:

1. **The three `main` refs are one line of history.** The fork's `main`
   (`3a25884`) is the fork's initial commit from 2026-09-23 and an ancestor of
   every other ref listed here. Person B's local `main` (`1bf40d6`) is upstream
   PR #1. It lacks only PR #2 (`ff8fab4`, merged as `f15ef33`) because it hasn't
   been fast-forwarded. Upstream `f15ef33` is the only current `main`, and
   nothing needs reconciling.
2. **P1.1 must name the commit, not `main`.** `1bf40d6` is the merge base of
   `f15ef33` and `rainem-bigChanges`, so it is already in the working branch's
   history. On a laptop whose local `main` is `1bf40d6`, `git merge -s ours main`
   does nothing, and the pull request into `main` then conflicts. Upstream PR #3
   (`rainem-bigChanges` at `cb27139` into `main`) was reported as conflicting and
   was closed on 2026-11-03, 31 seconds after it opened. P1.1 should use
   `f15ef336693febf8b5109d211603ad6ea492f9c5` for both the `legacy-main` tag and
   the ours-merge, after re-checking the upstream tip.
3. **The README's privacy-test deselection is stale, and the proposal's F5
   misdescribes its cause.** Person B added the deselection in `0bfbfc0`
   (2026-11-04 13:04). At that commit, four scanned files mentioned "rainem",
   for example "joint review with rainem". That matches Person B's machine name
   (`\bRAINEM\b`, case insensitive) and neither of Person A's names. Person B's
   `79b0d48` (2026-11-04 20:12) removed that wording, and no scanned file has
   matched on either laptop since. It was not a common-word false positive. On
   GitHub-hosted runners the account and machine names are the runner's, so the
   environment-derived check can't catch such leaks in CI under either design.
4. **Upstream CI on `main` is red.** The last "Offline checks" run on `f15ef33`
   (2026-10-30 UTC) failed in the test step of the windows-latest / Python 3.12
   job; the other three jobs passed. The previous run, on `1bf40d6`, passed. The
   `legacy-main` tag will preserve that state; P1.1's "CI green on `main`" refers
   to the new workflow.
5. **Procedure notes.** Person B's Docker Desktop version command looks only
   under `%ProgramFiles%`; per-user installs live under
   `%LOCALAPPDATA%\Programs\DockerDesktop`. The missing-containers case is
   recorded above.

## Completion

Both laptops are recorded. Person B reviews Person A's sections on this
document's pull request, and P0.1 is complete when it merges into
`rainem-bigChanges`. A future privacy failure is evidence for P1.1's test fix,
not permission to deselect the test.

## Appendix: second-laptop procedure

Person B wrote these instructions for the second laptop. Person A's run followed
them except where the results above note a deviation. They are kept so the
baseline can be reproduced.

Run in PowerShell on that laptop. Enter its existing checkout path when prompted.
These commands do not install dependencies or change Git refs. If the existing
venv or prerequisites are absent, report the blocker rather than substituting
a different environment or silently installing anything.

```powershell
$p0Repo = Read-Host 'Absolute path to the existing bounded-response-agent checkout'
Set-Location -LiteralPath $p0Repo
Get-Date -Format o
git status --short
git branch --show-current
git rev-parse HEAD
git rev-parse refs/heads/main
git branch -vv
git show-ref --heads
git stash list --format='%gd %H %s'
git remote -v
git ls-remote --symref origin HEAD refs/heads/main refs/heads/rainem-bigChanges
git ls-remote --symref upstream HEAD refs/heads/main refs/heads/rainem-bigChanges

$p0Python = Join-Path (Get-Location).Path '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $p0Python)) { throw 'Existing venv missing; report this blocker.' }
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:PYTEST_ADDOPTS = ''
$env:OPENAI_API_KEY = ''
& $p0Python -B -c "import sys,platform,pytest; print(sys.version); print(platform.platform()); print('pytest',pytest.__version__)"
Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion' |
    Select-Object ProductName,DisplayVersion,CurrentBuild,UBR
$p0Desktop = Join-Path $env:ProgramFiles 'Docker\Docker\Docker Desktop.exe'
if (Test-Path -LiteralPath $p0Desktop) {
    (Get-Item -LiteralPath $p0Desktop).VersionInfo | Select-Object ProductVersion,FileVersion
} else { Write-Output 'Docker Desktop version: PENDING (executable not found)' }
docker version --format '{{json .}}'
docker compose version
docker context show

$p0Temp = Join-Path ([System.IO.Path]::GetTempPath()) ('bra-p0-pytest-' + [guid]::NewGuid().ToString())
& $p0Python -u -B -m pytest -q -p no:cacheprovider --basetemp $p0Temp -o faulthandler_timeout=60
$p0TestExit = $LASTEXITCODE
Write-Output "PYTEST_EXIT=$p0TestExit"
```

Do not follow the README's privacy-test deselection for this baseline. To report
all environment-name matches without editing the test or printing file bodies:

```powershell
@'
import os, re, runpy
m = runpy.run_path('tests/test_warehouse_evidence.py')
patterns = [re.compile(r'\b' + re.escape(os.environ[k]) + r'\b', re.I)
            for k in ('USERNAME', 'USER', 'COMPUTERNAME')
            if len(os.environ.get(k, '')) >= 4]
print('LOCAL_PATTERNS:', [p.pattern for p in patterns])
hits = 0
for root in (m['PACKAGE'], m['EVALUATION']):
    for path in m['files'](root):
        content = m['text'](path)
        for pattern in patterns:
            match = pattern.search(content)
            if match:
                hits += 1
                print({'pattern': pattern.pattern,
                       'file': path.relative_to(m['REPO']).as_posix(),
                       'line': content[:match.start()].count('\n') + 1})
print('LOCAL_NAME_MATCHES:', hits)
'@ | & $p0Python -B -
```

For Docker, first run this **read-only** inspection:

```powershell
docker compose -f environments/docker_demo/compose.yaml ps --all --format '{{.Service}}|{{.State}}|{{.Health}}'
try {
    Invoke-RestMethod 'http://127.0.0.1:8765/health' -TimeoutSec 3 | ConvertTo-Json -Depth 8
    Invoke-RestMethod 'http://127.0.0.1:8765/events?limit=1' -TimeoutSec 3 | ConvertTo-Json -Depth 8
    Invoke-RestMethod 'http://127.0.0.1:8765/rules' -TimeoutSec 3 | ConvertTo-Json -Depth 8
} catch { Write-Output $_.Exception.Message }
Get-FileHash -Algorithm SHA256 -LiteralPath environments/docker_demo/service.py,environments/docker_demo/demo.py,environments/docker_demo/verify.py |
    Format-List Path,Hash
```

Stop if Docker is unavailable or the operator needs the current run. Start Docker
Desktop manually if appropriate. Only after that laptop's operator confirms the
run is disposable, use the following. `start` reuses existing containers; if they
do not exist or readiness fails, report the blocker instead of rebuilding or
recreating a lab. Compare the printed container hashes to the host hashes before
entering the final confirmation. Report a mismatch; do not call it a checkout test.

```powershell
$p0Consent = Read-Host 'This resets lab state. Type DISPOSABLE only if this run may be overwritten'
if ($p0Consent -cne 'DISPOSABLE') { throw 'Stopped; preserve the existing run.' }
docker compose -f environments/docker_demo/compose.yaml start --wait --wait-timeout 90
if ($LASTEXITCODE -ne 0) { throw 'Lab not ready; report the blocker.' }
docker compose -f environments/docker_demo/compose.yaml exec -T orders python -c "import hashlib,platform,sys; from pathlib import Path; print(sys.version); print(platform.platform()); print({n:hashlib.sha256(Path(n).read_bytes()).hexdigest() for n in ('service.py','demo.py','verify.py')})"
if ($LASTEXITCODE -ne 0) { throw 'Container inspection failed.' }
$p0Match = Read-Host 'Type MATCH only if all three host and container hashes match'
if ($p0Match -cne 'MATCH') { throw 'Stop and report source mismatch.' }
docker compose -f environments/docker_demo/compose.yaml exec -T orders python verify.py
$p0VerifyExit = $LASTEXITCODE
Write-Output "VERIFY_EXIT=$p0VerifyExit"
Invoke-RestMethod 'http://127.0.0.1:8765/health' -TimeoutSec 3 | ConvertTo-Json -Depth 8
Invoke-RestMethod 'http://127.0.0.1:8765/events?limit=1' -TimeoutSec 3 | ConvertTo-Json -Depth 8
Invoke-RestMethod 'http://127.0.0.1:8765/rules' -TimeoutSec 3 | ConvertTo-Json -Depth 8
```
