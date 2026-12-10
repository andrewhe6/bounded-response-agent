# REAL: real systems, target by target

> **Untested on a real system.** Merged on the offline suite alone: no drill has run, no real system has been attached, and no live model call was made. Treat it as untested until the drills and live checks below are recorded here.

Tasks REAL-2 to REAL-6 of [the checklist](https://github.com/andrewhe6/bounded-response-agent/blob/b35d2a705d98d3aac5260431ddcf1127fb929958/CHECKLIST.md), built on branch `real-systems`, stacked on REAL-1's
`real` (decision [D79](../decisions/0014-real-targets.md), proposed), one commit per task. Each section says what was
built, what checks it, and what is still to run. A task's box is ticked only once its drill and live checks are
recorded here.

## The owner's Compose apps (REAL-2, 2026-12-06)

**Built.** `bounded-agent consent <system> review` asks which attached copy, with synthetic data, each agreed action
was drilled on (`drill_system`), and records nothing until that copy is another attached system whose standing is
synthetic, whose manifest declares each action with the same kind, and whose decision history shows each one applied
and verified, then undone or ended by its own clock; the review step records the copy, and a signed review that
agrees to any change without one doesn't verify. The watch compares Bounded Response's own controls with what each
scan shows: one that vanished with no `control_changed` event (an app's own restart), or with a new run, is named in
the log and on the open incident and counted as not in effect, never sent again by itself. The recipes (USE-4),
redaction (D78) and `status`'s observation line were already there. [real-systems.md](../guides/real-systems.md) is
the guide.

**Checked.** `tests/program/test_consent_command.py` (a drill's every condition, and a review refused without one),
`tests/core/test_consent.py` (a review step's drill in the signed record) and `tests/webapp/test_dropped_control.py`
(on the sign-in test system: a limit the app dropped, one it lifted by its own clock, and a new run that kept or lost
it).

**Still to run.** The drill on a copy of one of the owner's apps, then the app itself attached with `--real`, live,
within the cap Person A set (40 model calls for REAL-2 to REAL-6).

## Linux hosts without containers (REAL-3, 2026-12-06)

**Built.** `templates/host/`: the host helper (`host_helper.py`, standard library and `contract_kit`), its
configuration's example, the nftables table it may change (`setup.nft`: two sets with timeouts and one input chain
that drops their addresses), and a hardened systemd unit (its own user, only `CAP_NET_ADMIN`). It reads sshd's sign-ins
from journald or the auth log, following the log across a rotation or a truncation, as `login` events; it declares one
control, `block_client` (temporary, its undo `unblock_client`), which adds or deletes one element through `nft` with a
fixed argument list; it refuses special, protected and in-session addresses, and every address when the sessions
can't be read. The wheel ships the folder.

**Checked.** `tests/program/test_host_helper.py` (27 tests), with `nft` and `ss` faked as the commands answer: the
lines read and left out, a client refused through the right set and let in again, every address it must never
refuse, an unreadable session list and a failing `nft`, each configuration mistake, and the log followed.

**Still to run.** The drill on a disposable virtual machine (Person A provides it), then a real host, live, within the
cap.

## Remote Docker hosts (REAL-4, 2026-12-06)

**Built.** No new code, by design (D79): the instance runs on the remote host, installed and attached there, so
attach's commands stay on the engine they run on (D26) and a remote engine stays refused (T21, T25). The guide's
[remote section](../guides/real-systems.md#remote-docker-hosts) writes the trust boundary down first: who can reach
the host, where the tokens live, and what a lost connection does to an operation in flight. Threat-model T75.

**Checked.** What it relies on is already tested: loopback binding with the Host check and sign-in through a tunnel
(`tests/webapp/test_signin.py`, TRUST-1), and attach refusing `DOCKER_HOST` and remote contexts
(`tests/program/test_attach.py`, `tests/program/test_review.py`).

**Still to run.** A remote lab (a virtual machine with Docker and a lab system, Person A provides it), reached through
the tunnel; then a real remote host, live, within the cap.

## Kubernetes (REAL-5, 2026-12-06)

**Built.** `templates/kubernetes/`: the Kubernetes helper (`k8s_helper.py`, standard library and `contract_kit`), its
image (`Dockerfile`, non-root) and `helper.json` (a service account, a Role in one namespace, its binding, a ConfigMap
and a Deployment that is non-root, read-only and without capabilities). It reads the namespace's events and its pods'
restarts through the API server, and declares two controls, each with its reversal: `isolate_workload` (kind
`isolate_host`, temporary), a deny-all NetworkPolicy for one listed workload, and `scale_to_zero` (kind `degrade`),
one listed deployment stopped with its replica count kept. It listens on its pod's loopback, reached through
`kubectl port-forward`. When it starts again it lifts an isolation an earlier run left, and keeps a deployment an
earlier run stopped stopped, named in its health. The wheel ships the folder. Threat-model T76.

**Checked.** `tests/program/test_k8s_helper.py` (21 tests), through a fake API server that keeps NetworkPolicies and
deployments as Kubernetes would: a workload isolated and released, a deployment stopped and restored with its count,
protected, unlisted and malformed targets refused before the API server hears of them, an API server that refuses or
is gone, the events read without their messages, what an earlier run left settled, each configuration mistake, and
the Role checked for what it must never allow.

**Still to run.** The drill on a local cluster (kind, Person A provides it), then a real namespace, live, within the
cap.

## Verify and document (REAL-6, 2026-12-06)

**Built.** Each target has its offline tests (above), a section of [the real-systems guide](../guides/real-systems.md),
and its row in [modes and safety](../parts/modes-and-safety.md#each-kind-of-real-system).

**Still to run, within Person A's cap of 40 model calls.** Each target's drill (a Compose copy, a virtual machine, a
remote lab, a kind cluster: Person A provides them), then its live check on a real system whose owner agreed, each
recorded here with its model usage and its real outcome. Approving or rejecting a request in a live check is the
person's own act. The boxes of REAL-2 to REAL-6 are ticked only then.
