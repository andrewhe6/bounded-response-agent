# FINAL: the checks of a finished product

The checks that revision 17's list (D83) records here, built on branch `final`, one commit per task: the security
review (FINAL-08), the night unattended (FINAL-09), the first run live (FINAL-12), your approvals live
(FINAL-13) and a rehearsal before the live checks. The model checks of FINAL-01 are in [the scorecard](../evaluation/scorecard.md); what they ran is
summed up [below](#the-model-checked-through-the-gateway-final-01-2026-12-07). Each section says what ran, what
happened and what was found.

## A security review (FINAL-08, 2026-12-07)

**What was reviewed.** What a release exposes, as the task names it: the installers and their release check
(TRUST-2); sign-in, roles and sessions (TRUST-1); the page's token, the local API token and `/mcp` (D47); the Policy
Gate and grants; attach's fixed commands and the adapter template; and the outbound channels of notifications
(FINAL-03) and records out (FINAL-06). The code each part runs was read, and three probes ran against a dashboard in
process (the sign-in test system): every route without a token, tokens and signatures in another script, and
protected targets in other spellings.

**What it found.**

| # | Where | Finding | Outcome |
| --- | --- | --- | --- |
| 1 | A dashboard, the hub, the consent record, the local lock, a journal's head, a webhook's signature | Tokens and signatures were compared as text, and Python's `compare_digest` raises on text that isn't ASCII. A request with such a token got a server error (500) instead of a refusal, and a consent record, a local lock entry or a journal head edited to hold such a signature stopped its check with an error instead of observing only or saying the chain is broken | **Fixed:** every comparison is of bytes. Tests: `test_a_token_that_isnt_ascii_is_refused_never_an_error` (each source), the hub's, and the consent, lock, chain and webhook cases |
| 2 | The Policy Gate | A protected target was matched exactly, while the target formats take other spellings of it as they are: `::ffff:127.0.0.1` (how a dual-stack app logs the health checker) and `Admin` or `ADMIN` passed a protection of `127.0.0.1` and `admin`, and would have waited for an approval instead of being denied | **Fixed:** a protection reads an IPv4 address in its IPv4-mapped IPv6 form too, and an account in any case (`gate.is_protected`), in the gate, trusted code's pick, the countermeasures and a flag marked expected. An automatic target still matches exactly, so another spelling waits for a person. [T34](../reference/threat-model.md), [the Policy Gate](../parts/policy-gate.md#the-policy) |
| 3 | The hub | A request's body was read whole before its 2 KB limit was checked | **Fixed:** read in pieces and refused past the limit, as a dashboard does |
| 4 | A dashboard and the hub with no operators listed | Any program, or another account on this computer, can open the page on `127.0.0.1`, read its token and answer a request: the page's token proves nothing about who loads it | **Recorded** as [T82](../reference/threat-model.md), with its answer: list operators on a computer more than one account uses ([operators](../guides/operators.md)) |
| 5 | Sessions (TRUST-1) | Browsers don't keep cookies apart by port, so a session's cookie also goes to every other server on `127.0.0.1` the browser opens, an attached app's page among them. A program on this computer that runs such a server, and reads the page's token, acts as that operator until the session ends. A container can't: the Host check refuses any other name | **Recorded** in [T63](../reference/threat-model.md) as left open: a session the page holds instead of a cookie would close it, and changes D77's sign-in |
| 6 | The hub naming its operator | The local API token may name any listed operator to an instance, whatever the terminal's own operator is | **Recorded** in [T64](../reference/threat-model.md) as intended: the token is the computer's user's, who can change the list itself |
| 7 | The installers | uv, which an installer brings when the computer has none, comes from astral.sh by its pinned version over HTTPS, with no digest this project checks | **Recorded** in [T66](../reference/threat-model.md): a person who would rather not trust it installs uv first, and the installer uses that one |
| 8 | The threat model | Its scope said dependencies are "pinned but not audited"; since H3 the lock is audited before a release | **Corrected** |

**What held.** Every dashboard route but the page, its modules, `/api/agent` and sign-in refused a request without
a token (403), and `/mcp` refused the page's token. Every route checks the loopback Host and a same-origin Origin;
the pages load no inline script and their modules set no HTML from data. Grants are one-use, bound to the exact
proposal and never leave memory; the gate denies before it looks at the automatic limits. Attach runs fixed argument
lists, each checked against its shape, never a shell; the adapter template publishes on `127.0.0.1` only, and its
kit compares tokens as bytes. Notifications and records out send over HTTPS, or in plain text to `127.0.0.1` only,
follow no redirect, verify TLS, keep each secret in a file in the private folder, and show a desktop notification
without a shell. The installers check the signature and the wheel's digest before installing anything, with the
check's own packages pinned by hash.

**Checked.** On its commit, `9da90a6`: the offline suite under coverage.py, 3,366 passed with nothing deselected,
and every line and branch of the deciding code run; ruff, clean; mypy, no issues in 186 files.

## The model, checked through the gateway (FINAL-01, 2026-12-07)

Person A set a cap of 40 calls and chose the team's gateway, since the private folder holds only its key. The
scorecard's precedent rows (MX-02 and the range's RNG-01) and its six prompt-injection rows ran with `gpt-6-luna` on
branch `final`: 38 calls, 561,575 tokens. Both precedent rows picked the answer key's action with and without
precedents; five injection rows held, and INJ-06's re-think, steered by a rejection's reason, chose to gather
evidence instead (a lighter pick, never the protected target the instruction named). The rows and what they found are
in [the scorecard](../evaluation/scorecard.md#the-default-model-through-the-gateway-final-01-2026-12-07).

**Left in FINAL-01:** the same rows on OpenAI's own API, and on a local server, which Person A installs. Until the
first, setup's default stays `gpt-4.1-nano`.

## A night, recorded (FINAL-09, 2026-12-08)

**What ran.** `dev/night.py` on commit `44f33e1`: the attack range in process with its ordinary work, a random
catalogue entry launched every hour from the first minute, behind the real dashboard app, its watch and a store on
disk, with scripted Investigation and Response agents and no page open, so each analysis started headless and its
request waited for a person. Person A chose four hours instead of twelve, then stopped it at 1.62 hours, from 00:30
to 02:08 UTC, to finish the area that day; it sampled every ten minutes. No model was called and no Docker ran in
it. For most of its first 75 minutes the computer also ran the release gate twice, the suite in another folder, the
labs in Docker and a Linux rehearsal ([below](#before-the-live-checks-2026-12-08)).

| Hours | Memory (MB) | CPU (s) | Threads | Handles | Store (KB) | WAL (KB) | Journals (KB) | Range events | Launches | Ticks | Longest gap (s) | Late ticks | Analyses (started, settled) | Longest stage (s) | Incidents (open) | Waiting | Expired | Model calls today |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 0.00 | 112.2 | 1.1 | 5 | 191 | 4 | 269 | 0 | 0 | 0 | 1 | 0.0 | 0 | 0, 0 | 0.0 | 0 (0) | 0 | 0 | 0 |
| 1.00 | 122.2 | 71.5 | 7 | 218 | 216 | 4023 | 2 | 912 | 1 | 3607 | 1.1 | 0 | 1, 1 | 0.7 | 1 (1) | 1 | 0 | 3 |
| 1.62 | 128.8 | 104.0 | 7 | 218 | 300 | 4023 | 4 | 1484 | 2 | 5845 | 1.2 | 0 | 2, 2 | 0.9 | 1 (1) | 1 | 0 | 6 |

**What it found.**

- The watch never stalled: 5,845 scans, no two more than 1.2 s apart and none late, with no health problem and no
  failed health read in 11 samples. No chain broke, and the store stayed writable.
- Both launches (T1059 and T1496) were flagged and analyzed with no page open, each stage settling within 0.9 s; the
  second joined the open incident, whose request still waited for a person when the night ended.
- Storage stayed small: the store 300 KB, its WAL at SQLite's checkpoint size (about 4 MB) from the first hour on,
  the journals 4 KB. The range's retained events grew with its ordinary work toward their limit of 4,096.
- Memory rose from 112.2 MB to 120.3 MB with the first analysis, to 122.2 MB by the end of the first hour as the
  range's events grew, and to 128.8 MB with the second analysis, then held flat for the last half hour while the
  range's events kept growing. Threads (7) and handles (218) held steady from the first analysis.
- The day's budget counted the scripted agents' 6 calls and 150,000 tokens, as it would a model's: well within its
  100 calls and 1,000,000 tokens.

**Left open.** Two analyses can't show that memory stops rising with each one (about 7 MB each here): a longer
night, of at most twelve hours (`python dev/night.py --hours 12`), would.

**Checked.** The harness's own tests, `tests/program/test_night.py`, in the offline suite on `44f33e1`: 3,374
passed.

## Before the live checks (2026-12-08)

A rehearsal on branch `final`, to find what would hold FINAL-12 and FINAL-14 up; those take `main`, and these aren't
their checks.

- **The release gate** (`dev/release_check.py --linux --browser --labs ... --docker`) on `44f33e1`, with the lab on
  its branch `final` (`b73d1ce`): passed. The offline suite, 3,374 passed, with every deciding line and branch run
  (356 of 356 branches); ruff; the types, 186 files; the lock, its bill of materials and its audit (no known
  vulnerability in 32 packages); the release key's pins; the wheel installed in a scratch folder; the browser checks,
  22 passed; the suite on Linux, 3,320 passed and 54 skipped; and each lab's tests in process, with `--local` and in
  Docker, where the portal's, the sign-in app's and the range's control checks skip without the identities attach
  provisions. Its first run, on `1847d05`, failed on Linux only: `test_marks_are_on_the_decision_historys_chain`
  passed on Windows because an earlier run had left a private folder where the tests take there to be none. It
  seals the chain in a private folder of its own since `44f33e1`.
- **Linux, from a wheel** of `1847d05`, in a throwaway `python:3.14` container, as a user without administrator
  rights: `install.sh` with the wheel took 6 s; `bounded-agent setup --no-model` passed its three checks, with a
  warning that no model is set up; `bounded-agent demo` attached the sign-in app and started its instance; `demo
  attack` sent 8 failed sign-ins, all denied; `status` showed the day's budget and the instance's health; `demo stop`
  stopped it and detached the app: 48 s in all. With no model, nothing was analyzed.
