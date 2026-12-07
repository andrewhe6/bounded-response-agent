# Real systems

How to let Bounded Response watch, and later act on, a system run for real: one whose records are about real people,
accounts or business. Every real system follows the same steps (decision D78), and each kind of target adds its own
(D79). Until a target's live checks are recorded in [the records](../releases/README.md), treat its section as a
drill on a copy, not a promise.

[Modes and safety](../parts/modes-and-safety.md#a-real-systems-standing) explains the standing these steps earn.

## The steps every real system takes

1. **The owner agrees.** Whoever owns the system agrees, outside Bounded Response, that it may read what attach finds
   and propose changes. Without that, stop here.
2. **Drill on a copy first.** Run a copy of the system with synthetic data (the same app, made-up accounts and
   records) and attach it with `--synthetic`. Let Bounded Response apply each action you mean to allow on the real
   one, approve it, and undo it (or let its time run out). The copy's decision history is the drill's record.
3. **Attach the real system** with `--real`: attach asks who its owner is and whether they agreed, and records it.
   It observes only for seven days; `bounded-agent status` says `real: observing, day 3 of 7`.
4. **Review the observation period:** `bounded-agent consent <system> review`. Its manifest must be pinned
   (`bounded-agent review <system>`). It shows the flags of those days, asks whether you reviewed them, which actions
   the owner agreed may change the system, and the copy each was drilled on. It records nothing until the copy's
   history shows each one applied, verified and then undone or ended. Then every control waits for your approval.
5. **Opt in a kind, if the owner wants:** `bounded-agent consent <system> automatic rate_limit`. That kind then runs
   automatically within limits stricter than any lab's: one at a time, one an hour, ten minutes apart, two minutes
   long.
6. **Withdraw at any time:** `bounded-agent consent <system> withdraw` is Observe only at once.

Evidence from a real system reaches a hosted model aliased and redacted; a local model keeps it on this computer
([what the model sees](../reference/model-inputs.md#what-never-leaves)).

## Your own Compose apps on this computer

The first target (REAL-2). Attach the app as any Compose project ([attach.md](attach.md)): a
[recipe](attach.md#recipes-for-well-known-apps) fills what it can for a well-known app, and its adapter reads the
app's output and calls only the admin API the adapter's `adapter.json` names.

- **The copy.** A second Compose project from the same files, with another project name, its own published ports
  and volumes, and synthetic accounts (`docker compose -p myapp-copy up -d`, with the ports changed in an override
  file of yours), attached with
  `bounded-agent attach myapp-copy --synthetic`. Pin it, drill each action you mean to allow (approve it from its
  dashboard, then undo it), and name it when the real one's review asks (`drill_system`).
- **When the app restarts.** Some apps keep a control across a restart and some lose it. When a control Bounded
  Response applied no longer holds and nothing lifted it, the watch says so (`... no longer holds ..., though nothing
  lifted it (did the app restart?)`), puts it on the open incident and counts it as not in effect. It never sends it
  again by itself: the next analysis may propose it again, for your approval.

## Linux hosts without containers

The second target (REAL-3). A host with no Compose project gets a small **host helper**
([templates/host/](../../templates/host/README.md)) that serves the agent contract on `127.0.0.1`, and Bounded
Response is installed and attached on the same host.

- **What it reads:** sshd's sign-ins, from journald (`"source": {"journal": "ssh.service"}`) or the auth log
  (`"source": {"auth_log": "/var/log/auth.log"}`), each a standard `login` event, as the SSH host lab's are.
- **What it may change:** one thing, `block_client`: one client address refused at the host's firewall for a while
  (ten minutes by default, an hour at most), as an element with a timeout in one of the two nftables sets
  `setup.nft` makes. Its undo, `unblock_client`, deletes the element. The helper never changes a rule.
- **What it never refuses:** loopback, link-local, multicast and unspecified addresses; every address in
  `protected` (put your own there); and every address with an SSH session open to the host when the request comes.
  If it can't read the sessions, it refuses every address.
- **Its rights:** its own system user, only `CAP_NET_ADMIN`, a hardened systemd unit, `nft`, `ss` and `journalctl`
  with fixed argument lists, never a shell.

Drill it on a disposable virtual machine first: the same helper, a made-up account to try passwords against from a
second machine, and `--synthetic`. Then the real host, attached with `--real`.

```
bounded-agent attach http://127.0.0.1:8795 --real
```
