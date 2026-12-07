"""The Kubernetes helper (REAL-5, D79): one namespace's events through the API server, and two controls with their
reversals, through a fake API server that keeps NetworkPolicies and deployments as Kubernetes would.

The helper's whole path runs through the contract kit, as Bounded Response reaches it; no cluster is touched.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

FOLDER = Path(__file__).resolve().parents[2] / "templates" / "kubernetes"
_spec = importlib.util.spec_from_file_location("k8s_helper", FOLDER / "k8s_helper.py")
k8s_helper = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(k8s_helper)

READ, CONTROL = "kube-read-token-0123456789", "kube-control-token-9876543210"
CONFIG = {"system": "shop", "event_prefix": "kube", "listen": {"port": 8796},
          "secrets": {"read_token": "/secrets/read.token", "control_token": "/secrets/control.token"},
          "workloads": {"web": {"app": "web"}, "ingress": {"app": "ingress"}}, "deployments": ["web", "ingress"],
          "protected": ["ingress"], "max_isolation_seconds": 900}
NETWORK = "/apis/networking.k8s.io/v1/namespaces/shop/networkpolicies"
APPS = "/apis/apps/v1/namespaces/shop/deployments"


class FakeAPI:
    """The API server's answers for one namespace: NetworkPolicies, deployments, events and pods."""

    def __init__(self) -> None:
        self.policies: dict[str, dict] = {}
        self.deployments = {"web": {"metadata": {"name": "web", "annotations": {}}, "spec": {"replicas": 3},
                                    "status": {"readyReplicas": 3}},
                            "ingress": {"metadata": {"name": "ingress"}, "spec": {"replicas": 1},
                                        "status": {"readyReplicas": 1}}}
        self.events: list[dict] = []
        self.pods = [{"metadata": {"name": "web-1"}, "status": {"containerStatuses": [{"restartCount": 0}]}}]
        self.calls: list[tuple[str, str]] = []
        self.down = False

    def __call__(self, method: str, path: str, body=None, content_type: str = "application/json"):
        self.calls.append((method, path))
        if self.down:
            return 0, None
        assert "/namespaces/shop/" in path and "exec" not in path and "secrets" not in path
        if path == NETWORK and method == "POST":
            name = body["metadata"]["name"]
            if name in self.policies:
                return 409, None
            self.policies[name] = body
            return 201, body
        if path.startswith(NETWORK + "/"):
            name = path.rsplit("/", 1)[1]
            if method == "GET":
                return (200, self.policies[name]) if name in self.policies else (404, None)
            if method == "DELETE":
                return (200, self.policies.pop(name)) if name in self.policies else (404, None)
        if path.startswith(APPS + "/"):
            found = self.deployments.get(path.rsplit("/", 1)[1])
            if found is None:
                return 404, None
            if method == "GET":
                return 200, json.loads(json.dumps(found))
            if method == "PATCH":
                assert content_type == "application/merge-patch+json"
                annotations = found["metadata"].setdefault("annotations", {})
                for key, value in body["metadata"]["annotations"].items():
                    if value is None:
                        annotations.pop(key, None)
                    else:
                        annotations[key] = value
                found["spec"]["replicas"] = body["spec"]["replicas"]
                found["status"]["readyReplicas"] = body["spec"]["replicas"]
                return 200, found
        if path.startswith("/api/v1/namespaces/shop/events"):
            return 200, {"items": self.events}
        if path.startswith("/api/v1/namespaces/shop/pods"):
            return 200, {"items": self.pods}
        return 404, None


@pytest.fixture
def kube():
    api = FakeAPI()
    helper = k8s_helper.KubernetesHelper(dict(CONFIG), transport=api, namespace="shop",
                                         tokens={"read_token": READ, "control_token": CONTROL})
    return helper, api


def control(helper, action, target, operation, duration=None):
    body = {"operation_id": operation, "run_id": helper.contract.run_id, "target": target, "parameters": {}}
    if duration is not None:
        body["duration_seconds"] = duration
    return helper.contract.handle("POST", f"/controls/{action}", {"Authorization": f"Bearer {CONTROL}"},
                                  json.dumps(body).encode("utf-8"))


def read(helper, path):
    status, body = helper.contract.handle("GET", path, {"Authorization": f"Bearer {READ}"})
    assert status == 200, body
    return body


