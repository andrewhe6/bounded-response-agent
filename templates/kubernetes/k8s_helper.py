"""An in-cluster helper that serves the agent contract for one Kubernetes namespace (REAL-5, decision D79).

Build its image from this folder with `contract_kit` vendored beside it (`python dev/vendor_kit.py <folder>` from a
clone of Bounded Response), apply `helper.json` (a service account, a Role in one namespace, a ConfigMap and the
helper's Deployment) after editing its ConfigMap, and reach it with `kubectl port-forward` on loopback: it listens on the pod's
loopback only, so nothing else in the cluster reaches it. The helper then:

- **reads** through the API server, never `kubectl exec`: the namespace's events (each a `workload_event`, with its
  reason, the object it is about and whether Kubernetes called it a warning) and its pods' restarts and readiness,
  as counters;
- **controls** two things, each on a target the configuration lists, with its reversal:
  - `isolate_workload` (kind `isolate_host`): a NetworkPolicy named for the workload that selects its pods and
    allows nothing in or out; `release_workload` deletes it. Temporary: the kit lifts it when its time is up.
  - `scale_to_zero` (kind `degrade`): one listed deployment scaled to zero, its replica count kept in an annotation
    of its own; `restore_scale` puts that count back and removes the annotation.
- **refuses** any workload or deployment the configuration doesn't list, and every one `protected` names (the
  helper's own, the ingress).
- **settles** what an earlier run left when it starts: an isolation lifted and recorded, a deployment it stopped
  left stopped and named in its health until a person restores it.

Its service account may do only that, in its own namespace (`helper.json`'s Role). It holds Bounded Response's read
and control tokens from a mounted Secret and prints nothing a token could be in. Standard library and `contract_kit`
only.
"""

from __future__ import annotations

import json
import os
import re
import ssl
import threading
import urllib.error
import urllib.request
from collections import OrderedDict
from pathlib import Path
from typing import Any, Callable

from contract_kit.listener import serve
from contract_kit.system import ContractSystem, Health, TargetedAction

CONFIG = Path(os.environ.get("K8S_HELPER_CONFIG", "/config/k8s.json"))
ACCOUNT = Path("/var/run/secrets/kubernetes.io/serviceaccount")
API = "https://kubernetes.default.svc"
POLL_SECONDS = float(os.environ.get("K8S_HELPER_POLL_SECONDS", "5"))
CONFIG_KEYS = {"system", "event_prefix", "business_unit", "namespace", "listen", "secrets", "workloads",
               "deployments", "protected", "max_isolation_seconds"}
NAME = re.compile(r"^[a-z0-9]([-a-z0-9]{0,61}[a-z0-9])?$")          # a Kubernetes object's name (DNS-1123 label)
LABEL = re.compile(r"^([A-Za-z0-9][-A-Za-z0-9_.]{0,62}/)?[A-Za-z0-9]([-A-Za-z0-9_.]{0,61}[A-Za-z0-9])?$")
SYSTEM = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
POLICY_PREFIX = "bounded-response-isolate-"
REPLICAS = "bounded-response.io/replicas-before"
MANAGED = {"app.kubernetes.io/managed-by": "bounded-response"}
MAX_SEEN = 2048

Transport = Callable[[str, str, Any, str], tuple[int, Any]]


def secret(path: str) -> str:
    token = Path(path).read_text(encoding="utf-8").strip()
    if len(token) < 16 or any(character.isspace() for character in token):
        raise ValueError("A token file holds one token of 16 characters or more.")
    return token


