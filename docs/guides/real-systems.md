# Real systems

How to let Bounded Response watch, and later act on, a system run for real: one whose records are about real people,
accounts or business. Every real system follows the same steps (decision D78), and each kind of target adds its own
(D79). Until a target's live checks are recorded in [the records](../releases/README.md), treat its section as a
drill on a copy, not a promise.

> **Experimental** (D84). Real-system support ships, tested offline and on one drill on a copy with synthetic data,
> but never on a real system. `attach --real` and `bounded-agent consent` say so first. The helpers for Linux hosts
> and Kubernetes, and the remote Docker host's steps, are untested: use them on a copy only, for a drill. Today a
> real system means the owner's own Compose app on this computer, drilled on a copy first
> ([AGENTS.md](../../AGENTS.md#safety-boundaries)).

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

*Untested: for a drill on a disposable virtual machine only (D84).* The second target (REAL-3). A host with no
Compose project gets a small **host helper**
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

## Remote Docker hosts

*Untested: for a drill on a virtual machine with a lab system only (D84).* The third target (REAL-4). Bounded
Response doesn't reach another computer's Docker engine: attach's commands run
only on the engine of the computer they run on, and a remote engine (`DOCKER_HOST`, a remote context) is refused
(threat model T21, T25). Instead, the instance runs **on the host itself**, and you reach its pages through an SSH
tunnel.

1. On the host: install Bounded Response ([install.md](install.md), `install.sh` on Linux), list its operators
   (`bounded-agent operator add`, [operators.md](operators.md)), and attach the system there, as on this computer.
2. From your computer: `ssh -N -L 8001:127.0.0.1:8001 you@host` (the instance's port, the same on both ends, so
   its Host check passes), then open `http://127.0.0.1:8001` and sign in. The hub the same way, on its port.

**The trust boundary, before any remote system is attached.**

| Question | The answer |
| --- | --- |
| Who can reach the host? | Whoever can sign in to it over SSH. Its instance and hub listen on its loopback only; a tunnel carries their pages, never a session or a token, and every page needs a sign-in once operators are listed (D77). Anyone with a shell on the host as the instance's user can read its tokens, as on this computer: give that account to no one else. |
| Where do the tokens live? | On the host: its private folder (the model key, the system's tokens, the lock and the consent record) and its runtime folder (the local API token, the store, the journals). Nothing is copied to your computer, and the hub on your computer doesn't reach a remote instance. |
| What does a lost connection do to an operation in flight? | Nothing: the operations journal, the writer lease and every grant are on the host, so an operation completes, or is reconciled through the system's read-only lookup, there. An approval whose request didn't arrive was never given; the page reads the request again when the tunnel is back, and it is still waiting or has expired. Automatic actions go on within the standing's limits with no one watching, as they do on this computer. |
| What does the host's owner agree to? | The same as for any real system (above): consent recorded on the host, its observation period, its review, a drill on a copy. |

Drill it on a remote lab first: a virtual machine with Docker and one of the lab systems, attached on the VM with
`--synthetic`, reached through the tunnel.

## Kubernetes

*Untested: for a drill on a local cluster only (D84).* The fourth target (REAL-5). One namespace gets a small **Kubernetes helper**
([templates/kubernetes/](../../templates/kubernetes/README.md)) that runs in it under a service account of its own and
serves the agent contract on its pod's loopback; you reach it with `kubectl port-forward` and attach it as any other
system.

- **What it reads:** through the API server, the namespace's events (a `workload_event` each: its reason, the object
  it is about and whether Kubernetes called it a warning, never its message) and its pods' restarts, as counters.
- **What it may change:** two things, each with its undo, on a target the configuration lists and `protected` doesn't
  name. `isolate_workload` (kind `isolate_host`, at most `max_isolation_seconds`, 15 minutes by default) creates a
  NetworkPolicy that selects the workload's pods and allows nothing in or out; `release_workload` deletes it.
  `scale_to_zero` (kind `degrade`) stops one deployment with its replica count kept in an annotation;
  `restore_scale` puts the count back.
- **Its rights:** a Role in its namespace only: read pods and events, create NetworkPolicies, and delete or patch
  only the ones it names (`resourceNames`): never a Secret, `exec`, another namespace or a cluster role. Its pod runs
  non-root, read-only, with every capability dropped.
- **When it starts again:** an isolation an earlier run left is lifted and recorded, as the kit asks of a system that
  starts a new run; a deployment an earlier run stopped stays stopped, and the helper's health names it until a person
  restores it, or a new `scale_to_zero` takes it over, which changes nothing in the cluster.

A NetworkPolicy isolates only where the cluster's network plugin enforces it: check yours. Drill it on a local cluster
first ([kind](https://kind.sigs.k8s.io/)), with a copy of the workload and synthetic data, attached with `--synthetic`;
then the real namespace, attached with `--real`.

```
kubectl -n shop port-forward deploy/bounded-response-helper 8796:8796
bounded-agent attach http://127.0.0.1:8796 --real
```
