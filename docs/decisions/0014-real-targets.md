# 0014: Real systems, target by target

**Status: accepted, 2026-12-06 (decision D79), when Person A (D56) merged the pull request that builds REAL-2 to
REAL-6 (#44)**, stacked on REAL-1's ([0013](0013-real-systems.md), D78). D84 ([0016](0016-revision-17.md)) then
amended it: real systems are experimental, and the templates past a Compose app are untested, for a drill on a
copy only. D58 named the targets in order: the
owner's own Compose apps on this computer, Linux hosts without containers, remote Docker hosts, then Kubernetes. This
decision says how each is reached, with nothing more permissive than D78 allows a real system.

## D79: one shape per target, the same boundary for all

Amends D58; keeps D26, D78 and the threat model's T21 and T25 as they are.

### The owner's Compose apps (REAL-2)

- **A drill before the review.** `bounded-agent consent <system> review` names the copy of the app, with synthetic
  data, that it was drilled on: an attached system whose standing is synthetic and whose manifest declares each
  agreed action with the same name and kind. The review is refused until the copy's decision history shows each
  agreed action applied and verified, and then undone (or ended by its own clock). The review step records the
  copy's name.
- **A control the app dropped.** When a control Bounded Response verified no longer holds and nothing lifted it (no
  `control_changed` event for it or its reversal, as after the app's own restart), the watch says so, puts it on the
  open incident, and treats it as not in effect. It is never sent again by itself: a new analysis, and the person's
  approval where the standing needs it, apply it again.
- The recipes (USE-4) are the start, redaction is on (D78), and `status` shows the observation period.

### Linux hosts without containers (REAL-3)

- **A host helper** (`templates/host/`), not a shell: a small program that serves the agent contract on loopback
  with `contract_kit`, run by systemd as its own user with only `CAP_NET_ADMIN`.
- **Reads:** the auth log (a file, or journald through `journalctl` with a fixed argument list), each sign-in a
  standard `login` event, as the authlog lab's adapter reads them.
- **One control:** refuse one client address (`block_client`), temporary, as an element with a timeout in one
  nftables set the person creates once (`setup.nft`); its reversal deletes that element. The helper runs `nft` with
  a fixed argument list for that set alone, never a command line.
- **Protected targets:** loopback and link-local addresses, the addresses the configuration names (the operator's
  own), and every address with an SSH session to the host when the request comes; each is refused before `nft` runs.
- A drill on a disposable virtual machine first.

### Remote Docker hosts (REAL-4)

- **The instance runs on the host**, installed and attached there as on this computer: attach's commands stay local
  to the engine they run on (D26), and a remote engine through a Docker context stays refused (T21, T25).
- **The hub and the dashboards reach it through an SSH tunnel** to the same port (D59, D77): the tunnel carries the
  page, never a session or a token, and the instance's operators sign in.
- **A lost connection** loses only the view: the operations journal, the lease and every grant are on the host, so an
  operation in flight completes or is reconciled there, and an approval that didn't arrive was never given.
- The trust boundary is written in [the real-systems guide](../guides/real-systems.md#remote-docker-hosts) before any
  remote system is attached; a remote lab first.

### Kubernetes (REAL-5)

- **An in-cluster helper** (`templates/kubernetes/`) serves the agent contract for one namespace, through a service
  account whose Role allows only what it needs there: read pods and events; create NetworkPolicies, and read and
  delete the ones it names; read and patch the deployments the configuration lists. Kubernetes can't limit a create by
  name, so the owner's review agrees to that (T76).
- **Two controls, each with its reversal:** isolate one workload with a deny-all NetworkPolicy on its pods
  (`isolate_host`), and scale one listed deployment to zero, keeping its replica count to restore (`degrade`).
- **Reads through the API server**, never `kubectl exec`: the namespace's events and its pods' restarts and
  readiness, as contract events and counters.
- Bounded Response reaches the helper through `kubectl port-forward` to its pod's loopback, where it listens alone.
  When the helper starts again, it lifts an isolation an earlier run left, as the kit asks of a new run, and keeps a
  deployment an earlier run stopped stopped, named in its health: it never starts a workload by itself. A local
  cluster (kind) as the lab first.

### What stays (all targets)

Declared operations only, on targets from the evidence; one Policy Gate; a one-use grant for every execution; the
journal before every dispatch; D78's consent, standing, stricter limits and redaction. Each target's live checks,
within the cap Person A sets, are recorded in `docs/releases/` before its box is ticked (REAL-6).
