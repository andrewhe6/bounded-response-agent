"""An adapter container that serves the agent contract for an app that doesn't (O13b).

Copy this folder into your app's repository, vendor `contract_kit` beside it
(`python tools/vendor_kit.py <folder>` from the agent's clone), write `adapter.json` from
`adapter.example.json`, and add the service in `compose.adapter.yaml` to your app's Compose
project. The adapter then:

- **reads** the app's JSON-lines logs (one object per line, in a volume it mounts read-only) and
  turns each line the configuration maps into one contract event, and each event into counters;
- **polls** the app's health URLs on the project's internal network for `/health`;
- **controls** the app only through the fixed admin calls the configuration names for each action
  (method, URL and JSON body, all written here, never chosen by the agent), with the app's admin
  token, which stays inside the project; and reads each control's state the same way.

The agent's read and control tokens, and the app's admin token, are files Compose mounts as
secrets. Nothing is ever printed. Standard library and `contract_kit` only.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import threading
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable

from contract_kit.listener import serve
from contract_kit.system import Action, ContractSystem, Health, Probe, Refused

CONFIG = Path(os.environ.get("ADAPTER_CONFIG", "/adapter/adapter.json"))
POLL_SECONDS = float(os.environ.get("ADAPTER_POLL_SECONDS", "2"))
MAX_LINE = 8192
CONFIG_KEYS = {"system", "event_prefix", "business", "mission", "listen", "secrets", "health", "logs",
               "counters", "actions", "probes", "functions", "state_dir"}
LOOPBACK_OR_SERVICE = re.compile(r"^http://[a-z0-9][a-z0-9.-]{0,62}(:[0-9]{1,5})?/[A-Za-z0-9/_.~-]{0,200}$")


def read_secret(path: str) -> str:
    """A token from a mounted secret file: one line, at least 16 characters."""
    token = Path(path).read_text(encoding="utf-8").strip()
    if len(token) < 16 or any(character.isspace() for character in token):
        raise ValueError(f"The secret in {Path(path).name} is missing or malformed.")
    return token


def http_json(method: str, url: str, token: str | None, body: Any = None, timeout: float = 5) -> tuple[int, Any]:
    """One call to the app on the project's internal network: (status, parsed JSON or None)."""
    data = None if body is None else json.dumps(body).encode()
    headers = {"Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})}
    request = urllib.request.Request(url, data=data, method=method, headers=headers)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=timeout) as response:
            raw = response.read(256 * 1024)
            return response.status, json.loads(raw) if raw else None
    except urllib.error.HTTPError as error:
        return error.code, None
    except (OSError, ValueError):
        return 0, None


def _dig(value: Any, path: str) -> Any:
    for part in path.split(".") if path else []:
        value = value.get(part) if type(value) is dict else None
    return value


def _call(spec: dict[str, Any]) -> None:
    for key in ("method", "url"):
        if key not in spec:
            raise ValueError(f"An admin call needs {key}.")
    if spec["method"] not in {"GET", "POST", "PUT", "DELETE"} or not LOOPBACK_OR_SERVICE.fullmatch(spec["url"]):
        raise ValueError("An admin call is GET, POST, PUT or DELETE to an http:// URL on the project's network.")


