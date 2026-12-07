"""Container-level controls (OPT-3, decision D80): a fixed catalog over one opted-in service of a local Compose project.

A manifest's `container_controls` names one project, one service of it and one of its networks. Bounded Response may
then disconnect that service from that network and connect it again, pause and unpause it, and restart it as a repair,
and nothing else:

    docker network disconnect <project>_<network> <container>     (undo: docker network connect ...)
    docker pause <container>                                       (undo: docker unpause <container>)
    docker restart --time 10 <container>                           (a repair, after the system's own)

Each runs as a fixed argument list on this computer's engine only (docker_local.py: never from a container, never
through `DOCKER_HOST` or another context), and only on the one container `docker ps` finds for the project's service
whose Compose file labels it `bounded-response.container: control`; `docker inspect` reads it back before and after.
None is ever automatic, contain first or trusted code's pick, and a system not recorded as synthetic has none (D80).
An optional `operations` narrows the catalog for a service that one of them would cut off from its own contract (the
range has one service, so it offers only the restart).
"""

from __future__ import annotations

import json
import re
from typing import Any, Mapping

from integrations.contract import docker_local

NAME = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}$")
CONTAINER_ID = re.compile(r"^[0-9a-f]{12,64}$")
LABEL = "bounded-response.container"
KEYS = {"project", "service", "network", "disruption", "label", "could_stop", "mission_disruption"}
OPERATIONS = ("disconnect_service", "pause_service", "restart_service")
# The forward operations, each with its undo, kind and how its readback shows it in effect.
FORWARD = {"disconnect_service": ("reconnect_service", "container_disconnect"),
           "pause_service": ("unpause_service", "container_pause")}
REPAIR = "restart_service"
NAMES = frozenset({*FORWARD, *(undo for undo, _kind in FORWARD.values()), REPAIR})


class ContainerProblem(Exception):
    """A container control that can't run, or didn't do what it should: nothing is retried."""


def validate(spec: Any) -> None:
    """The shape of a manifest's `container_controls`; ValueError says what is wrong."""
    if type(spec) is not dict or not KEYS <= set(spec) <= KEYS | {"operations"}:
        raise ValueError(f"container_controls names exactly {', '.join(sorted(KEYS))}, and may name operations.")
    chosen = spec.get("operations", list(OPERATIONS))
    if (type(chosen) is not list or not chosen or len(set(chosen)) != len(chosen)
            or any(item not in OPERATIONS for item in chosen)):
        raise ValueError(f"container_controls.operations lists some of {', '.join(OPERATIONS)}, once each.")
    for key in ("project", "service", "network"):
        if type(spec[key]) is not str or not NAME.fullmatch(spec[key]):
            raise ValueError(f"container_controls.{key} is a Docker name.")
    if type(spec["disruption"]) is not int or not 1 <= spec["disruption"] <= 8:
        raise ValueError("container_controls.disruption is 1 to 8: pausing ranks one above disconnecting.")
    for key in ("label", "could_stop", "mission_disruption"):
        if type(spec[key]) is not str or not 0 < len(spec[key]) <= 200:
            raise ValueError(f"container_controls.{key} is text of at most 200 characters.")


