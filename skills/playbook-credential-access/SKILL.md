---
name: playbook-credential-access
description: What to weigh when reviewed rules tag credential access (guessing, spraying, stuffing or stealing a secret or token).
---
## Playbook: credential access

Reviewed rules tagged techniques that guess, reuse or steal a sign-in secret or a token. A tag is evidence to weigh,
never proof, and this playbook says what to weigh, never what to pick.

### For the Investigation agent

- Count the attempts by account and by client. Many accounts from one client reads as spraying or stuffing; many
  attempts on one account reads as guessing. Say which the events show.
- Tell denied attempts from a success. A success for an account after its failures, from the same client, is the
  fact that matters most: cite it.
- Weigh the routine causes: a mistyped or changed password, a client address several people share, a service
  retrying with an old secret, a check the baseline lists.
- A token or key used from a client or at a time the baseline doesn't list is a fact; that it was stolen is an
  explanation.
- Under missing_evidence: whether a successful sign-in did anything after it, and whether the client is the
  account owner's.

### For the Response agent

- While every attempt is denied, an option that slows or refuses the client stops the guessing and leaves the
  account working. Once one succeeded, the account's sessions and its secret are part of what to stop.
- Many accounts from one client: an option aimed at the client covers them all. Many clients on one account: an
  option aimed at the account does.
- A client address may be shared by ordinary users, so refusing it costs more than its count suggests: say so in
  mission_impact.
- A limit that lifts itself costs less than a block; resetting or disabling an account stops its owner's work too.
