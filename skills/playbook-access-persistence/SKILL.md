---
name: playbook-access-persistence
description: What to weigh when reviewed rules tag initial access, persistence or privilege escalation (a way in, and what is added to stay).
---
## Playbook: initial access and persistence

Reviewed rules tagged techniques that get in (an exploited public application, an outside remote service, a valid
account) or stay and gain more (a new or changed account, a scheduled task, a key added). A tag is evidence to
weigh, never proof, and this playbook says what to weigh, never what to pick.

### For the Investigation agent

- Name the way in: the request, sign-in or service, and its result. A valid account's sign-in is ordinary unless
  where, when or what follows it isn't.
- List what was added or changed to stay: a new account, a changed role or group, a scheduled task, a key. Give
  each its event, and say whether the baseline expects it.
- Weigh the routine causes: an administrator's change, a deployment, a scheduled job the baseline lists.
- Under missing_evidence: changes made before the window, and who asked for a change.

### For the Response agent

- Weigh both the way in, which an option may close, and what was added to stay, which an option may remove or
  disable. Closing only the way in leaves what was added: say so under leaves_open.
- For a new or changed account, disabling it or resetting its secret stops its use. It costs whoever relies on it,
  which may be no one for an account the baseline doesn't list.
- A task or key that no connector can remove is a recommendation, never sent.