def test_a_workload_is_cut_off_by_a_policy_of_its_own_and_released(kube):
    helper, api = kube
    status, answer = control(helper, "isolate_workload", "web", "OP-00000000000A", duration=600)
    assert status == 200 and answer["status"] == "applied", answer
    policy = api.policies["bounded-response-isolate-web"]
    assert policy["spec"] == {"podSelector": {"matchLabels": {"app": "web"}}, "policyTypes": ["Ingress", "Egress"],
                              "ingress": [], "egress": []}
    assert policy["metadata"]["labels"] == {"app.kubernetes.io/managed-by": "bounded-response"}
    status, answer = control(helper, "release_workload", "web", "OP-00000000000B")
    assert status == 200 and api.policies == {}


def test_a_deployment_is_scaled_to_zero_with_its_count_kept_and_restored(kube):
    helper, api = kube
    status, answer = control(helper, "scale_to_zero", "web", "OP-00000000000C")
    assert status == 200 and answer["status"] == "applied", answer
    web = api.deployments["web"]
    assert web["spec"]["replicas"] == 0 and web["metadata"]["annotations"] == {k8s_helper.REPLICAS: "3"}
    assert helper.health().healthy is True  # stopped by Bounded Response, so not a failure of its own
    helper.scale(True, "web", {})  # again: the count before is kept, not overwritten with zero
    assert web["metadata"]["annotations"] == {k8s_helper.REPLICAS: "3"}
    status, answer = control(helper, "restore_scale", "web", "OP-00000000000D")
    assert status == 200 and web["spec"]["replicas"] == 3 and web["metadata"]["annotations"] == {}
    helper.scale(False, "web", {})  # nothing to restore: nothing sent
    assert [call for call in api.calls if call[0] == "PATCH"] == [("PATCH", f"{APPS}/web")] * 2


@pytest.mark.parametrize("action,target", [("isolate_workload", "ingress"), ("scale_to_zero", "ingress"),
                                           ("isolate_workload", "db"), ("scale_to_zero", "db"),
                                           ("isolate_workload", "web; kubectl")])
def test_a_protected_or_unlisted_target_is_refused_before_the_api_server_hears_of_it(kube, action, target):
    helper, api = kube
    status, answer = control(helper, action, target, "OP-00000000000E", duration=600 if "isolate" in action else None)
    assert status != 200 or answer.get("status") != "applied"
    assert not [call for call in api.calls if call[0] in ("POST", "PATCH", "DELETE")]
    with pytest.raises(k8s_helper.Refusal):
        (helper.isolate if action == "isolate_workload" else helper.scale)(True, target, {})


def test_an_api_server_that_refuses_or_is_gone_changes_nothing(kube):
    helper, api = kube
    api.down = True
    status, answer = control(helper, "scale_to_zero", "web", "OP-00000000000F")
    assert answer.get("status") != "applied" and api.deployments["web"]["spec"]["replicas"] == 3
    assert helper.health().healthy is False
    api.down = False
    api.deployments["web"]["metadata"]["annotations"] = {k8s_helper.REPLICAS: "lots"}
    with pytest.raises(k8s_helper.Refusal):
        helper.scale(False, "web", {})


def test_the_namespaces_events_and_restarts_are_read_through_the_api_server(kube):
    helper, api = kube
    api.events = [{"metadata": {"uid": "u1"}, "type": "Warning", "reason": "BackOff",
                   "involvedObject": {"kind": "Pod", "name": "web-1"}, "message": "secret=hunter22 not kept"},
                  {"metadata": {"uid": "u2"}, "type": "Normal", "reason": "Scheduled",
                   "involvedObject": {"kind": "Pod", "name": "web-2"}},
                  {"metadata": {"uid": "u3"}, "type": "Normal", "reason": "bad reason!",
                   "involvedObject": {"kind": "Pod", "name": "web-3"}}]
    helper.poll()
    api.pods[0]["status"]["containerStatuses"][0]["restartCount"] = 2
    helper.poll()  # the same events again: each is recorded once
    events = read(helper, "/events")["events"]
    assert [(event["outcome"], event["detail"]["reason"]) for event in events] == [("failed", "BackOff"),
                                                                                   ("observed", "Scheduled")]
    assert "hunter22" not in json.dumps(events)  # a message is never kept
    metrics = json.dumps(read(helper, "/metrics"))
    assert "pod_restarts" in metrics
    assert all(method == "GET" for method, _ in api.calls)


@pytest.mark.parametrize("change,message", [
    ({"extra": 1}, "takes only"), ({"namespace": "Shop!"}, "Kubernetes name"), ({"listen": {"port": 1}}, "listen"),
    ({"workloads": {"web": {}}}, "labels"), ({"deployments": ["Web"]}, "deployments"),
    ({"protected": [1]}, "protected"), ({"max_isolation_seconds": 86400}, "max_isolation"),
    ({"system": "Shop"}, "short lowercase")])
