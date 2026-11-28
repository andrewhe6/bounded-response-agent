---
name: playbook-exfiltration
description: What to weigh when reviewed rules tag collection or exfiltration (data gathered, staged or archived, then moved out).
---
## Playbook: collection and exfiltration

Reviewed rules tagged techniques that gather data (from a host, a share, a repository or cloud storage; staged or
archived) or move it out (over a web service or another protocol, in small or scheduled pieces, to a cloud
account). A tag is evidence to weigh, never proof, and this playbook says what to weigh, never what to pick.

### For the Investigation agent

- Follow the data: which account and process read it, where it was staged or archived, and which destination
  received it. Tie each step to its events.
- Tell an attempt from a completed transfer. A denied or failed send moved nothing; a completed one, and its size,
  is the fact that matters most.
- Compare the destination, the account, the volume and the time with the baseline's approved flows. An approved
  flow in an unusual volume is a different fact from a destination the baseline doesn't list.
- Weigh the routine causes: a backup, a sync, a report, a migration, a job whose destination moved.
- Under missing_evidence: the content, transfers that may have left before the window, and who owns the
  destination.

### For the Response agent

- Weigh each option by the flow it cuts: one destination, one flow, the account or the host. The narrowest that
  stops the transfers the facts show leaves the rest of the work running.
- Data already sent can't be called back: say so under leaves_open, and weigh what stops the next transfer.
- A destination an approved function also uses costs that function; the flow review says which.
- Data gathered but not yet sent: weigh whether its way out can be cut before it is used.