class Adapter:
    """One app, adapted: its contract side, its log readers and its admin calls."""

    def __init__(self, config: dict[str, Any], *, call: Callable[..., tuple[int, Any]] = http_json,
                 secret: Callable[[str], str] = read_secret) -> None:
        if type(config) is not dict or set(config) - CONFIG_KEYS:
            raise ValueError(f"adapter.json has unknown keys: {sorted(set(config) - CONFIG_KEYS)}.")
        self.config, self.call = config, call
        tokens = {name: secret(path) for name, path in config["secrets"].items()}
        self.admin_token = tokens.get("admin_token")
        state = Path(config.get("state_dir", "/state"))
        self.deployment_id = self._deployment_id(state)
        self.health_status: dict[str, bool] = {item["service"]: False for item in config["health"]}
        self.business_count = 0
        self.offsets: dict[str, int] = {}
        mapped = {rule["event_type"] for log in config["logs"] for rule in log["map"].values()}
        self.contract = ContractSystem(
            system=config["system"], event_prefix=config["event_prefix"], deployment_id=self.deployment_id,
            business_unit=config["business"]["unit"], health=self.health, control_token=tokens["control_token"],
            read_token=tokens.get("read_token"), functions=list(config.get("functions", [])),
            counters=[{"series": item["series"], "labels": list(item["labels"]), "unit": item["unit"]}
                      for item in config["counters"]],
            event_types=sorted(mapped | {"health_condition"}))
        for spec in config["actions"]:
            self._add_action(spec)
        for spec in config.get("probes", []):
            _call(spec["call"])
            self.contract.add_probe(Probe(spec["name"], spec["description"], self._prober(spec)))
        self.contract.new_run()

    @staticmethod
    def _deployment_id(state: Path) -> str:
        """This installation's ID, kept in the adapter's own volume so it survives a restart."""
        path = state / "deployment-id"
        try:
            value = path.read_text(encoding="utf-8").strip()
            if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{3,63}", value):
                return value
        except OSError:
            pass
        value = f"dep-{secrets.token_hex(8)}"
        try:
            state.mkdir(parents=True, exist_ok=True)
            path.write_text(value, encoding="utf-8")
        except OSError:
            pass  # without a volume the ID lasts as long as the container
        return value

    # ----- controls: fixed admin calls -----

    def _add_action(self, spec: dict[str, Any]) -> None:
        for key in ("apply", "lift", "state"):
            if key in spec:
                _call(spec[key])

        def switch(on: bool) -> None:
            status, _ = self.call(**self._request(spec["apply" if on else "lift"]))
            if not 200 <= status < 300:
                raise Refused("app_refused")

        state = None
        if spec["kind"] != "repair":
            def state() -> bool:
                status, answer = self.call(**self._request(spec["state"]))
                if status != 200:
                    raise ValueError("The app's control state is unavailable.")
                return _dig(answer, spec["state"].get("field", "")) == spec["state"].get("equals", True)
        self.contract.add_action(Action(spec["name"], spec["kind"], spec["target"], spec["description"],
                                        spec["disruption"], switch, state, spec.get("reversal"),
                                        spec.get("reversal_description", "Lift the control.")))

    def _request(self, spec: dict[str, Any]) -> dict[str, Any]:
        return {"method": spec["method"], "url": spec["url"], "token": self.admin_token, "body": spec.get("body")}

    def _prober(self, spec: dict[str, Any]) -> Callable[[], str]:
        def run() -> str:
            status, answer = self.call(**self._request(spec["call"]))
            outcome = _dig(answer, spec["call"].get("field", "outcome")) if status == 200 else "failed"
            return outcome if outcome in {"allowed", "denied", "failed"} else "failed"
        return run

    # ----- reads -----

    def health(self) -> Health:
        mission = self.config["mission"]
        return Health(healthy=self.health_status.get(mission["service"], False), requirement=mission["requirement"],
                      services=dict(self.health_status), business_count=self.business_count)

    def poll_health(self) -> None:
        for item in self.config["health"]:
            status, _ = self.call(method="GET", url=item["url"], token=None, body=None)
            up = 200 <= status < 300
            if up != self.health_status[item["service"]]:
                self.contract.record("health_condition", item["service"], "changed" if up else "failed",
                                     service=item["service"], available=up)
            self.health_status[item["service"]] = up

    def poll_logs(self) -> int:
        """Read the new lines of each log; return how many became events."""
        recorded = 0
        for log in self.config["logs"]:
            path = Path(log["path"])
            try:
                size = path.stat().st_size
            except OSError:
                continue
            offset = self.offsets.get(log["path"], 0)
            if size < offset:
                offset = 0  # the app rotated or truncated its log
            with path.open("rb") as source:
                source.seek(offset)
                chunk = source.read(1024 * 1024)
            lines = chunk.split(b"\n")
            complete, rest = lines[:-1], lines[-1]
            self.offsets[log["path"]] = offset + len(chunk) - len(rest)
            for raw in complete:
                recorded += self._line(log, raw)
        return recorded

    def _line(self, log: dict[str, Any], raw: bytes) -> int:
        if not raw.strip() or len(raw) > MAX_LINE:
            return 0
        try:
            entry = json.loads(raw)
        except ValueError:
            return 0
        rule = log["map"].get(str(_dig(entry, log["type_field"]))) if type(entry) is dict else None
        if rule is None:
            return 0
        outcome = str(_dig(entry, rule["outcome_field"])) if "outcome_field" in rule else rule.get("outcome", "observed")
        outcome = rule.get("outcomes", {}).get(outcome, outcome)
        detail = {name: _dig(entry, source) for name, source in rule.get("detail", {}).items()}
        detail = {key: value for key, value in detail.items() if type(value) in (str, int, bool) or value is None}
        try:
            event = self.contract.record(rule["event_type"], rule["source_asset"], outcome, **detail)
        except ValueError:
            return 0  # a line the contract can't carry is skipped, never sent half-formed
        if rule.get("business") and outcome in {"observed", "allowed"}:
            self.business_count += 1
        for counter in self.config["counters"]:
            if counter["from_event"] == rule["event_type"]:
                value = event["detail"].get(counter["value_field"], 1) if counter.get("value_field") else 1
                labels = {label: str(event["detail"].get(label, event.get(label, "")) or "-") for label in counter["labels"]}
                self.contract.count(counter["series"], value if type(value) is int and value >= 0 else 0, **labels)
        return 1

    def poll(self) -> None:
        self.poll_health()
        self.poll_logs()


def main() -> None:
    adapter = Adapter(json.loads(CONFIG.read_text(encoding="utf-8")))
    listen = adapter.config["listen"]
    names = listen.get("names", [])
    servers = [serve(adapter.contract, "0.0.0.0", listen["read"], names=names)]
    if listen.get("control") not in (None, listen["read"]):
        servers.append(serve(adapter.contract, "0.0.0.0", listen["control"], names=names))
    stop = threading.Event()
    while not stop.is_set():
        try:
            adapter.poll()
        except Exception:  # noqa: BLE001 - a failed poll is retried; its text could carry app data
            pass
        stop.wait(POLL_SECONDS)


if __name__ == "__main__":
    main()
