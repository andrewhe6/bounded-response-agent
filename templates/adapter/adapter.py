"""An adapter container that serves the agent contract for an app that doesn't (O13b).

Copy this folder into your app's repository, vendor `contract_kit` beside it
(`python dev/vendor_kit.py <folder>` from a clone of Bounded Response), write `adapter.json` from
`adapter.example.json`, and add the service in `compose.adapter.yaml` to your app's Compose
project. The adapter then:

- **reads** the app's logs and turns each line the configuration maps into one contract event, and
  each event into counters. A log is a file in a volume it mounts read-only (`"path"`), or a
  service's own output, which Docker's GELF logging driver sends to the adapter's UDP port on
  loopback (`"gelf": "<service>"`; `bounded-agent attach` writes that override, Q3). A line is a
  JSON object, or a plain line that one of the log's reviewed `patterns` matches: its named groups
  become the record, and the pattern's `kind` its kind;
- **polls** the app's health URLs on the project's internal network for `/health`;
- **controls** the app only through the fixed admin calls the configuration names for each action
  (method, URL and JSON body, all written here, never chosen by Bounded Response), with the app's admin
  token, which stays inside the project; and reads each control's state the same way. A targeted action
  (FIX-4) takes its target from the request: one of its type and format, never a protected one, put in one
  fixed place of its calls (`{target}`, once in the URL's path or as one value of the body), with each
  bounded integer parameter as one value of the body (`{name}`). A temporary one is lifted by the
  adapter's own clock when its time is up, and on the adapter's next start if it stopped first.

Bounded Response's read and control tokens, and the app's admin token, are files Compose mounts as
secrets. Nothing is ever printed. Standard library and `contract_kit` only.
"""

from __future__ import annotations

import collections
import gzip
import io
import json
import os
import re
import secrets
import socket
import threading
import urllib.error
import urllib.parse
import urllib.request
import zlib
from pathlib import Path
from typing import Any, Callable

from contract_kit.listener import serve
from contract_kit.system import Action, ContractSystem, Health, Probe, Refused, TargetedAction

CONFIG = Path(os.environ.get("ADAPTER_CONFIG", "/adapter/adapter.json"))
POLL_SECONDS = float(os.environ.get("ADAPTER_POLL_SECONDS", "2"))
MAX_LINE = 8192
MAX_DATAGRAM = 64 * 1024
MAX_QUEUED = 10_000   # lines a service may have waiting between polls; older ones are dropped first
MAX_PATTERN = 500
CONFIG_KEYS = {"system", "event_prefix", "business", "mission", "listen", "secrets", "health", "logs",
               "counters", "actions", "probes", "functions", "state_dir"}
LOG_KEYS = {"path", "gelf", "type_field", "map", "patterns"}
METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE"}
LOOPBACK_OR_SERVICE = re.compile(r"^http://[a-z0-9][a-z0-9.-]{0,62}(:[0-9]{1,5})?/[A-Za-z0-9/_.~-]{0,200}$")
SERVICE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,62}$")
TARGET = "{target}"  # FIX-4: where a targeted action's calls put its target
PARAMETER = re.compile(r"^\{([a-z][a-z0-9_]{0,39})\}$")
TEMPORARY = "temporary.json"  # in the state folder: the temporary controls in effect, lifted at the next start


def read_secret(path: str) -> str:
    """A token from a mounted secret file: one line, at least 16 characters."""
    token = Path(path).read_text(encoding="utf-8").strip()
    if len(token) < 16 or any(character.isspace() for character in token):
        raise ValueError(f"The secret in {Path(path).name} is missing or malformed.")
    return token


NOT_JSON = object()  # an answer whose body isn't JSON: only a health poll accepts it


def http_json(method: str, url: str, token: str | None, body: Any = None, timeout: float = 5) -> tuple[int, Any]:
    """One call to the app on the project's internal network: (status, parsed JSON or None). An answer that isn't
    JSON keeps its status with NOT_JSON: a web server's page at its health URL is up (USE-4's live check), while an
    admin call or a control's state read refuses it (`Adapter._app`)."""
    data = None if body is None else json.dumps(body).encode()
    headers = {"Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})}
    request = urllib.request.Request(url, data=data, method=method, headers=headers)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=timeout) as response:
            raw = response.read(256 * 1024)
            try:
                return response.status, json.loads(raw) if raw else None
            except ValueError:
                return response.status, NOT_JSON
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
    if spec["method"] not in METHODS or not LOOPBACK_OR_SERVICE.fullmatch(spec["url"]):
        raise ValueError("An admin call is GET, POST, PUT, PATCH or DELETE to an http:// URL on the project's network.")


