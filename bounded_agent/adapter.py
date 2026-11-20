"""An adapter for a Compose project that serves no agent contract, from its configuration (Q3).

`bounded-agent attach` offers it when no service of a project answers the contract. From the
project's `docker compose config` (compose.py: services, health checks, ports, networks; never its
environment) it proposes, and the person confirms:

- **logs**: which services' output the adapter reads. Their output reaches it through Docker's GELF
  logging driver, set for those services in the override, sent to the adapter's UDP port on
  loopback; each line is a JSON object or matches one of the log's reviewed patterns;
- **health URLs**: the HTTP URLs the services' own health checks use, on the project's network;
- **admin calls**: the controls the agent may propose, each a fixed apply, lift and state call to
  the app's admin API, with the app's admin token (asked without echo, never printed).

It writes the template's adapter (`systems/<system>/adapter/`: adapter.py, the vendored contract kit
and `adapter.json`, checked by building the adapter once in process) and a hardened override,
`compose.adapter.yaml`, that adds the adapter service to the project and changes no file of the
app's. Attach prints the override's `docker compose ... up -d --build` command for the person to
run. With no admin call the system is observed only, until a person adds some or V3's
container-level controls apply.
"""

from __future__ import annotations

import importlib.util
import json
import re
import socket
import tempfile
from pathlib import Path
from typing import Any, Callable

from bounded_agent import private, systems, vendoring
from bounded_agent.ask import Asker
from bounded_agent.identities import secrets_folder, up_command, yaml_path
from bounded_agent.locate import Location, system_name
from bounded_agent.systems import Attached
from product import localhost, paths

SERVICE = "agent-adapter"
OVERRIDE = "compose.adapter.yaml"
READ_PORT, CONTROL_PORT, GELF_PORT = 8790, 8791, 12201   # inside the adapter's container
ADMIN_TOKEN = "app-admin.token"
HEALTH_URL = re.compile(r"https?://(?:localhost|127\.0\.0\.1|0\.0\.0\.0)(?::(?P<port>\d{1,5}))?(?P<path>/[A-Za-z0-9/_.~-]{0,200})?")
KINDS = ["restrict_flow", "block_destination", "revoke_credential", "disable_account", "isolate_host", "failover",
         "degrade", "repair"]
OUTCOMES = {"allowed", "denied", "failed", "observed"}


class Declined(Exception):
    """The person chose no adapter."""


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
    for service in location.summary.services.values():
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


def ask_actions(asker: Asker) -> list[dict[str, Any]]:
    """The controls the agent may propose: each a fixed call to the app's admin API."""
    actions = []
    while asker.yes("more_actions", "Add a control the agent may propose? (a fixed call to the app's admin API)"):
        name = asker.text("action_name", "  Its name", check=_name)
        kind = asker.choose("action_kind", "  What kind of control is it?", [(kind, "") for kind in KINDS])
        action: dict[str, Any] = {
            "name": name, "kind": kind, "target": asker.text("action_target", "  Its exact target (one account, "
                                                                              "one flow, one host)"),
            "disruption": int(asker.text("action_disruption", "  How disruptive, 1 (least) to 9", default="3",
                                         check=_disruption)),
            "description": asker.text("action_description", "  What it does, in one sentence"),
            "apply": _call(asker, "apply", "The call that applies it")}
        if kind != "repair":
            action["reversal"] = asker.text("action_reversal", "  The name of its undo", default=f"undo_{name}",
                                            check=_name)
            action["reversal_description"] = asker.text("action_reversal_description", "  What the undo does",
                                                        default="Lift the control.")
            action["lift"] = _call(asker, "lift", "The call that lifts it")
            action["state"] = _call(asker, "state", "The call that reads whether it is on", state=True)
        actions.append(action)
    return actions