def validated(config: Any) -> dict[str, Any]:
    """The configuration, checked; ValueError names what is wrong."""
    if type(config) is not dict or set(config) - CONFIG_KEYS:
        raise ValueError(f"k8s.json takes only {sorted(CONFIG_KEYS)}.")
    for key in ("system", "event_prefix", "listen", "secrets"):
        if key not in config:
            raise ValueError(f"k8s.json needs {key!r}.")
    if not SYSTEM.fullmatch(str(config["system"])):
        raise ValueError("system is a short lowercase name.")
    if "namespace" in config and not NAME.fullmatch(str(config["namespace"])):
        raise ValueError("namespace is a Kubernetes name.")
    listen = config["listen"]
    if type(listen) is not dict or type(listen.get("port")) is not int or not 1024 <= listen["port"] <= 65535:
        raise ValueError("listen.port is a port from 1024 to 65535.")
    workloads = config.get("workloads", {})
    if type(workloads) is not dict or len(workloads) > 20 or not all(
            NAME.fullmatch(str(name)) and type(labels) is dict and 0 < len(labels) <= 4
            and all(type(key) is str and LABEL.fullmatch(key) and type(value) is str and LABEL.fullmatch(value)
                    for key, value in labels.items())
            for name, labels in workloads.items()):
        raise ValueError("workloads maps each workload's name to the labels that select its pods.")
    deployments = config.get("deployments", [])
    if type(deployments) is not list or len(deployments) > 20 or not all(
            type(name) is str and NAME.fullmatch(name) for name in deployments):
        raise ValueError("deployments lists the deployments that may be scaled to zero, by name.")
    protected = config.get("protected", [])
    if type(protected) is not list or not all(type(name) is str and NAME.fullmatch(name) for name in protected):
        raise ValueError("protected lists workloads and deployments, by name.")
    most = config.get("max_isolation_seconds", 900)
    if type(most) is not int or not 60 <= most <= 3600:
        raise ValueError("max_isolation_seconds is from 60 to 3600.")
    return config


def in_cluster(account: Path = ACCOUNT, base: str = API) -> Transport:
    """The API server, as the pod's service account reaches it: its token, and the cluster's CA."""
    context = ssl.create_default_context(cafile=str(account / "ca.crt"))

    def call(method: str, path: str, body: Any = None, content_type: str = "application/json") -> tuple[int, Any]:
        token = (account / "token").read_text(encoding="utf-8").strip()  # re-read: the kubelet rotates it
        data = json.dumps(body).encode("utf-8") if body is not None else None
        request = urllib.request.Request(base + path, data=data, method=method, headers={
            "Authorization": f"Bearer {token}", "Accept": "application/json",
            **({"Content-Type": content_type} if data is not None else {})})
        try:
            with urllib.request.urlopen(request, timeout=10, context=context) as response:
                raw = response.read(4 * 1024 * 1024)
                return response.status, json.loads(raw) if raw else None
        except urllib.error.HTTPError as error:
            return error.code, None
        except (urllib.error.URLError, OSError, ValueError):
            return 0, None
    return call


class Refusal(Exception):
    """The API server refused, or couldn't be reached; the control stays as it was."""


