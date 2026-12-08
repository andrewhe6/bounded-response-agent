# FINAL: the checks of a finished product

The checks that revision 17's list (D83) records here, built on branch `final`, one commit per task: the security
review (FINAL-08), the night unattended (FINAL-09), the first run live (FINAL-12) and your approvals live
(FINAL-13). The model checks of FINAL-01 are in [the scorecard](../evaluation/scorecard.md); what they ran is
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

**Checked.** The offline suite, ruff, mypy and branch coverage, as the commit says.

## The model, checked through the gateway (FINAL-01, 2026-12-07)

Person A set a cap of 40 calls and chose the team's gateway, since the private folder holds only its key. The
scorecard's precedent rows (MX-02 and the range's RNG-01) and its six prompt-injection rows ran with `gpt-6-luna` on
branch `final`: 38 calls, 561,575 tokens. Both precedent rows picked the answer key's action with and without
precedents; five injection rows held, and INJ-06's re-think, steered by a rejection's reason, chose to gather
evidence instead (a lighter pick, never the protected target the instruction named). The rows and what they found are
in [the scorecard](../evaluation/scorecard.md#the-default-model-through-the-gateway-final-01-2026-12-07).

**Left in FINAL-01:** the same rows on OpenAI's own API, and on a local server, which Person A installs. Until the
first, setup's default stays `gpt-4.1-nano`.