def plan(location: Location, asker: Asker, say: Callable[[str], None], system: str) -> dict[str, Any]:
    """The adapter's configuration, from the project's config and the person's answers."""
    names = sorted(location.summary.services)
    logs = asker.answers.get("logs")
    if logs is None:
        chosen = _services(asker.text("log_services", f"Which services' output should the adapter read? "
                                                      f"({', '.join(names)}; comma-separated)",
                                      default=",".join(names)), names)
        logs = []
        for service in chosen:
            patterns, rules = ask_patterns(service, asker)
            logs.append({"gelf": service, "type_field": "kind", "patterns": patterns, "map": rules})
    proposed = health_urls(location)
    health = asker.answers.get("health")
    if health is None:
        health = [{"service": service, "url": url} for service, url in proposed
                  if asker.yes(f"health_{service}", f"Poll {url} for {service}'s health?", default=True)]
        while asker.yes("more_health", "Add a health URL?"):
            service = asker.choose("health_service", "  For which service?", [(name, "") for name in names])
            health.append({"service": service, "url": asker.text("health_url", f"  The URL (http://{service}:<port>/...)")})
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
        "counters": asker.answers.get("counters", []), "functions": asker.answers.get("functions", []),
        "actions": asker.answers["actions"] if "actions" in asker.answers else ask_actions(asker),
        "probes": asker.answers.get("probes", [])}
    if config["actions"] or config["probes"]:
        config["secrets"]["admin_token"] = "/run/secrets/app_admin_token"
    check_config(config)
    return config


def offer(location: Location, asker: Asker, say: Callable[[str], None], *, name: str | None,
          container: bool) -> Attached | None:
    """Attach's offer for a project that serves no contract: the adapter's record, or None."""
    project = location.project.name
    say(f"No service of {project} answers the agent contract. The agent can add an adapter: one more service in "
        f"{project}'s project that turns its output, health checks and admin calls into the contract, without "
        "changing any file of the app's.")
    if not asker.yes("adapter", f"Write an adapter for {project}?", default=True):
        say("No adapter: serve the contract natively with contract_kit instead (docs/connect-a-system.md).")
        return None
    from bounded_agent.attach import Stop, _not_elsewhere, _system

    system = asker.text("system", "The system's short name", default=name or system_name(project), check=_system)
    _not_elsewhere(system, location)
    config = plan(location, asker, say, system)
    ports = host_ports(system)
    # The adapter joins the networks of the services it reads and polls.
    reached = {log["gelf"] for log in config["logs"] if "gelf" in log} | {item["service"] for item in config["health"]}
    networks = sorted({network for service in reached if service in location.summary.services
                       for network in location.summary.services[service].networks}) or ["default"]
    record = Attached(system=system, kind="compose", read_url=f"http://127.0.0.1:{ports['read']}",
                      control_url=f"http://127.0.0.1:{ports['control']}", project=project,
                      directory=str(location.project.directory), files=[str(path) for path in location.project.files],
                      service=SERVICE, read_identity="bearer", control_via="http", adapter=True, manifest="local",
                      docker_project=project, mode="container" if container else "host",
                      agent_read_url=f"http://{SERVICE}:{READ_PORT}", agent_control_url=f"http://{SERVICE}:{CONTROL_PORT}",
                      networks=networks, adapter_ports=ports,
                      log_services=[log["gelf"] for log in config["logs"] if "gelf" in log])
    if config["actions"] or config["probes"]:
        admin = asker.secret("app_admin_token", f"The app's admin token for {len(config['actions'])} admin call(s) "
                                                "(not shown)", check=_token)
        private.write(secrets_folder(record) / ADMIN_TOKEN, admin + "\n", replace=True, mode=0o644)
    else:
        say("No admin call: the agent will observe this system only, until a person adds controls to adapter.json "
            "(or V3's container-level controls apply).")
    write(record, config)
    say(f"Wrote the adapter for {system} in {record.folder / 'adapter'}: {len(config['logs'])} log(s), "
        f"{len(config['health'])} health URL(s), {len(config['actions'])} control(s).")
    if not record.log_services:
        raise Stop("The adapter reads no service's output.")
    return record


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
        f"      - \"127.0.0.1:{ports['read']}:{READ_PORT}\"",
        f"      - \"127.0.0.1:{ports['control']}:{CONTROL_PORT}\"",
        f"      - \"127.0.0.1:{ports['gelf']}:{GELF_PORT}/udp\"",
        "    volumes:",
        "      - agent-adapter-state:/state",
        f"    secrets: [{', '.join(names)}]",
        f"    networks: [{', '.join(record.networks or ['default'])}]",
        "    labels:",
        '      bounded-response.agent: "read"   # D21: the agent may read this service\'s runtime, read-only',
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


def commands(record: Attached, say: Callable[[str], None]) -> list[str]:
    """The override, written now that the tokens exist, and the command the person runs."""
    path = record.folder / OVERRIDE
    path.write_text(override_text(record), encoding="utf-8")
    command = up_command(record, path) + " --build"
    say(f"Start {record.project} with the adapter (it recreates {', '.join(record.log_services)} to route their "
        f"output to it; their data is kept):\n  {command}")
    return [command]