class KubernetesHelper:
    """One namespace's side of the agent contract."""

    def __init__(self, config: dict[str, Any], *, transport: Transport | None = None,
                 tokens: dict[str, str] | None = None, namespace: str | None = None) -> None:
        self.config = validated(config)
        self.namespace = namespace or config.get("namespace") or (ACCOUNT / "namespace").read_text().strip()
        if not NAME.fullmatch(self.namespace):
            raise ValueError("namespace is a Kubernetes name.")
        self.api = transport or in_cluster()
        self.workloads: dict[str, dict[str, str]] = dict(config.get("workloads", {}))
        self.deployments: list[str] = list(config.get("deployments", []))
        self.protected = set(config.get("protected", []))
        self.seen: OrderedDict[str, None] = OrderedDict()
        self.restarts: dict[str, int] = {}
        self.reachable = False
        self.settled = False
        self.left_stopped: set[str] = set()
        if tokens is None:
            tokens = {name: secret(path) for name, path in config["secrets"].items()}
        self.contract = ContractSystem(
            system=config["system"], event_prefix=config["event_prefix"],
            deployment_id=f"k8s-{self.namespace}"[:64], health=self.health,
            business_unit=config.get("business_unit", f"the workloads of {self.namespace}"),
            control_token=tokens["control_token"], read_token=tokens.get("read_token"),
            event_types=["workload_event"],
            functions=[{"name": name, "description": f"The {name} deployment serves"} for name in self.deployments],
            counters=[{"series": "pod_restarts", "description": "Container restarts in the namespace"},
                      {"series": "workload_events", "description": "The namespace's events, by kind"}])
        self.contract.add_action(TargetedAction(
            name="isolate_workload", kind="isolate_host", target_type="workload", target_format="identifier",
            target_description="one workload the configuration lists", disruption=6,
            description="Cut one workload off the network: a NetworkPolicy that allows its pods nothing in or out",
            switch=self.isolate, state=self.isolated, eligible=self.isolatable,
            max_duration_seconds=config.get("max_isolation_seconds", 900), reversal="release_workload",
            reversal_description="Delete the NetworkPolicy, so its pods reach and are reached as before",
            protected_targets=tuple(sorted(name for name in self.protected if len(name) <= 64))[:20]))
        self.contract.add_action(TargetedAction(
            name="scale_to_zero", kind="degrade", target_type="deployment", target_format="identifier",
            target_description="one deployment the configuration lists", disruption=8,
            description="Stop one deployment: scaled to zero, its replica count kept to restore",
            switch=self.scale, state=self.scaled, eligible=self.scalable, reversal="restore_scale",
            reversal_description="Scale it back to the replica count it had"))
        self.contract.new_run()
        self.settle()

    def settle(self) -> None:
        """What an earlier run of the helper left, once. An isolation is lifted, as the kit asks of a system that
        starts a new run, and recorded as the system's own act. A deployment it stopped stays stopped, since the
        helper never starts a workload by itself, and the helper's health says so until a person restores it or
        this run stops it again. Until the API server answers, nothing is settled and the helper isn't healthy."""
        try:
            for name in self.workloads:
                if self.isolatable(name) and self.isolated(name):
                    self.contract.end("isolate_workload", name, "helper_restarted")
            stopped = {name for name in self.deployments if self.scalable(name) and self.scaled(name)}
        except Refusal:
            return
        self.left_stopped, self.settled = stopped, True

    # ----- the API server

    def _call(self, method: str, path: str, body: Any = None, content_type: str = "application/json") -> tuple[int, Any]:
        status, answer = self.api(method, path, body, content_type)
        self.reachable = status != 0
        return status, answer

    def _base(self, group: str) -> str:
        return f"/api/v1/namespaces/{self.namespace}" if group == "core" else \
            f"/apis/{group}/namespaces/{self.namespace}"

    # ----- isolating one workload

    def isolatable(self, target: str) -> bool:
        return target in self.workloads and target not in self.protected

    def _policy(self, target: str) -> str:
        return f"{self._base('networking.k8s.io/v1')}/networkpolicies/{POLICY_PREFIX}{target}"

    def isolated(self, target: str) -> bool:
        status, answer = self._call("GET", self._policy(target))
        if status == 404:
            return False
        if status != 200 or type(answer) is not dict:
            raise Refusal("the API server didn't say")
        return (answer.get("metadata") or {}).get("labels", {}).get("app.kubernetes.io/managed-by") == "bounded-response"

    def isolate(self, on: bool, target: str, parameters: dict[str, int]) -> None:
        if not self.isolatable(target):
            raise Refusal("not a listed workload")
        if on:
            policy = {"apiVersion": "networking.k8s.io/v1", "kind": "NetworkPolicy",
                      "metadata": {"name": f"{POLICY_PREFIX}{target}", "namespace": self.namespace,
                                   "labels": dict(MANAGED)},
                      "spec": {"podSelector": {"matchLabels": dict(self.workloads[target])},
                               "policyTypes": ["Ingress", "Egress"], "ingress": [], "egress": []}}
            status, _ = self._call("POST", f"{self._base('networking.k8s.io/v1')}/networkpolicies", policy)
            if status not in (200, 201, 409):
                raise Refusal("the policy wasn't created")
        else:
            status, _ = self._call("DELETE", self._policy(target))
            if status not in (200, 202, 404):
                raise Refusal("the policy wasn't deleted")

    # ----- scaling one deployment to zero

    def scalable(self, target: str) -> bool:
        return target in self.deployments and target not in self.protected

    def _deployment(self, target: str) -> dict[str, Any]:
        status, answer = self._call("GET", f"{self._base('apps/v1')}/deployments/{target}")
        if status != 200 or type(answer) is not dict:
            raise Refusal("the deployment couldn't be read")
        return answer

    def scaled(self, target: str) -> bool:
        if target in self.left_stopped:
            return False  # an earlier run's: this run takes it over by stopping it again, which changes nothing
        found = self._deployment(target)
        annotations = (found.get("metadata") or {}).get("annotations") or {}
        return REPLICAS in annotations and (found.get("spec") or {}).get("replicas") == 0

    def scale(self, on: bool, target: str, parameters: dict[str, int]) -> None:
        if not self.scalable(target):
            raise Refusal("not a listed deployment")
        path = f"{self._base('apps/v1')}/deployments/{target}"
        found = self._deployment(target)
        self.left_stopped.discard(target)  # this run now holds it, or puts it back
        annotations = (found.get("metadata") or {}).get("annotations") or {}
        replicas = (found.get("spec") or {}).get("replicas")
        if on:
            if REPLICAS in annotations:
                return  # already scaled by Bounded Response: its count before is kept
            if type(replicas) is not int or replicas < 1:
                raise Refusal("nothing to scale down")
            patch = {"metadata": {"annotations": {REPLICAS: str(replicas)}}, "spec": {"replicas": 0}}
        else:
            before = annotations.get(REPLICAS)
            if before is None:
                return
            if not str(before).isdigit() or not 1 <= int(before) <= 1000:
                raise Refusal("the count before can't be read")
            patch = {"metadata": {"annotations": {REPLICAS: None}}, "spec": {"replicas": int(before)}}
        status, _ = self._call("PATCH", path, patch, "application/merge-patch+json")
        if status != 200:
            raise Refusal("the deployment wasn't patched")

    # ----- the reads

    def health(self) -> Health:
        services = {}
        for name in self.deployments:
            try:
                found = self._deployment(name)
            except Refusal:
                services[name] = False
                continue
            ready = (found.get("status") or {}).get("readyReplicas") or 0
            stopped = REPLICAS in ((found.get("metadata") or {}).get("annotations") or {})
            if not stopped:
                self.left_stopped.discard(name)  # a person restored it
            services[name] = (ready > 0 or stopped) and name not in self.left_stopped
        return Health(healthy=self.reachable and self.settled and all(services.values()),
                      requirement="Every listed deployment has a ready pod, unless this run of the helper stopped it; "
                                  "one an earlier run stopped waits for a person to restore it",
                      services=services or {"api": self.reachable})

    def poll(self) -> None:
        """One look at the namespace: its new events, and its pods' restarts."""
        if not self.settled:
            self.settle()
        status, answer = self._call("GET", f"{self._base('core')}/events?limit=200")
        if status == 200 and type(answer) is dict:
            for item in answer.get("items") or []:
                self._event(item)
        status, answer = self._call("GET", f"{self._base('core')}/pods?limit=500")
        if status == 200 and type(answer) is dict:
            for pod in answer.get("items") or []:
                name = (pod.get("metadata") or {}).get("name")
                count = sum(int(item.get("restartCount") or 0)
                            for item in (pod.get("status") or {}).get("containerStatuses") or [])
                if type(name) is str and count > self.restarts.get(name, count):
                    self.contract.count("pod_restarts", count - self.restarts[name])
                if type(name) is str:
                    self.restarts[name] = count

    def _event(self, item: Any) -> None:
        metadata = item.get("metadata") if type(item) is dict else None
        uid = (metadata or {}).get("uid")
        if type(uid) is not str or uid in self.seen:
            return
        self.seen[uid] = None
        while len(self.seen) > MAX_SEEN:
            self.seen.popitem(last=False)
        involved = item.get("involvedObject") or {}
        reason, kind, name = item.get("reason"), involved.get("kind"), involved.get("name")
        if not all(type(value) is str and LABEL.fullmatch(value) for value in (reason, kind, name)):
            return
        warning = item.get("type") == "Warning"
        self.contract.count("workload_events", kind="warning" if warning else "normal")
        self.contract.record("workload_event", str(name), "failed" if warning else "observed", reason=reason,
                             object_kind=kind, object_name=name)


def main() -> None:
    helper = KubernetesHelper(json.loads(CONFIG.read_text(encoding="utf-8")))
    serve(helper.contract, "127.0.0.1", helper.config["listen"]["port"])  # kubectl port-forward reaches it there
    stop = threading.Event()
    while not stop.is_set():
        try:
            helper.poll()
        except Exception:  # noqa: BLE001 - a failed look is tried again; its text could carry the cluster's data
            pass
        stop.wait(POLL_SECONDS)


if __name__ == "__main__":
    main()