def _leaves(value: Any) -> list[Any]:
    """A JSON body's values, depth first."""
    if type(value) is dict:
        return [leaf for item in value.values() for leaf in _leaves(item)]
    if type(value) is list:
        return [leaf for item in value for leaf in _leaves(item)]
    return [value]


def _targeted_call(spec: dict[str, Any], parameters: set[str]) -> None:
    """FIX-4: a targeted action's call. Its target goes in one fixed place: once in the URL's path, or as one whole
    value of the body; each of `parameters` goes as one whole value of the body; nothing else in it varies."""
    if type(spec.get("url")) is not str:
        raise ValueError("An admin call needs url.")
    _call({**spec, "url": spec["url"].replace(TARGET, "x")})
    leaves = _leaves(spec.get("body"))
    placed = [leaf for leaf in leaves if type(leaf) is str and PARAMETER.fullmatch(leaf)]
    named = sorted(leaf[1:-1] for leaf in placed if leaf != TARGET)
    if (spec["url"].count(TARGET) + leaves.count(TARGET) != 1 or "{" in spec["url"].replace(TARGET, "")
            or named != sorted(parameters)):
        raise ValueError("A targeted action's call puts {target} in one place (once in the URL's path, or as one value "
                         "of its body), and each of its parameters as one value of the body: "
                         f"{', '.join(sorted(parameters)) or 'none here'}.")


def _filled(value: Any, target: str, parameters: dict[str, int]) -> Any:
    """A body with its target and parameters in their places."""
    if type(value) is dict:
        return {key: _filled(item, target, parameters) for key, item in value.items()}
    if type(value) is list:
        return [_filled(item, target, parameters) for item in value]
    if value == TARGET:
        return target
    found = PARAMETER.fullmatch(value) if type(value) is str else None
    return parameters[found.group(1)] if found and found.group(1) in parameters else value


def _patterns(log: dict[str, Any]) -> list[tuple[re.Pattern[str], str]]:
    """A log's reviewed line patterns: each a regular expression whose named groups become the record."""
    compiled = []
    for item in log.get("patterns", []):
        if type(item) is not dict or set(item) != {"regex", "kind"} or type(item["regex"]) is not str \
                or type(item["kind"]) is not str or not 0 < len(item["regex"]) <= MAX_PATTERN:
            raise ValueError("A line pattern is {\"regex\": ..., \"kind\": ...}, the regex at most 500 characters.")
        try:
            compiled.append((re.compile(item["regex"]), item["kind"]))
        except re.error:
            raise ValueError("A line pattern isn't a valid regular expression.") from None
    return compiled


