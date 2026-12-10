# TRUST: operators, and releases you can check

The TRUST area of [the checklist](https://github.com/andrewhe6/bounded-response-agent/blob/b35d2a705d98d3aac5260431ddcf1127fb929958/CHECKLIST.md), built on branch `trust` (decision
[D77](../decisions/0012-trust.md)), one commit per task. Each section says what was built, what checks it, and what
ran beyond the offline suite.

## A bill of materials (TRUST-3, 2026-12-05)

**Built.** `dev/sbom.py` writes a CycloneDX 1.6 JSON document from `config/requirements.lock` alone: every locked
package with its version, purl, the hashes the lock allows, its environment marker and what needs it, and Bounded
Response with its wheel's digest. It has no timestamp, so the same lock and wheel give the same bytes.
`dev/release_assets.py` writes a release's files from one commit's own files (`git archive`) with `SHA256SUMS`, and
uploads nothing. `dev/lock.py --audit` now reads pip-audit's JSON report: a known vulnerability with a fix holds the
release, and one with no fix yet is listed. The release gate gained a "bill of materials" step.
[releasing.md](../reference/releasing.md) says how a release is made.

**Checked.** `tests/program/test_sbom.py` (10 tests). Beyond the suite, on 2026-12-05:

- The document from this lock (33 packages) validated against CycloneDX's own 1.6 JSON schema, downloaded for the
  check and not kept in the repository: no errors.
- `dev/lock.py --audit` on the lock: "No known vulnerabilities found in 32 packages" (pip-audit's report lists one
  package fewer than the lock's 33; which one, and why, wasn't looked into).
- `dev/release_assets.py HEAD` at `7a9a719` built all six files; the installers' and the lock's digests matched
  [v5.0.0's record](SHIP-v5.md#the-release).

## Signed releases (TRUST-2, 2026-12-05)

**Built.** `dev/release_sign.py` makes Person A's Ed25519 key (encrypted with a passphrase, in the private folder),
pins its public half in `bounded_agent/release_key.py` and both installers with each installer's release check,
signs a release's `SHA256SUMS` (only with the pinned key) and verifies one. `dev/release_assets.py --sign` signs as
it writes. Both installers, for the wheel they download, fetch `SHA256SUMS` and `SHA256SUMS.sig`, install
`cryptography`, `cffi` and `pycparser` into a scratch folder against the lock's hashes, which they pin, verify the
signature and the wheel's digest, and only then stop an instance for an upgrade and install; afterwards they write
what they checked beside the program, which `bounded-agent version` and the hub print. A wheel named on the command
line or by `BRA_WHEEL`, or one built from a clone, isn't checked, and they say so. `BRA_RELEASE` names another place
with a release's files. The gate gained a "release key" step, which fails until Person A pins a key. Threat-model
T25 updated and T66 added.

**Checked.** `tests/program/test_release_sign.py` (13 tests), with throwaway keys. Beyond the suite, on 2026-12-05,
each installer ran end to end against a signed release in a folder (`BRA_RELEASE`): a wheel built from the working
tree, the files `release_assets.py` writes, signed with a throwaway key that a copy of each installer pinned. The
copies didn't stop instances or edit the shell's PATH, and installed into scratch tool folders:

| Run | Windows (`install.ps1`, PowerShell 5.1) | Linux (`install.sh`, `python:3.14-slim` in Docker) |
| --- | --- | --- |
| The signed release | Installed; `version` printed "signature verified with ed25519:…" and the wheel's digest | The same |
| One byte added to the wheel | "isn't the file the signed SHA256SUMS names"; nothing installed | The same |
| A signature of zeros | "isn't signed by the key this installer pins"; nothing installed | Not run |
| A wheel named on the command line | Not run | Installed; "Not checking the wheel's signature"; `version` says "not checked" |

The check's own packages installed by hash on both systems (`--require-hashes`), so the universal lock's hashes
cover each platform's wheel of `cryptography` and `cffi`.

**The key.** On 2026-12-05 Person A made the release key with `dev/release_sign.py --new-key` at their own terminal
(the passphrase and the private key never left it), and it was pinned with `--pin`: `ed25519:916bdb6a5e6fdc2a`,
whose public half is `ORFM9nB4fT73woKIxtLVls46UgvwDT+itk45GRgNKyc=`. `--check` passes. No release is signed with it
yet: the first is SHIP-8's.

## Operators and sign-in (TRUST-1, 2026-12-05)

**Built.** `product/operators.py` keeps the list (`operators.json` in the private folder: each operator's name, role
and a scrypt hash of their password), the sessions (in one process's memory, a cookie for its port) and who a
request acts for (`CURRENT`). `bounded-agent operator list|add|password|local|remove` writes the list, with the
password typed twice at a prompt that doesn't echo it. `webapp/signin.py` serves the sign-in page and its routes
for a dashboard and the hub. With someone listed:

- every dashboard and the hub serve the sign-in page at their own address until their viewer signs in; the page
  then names the operator and their role, with Sign out;
- every API route needs who it acts for (the page's session, the terminal's own operator, or the operator the hub
  names beside the local API token), and every change needs the role `ROLES` names for it (an approver to answer,
  an admin for the mode and the settings, a POST no row names an admin); the hub checks its own changes and names its
  operator to the instance, which checks again;
- each answer, undo, mode change and mark records the operator with their role: in the incident's step, the audit
  journal, the decision history's answer, the request and the mark; an incident's report names them; an answer
  taken while another step runs keeps who gave it; the watch's own loop never runs as a person;
- a list that can't be read lets nobody in.

With no one listed, nothing changes. A guide, [operators.md](../guides/operators.md), shows the roles and an SSH
tunnel; threat-model rows T62 to T65; D77 amended: the page names who is signed in and says why a change was
refused, rather than greying out what the role can't do.

**Checked.** Offline: `tests/core/test_operators.py` (12 tests: the list, roles, sessions ending idle, at their
lifetime, at a new password and at removal, failed sign-ins slowing down, the audit journal naming the operator),
`tests/webapp/test_signin.py` (13: every POST route's role, the page and its routes with no one listed and with a
team, each role on its routes, the terminal's and the hub's operator, an answer's record, a damaged list),
`tests/program/test_hub_signin.py` (4), `tests/program/test_operator_command.py` (5), two JS tests and
`tests/browser/test_signin_page.py` (2, in Chromium: the sign-in page under the content security policy, a wrong
password, the dashboard with who is signed in, Sign out, a viewer's change refused).

**Not run.** A second computer reaching a page through an SSH tunnel: a person's check, as the guide describes.

