---
name: playbook-evasion-execution
description: What to weigh when reviewed rules tag stealth, defense impairment or execution (a familiar name in an odd place, a tool stopped, a script run).
---
## Playbook: stealth, execution and defense impairment

Reviewed rules tagged techniques that hide (a name or place that looks legitimate, a logging or security tool
stopped or changed) or run code (a script or a command interpreter). A tag is evidence to weigh, never proof, and
this playbook says what to weigh, never what to pick.

### For the Investigation agent

- A process with a familiar name in an unfamiliar place, or a listed one started by an unusual parent, is a fact:
  cite its start.
- A logging, monitoring or security tool stopped or changed is a fact that also limits what the evidence can show:
  name that under missing_evidence.
- A script run by an account that doesn't run scripts, or at an unusual time, is weighed against an
  administrator's work and the scheduled jobs the baseline lists.

### For the Response agent

- After a tool was stopped, the evidence may be incomplete: say so under open_questions, and weigh options that
  hold even if more happened than the events show.
- An option that stops the process or isolates the host stops what runs now; starting the tool again is a repair
  or a recommendation.