def gelf_message(datagram: bytes) -> tuple[str, str] | None:
    """(the service's tag, its line) from one GELF datagram, or None: chunked, oversized, compressed
    beyond the limit, or malformed messages are dropped."""
    if not datagram or len(datagram) > MAX_DATAGRAM or datagram[:2] == b"\x1e\x0f":
        return None
    try:
        if datagram[:2] == b"\x1f\x8b":
            datagram = gzip.GzipFile(fileobj=io.BytesIO(datagram)).read(MAX_DATAGRAM + 1)
        elif datagram[:1] == b"\x78":
            datagram = zlib.decompressobj().decompress(datagram, MAX_DATAGRAM + 1)
        if len(datagram) > MAX_DATAGRAM:
            return None
        message = json.loads(datagram)
    except (OSError, EOFError, zlib.error, ValueError):
        return None
    if type(message) is not dict:
        return None
    tag, line = message.get("_tag"), message.get("short_message")
    if type(tag) is not str or type(line) is not str:
        return None
    return tag, line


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
        self.state_dir = state
        self.deployment_id = self._deployment_id(state)
        self.temporary: dict[str, list[str]] = {}  # FIX-4: action name -> targets under a temporary control
        self.health_status: dict[str, bool] = {item["service"]: False for item in config["health"]}
        self.business_count = 0
        self.offsets: dict[str, int] = {}
        for log in config["logs"]:
            if type(log) is not dict or set(log) - LOG_KEYS or ("path" in log) == ("gelf" in log) \
                    or ("gelf" in log and not SERVICE.fullmatch(str(log["gelf"]))):
                raise ValueError("A log is a file (\"path\") or one service's output (\"gelf\"), with its map.")
        self.patterns = {id(log): _patterns(log) for log in config["logs"]}
        # GELF: each service's lines, queued by the listener thread until the next poll.
        self.gelf: dict[str, collections.deque[bytes]] = {log["gelf"]: collections.deque(maxlen=MAX_QUEUED)
                                                          for log in config["logs"] if "gelf" in log}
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
        self._lift_left_over()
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
        if "target_type" in spec:
            self._add_targeted(spec)
            return
        for key in ("apply", "lift", "state"):
            if key in spec:
                _call(spec[key])

        def switch(on: bool) -> None:
            status, _ = self._app(**self._request(spec["apply" if on else "lift"]))
            if not 200 <= status < 300:
                raise Refused("app_refused")

        state = None
        if spec["kind"] != "repair":
            def state() -> bool:
                status, answer = self._app(**self._request(spec["state"]))
                if status != 200:
                    raise ValueError("The app's control state is unavailable.")
                return _dig(answer, spec["state"].get("field", "")) == spec["state"].get("equals", True)
        self.contract.add_action(Action(spec["name"], spec["kind"], spec["target"], spec["description"],
                                        spec["disruption"], switch, state, spec.get("reversal"),
                                        spec.get("reversal_description", "Lift the control.")))

    def _add_targeted(self, spec: dict[str, Any]) -> None:
        """FIX-4: a control whose target the request names, within its type, format and protected targets, which the
        kit checks before any call; its parameters bounded; a temporary one lifted when its time is up."""
        bounds = spec.get("parameters", {})
        if type(bounds) is not dict or not all(
                type(item) is list and len(item) == 3 and type(item[0]) is int and type(item[1]) is int
                and type(item[2]) is str for item in bounds.values()):
            raise ValueError("A targeted action's parameters map each name to [minimum, maximum, description].")
        _targeted_call(spec["apply"], set(bounds))
        for key in ("lift", "state"):
            _targeted_call(spec[key], set())
        temporary = spec.get("max_duration_seconds") is not None

        def switch(on: bool, target: str, parameters: dict[str, int]) -> None:
            status, _ = self._app(**self._request(spec["apply" if on else "lift"], target, parameters))
            if not 200 <= status < 300:
                raise Refused("app_refused")
            if temporary:
                self._keep_temporary(spec["name"], target, on)

        def state(target: str) -> bool:
            status, answer = self._app(**self._request(spec["state"], target))
            if status != 200:
                raise ValueError("The app's control state is unavailable.")
            return _dig(answer, spec["state"].get("field", "")) == spec["state"].get("equals", True)
        self.contract.add_action(TargetedAction(
            spec["name"], spec["kind"], spec["target_type"], spec["target_format"], spec["target_description"],
            spec["description"], spec["disruption"], switch, state,
            parameters={name: (low, high, text) for name, (low, high, text) in bounds.items()},
            max_duration_seconds=spec.get("max_duration_seconds"), reversal=spec.get("reversal"),
            reversal_description=spec.get("reversal_description", "Lift the control."),
            protected_targets=tuple(spec.get("protected_targets", ()))))

    def _keep_temporary(self, name: str, target: str, on: bool) -> None:
        """What is under a temporary control, in the adapter's volume, so the next start lifts what a stop left."""
        held = [item for item in self.temporary.get(name, []) if item != target] + ([target] if on else [])
        self.temporary[name] = held[-256:]
        try:
            (self.state_dir / TEMPORARY).write_text(json.dumps(self.temporary), encoding="utf-8")
        except OSError:
            pass

    def _lift_left_over(self) -> None:
        """A temporary control the adapter applied before it stopped has no clock left to end it: lifted now, before
        the new run (a new run starts with nothing of the last one in effect). One the app refuses to lift stays listed
        for the next start."""
        try:
            left = json.loads((self.state_dir / TEMPORARY).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        actions = {spec["name"]: spec for spec in self.config["actions"] if "target_type" in spec}
        self.temporary = {name: [str(target) for target in targets] for name, targets in
                          (left.items() if type(left) is dict else ()) if name in actions and type(targets) is list}
        for name, targets in list(self.temporary.items()):
            for target in list(targets):
                status, _ = self._app(**self._request(actions[name]["lift"], target))
                if 200 <= status < 300:
                    self._keep_temporary(name, target, False)

    def _app(self, **request: Any) -> tuple[int, Any]:
        """An admin call, a control's state read or a probe: an answer that isn't JSON is no answer (status 0), so a
        page from a proxy or an error handler never reads as a control applied, lifted or in place."""
        status, answer = self.call(**request)
        return (0, None) if answer is NOT_JSON else (status, answer)

    def _request(self, spec: dict[str, Any], target: str | None = None,
                 parameters: dict[str, int] | None = None) -> dict[str, Any]:
        if target is None:
            return {"method": spec["method"], "url": spec["url"], "token": self.admin_token, "body": spec.get("body")}
        return {"method": spec["method"], "url": spec["url"].replace(TARGET, urllib.parse.quote(target, safe="")),
                "token": self.admin_token, "body": _filled(spec.get("body"), target, parameters or {})}

    def _prober(self, spec: dict[str, Any]) -> Callable[[], str]:
        def run() -> str:
            status, answer = self._app(**self._request(spec["call"]))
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

    def receive(self, datagram: bytes) -> bool:
        """One GELF datagram from Docker: queued for its service's log, if one is configured."""
        message = gelf_message(datagram)
        if message is None or message[0] not in self.gelf:
            return False
        line = message[1].encode("utf-8", "replace")
        self.gelf[message[0]].append(line)
        return True

    def poll_logs(self) -> int:
        """Read the new lines of each log; return how many became events."""
        recorded = 0
        for log in self.config["logs"]:
            if "gelf" in log:
                queue = self.gelf[log["gelf"]]
                while queue:
                    recorded += self._line(log, queue.popleft())
                continue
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

    def _entry(self, log: dict[str, Any], raw: bytes) -> Any:
        """A line as a record: its JSON object, or the named groups of the first reviewed pattern it
        matches, with the pattern's kind (digits become numbers)."""
        try:
            return json.loads(raw)
        except ValueError:
            pass
        text = raw.decode("utf-8", "replace").rstrip("\r\n")
        for pattern, kind in self.patterns.get(id(log), []):
            found = pattern.search(text)
            if found:
                groups = {name: (int(value) if value.isdigit() and len(value) <= 15 else value)
                          for name, value in found.groupdict().items() if value is not None}
                return {**groups, log.get("type_field", "kind"): kind}
        return None

    def _line(self, log: dict[str, Any], raw: bytes) -> int:
        if not raw.strip() or len(raw) > MAX_LINE:
            return 0
        entry = self._entry(log, raw)
        rule = log["map"].get(str(_dig(entry, log.get("type_field", "kind")))) if type(entry) is dict else None
        if rule is None:
            return 0
        outcome = str(_dig(entry, rule["outcome_field"])) if "outcome_field" in rule else rule.get("outcome", "observed")
        outcomes = rule.get("outcomes", {})
        outcome = outcomes.get(outcome, outcomes.get("*", outcome))  # "*": every value the mapping doesn't name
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
        self.contract.sweep()  # FIX-4: a temporary control whose time is up is lifted by the adapter's own clock
        self.poll_health()
        self.poll_logs()


def listen_gelf(adapter: Adapter, port: int) -> socket.socket:
    """The UDP port Docker's GELF logging driver sends the app's output to (published on loopback)."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(("0.0.0.0", port))

    def receive() -> None:
        while True:
            try:
                datagram, _ = sock.recvfrom(MAX_DATAGRAM + 1)
            except OSError:
                return
            adapter.receive(datagram)
    threading.Thread(target=receive, name="gelf", daemon=True).start()
    return sock


def main() -> None:
    adapter = Adapter(json.loads(CONFIG.read_text(encoding="utf-8")))
    listen = adapter.config["listen"]
    names = listen.get("names", [])
    servers = [serve(adapter.contract, "0.0.0.0", listen["read"], names=names)]
    if listen.get("control") not in (None, listen["read"]):
        servers.append(serve(adapter.contract, "0.0.0.0", listen["control"], names=names))
    if adapter.gelf:
        listen_gelf(adapter, int(listen.get("gelf", 12201)))
    stop = threading.Event()
    while not stop.is_set():
        try:
            adapter.poll()
        except Exception:  # noqa: BLE001 - a failed poll is retried; its text could carry app data
            pass
        stop.wait(POLL_SECONDS)


if __name__ == "__main__":
    main()
