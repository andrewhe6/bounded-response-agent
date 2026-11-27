---
name: playbook-lateral-movement
description: What to weigh when reviewed rules tag lateral movement (from one host or service to another, through remote services, shared content or reused tokens).
---
## Playbook: lateral movement

Reviewed rules tagged techniques that move from one host or service to another: remote services such as SSH,
shared content, or reused tokens and keys. A tag is evidence to weigh, never proof, and this playbook says what to
weigh, never what to pick.

### For the Investigation agent

- Map the path: which account reached which host, from which host, in what order, and whether each step succeeded.
- Compare each step with the baseline's remote sign-ins and service paths. A step the baseline lists is routine,
  even at an odd hour, unless something else about it isn't.
- A token or key used on a host it wasn't issued for is a fact. A shared file changed on one host and then run on
  another is two facts, each with its events.
- Under missing_evidence: what was done on each host after the step.

### For the Response agent

- Weigh where to cut: the account used, the host it came from, or the host it reached. Cutting at the host it came
  from stops further steps; cutting at the one it reached stops only that one.
- An account used on several hosts: an option on the account covers all of them, at the cost of its owner's work.
- Isolating a host also cuts every business function on it: name them in mission_impact.
