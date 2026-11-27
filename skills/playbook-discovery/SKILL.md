---
name: playbook-discovery
description: What to weigh when reviewed rules tag discovery or reconnaissance (listing files and folders, scanning services, trying many names or paths).
---
## Playbook: discovery and reconnaissance

Reviewed rules tagged techniques that look around: listing files and folders, scanning services, trying many
names or paths. A tag is evidence to weigh, never proof, and this playbook says what to weigh, never what to pick.

### For the Investigation agent

- Looking around alone reads and changes nothing: say so. What matters is who did it, how much, and what came
  next.
- Many denied or not-found requests from one client in a short time is a fact; that it is a scan is an
  explanation, weighed with a crawler, a broken link or a client set up wrong.
- Tie it to anything that follows it in the window: a sign-in, a read, a transfer.

### For the Response agent

- Looking around that changed nothing seldom calls for more than the least disruptive option that slows it, or
  continued monitoring; what follows it is what to weigh.
- A limit on one client that lifts itself costs little; refusing the client costs more when others share it.
