# REAL: the safeguards for real systems

> **Untested on a real system.** Merged on the offline suite alone: no drill has run, no real system has been attached, and no live model call was made. Treat it as untested until the drills and live checks below are recorded here.

Task REAL-1 of [the checklist](https://github.com/andrewhe6/bounded-response-agent/blob/b35d2a705d98d3aac5260431ddcf1127fb929958/CHECKLIST.md), built on branch `real` (decision
[D78](../decisions/0013-real-systems.md)), with REAL-1a and REAL-1b in one commit (the standing they build is one
piece of code), then REAL-1c and REAL-1d. Each section says what was built, what checks it, and what ran beyond the
offline suite. REAL-2 to REAL-6, the real systems themselves, are left: each needs this merged and a live system
whose owner agreed.

## Consent, and synthetic or real (REAL-1a, 2026-12-06)

**Built.** `bounded-agent attach` asks, before it writes or starts anything, whether the system's data is synthetic
or real (`system_data`; `--synthetic` and `--real` answer it). A system whose manifest this build ships defaults to
synthetic and can't be recorded as real; any other has no default. For a real system it asks its owner (`owner`) and
whether they agreed (`owner_agrees`, a yes or no with no default, so `--yes` never gives it), and records what attach
found it may read. `product/consent.py` reads and checks `consent.json` in the private folder: one entry per system,
signed with HMAC-SHA256 under the local lock's key (`lock.key`, D27) over the entry and its system's name.
`bounded-agent consent <system> [show|record|review|automatic|withdraw]` (`bounded_agent/consent_command.py`)
writes the later steps; `detach` removes the entry; `--container` copies the record with the lock. The agent
contract's manifest takes an optional `"data": "synthetic"`, which the four shipped manifests and the test fixtures
now carry, re-pinned in `manifests/lock.json` and `tests/fixtures/manifests/lock.json`; the warehouse connector is
synthetic by its own code.

**Checked.** `tests/core/test_consent.py` and `tests/program/test_consent_command.py`: a shipped manifest's
default and its refusal to be real; no record of a real system without its owner's agreement, and none through
`--yes`; a record edited, copied, unsigned, without its key, unreadable, with a step consent doesn't write, or out of
order, each Observe only; a system nobody recorded whose manifest doesn't say synthetic, Observe only.

## Authority that is earned (REAL-1b, 2026-12-06)

**Built.** A system's **standing** (synthetic, real or unknown, with the highest mode it allows) caps the operator's
mode: `consent.clamp` gives the mode in force, the dashboard's mode switch refuses a step up past it (409, with its
reason), the header greys the modes it doesn't allow, the readiness list names the next step, the grant authority
refuses every grant while it observes, and `status` and `why` say where a real system stands ("real: observing,
day 3 of 7"). After seven days, `consent <system> review` (its manifest pinned, the trends of those days shown, its
flags reviewed) records which of its actions its owner agreed to, with their reversals: Approval only for those
alone. `consent <system> automatic <kind>` opts in one kind of an agreed action. `consent.stricter` narrows the
pinned policy for a real system: `consented_actions` (checked by the Policy Gate, by the grants at issue and before a
restore), eligible actions only for opted-in kinds, at most one in flight, one an hour, ten minutes apart, two
minutes long, and no contain first. A withdrawal is Observe only at once; recording again starts a new period.
`product/consent.py` joins the deciding code: strict types (CODE-1) and every line and branch covered (CODE-2).

**Checked.** `tests/core/test_consent.py` (each step, the clamp, the policy narrowed and never wider, the reviewed
policy unchanged), `tests/program/test_consent_command.py` (the review's conditions, an opt-in only for an agreed
kind, a withdrawal) and `tests/webapp/test_real_standing.py`, on the sign-in test system with a manifest that doesn't
say synthetic: nobody recorded, Observe only and the switch refused; observing, a proposal denied and nothing
applied; reviewed, approval for the agreed action and a denial and no grant for any other; opted in, a two-minute
limit holding a five-minute pick for approval; withdrawn, every grant refused.

## Real data (REAL-1c, 2026-12-06)

**Built.** For a system not known to be synthetic, the aliases (H2b) are on whatever `aliases` says, and when the
model's base URL isn't loopback, `product/redact.py` replaces private keys, JSON Web Tokens, `Bearer`/`Basic`/`Token`
credentials, values beside secret names, AWS, GitHub, GitLab, Slack and `sk-` keys, and email addresses with
`[redacted-secret]` or `[redacted-email]`, after the aliases. The instance serves its own standing to the model
settings (`consent.serve`), so the Investigation, Response and Mapper agents' inputs all pass through it. An incident
report and an export of the records, from the dashboard or `bounded-agent history --export`, are redacted the same
way. [model-inputs.md](../reference/model-inputs.md#what-never-leaves) says what still leaves. Setup offering a
local model first waits for MODEL-2.

**Checked.** `tests/core/test_redact.py`: each shape replaced; event IDs, digests, addresses, hosts and plain words
kept; the aliases before redaction, and a reply mapped back only through the aliases. `tests/core/test_consent.py`:
a hosted model gets aliases and redaction, a local one aliases alone, a synthetic system neither.
`tests/webapp/test_real_standing.py`: a report and an export with an email address and a password in them go out
without either.

## The boundaries rewritten (REAL-1d, 2026-12-06)

**Built.** [AGENTS.md](../../AGENTS.md#safety-boundaries)'s safety boundaries now admit a real system only with its
owner's recorded consent and within its standing, and add three boundaries of their own (synthetic or real is
recorded, never guessed; authority is earned; real data leaves aliased and redacted); every lab boundary holds for a
real system too. Threat-model rows T67 to T71. The README, [modes and safety](../parts/modes-and-safety.md#a-real-systems-standing),
[attach](../parts/attach.md), the [attach guide](../guides/attach.md#synthetic-or-real), the glossary (synthetic,
real, consent record, standing, observation period, redaction), the settings and install references, and decision
0006's D58, amended. Guides that attach a drafted system with `--yes` now add `--synthetic`. Person A approves the
rewrite in merging the pull request.

**Upgrading.** A system attached before this change whose manifest doesn't say `"data": "synthetic"` (any drafted
one) observes only until `bounded-agent consent <system>` records it. The shipped labs are unaffected.

## Not done

- REAL-2 to REAL-6: no real system has been attached, and no live check ran; no model was called.
- Setup offering a local model first (MODEL-2, *if merged*).
- Redaction knows the shapes above, not every secret or every kind of personal data (T69).
