"""An adapter for a Compose project that serves no agent contract, from its configuration (Q3).

`bounded-agent attach` offers it when no service of a project answers the contract. From the
project's `docker compose config` (compose.py: services, health checks, ports, networks; never its
environment) it proposes everything it can find, and the person confirms it once (EASE-6, D67); only
what it can't find is asked, and no admin call, so the app is observed only until its adapter.json names one:

- **logs**: which services' output the adapter reads. Their output reaches it through Docker's GELF
  logging driver, set for those services in the override, sent to the adapter's UDP port on
  loopback; each line is a JSON object or matches one of the log's reviewed patterns;
- **health URLs**: the HTTP URLs the services' own health checks use, on the project's network;
- **admin calls**: the controls Bounded Response may propose, each a fixed apply, lift and state call to
  the app's admin API, with the app's admin token (asked without echo, never printed).

It writes the template's adapter (`systems/<system>/adapter/`: adapter.py, the vendored contract kit
and `adapter.json`, checked by building the adapter once in process) and a hardened override,
`compose.adapter.yaml`, that adds the adapter service to the project and changes no file of the
app's. Attach prints the override's `docker compose ... up -d --build` command, and runs it once the
person says yes. With no admin call the system is observed only, until a person adds some or V3's
container-level controls apply.

A service's output is read in one of three ways, chosen per service (Q7): **web access lines**
(the common and combined formats nginx, Apache, gunicorn, Flask and Express write, and uvicorn's),
each request an `http_request` event whose status gives its outcome (401, 403 and 407 denied, other
4xx and 5xx failed, 2xx and 3xx allowed; query strings are never kept; the requests the adapter
makes itself, for its health URLs and its controls' state, are left out); **JSON lines**, where the
person names the field that says what kind of line it is and which kinds to record; or **patterns**:
regular expressions the person writes. Attach proposes the format from the service's last 50 lines
(Q18c: `docker compose logs`, read-only, on this computer's engine): the one of the first three that
reads the most of them, if it reads at least half; nothing it read is kept, written or printed beyond
a count. A Compose label (`bounded-response.attach: logs:<format>`, Q18d) names the format instead.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import re
import socket
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlsplit

import contract_kit

from bounded_agent import compose, private, systems, vendoring
from bounded_agent.ask import Asker
from bounded_agent.identities import secrets_folder, up_command, yaml_path
from bounded_agent.locate import Location, system_name
from bounded_agent.systems import Attached
from product import localhost, paths

SERVICE = "agent-adapter"
OVERRIDE = "compose.adapter.yaml"
# The plan's listening ports; attach then sets the read and control ports to the free host ports it
# publishes them on (the listener's Host check), and keeps GELF's inside.
READ_PORT, CONTROL_PORT, GELF_PORT = 8790, 8791, 12201
ADMIN_TOKEN = "app-admin.token"
HEALTH_URL = re.compile(r"https?://(?:localhost|127\.0\.0\.1|0\.0\.0\.0)(?::(?P<port>\d{1,5}))?(?P<path>/[A-Za-z0-9/_.~-]{0,200})?")
KINDS = ["restrict_flow", "block_destination", "revoke_credential", "disable_account", "isolate_host", "failover",
         "degrade", "repair", "rate_limit", "block_client", "end_sessions", "reset_credential", "quarantine_file"]
TARGET_FORMATS = [("ip_address", "an IPv4 or IPv6 address"), ("identifier", "a name: letters, digits and . _ @ -")]
OUTCOMES = {"allowed", "denied", "failed", "observed"}


class Defaults(Asker):
    """EASE-6 (D67): how attach proposes an adapter. Every question with a default takes it unasked; one
    without (what attach can't find) is asked of the person, or a script's answer is used. A script's answer
    always counts. The person then confirms the whole proposal once."""

    def __init__(self, person: Asker) -> None:  # noqa: D107 - the person's asker, shared answers
        self.person, self.answers = person, person.answers
        self.interactive, self.assume_yes, self.say = person.interactive, person.assume_yes, person.say

    def text(self, key: str, question: str, *, default: str | None = None,
             check: Callable[[str], str] | None = None) -> str:
        if key in self.answers or default is None:
            return self.person.text(key, question, default=default, check=check)
        return (check or (lambda value: value))(default)

    def yes(self, key: str, question: str, *, default: bool = False) -> bool:
        return self.person.yes(key, question, default=default) if key in self.answers else default

    def choose(self, key: str, question: str, options, *, default: str | None = None) -> str:
        if key in self.answers or default is None:
            return self.person.choose(key, question, options, default=default)
        return default

    def secret(self, key: str, question: str, *, check: Callable[[str], str]) -> str:
        return self.person.secret(key, question, check=check)


def template_module():
    """The adapter template, loaded in process to check a configuration before it is written."""
    path = paths.shipped("templates/adapter/adapter.py")
    spec = importlib.util.spec_from_file_location("bounded_agent_adapter_template", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def check_config(config: dict[str, Any]) -> None:
    """Build the adapter once from the configuration, with stand-in secrets and no app: ValueError if
    the template refuses it."""
    module = template_module()
    stand_in = lambda path: f"stand-in-secret-{Path(path).name}-0123456789"  # noqa: E731 - one per identity
    with tempfile.TemporaryDirectory() as state:
        module.Adapter({**config, "state_dir": state}, call=lambda **_: (0, None), secret=stand_in)


def health_urls(location: Location) -> list[tuple[str, str]]:
    """The HTTP URLs the services' own health checks call, as the adapter reaches them on the project's network."""
    found = []
    for service in location.compose_parts()[1].services.values():
        for part in service.health_test:
            match = HEALTH_URL.search(part)
            if match:
                port = match["port"] or "80"
                found.append((service.name, f"http://{service.name}:{port}{match['path'] or '/'}"))
                break
    return found


def free_udp(port: int) -> bool:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.bind(("127.0.0.1", port))
    except OSError:
        return False
    return True


def host_ports(system: str) -> dict[str, int]:
    """Free loopback ports for the adapter's reads, controls and GELF, none another system was given."""
    taken = {port for record in systems.attached() if record.system != system for port in record.adapter_ports.values()}
    chosen: dict[str, int] = {}
    for name, start, check in (("read", 8790, lambda port: not localhost.listening(port)),
                               ("control", 8791, lambda port: not localhost.listening(port)),
                               ("gelf", 12201, free_udp)):
        port = next((port for port in range(start, start + 200)
                     if port not in taken and port not in chosen.values() and check(port)), None)
        if port is None:
            raise ValueError(f"No free loopback port for the adapter's {name}.")
        chosen[name] = port
    return chosen


def _services(value: str, known: list[str]) -> list[str]:
    names = [part.strip() for part in value.split(",") if part.strip()]
    unknown = [name for name in names if name not in known]
    if unknown:
        raise ValueError(f"Not a service of this project: {', '.join(unknown)}. Choose from {', '.join(known)}.")
    return names


def _json(value: str, what: str) -> Any:
    try:
        return json.loads(value)
    except ValueError:
        raise ValueError(f"{what} is JSON, such as {{\"login_name\": \"x\"}}.") from None


def ask_patterns(service: str, asker: Asker) -> tuple[list[dict], dict[str, dict]]:
    """Line patterns for one service's plain output, and how each kind becomes an event."""
    patterns, rules = [], {}
    while asker.yes(f"more_patterns_{service}", f"Add a line pattern for {service}'s output? (a regular "
                                                 "expression; its named groups become the event's detail)"):
        regex = asker.text(f"regex_{service}", "  Regular expression", check=_regex)
        kind = asker.text(f"kind_{service}", "  A short name for this kind of line", check=_name)
        event_type = asker.text(f"event_type_{service}", "  The event type it records", default=kind, check=_name)
        outcome = asker.text(f"outcome_{service}", "  Its outcome: allowed, denied, failed, observed, or a group "
                                                   "name to read it from", default="observed")
        groups = list(re.compile(regex).groupindex)
        rule: dict[str, Any] = {"event_type": event_type, "source_asset": service,
                                "detail": {name: name for name in groups[:16]}}
        if outcome in OUTCOMES:
            rule["outcome"] = outcome
        elif outcome in groups:
            rule["outcome_field"] = outcome
            rule["outcomes"] = _json(asker.text(f"outcomes_{service}", f"  How {outcome}'s values map to outcomes "
                                                "(JSON)", default='{}'), "The mapping")
        else:
            raise ValueError(f"{outcome} is neither an outcome nor a group of the expression.")
        patterns.append({"regex": regex, "kind": kind})
        rules[kind] = rule
    return patterns, rules


# ----- the log formats a person can choose instead of writing patterns (Q7) -----

FORMATS = [("access", "web access lines: the request logs of nginx, Apache, gunicorn, uvicorn, Flask or Express"),
           ("json", "one JSON object per line: you name the field that says what happened"),
           ("auth", "Linux authentication lines: sshd and PAM (Failed password, Invalid user, Accepted ...)"),
           ("patterns", "other plain lines: you write a regular expression for each kind that matters")]
# A request line and its status; the path keeps no query string (it can carry a token). SKIP becomes
# the paths the adapter calls itself, which aren't the app's users' activity.
_REQUEST = r'"(?P<method>[A-Z]{3,10}) (?P<path>SKIP/[^\s"?]{0,199})[^\s"]* HTTP/[0-9.]{1,4}" (?P<status>STATUS)(?!\d)'
ACCESS_FORMS = (
    # the common and combined formats: nginx, Apache, gunicorn, Flask's server, Express's morgan
    r"^(?P<client>[0-9A-Fa-f.:]{2,45}) \S{1,80} (?P<user>\S{1,80}) \[[^\]]{1,40}\] " + _REQUEST,
    # an address (and its port), then the request line: uvicorn and the like
    r"(?P<client>\d{1,3}(?:\.\d{1,3}){3}|\[?[0-9A-Fa-f]{0,4}:[0-9A-Fa-f:.]{2,41}\]?)(?::\d{1,5})? .{0,40}?" + _REQUEST,
)
STATUSES = (("denied", "40[137]"), ("failed", "[45][0-9][0-9]"), ("allowed", "[23][0-9][0-9]"))
REQUEST_COUNTER = {"series": "http_requests", "from_event": "http_request", "labels": ["outcome"], "unit": "requests"}
# What a JSON line's outcome field commonly says; any other value is recorded as observed.
OUTCOME_WORDS = {**{word: "allowed" for word in ("ok", "OK", "success", "succeeded", "allowed", "True", "true")},
                 **{word: "denied" for word in ("denied", "forbidden", "unauthorized", "rejected", "blocked",
                                                "invalid")},
                 **{word: "failed" for word in ("fail", "failed", "failure", "error", "False", "false")},
                 "observed": "observed", "*": "observed"}
FIELD = re.compile(r"[A-Za-z_][A-Za-z0-9_-]{0,39}(\.[A-Za-z_][A-Za-z0-9_-]{0,39})?")


def access_log(service: str, skip: list[str] | tuple[str, ...] = (), *,
               forms: tuple[str, ...] = ACCESS_FORMS) -> dict[str, Any]:
    """A service's web access lines: each request an `http_request` event, its status its outcome.

    Requests for the `skip` paths are left out: the adapter's own health polls and control-state
    reads, and the service's own health checks on the same paths. Recorded, they would be routine
    events every few seconds that Bounded Response never needs, and the watch would wait for them to stop.
    `forms` are the request lines' forms: the access formats, or a recipe's own (USE-4).
    """
    paths = sorted({path for path in skip if re.fullmatch(r"/[A-Za-z0-9/_.~-]{0,200}", path.replace("{target}", "t"))})
    # FIX-4: a targeted control's state read names its target in its path: any one segment there
    avoid = (f'(?!(?:{"|".join(re.escape(path).replace(re.escape("{target}"), "[^\\s\"?/]+") for path in paths)})'
             f'[\\s"?])' if paths else "")
    patterns, rules = [], {}
    for outcome, status in STATUSES:
        kind = f"request_{outcome}"
        patterns += [{"regex": form.replace("STATUS", status).replace("SKIP", avoid), "kind": kind}
                     for form in forms]
        rules[kind] = {"event_type": "http_request", "source_asset": service, "outcome": outcome,
                       "detail": {name: name for name in ("client", "user", "method", "path", "status")},
                       **({"business": True} if outcome == "allowed" else {})}
    return {"gelf": service, "type_field": "kind", "patterns": patterns, "map": rules}


# Q15: Linux authentication lines (sshd and PAM, as syslog or journald writes them), each sign-in
# the contract's standard `login` event, so the same rule reads them as a web app's sign-ins.
_USER = r"(?P<user>[A-Za-z0-9._@-]{1,40})"
_FROM = r" from (?P<address>[0-9A-Fa-f.:]{2,45})"
AUTH_FORMS = (
    ("denied", r"sshd\[\d{1,7}\]: Failed (?P<method>password|publickey|keyboard-interactive/pam) for "
               r"(?:invalid user )?" + _USER + _FROM),
    ("denied", r"sshd\[\d{1,7}\]: Invalid user " + _USER + _FROM),
    # PAM's "authentication failure" line repeats an attempt sshd already reported: left out, so one
    # attempt is one event.
    ("allowed", r"sshd\[\d{1,7}\]: Accepted (?P<method>password|publickey|keyboard-interactive/pam) for "
                + _USER + _FROM),
)


def auth_log(service: str) -> dict[str, Any]:
    """A service's Linux authentication lines: every failed or accepted sign-in a standard `login`
    event (contract 1.1.0) with the account tried, the client's address and how; other lines are
    left out. No regular expression to write."""
    patterns, rules = [], {}
    for index, (outcome, regex) in enumerate(AUTH_FORMS):
        kind = f"login_{outcome}_{index}"
        patterns.append({"regex": regex, "kind": kind})
        rules[kind] = {"event_type": "login", "source_asset": service, "outcome": outcome,
                       "detail": {name: name for name in ("user", "address", "method")
                                  if f"(?P<{name}>" in regex}}
    return {"gelf": service, "type_field": "kind", "patterns": patterns, "map": rules}


def _field(value: str) -> str:
    if not FIELD.fullmatch(value):
        raise ValueError("A field name is letters, digits, _ and -, with one dot for a nested field.")
    return value


def _fields(value: str) -> list[str]:
    names = [_field(part.strip()) for part in value.split(",") if part.strip()]
    if not 1 <= len(names) <= 16:
        raise ValueError("Name 1 to 16 fields, comma-separated.")
    return names


def _event_name(value: str) -> str:
    name = re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_")[:40]
    if not re.fullmatch(r"[a-z][a-z0-9_]{0,39}", name):
        raise ValueError(f"{value!r} can't name an event type: start it with a letter.")
    return name


# ----- proposing a format from a service's own lines (Q18c, D38) -----

GUESSED = (("access", "web access lines"), ("json", "JSON lines"), ("auth", "Linux authentication lines"))
KIND_FIELDS = ("event", "event_type", "type", "kind")  # a JSON line's kind field, the first most lines have
MAX_LINE = 16 * 1024


@dataclass(frozen=True)
class Guess:
    """What a service's lines read as: the format proposed (None: none read half of them), how many
    of the non-empty lines it read, and for JSON lines the field that says what kind each is."""
    format: str | None
    read: int
    total: int
    kind_field: str | None = None

    def __str__(self) -> str:
        if self.format is None:
            return (f"no format reads at least half of its {self.total} lines" if self.total
                    else "no output to read yet")
        return f"{self.read} of {self.total} lines read as {dict(GUESSED)[self.format]}"


def _object(line: str) -> dict[str, Any] | None:
    try:
        value = json.loads(line[:MAX_LINE])
    except ValueError:
        return None
    return value if type(value) is dict else None


def guess_format(lines: list[str]) -> Guess:
    """The format that reads the most of a service's lines (access, JSON lines or auth), if it reads
    at least half of the non-empty ones; for JSON lines, the first of `event`, `event_type`, `type`
    and `kind` that at least 80% of them have. Only counts leave this function."""
    text = [line.strip() for line in lines if line.strip()]
    access = [re.compile(form.replace("STATUS", r"[1-5][0-9][0-9]").replace("SKIP", "")) for form in ACCESS_FORMS]
    auth = [re.compile(regex) for _, regex in AUTH_FORMS]
    objects = [found for found in map(_object, text) if found is not None]
    counts = {"access": sum(1 for line in text if any(pattern.search(line[:MAX_LINE]) for pattern in access)),
              "json": len(objects),
              "auth": sum(1 for line in text if any(pattern.search(line[:MAX_LINE]) for pattern in auth))}
    best = max(counts, key=lambda name: counts[name])  # a tie goes to the first tried
    if not counts[best] or counts[best] * 2 < len(text):
        return Guess(None, counts[best], len(text))
    field = None
    if best == "json":
        field = next((name for name in KIND_FIELDS if sum(1 for item in objects if name in item) * 5 >= len(objects) * 4),
                     None)
    return Guess(best, counts[best], len(text), field)


def read_guess(project: str, service: str, say: Callable[[str], None], runner=None) -> Guess | None:
    """The format a service's last 50 lines propose, said as a count; None when they can't be read."""
    try:
        lines = compose.logs(project, service, **({"runner": runner} if runner else {}))
    except (compose.DockerUnavailable, ValueError):
        say(f"{service}: its output couldn't be read to propose a format.")
        return None
    found = guess_format(lines)
    del lines  # nothing read is kept
    say(f"{service}: {found}.")
    return found


def json_log(service: str, asker: Asker, kind_field: str | None = None) -> dict[str, Any]:
    """A service's JSON lines: the kinds the person names, each an event of its own. A kind that names
    a standard event type (a `login`, contract 1.1.0) keeps the standard's shape, so Bounded Response's rules
    read it like every other source's: it needs a field that says how it went, and each field the
    standard names comes from a field of the line (guessed from the kept fields, and asked)."""
    kind_field = asker.text(f"json_kind_field_{service}", f"  Which field of {service}'s lines says what happened? "
                                                           "(a.b for a nested field)", default=kind_field or "event",
                            check=_field)
    kinds = asker.text(f"json_kinds_{service}", f"  Which values of {kind_field} should become events? "
                                                "(comma-separated, such as login,upload)",
                       check=lambda value: ",".join(_kinds(value)))
    standard = {kind for kind in _kinds(kinds) if _event_name(kind) in contract_kit.STANDARD_EVENTS}
    outcome_field = asker.text(f"json_outcome_field_{service}", "  Which field says how it went? (ok, success, "
                                                                "denied, forbidden, failed, error ...; blank: none)",
                               default="", check=lambda value: _field(value) if value else _no_outcome(standard))
    keep = asker.text(f"json_detail_{service}", "  Which fields should each event keep? (comma-separated, up to 16)",
                      default="user,ip,path,status", check=lambda value: ",".join(_fields(value)))
    rules = {}
    for kind in _kinds(kinds):
        detail = {_event_name(path): path for path in keep.split(",")}
        if kind in standard:
            detail = _standard_detail(_event_name(kind), service, keep.split(","), detail, asker)
        rule: dict[str, Any] = {"event_type": _event_name(kind), "source_asset": service, "detail": detail}
        if outcome_field:
            rule.update(outcome_field=outcome_field, outcomes=dict(OUTCOME_WORDS))
        else:
            rule["outcome"] = "observed"
        rules[kind] = rule
    return {"gelf": service, "type_field": kind_field, "patterns": [], "map": rules}


def _no_outcome(standard: set[str]) -> str:
    if standard:
        raise ValueError(f"A {_event_name(sorted(standard)[0])} event says how it went: name the field that does.")
    return ""


# Words in a field's name that suggest it holds a standard detail field, for the default answer.
STANDARD_HINTS = {"user": ("user", "login", "account", "name"), "address": ("ip", "addr", "client", "remote", "host")}


def _standard_detail(event_type: str, service: str, paths: list[str], detail: dict[str, str],
                     asker: Asker) -> dict[str, str]:
    """A standard event's detail: each field the standard names, from the field of the line the
    person names, beside the other kept fields (at most 16 in all)."""
    chosen: dict[str, str] = {}
    for name in contract_kit.STANDARD_EVENTS[event_type]["detail"]:
        guess = next((path for path in paths if any(hint in path.lower().rsplit(".", 1)[-1]
                                                    for hint in STANDARD_HINTS.get(name, (name,)))), None)
        chosen[name] = asker.text(f"json_{event_type}_{name}_{service}",
                                  f"  Which field of {service}'s {event_type} lines holds the {name}?",
                                  default=guess, check=_field)
    kept = [(key, path) for key, path in detail.items() if path not in chosen.values() and key not in chosen]
    return {**dict(kept[:16 - len(chosen)]), **chosen}


def _kinds(value: str) -> list[str]:
    kinds = [part.strip() for part in value.split(",") if part.strip()]
    if not 1 <= len(kinds) <= 24 or any(len(kind) > 80 for kind in kinds):
        raise ValueError("Name 1 to 24 kinds, comma-separated.")
    for kind in kinds:
        _event_name(kind)
    return kinds


def service_log(service: str, asker: Asker, guess: Guess | None = None,
                formats: dict[str, str] | None = None) -> dict[str, Any]:
    """How the adapter reads one service's output: a format the person chooses, or their patterns.
    The format its lines read as is proposed (Q18c); with none, a script must name it. `formats`
    records the one chosen, for the proposal attach shows (EASE-6)."""
    chosen = asker.choose(f"log_format_{service}", f"How does {service} write its output?", FORMATS,
                          default=guess.format if guess else None)
    if formats is not None:
        formats[service] = chosen
    if chosen == "access":
        return access_log(service)
    if chosen == "json":
        return json_log(service, asker, guess.kind_field if guess and guess.format == "json" else None)
    if chosen == "auth":
        return auth_log(service)
    patterns, rules = ask_patterns(service, asker)
    return {"gelf": service, "type_field": "kind", "patterns": patterns, "map": rules}


def _regex(value: str) -> str:
    if not 0 < len(value) <= 500:
        raise ValueError("A pattern is 1 to 500 characters.")
    try:
        re.compile(value)
    except re.error as error:
        raise ValueError(f"Not a valid regular expression ({error}).") from None
    return value


def _name(value: str) -> str:
    if not re.fullmatch(r"[a-z][a-z0-9_]{0,39}", value):
        raise ValueError("A name is lowercase letters, digits and _, starting with a letter.")
    return value


def _disruption(value: str) -> str:
    if not (value.isdigit() and 1 <= int(value) <= 9):
        raise ValueError("A number from 1 to 9.")
    return value


def _call(asker: Asker, key: str, question: str, *, state: bool = False) -> dict[str, Any]:
    method = asker.choose(f"{key}_method", f"  {question}: method", [(name, "") for name in
                                                                     ("GET", "POST", "PUT", "PATCH", "DELETE")],
                          default="GET" if state else "POST")
    url = asker.text(f"{key}_url", "  its URL on the project's network (http://<service>:<port>/<path>)")
    call: dict[str, Any] = {"method": method, "url": url}
    if not state and asker.yes(f"{key}_has_body", "  Does it send a JSON body?"):
        call["body"] = _json(asker.text(f"{key}_body", "  the body (JSON)"), "The body")
    if state:
        call["field"] = asker.text(f"{key}_field", "  the answer's field that says the control is on (a.b for nested)")
        call["equals"] = _json(asker.text(f"{key}_equals", "  the field's value while it is on (JSON)", default="true"),
                               "The value")
    return call


def _bound(value: str) -> str:
    if not (value.isdigit() and int(value) <= 1_000_000):
        raise ValueError("A whole number from 0 to 1000000.")
    return value


def _seconds(value: str) -> str:
    if not (value.isdigit() and 1 <= int(value) <= 86400):
        raise ValueError("Seconds, from 1 to 86400.")
    return value


def ask_targeting(asker: Asker) -> dict[str, Any]:
    """FIX-4: a control whose request names its target: its type and format, the targets it must never act on, its
    bounded numbers, and how long a temporary one lasts. Its calls put the target and the numbers in fixed places."""
    target_type = asker.text("action_target_type", "  What kind of target does it take (client, account, host)?",
                             check=_name)
    target_format = asker.choose("action_target_format", "  Its format", TARGET_FORMATS)
    check = contract_kit.system.FORMATS[target_format]
    targeting: dict[str, Any] = {
        "target_type": target_type, "target_format": target_format,
        "target_description": asker.text("action_target_description", "  The target, in a few words",
                                         default=f"one {target_type}")}

    def protected(value: str) -> str:
        items = [item.strip() for item in value.split(",") if item.strip()]
        if len(items) > 20 or len(set(items)) != len(items) or not all(check(item) for item in items):
            raise ValueError(f"At most 20 distinct targets, separated by commas, each {dict(TARGET_FORMATS)[target_format]}.")
        return ",".join(items)
    listed = asker.text("action_protected", "  Targets it must never act on, separated by commas (the app's health "
                                            "checker, an admin; none: leave empty)", default="", check=protected)
    if listed:
        targeting["protected_targets"] = listed.split(",")
    parameters: dict[str, list[Any]] = {}
    while len(parameters) < 4 and asker.yes("more_parameters", "  Does it take a number Bounded Response chooses "
                                                               "within bounds (attempts a minute, say)?"):
        name = asker.text("parameter_name", "    Its name", check=_name)
        low = int(asker.text("parameter_min", "    Its least value", default="1", check=_bound))
        high = int(asker.text("parameter_max", "    Its greatest value", check=_bound))
        if high < low:
            raise ValueError("A parameter's greatest value is at least its least.")
        parameters[name] = [low, high, asker.text("parameter_description", "    What it means, in a few words")]
    if parameters:
        targeting["parameters"] = parameters
    if asker.yes("action_temporary", "  Does it end by itself after a while (the adapter lifts it)?"):
        targeting["max_duration_seconds"] = int(asker.text("action_max_seconds", "    At most how many seconds",
                                                           default="300", check=_seconds))
    return targeting


def ask_actions(asker: Asker, say: Callable[[str], None] = lambda text: None) -> list[dict[str, Any]]:
    """The controls Bounded Response may propose: each a fixed call to the app's admin API."""
    actions = []
    while asker.yes("more_actions", "Add a control Bounded Response may propose? (a fixed call to the app's admin API)"):
        name = asker.text("action_name", "  Its name", check=_name)
        kind = asker.choose("action_kind", "  What kind of control is it?", [(kind, "") for kind in KINDS])
        targeted = kind != "repair" and asker.yes(
            "action_targeted", "  Does the request name its target (one client, one account), not one fixed target?")
        action: dict[str, Any] = {"name": name, "kind": kind}
        if targeted:
            action.update(ask_targeting(asker))
            say("  In the calls below, write {target} where the target goes, once: in the URL's path or as one value "
                "of the body; and {name} for each number, as one value of the body.")
        else:
            action["target"] = asker.text("action_target", "  Its exact target (one account, one flow, one host)")
        action.update({
            "disruption": int(asker.text("action_disruption", "  How disruptive, 1 (least) to 9", default="3",
                                         check=_disruption)),
            "description": asker.text("action_description", "  What it does, in one sentence"),
            "apply": _call(asker, "apply", "The call that applies it")})
        if kind != "repair":
            action["reversal"] = asker.text("action_reversal", "  The name of its undo", default=f"undo_{name}",
                                            check=_name)
            action["reversal_description"] = asker.text("action_reversal_description", "  What the undo does",
                                                        default="Lift the control.")
            action["lift"] = _call(asker, "lift", "The call that lifts it")
            action["state"] = _call(asker, "state", "The call that reads whether it is on", state=True)
        actions.append(action)
    return actions


def recipe_choices(location: Location, asker: Asker, say: Callable[[str], None], names: list[str],
                   runner=None) -> dict[str, Any]:
    """USE-4 (D76): the services a reviewed recipe matches by image, whose format no answer names already; each is
    checked against its last lines first, and one whose recipe reads none of them isn't used (T43)."""
    from bounded_agent import recipes

    found, problems = recipes.available()
    for problem in problems:
        say(problem)
    services = location.compose_parts()[1].services
    chosen: dict[str, Any] = {}
    for service in names:
        recipe = recipes.match(services[service].image, found) if service in services else None
        if recipe is None or f"log_format_{service}" in asker.answers:
            continue
        try:
            lines = compose.logs(location.compose_parts()[0].name, service, **({"runner": runner} if runner else {}))
        except (compose.DockerUnavailable, ValueError):
            lines = []
        read, total = recipes.reads(recipe, lines)
        del lines  # nothing read is kept
        if not recipes.used(recipe, read, total):
            say(f"{service}: its image matches the {recipe.title} recipe, but the recipe reads none of its {total} lines, "
                "so it isn't used: is this another app?")
            continue
        say(f"{service}: the {recipe.title} recipe, for its image {services[service].image} ("
            + (f"{read} of {total} lines read as its format)" if total else "no output to check it against yet)"))
        chosen[service] = recipe
    return chosen


def plan(location: Location, asker: Asker, say: Callable[[str], None], system: str, *,
         labeled: dict[str, str] | None = None, runner=None, person: Asker | None = None,
         formats: dict[str, str] | None = None, used: dict[str, str] | None = None) -> dict[str, Any]:
    """The adapter's configuration, from the project's config and the person's answers. `labeled`
    maps the services a Compose label names to their format (Q18d): they are read, and the label
    adds no admin call. Otherwise each service's format is proposed from its own lines (Q18c). With
    `asker` a proposal's (`Defaults`, EASE-6), `person` is asked what attach can't find: a service
    whose format nothing proposes, and a health URL when no health check names one."""
    person = person or asker
    names = sorted(location.compose_parts()[1].services)
    logs = asker.answers.get("logs")
    if logs is None and labeled:
        for service, form in labeled.items():  # the label answers the format question
            asker.answers.setdefault(f"log_format_{service}", form)
        logs = [service_log(service, asker, formats=formats) for service in sorted(labeled)]
    elif logs is None:
        guesses: dict[str, Guess | None] = {}
        matched = recipe_choices(location, asker, say, names, runner)  # USE-4: below a label and an answer

        def guessed(service: str) -> Guess | None:
            if service not in guesses:
                guesses[service] = (None if f"log_format_{service}" in asker.answers or service in matched
                                    else read_guess(location.compose_parts()[0].name, service, say, runner))
            return guesses[service]
        if "log_services" not in asker.answers:
            for service in names:
                guessed(service)
        readable = [service for service in names
                    if service in matched or (guesses.get(service) or Guess(None, 0, 0)).format]
        chosen = _services(asker.text("log_services", f"Which services' output should the adapter read? "
                                                      f"({', '.join(names)}; comma-separated)",
                                      default=",".join(readable or names)), names)
        # A service whose format no guess proposes is the person's to describe, every question of it; one a recipe
        # reads is read as its recipe says, once its health URLs are known (below).
        logs = [{"gelf": service, "recipe": matched[service].name} if service in matched else
                service_log(service, asker if (guessed(service) or Guess(None, 0, 0)).format else person,
                            guessed(service), formats) for service in chosen]
        for service in chosen:
            if service in matched:
                if formats is not None:
                    formats[service] = f"the {matched[service].title} recipe"
                if used is not None:
                    used[service] = matched[service].name
    counters = asker.answers.get("counters")
    if counters is None:  # the access format's request counter, which the anomaly detector learns
        counters = [REQUEST_COUNTER] if any(rule.get("event_type") == "http_request" for log in logs
                                            for rule in log.get("map", {}).values()) else []
    proposed = health_urls(location)
    for log in logs:  # USE-4: a recipe's health URL, for a service whose health check names none
        if "recipe" in log and not any(service == log["gelf"] for service, _ in proposed):
            from bounded_agent import recipes
            proposed.append((log["gelf"], recipes.load(log["recipe"]).health_url(log["gelf"])))
    health = asker.answers.get("health")
    if health is None:
        health = [{"service": service, "url": url} for service, url in proposed
                  if asker.yes(f"health_{service}", f"Poll {url} for {service}'s health?", default=True)]
        # EASE-6: with none found, the person is asked for one (Enter adds it).
        while (asker if health else person).yes("more_health", "Add a health URL?", default=not health):
            service = person.choose("health_service", "  For which service?", [(name, "") for name in names])
            health.append({"service": service, "url": person.text("health_url",
                                                                  f"  The URL (http://{service}:<port>/...)")})
    if not health:
        raise ValueError("The adapter needs at least one health URL: the mission's service must say whether it works.")
    mission = asker.choose("mission_service", "Which service is the mission: the one that must keep working?",
                           [(item["service"], item["url"]) for item in health], default=health[0]["service"])
    config = {
        "system": system,
        "event_prefix": (re.sub(r"[^a-z0-9]", "", system)[:6] or "app").ljust(2, "x"),
        "business": {"unit": asker.text("business_unit", "What unit of work counts as business? (a short name, "
                                                         "such as requests)", default="requests", check=_name)},
        "mission": {"requirement": asker.text("mission_requirement", "The mission in one sentence",
                                              default=f"{mission} keeps serving its users."),
                    "service": mission},
        "listen": {"read": READ_PORT, "control": CONTROL_PORT, "gelf": GELF_PORT, "names": [SERVICE]},
        "secrets": {"read_token": "/run/secrets/agent_read_token", "control_token": "/run/secrets/agent_control_token"},
        "state_dir": "/state", "health": health, "logs": logs,
        "counters": counters, "functions": asker.answers.get("functions", []),
        "actions": [] if labeled else asker.answers["actions"] if "actions" in asker.answers else ask_actions(asker, say),
        "probes": asker.answers.get("probes", [])}
    if config["actions"] or config["probes"]:
        config["secrets"]["admin_token"] = "/run/secrets/app_admin_token"
    # The access format leaves out what the adapter calls itself: the health URLs and the state reads.
    own = [urlsplit(item["url"]).path for item in health] + [
        urlsplit(action["state"]["url"]).path for action in config["actions"]
        if type(action.get("state")) is dict and type(action["state"].get("url")) is str]
    from bounded_agent import recipes
    config["logs"] = [recipes.log_for(recipes.load(log["recipe"]), log["gelf"], own) if "recipe" in log else
                      access_log(log["gelf"], own) if _is_access(log) else log for log in config["logs"]]
    check_config(config)
    return config


def _is_access(log: dict[str, Any]) -> bool:
    """A log the access format wrote (its three request kinds), from a service's output."""
    rules = log.get("map", {}) if type(log) is dict else {}
    return ("gelf" in log and set(rules) == {f"request_{outcome}" for outcome, _ in STATUSES}
            and all(rule.get("event_type") == "http_request" for rule in rules.values()))


def proposal(project: str, system: str, config: dict[str, Any], formats: dict[str, str],
             services: list[str]) -> list[str]:
    """EASE-6: the adapter attach proposes, as the person confirms it: what it reads and how, what it polls,
    the mission, and that it is observed only until adapter.json names an admin call."""
    read = [log["gelf"] for log in config["logs"] if "gelf" in log]
    lines = [f"The adapter for {project} (system {system}):",
             "  reads: " + ", ".join(f"{service} ({formats.get(service, 'as given')})" for service in read)]
    unread = [service for service in services if service not in read]
    if unread:
        lines.append(f"  not read: {', '.join(unread)} (no format reads most of their output, or not chosen)")
    lines += ["  health: " + ", ".join(f"{item['service']} {item['url']}" for item in config["health"]),
              f"  mission: {config['mission']['requirement']} (business counted in {config['business']['unit']})",
              f"  controls: {len(config['actions'])}" + ("" if config["actions"] else
                                                         ": none, so Bounded Response only observes it until its "
                                                         "adapter.json names an admin call")]
    return lines


def offer(location: Location, asker: Asker, say: Callable[[str], None], *, name: str | None,
          container: bool, labeled: dict[str, str] | None = None, runner=None) -> Attached | None:
    """Attach's offer for a project that serves no contract: the adapter's record, or None. Attach
    proposes everything it can find and the person confirms it once (EASE-6, D67): only what it can't
    find is asked, and no admin call, so the app is observed until its adapter.json names one (EASE-7). A
    project whose services' labels name their log format (Q18d) was confirmed by attaching it."""
    compose_project, summary = location.compose_parts()
    project = compose_project.name
    say(f"No service of {project} answers the agent contract. Bounded Response can add an adapter: one more service in "
        f"{project}'s project that turns its output, health checks and admin calls into the contract, without "
        "changing any file of the app's.")
    if labeled:
        say(f"Its label names how to read {', '.join(f'{service} ({form})' for service, form in sorted(labeled.items()))}"
            ": the adapter watches only, with no admin call.")
    if not labeled and asker.answers.get("adapter") is False:  # a script that wants none needs no proposal
        say("No adapter: serve the contract natively with contract_kit instead (docs/guides/attach.md).")
        return None
    from bounded_agent.attach import Stop, _not_elsewhere, _system
    proposing = Defaults(asker)
    formats: dict[str, str] = {}
    used: dict[str, str] = {}  # USE-4: the services a recipe reads, and which
    # A project whose label names one service's output is named after that service (the SSH host's
    # `bastion`, say); any other after its project.
    named = system_name(next(iter(labeled))) if labeled and len(labeled) == 1 else system_name(project)
    system = proposing.text("system", "The system's short name", default=name or named, check=_system)
    _not_elsewhere(system, location)
    config = plan(location, proposing, say, system, labeled=labeled, runner=runner, person=asker, formats=formats,
                  used=used)
    for line in proposal(project, system, config, formats, sorted(summary.services)):
        say(line)
    if not labeled and not asker.yes("adapter", f"Add this adapter to {project}?", default=True):
        say(f"Nothing written. Say yes and edit {system}'s adapter.json afterwards (bounded-agent review {system} "
            "applies it), give other answers in --answers (docs/guides/attach.md), or serve the contract natively "
            "with contract_kit.")
        return None
    ports = host_ports(system)
    # The adapter's listener checks the Host it is reached by against the port it listens on, so it
    # listens on the very ports it publishes (found live, Q7: 8790 inside, 8792 outside, every read
    # refused). Only the GELF port, UDP with no Host, keeps its port inside.
    config["listen"].update(read=ports["read"], control=ports["control"])
    # The adapter joins the networks of the services it reads and polls.
    reached = {log["gelf"] for log in config["logs"] if "gelf" in log} | {item["service"] for item in config["health"]}
    networks = sorted({network for service in reached if service in summary.services
                       for network in summary.services[service].networks}) or ["default"]
    record = Attached(system=system, kind="compose", read_url=f"http://127.0.0.1:{ports['read']}",
                      control_url=f"http://127.0.0.1:{ports['control']}", project=project,
                      directory=str(compose_project.directory), files=[str(path) for path in compose_project.files],
                      service=SERVICE, read_identity="bearer", control_via="http", adapter=True, manifest="local",
                      docker_project=project, mode="container" if container else "host",
                      agent_read_url=f"http://{SERVICE}:{ports['read']}",
                      agent_control_url=f"http://{SERVICE}:{ports['control']}",
                      networks=networks, adapter_ports=ports,
                      log_services=[log["gelf"] for log in config["logs"] if "gelf" in log],
                      recipes={service: name for service, name in used.items()
                               if service in {log.get("gelf") for log in config["logs"]}})
    if config["actions"] or config["probes"]:
        admin = asker.secret("app_admin_token", f"The app's admin token for {len(config['actions'])} admin call(s) "
                                                "(not shown)", check=_token)
        private.write(secrets_folder(record) / ADMIN_TOKEN, admin + "\n", replace=True, mode=0o644)
    else:
        say(f"No admin call: Bounded Response will observe this system only, until you add controls to its adapter.json; "
            f"bounded-agent review {system} then applies them.")
    write(record, config)
    say(f"Wrote the adapter for {system} in {record.folder / 'adapter'}: {len(config['logs'])} log(s), "
        f"{len(config['health'])} health URL(s), {len(config['actions'])} control(s).")
    if not record.log_services:
        raise Stop("The adapter reads no service's output.")
    return record


# ----- EASE-7 (D67): controls added to adapter.json later, applied by a review -----

BUILT = "adapter.built"  # beside the adapter's folder: the SHA-256 of the adapter.json it was last built with


def config_path(record: Attached) -> Path:
    return record.folder / "adapter" / "adapter.json"


def digest(record: Attached) -> str | None:
    try:
        return hashlib.sha256(config_path(record).read_bytes()).hexdigest()
    except OSError:
        return None


def built(record: Attached) -> str | None:
    """The digest of the adapter.json the running adapter was built from; None before attach knew it."""
    try:
        value = (record.folder / BUILT).read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return value if re.fullmatch(r"[0-9a-f]{64}", value) else None


def mark_built(record: Attached) -> None:
    """The adapter now runs with this adapter.json: once its project started with `up --build`."""
    found = digest(record)
    if found is not None:
        private.write(record.folder / BUILT, found + "\n", replace=True)


def changed(record: Attached) -> bool:
    """Whether adapter.json differs from the one the adapter was built with."""
    before = built(record)
    return before is not None and digest(record) not in (None, before)


def admin_ready(config: dict[str, Any]) -> bool:
    """A configuration with an admin call or probe names the admin token's secret; True when this added it."""
    if not (config.get("actions") or config.get("probes")):
        return False
    secrets = config.setdefault("secrets", {})
    if secrets.get("admin_token") == "/run/secrets/app_admin_token":
        return False
    secrets["admin_token"] = "/run/secrets/app_admin_token"
    return True


def admin_token(record: Attached, config: dict[str, Any], asker: Asker) -> bool:
    """The app's admin token, asked without echo when an admin call needs it and none is kept; True when asked."""
    if not (config.get("actions") or config.get("probes")) or (secrets_folder(record) / ADMIN_TOKEN).is_file():
        return False
    count = len(config.get("actions") or [])
    value = asker.secret("app_admin_token", f"The app's admin token for {count} admin call(s) (not shown)", check=_token)
    private.write(secrets_folder(record) / ADMIN_TOKEN, value + "\n", replace=True, mode=0o644)
    return True


def _token(value: str) -> str:
    if len(value) < 16 or any(character.isspace() for character in value):
        raise ValueError("The admin token is one line of 16 or more characters, with no spaces.")
    return value


def write(record: Attached, config: dict[str, Any]) -> Path:
    """The adapter's build context: the template, the vendored kit and its configuration."""
    folder = record.folder / "adapter"
    folder.mkdir(parents=True, exist_ok=True)
    template = paths.shipped("templates/adapter")
    for name in ("adapter.py", "Dockerfile"):
        (folder / name).write_bytes((template / name).read_bytes().replace(b"\r\n", b"\n"))
    vendoring.vendor(folder)
    (folder / "adapter.json").write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8", newline="\n")
    return folder


def override_text(record: Attached) -> str:
    secrets = secrets_folder(record)
    ports = record.adapter_ports
    admin = (secrets / ADMIN_TOKEN).is_file()
    names = ["agent_read_token", "agent_control_token", *(["app_admin_token"] if admin else [])]
    lines = [
        f"# Written by bounded-agent attach (Q3): the agent-contract adapter for {record.system}, added to",
        f"# {record.project}'s project without changing any of the app's files. Start the project with it:",
        f"#   docker compose {' '.join(record.compose_args())} -f {OVERRIDE} up -d --build",
        f"# It recreates {', '.join(record.log_services)} so their output also goes to the adapter (Docker's GELF",
        "# driver; `docker compose logs` keeps working); their data volumes are kept. The adapter is read-only,",
        "# non-root, with every capability dropped and no Docker socket; its ports are on 127.0.0.1 only.",
        "services:",
        f"  {SERVICE}:",
        "    build:",
        f"      context: {yaml_path(record.folder / 'adapter')}",
        f"    image: bounded-agent-adapter-{record.system.replace('_', '-')}:local",
        "    read_only: true",
        '    user: "10001"',
        "    cap_drop: [ALL]",
        '    security_opt: ["no-new-privileges:true"]',
        "    tmpfs: [/tmp]",
        "    ports:",
        f"      - \"127.0.0.1:{ports['read']}:{ports['read']}\"",
        f"      - \"127.0.0.1:{ports['control']}:{ports['control']}\"",
        f"      - \"127.0.0.1:{ports['gelf']}:{GELF_PORT}/udp\"",
        "    volumes:",
        "      - agent-adapter-state:/state",
        f"    secrets: [{', '.join(names)}]",
        f"    networks: [{', '.join(record.networks or ['default'])}]",
        "    labels:",
        '      bounded-response.agent: "read"   # D21: Bounded Response may read this service\'s runtime, read-only',
        "    restart: unless-stopped"]
    for service in record.log_services:
        lines += [f"  {service}:",
                  "    logging:",
                  "      driver: gelf",
                  "      options:",
                  f"        gelf-address: \"udp://127.0.0.1:{ports['gelf']}\"",
                  '        gelf-compression-type: "none"',
                  f"        tag: \"{service}\""]
    lines.append("secrets:")
    for name, file in (("agent_read_token", "read.token"), ("agent_control_token", "control.token"),
                       ("app_admin_token", ADMIN_TOKEN)):
        if name in names:
            lines += [f"  {name}:", f"    file: {yaml_path(secrets / file)}"]
    lines += ["volumes:", "  agent-adapter-state: {}", ""]
    return "\n".join(lines)


def commands(record: Attached, say: Callable[[str], None]) -> list[list[str]]:
    """The override, written now that the tokens exist, and the command that starts the project with it."""
    from bounded_agent.compose import shown

    path = record.folder / OVERRIDE
    path.write_text(override_text(record), encoding="utf-8")
    command = up_command(record, path, build=True)
    recreated = (f" (it recreates {', '.join(record.log_services)} to route their output to it; their data is kept)"
                 if record.log_services else "")
    say(f"Start {record.project} with the adapter{recreated}:\n  {shown(command)}")
    return [command]