def actions(spec: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The catalog's entries for one opted-in service: two forward controls with their undos, and the repair."""
    service, network = spec["service"], spec["network"]
    chosen = spec.get("operations", OPERATIONS)
    return [action for action in [
        {"name": "disconnect_service", "target": f"{service}/{network}", "reversal": "reconnect_service",
         "kind": "container_disconnect", "disruption": spec["disruption"],
         "label": f"Disconnect {spec['label']} from {network}", "reversal_label": f"Connect {spec['label']} to {network}"},
        {"name": "pause_service", "target": service, "reversal": "unpause_service", "kind": "container_pause",
         "disruption": spec["disruption"] + 1, "label": f"Pause {spec['label']}",
         "reversal_label": f"Unpause {spec['label']}"},
        {"name": REPAIR, "target": service, "reversal": None, "kind": "repair", "disruption": None,
         "label": f"Restart {spec['label']}", "reversal_label": None}] if action["name"] in chosen]


def in_effect(action: str, state: Mapping[str, Any] | None) -> bool | None:
    """Whether a forward container control holds in a readback; None when it can't be told."""
    if state is None:
        return None
    if action == "disconnect_service":
        return state["connected"] is False
    if action == "pause_service":
        return state["paused"] is True
    return None


class Containers:
    """The one opted-in service of a manifest, read back and changed through the local docker CLI only."""

    def __init__(self, spec: Mapping[str, Any], runner: docker_local.Runner = docker_local.run,
                 refusal: Any = docker_local.refusal) -> None:
        validate(dict(spec))
        self.project, self.service, self.network = spec["project"], spec["service"], spec["network"]
        self.network_name = f"{self.project}_{self.network}"
        self.offered = {name for item in actions(spec) for name in (item["name"], item["reversal"]) if name}
        self.runner, self.refusal = runner, refusal

    def _docker(self, *arguments: str) -> str:
        why = self.refusal(self.runner)
        if why is not None:
            raise ContainerProblem(why)
        try:
            done = self.runner(["docker", *arguments], timeout=30)
        except Exception as problem:  # noqa: BLE001 - the CLI's text never travels
            raise ContainerProblem("The docker CLI didn't answer.") from problem
        if done.returncode != 0:
            raise ContainerProblem(f"docker {arguments[0]} failed.")
        return done.stdout or ""

    def find(self) -> str:
        """The one container of the project's service, by its Compose labels."""
        found = self._docker("ps", "--all", "--no-trunc", "--filter", f"label=com.docker.compose.project={self.project}",
                             "--filter", f"label=com.docker.compose.service={self.service}", "--format", "{{.ID}}")
        ids = [line.strip() for line in found.splitlines() if line.strip()]
        if len(ids) != 1 or not CONTAINER_ID.fullmatch(ids[0]):
            raise ContainerProblem(f"{self.project}'s {self.service} isn't exactly one container.")
        return ids[0]

    def state(self) -> dict[str, Any]:
        """The service's container read back: its ID, whether it runs, is paused and is on the network, and when it
        started. ContainerProblem when it isn't the opted-in container of the named project and service."""
        container = self.find()
        try:
            data = json.loads(self._docker("inspect", container))[0]
            labels = data["Config"]["Labels"] or {}
            status = data["State"]
            networks = data["NetworkSettings"]["Networks"] or {}
        except (ValueError, KeyError, IndexError, TypeError) as problem:
            raise ContainerProblem("docker inspect answered something else.") from problem
        if (labels.get("com.docker.compose.project") != self.project
                or labels.get("com.docker.compose.service") != self.service or labels.get(LABEL) != "control"):
            raise ContainerProblem(f"{self.service} isn't labeled {LABEL}: control in {self.project}.")
        return {"id": container, "running": status.get("Running") is True, "paused": status.get("Paused") is True,
                "connected": self.network_name in networks, "started_at": str(status.get("StartedAt") or "")}

    def read(self) -> dict[str, Any] | None:
        """The readback, or None when it can't be read now."""
        try:
            return self.state()
        except ContainerProblem:
            return None

    def apply(self, action: str) -> dict[str, Any]:
        """Run one operation of the catalog on the opted-in container, read back first; the readback after."""
        before = self.state()
        container = before["id"]
        commands = {"disconnect_service": ("network", "disconnect", self.network_name, container),
                    "reconnect_service": ("network", "connect", self.network_name, container),
                    "pause_service": ("pause", container), "unpause_service": ("unpause", container),
                    REPAIR: ("restart", "--time", "10", container)}
        if action not in commands or action not in self.offered:
            raise ContainerProblem(f"{action} isn't a container control.")
        self._docker(*commands[action])
        after = self.state()
        done = {"disconnect_service": after["connected"] is False, "reconnect_service": after["connected"] is True,
                "pause_service": after["paused"] is True, "unpause_service": after["paused"] is False,
                REPAIR: after["running"] and not after["paused"] and after["started_at"] != before["started_at"]}
        if after["id"] != container or not done[action]:
            raise ContainerProblem(f"The readback doesn't show {action} done.")
        return after
