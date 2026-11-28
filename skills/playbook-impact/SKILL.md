---
name: playbook-impact
description: What to weigh when reviewed rules tag impact (data destroyed, encrypted or changed, or accounts taken from their owners).
---
## Playbook: impact

Reviewed rules tagged techniques that destroy, encrypt or change data, or take accounts away from their owners. A
tag is evidence to weigh, never proof, and this playbook says what to weigh, never what to pick.

### For the Investigation agent

- Count what changed: how many files or records, how fast, by which account and process, and whether each change
  completed. A burst of writes or renames by one process across many files is the fact that matters most.
- Tell routine bulk work (a migration, a cleanup job, an update the baseline lists) from changes no function
  explains.
- Note whether backups or their copies were touched, and whether accounts lost access, such as sign-ins newly
  denied for many accounts.
- Under missing_evidence: whether the changes can be undone, and what the data was.

### For the Response agent

- Time matters most: each minute more data changes. Weigh the options that stop the process or account doing it
  now against what they cost.
- Isolating a host stops everything on it; putting a file out of reach or stopping one account is narrower. The
  comparison says what each stops.
- Getting data back is a repair, not a control: name it under open_questions, or as a recommendation when no
  connector declares it.
- Data already changed stays changed: say so under leaves_open.
