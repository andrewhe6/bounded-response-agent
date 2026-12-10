# 0012: Operators, signed releases and a bill of materials

**Status: accepted, 2026-12-05 (decision D77), by Person A (D56)**, before the TRUST area was built. Tasks TRUST-1
(operators and sign-in), TRUST-2 (signed releases) and TRUST-3 (a bill of materials) in
[CHECKLIST.md](https://github.com/andrewhe6/bounded-response-agent/blob/b35d2a705d98d3aac5260431ddcf1127fb929958/CHECKLIST.md) build what D59 and D61 left for later. D59 said that several operators sign in and
are named in the record, and that the hub stays on loopback; this decision says how they sign in, what each role may
do and how a release can be checked before it is installed.

## D77: who answers, and what was released

Amends D59 and D61.

### Operators (TRUST-1)

- **One list for the computer.** `operators.json` in the private folder names each operator, their role (viewer,
  approver or admin) and a scrypt hash of their password (the standard library's), never the password itself. Only
  the terminal writes it: `bounded-agent operator add|remove|password|list`, the password typed at a prompt that
  doesn't echo it. The page and the hub never set one; they show the command, as they do for the model key (D71).
- **Sign-in is on once someone is listed.** The first operator must be an admin, and the last admin can't be removed
  while anyone else is listed. With no list, the page works as it does today for the computer's one user (D39), so
  the demo and a first run ask nothing more.
- **A session.** With sign-in on, the dashboard and the hub serve their page only after sign-in. A session is a
  random value in an HttpOnly, SameSite=Strict cookie named for the port, kept in the process's memory, so a restart
  ends it; it also ends after 30 minutes idle, after 12 hours, or at sign-out. Failed sign-ins slow down, by name and
  for the whole process. The page's token and the local API token keep their jobs (T38, T46): a call from the page
  needs the page's token and the session.
- **Roles.** A viewer reads. An approver also answers requests (approve, reject, another option), asks for and
  answers an undo or a repair, dismisses requests, marks a flag expected and starts an analysis. An admin also
  changes the mode, turns the watch on or off, disables and enables, drafts the policy, relearns, maps, and on the hub
  starts, stops, attaches, reviews, pins, detaches and sets autostart. The instance checks the role on every route
  it serves, and a change no row names needs an admin; the page shows who is signed in with their role and says
  why a change was refused.
- **The terminal and the hub.** The terminal holds the local API token, which only the computer's user can read; it
  acts as the operator the list names as the computer's own (the first admin, unless `operator add --local` names
  another). The hub names its signed-in operator to an instance, which checks that operator's role itself. `/mcp`
  is unchanged: the local API token alone, for the computer's own programs.
- **The record.** Every approval, rejection, undo, repair, mode change and mark records the operator and their role
  beside its source (dashboard, terminal or hub).
- **Reach.** Everything stays on loopback. Another operator reaches a dashboard or the hub through an SSH tunnel to
  the same port, directly or across a private network such as Tailscale; the Host check stays, so the tunnel keeps
  the port. Bounded Response serves no TLS and listens on no other address.
- **What could go wrong.** A tunnel someone else on the far computer uses still needs a sign-in; a stolen session
  is bounded by its cookie, its idle time and a restart; an operator past their role is refused by the instance;
  password guessing is slowed and the hash is costly. Threat-model rows T62 to T65.

### Signed releases (TRUST-2)

- **Person A's key.** An Ed25519 key, made and kept in the private folder by `dev/release_sign.py --new-key`,
  encrypted with a passphrase and never in a repository. Its public key is pinned in both installers and in the code,
  and a test holds the three to one value.
- **What is signed.** A release carries `SHA256SUMS`, the digest of each of its files (the wheel, both installers,
  the lock and the bill of materials), and `SHA256SUMS.sig`, the key's signature of it.
- **What the installers check.** For the wheel they download from the release, they download both files, verify the
  signature with the pinned key and check the wheel's digest before anything is installed; any failure installs
  nothing. They verify with `cryptography` installed into a scratch environment against hashes pinned in the
  installer itself (the lock's versions, which a test holds), so nothing unchecked runs first. A wheel the person
  names, or one built from a clone, isn't checked, and the installer says so. `BRA_RELEASE` may name another place
  with the release's files (a folder or a URL); they are checked the same way.
- **What `version` says.** The installer records what it checked beside the installed program, in its own
  environment's folder, so the record goes with the install it describes: the version, the wheel's digest and
  whether its signature was verified, with the key's fingerprint, or why it wasn't. `bounded-agent version` and the
  hub print it.
- **What it doesn't cover.** A one-line install trusts the place the installer comes from; the installers' own
  digests are in the signed `SHA256SUMS`, which a person can check by hand, as the install guide shows. A new key
  needs new installers. Threat-model T25's gap is closed for the wheel, and T66 names the installer's.

### A bill of materials (TRUST-3)

- **From the lock.** `dev/sbom.py` writes a CycloneDX 1.6 JSON document from the lock alone: every locked package
  with its version, package URL, hashes, environment marker and what needs it, and Bounded Response itself with its
  wheel's digest. The same lock and wheel give the same bytes. It is released with each release and listed in
  `SHA256SUMS`.
- **The audit.** `dev/lock.py --audit` reads pip-audit's report: a known vulnerability with a fix holds the release
  until the lock moves; one with no fix yet is listed and doesn't hold it. The release record names both.
