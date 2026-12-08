# The Kubernetes helper

> **Untested** (D84): this helper has never run on a real cluster. Use it on a local cluster (kind) with synthetic
> data only, for a drill; real-system support is experimental.

A small program that lets Bounded Response watch one Kubernetes namespace, cut one listed workload off the network,
and stop one listed deployment, each with its undo (REAL-5, decision
[D79](../../docs/decisions/0014-real-targets.md)). It runs in the namespace under a service account that may do only
that, and Bounded Response reaches it through `kubectl port-forward` on loopback
([real systems](../../docs/guides/real-systems.md#kubernetes)).

| File | What it is |
| --- | --- |
| `k8s_helper.py` | The helper: reads events and pods through the API server, serves the contract |
| `helper.json` | Its service account, Role, RoleBinding, ConfigMap and Deployment, for one namespace (`shop`: edit it) |
| `Dockerfile` | Its image: standard library and `contract_kit`, non-root |

## Try it on a local cluster first

With [kind](https://kind.sigs.k8s.io/) and a test namespace holding a copy of the workload with synthetic data:

```
python dev/vendor_kit.py templates/kubernetes          # from a clone of Bounded Response
docker build -t bounded-response-k8s-helper:local templates/kubernetes
kind load docker-image bounded-response-k8s-helper:local
kubectl -n shop create secret generic bounded-response-tokens   --from-file=read.token=<read token file> --from-file=control.token=<control token file>
kubectl apply -f templates/kubernetes/helper.json       # after editing the namespace, the ConfigMap and the Role
kubectl -n shop port-forward deploy/bounded-response-helper 8796:8796
bounded-agent attach http://127.0.0.1:8796 --synthetic
```

The token files are the ones `bounded-agent attach` made in the system's folder of the private folder
(`systems/<system>/secrets/`); `kubectl create secret` reads them without printing them. Attach first to make
them, then create the Secret and restart the helper.

The Role names each NetworkPolicy and deployment the helper may touch (`resourceNames`): keep it in step with the
ConfigMap's `workloads` and `deployments`. A NetworkPolicy only isolates where the cluster's network plugin enforces
it (kind's default does).

## What it never does

- It never runs `kubectl exec`, reads a Secret, or acts outside its namespace; its Role allows none of it.
- It never touches a workload or a deployment the configuration doesn't list, or one `protected` names.
- It isolates a workload for at most `max_isolation_seconds`; it scales a deployment to zero only with its replica
  count kept beside it, which its undo puts back.
- It listens on its pod's loopback only: `kubectl port-forward` reaches it, nothing else in the cluster does.
- When it starts again, it lifts an isolation an earlier run left and records it; a deployment an earlier run stopped
  stays stopped, and its health names it until a person restores it.
- It prints nothing a token could be in.