def test_a_configuration_the_helper_doesnt_take_names_what_is_wrong(change, message):
    with pytest.raises(ValueError, match=message):
        k8s_helper.validated({**CONFIG, **change})


def test_the_role_allows_only_what_the_helper_needs_in_its_namespace():
    documents = json.loads((FOLDER / "helper.json").read_text(encoding="utf-8"))["items"]
    kinds = [document["kind"] for document in documents]
    assert kinds == ["ServiceAccount", "Role", "RoleBinding", "ConfigMap", "Deployment"]  # no Service: loopback only
    assert "ClusterRole" not in kinds and "ClusterRoleBinding" not in kinds
    role = documents[1]
    allowed = {(group, resource, verb) for rule in role["rules"] for group in rule["apiGroups"]
               for resource in rule["resources"] for verb in rule["verbs"]}
    assert not {resource for _, resource, _ in allowed} & {"secrets", "pods/exec", "pods/attach", "roles",
                                                         "rolebindings", "serviceaccounts"}
    assert {verb for _, _, verb in allowed} <= {"get", "list", "create", "delete", "patch"}
    for rule in role["rules"]:
        if set(rule["verbs"]) & {"delete", "patch"}:
            assert rule.get("resourceNames"), rule  # only the objects it may change, by name
    pod = documents[4]["spec"]["template"]["spec"]
    container = pod["containers"][0]["securityContext"]
    assert pod["securityContext"]["runAsNonRoot"] is True and container["readOnlyRootFilesystem"] is True
    assert container["allowPrivilegeEscalation"] is False and container["capabilities"]["drop"] == ["ALL"]
    config = json.loads(documents[3]["data"]["k8s.json"])
    assert k8s_helper.validated(config) == config


def test_a_new_run_lifts_an_isolation_left_behind_and_keeps_a_stopped_deployment_stopped():
    api = FakeAPI()
    api.policies["bounded-response-isolate-web"] = {"metadata": {"name": "bounded-response-isolate-web",
                                                                 "labels": dict(k8s_helper.MANAGED)}}
    web = api.deployments["web"]
    web["spec"]["replicas"] = web["status"]["readyReplicas"] = 0
    web["metadata"]["annotations"] = {k8s_helper.REPLICAS: "3"}
    helper = k8s_helper.KubernetesHelper(dict(CONFIG), transport=api, namespace="shop",
                                         tokens={"read_token": READ, "control_token": CONTROL})
    assert api.policies == {}  # its time was lost with the earlier run: lifted, as the kit asks
    lifted = [event for event in read(helper, "/events")["events"] if event["event_type"] == "control_changed"]
    assert [(event["detail"]["action"], event["detail"]["reason"]) for event in lifted] == [
        ("isolate_workload", "helper_restarted")]
    assert web["spec"]["replicas"] == 0  # never started by the helper itself
    health = helper.health()
    assert health.healthy is False and health.services["web"] is False
    status, answer = control(helper, "scale_to_zero", "web", "OP-000000000010")  # this run takes it over
    assert status == 200 and answer["status"] == "applied" and helper.health().healthy is True
    assert not [call for call in api.calls if call[0] == "PATCH"]  # nothing changed in the cluster
    status, answer = control(helper, "restore_scale", "web", "OP-000000000011")
    assert status == 200 and web["spec"]["replicas"] == 3


def test_a_person_who_restores_a_left_deployment_clears_the_helpers_health():
    api = FakeAPI()
    web = api.deployments["web"]
    web["spec"]["replicas"] = 0
    web["metadata"]["annotations"] = {k8s_helper.REPLICAS: "3"}
    helper = k8s_helper.KubernetesHelper(dict(CONFIG), transport=api, namespace="shop",
                                         tokens={"read_token": READ, "control_token": CONTROL})
    assert helper.health().healthy is False
    web["metadata"]["annotations"], web["spec"]["replicas"] = {}, 3  # kubectl scale and annotate, by a person
    assert helper.health().healthy is True


def test_an_api_server_gone_at_the_start_settles_nothing_until_it_answers():
    api = FakeAPI()
    api.down = True
    helper = k8s_helper.KubernetesHelper(dict(CONFIG), transport=api, namespace="shop",
                                         tokens={"read_token": READ, "control_token": CONTROL})
    assert helper.settled is False and helper.health().healthy is False
    api.down = False
    helper.poll()
    assert helper.settled is True and helper.health().healthy is True
