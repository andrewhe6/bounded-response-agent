"""`bounded-agent attach`: one guided command from a location to a running instance (Q2, decision D26).

    bounded-agent attach [LOCATION] [--name SYSTEM] [--port N] [--container] [--answers FILE] [--yes]
                         [--synthetic | --real]

LOCATION is a Compose project's name, a folder holding its Compose files, or an agent-contract read
URL on loopback. With none, attach attaches the projects whose services announce themselves with a
Compose label (`bounded-response.attach`: `contract:<port>` or `logs:<access|json|auth>`, Q18d),
watching only, after one yes; with no labeled project it lists this computer's Compose projects and
asks. `--yes` takes every question's default and stops, naming its answers-file key, at a question
that has none (Q18b). On a computer `bounded-agent setup` hasn't prepared yet, attach runs it first
(Q7). Then, each step also a command of its own that can be run again alone (`bounded-agent <step>
<system>`):

1. **Locate** (Q2a): the project's services and loopback ports (`docker compose ls`/`config`).
2. **Contract**: which port answers the agent contract's `GET /ready`; none, and attach offers an
   adapter (Q3).
3. **Identities** (Q2b, `bounded-agent identities`): the read and control tokens, and the override
   that mounts them. Attach prints the `docker compose ... up -d` command that starts the project
   with it and, if the person says yes, runs exactly that command (D26, amended by Q7), then waits
   for the contract to answer. A system whose reads answer with no token and whose manifest attach
   drafts is watched at once instead (Q18a, D38): no token, no override and no restart until a
   person lets Bounded Response act (`bounded-agent review`, Q19).
4. **Check** (Q2c, `bounded-agent verify-system`): the system against the contract, read-only.
5. **Manifest** (Q2d, `bounded-agent draft`, then Q4's `bounded-agent review`): the reviewed manifest
   this build ships for the system, or a local draft that observes only until a person reviews it
   part by part and pins it in the local lock (D27); attach offers that review at once.
6. **Run** (Q2e, `bounded-agent start`): the settings (with `[watch] analyze_headless`, so its
   analyses run with no dashboard open, Q18e), a free loopback port, one instance in the background,
   and the dashboard, opened in the browser when someone is at the terminal.

Between steps 2 and 3, before it starts or changes anything, attach asks whether the system's data is synthetic or
real (REAL-1a, D78; `--synthetic`, `--real`, or `system_data` in `--answers`), and for a real system who owns it and
whether they agree; it records the answer, signed, in the private folder (`bounded-agent consent`). A real system
observes only until its observation period is reviewed.

Until the manifest is pinned, attach and Bounded Response send the system nothing but reads. Attach runs no
Docker command but the fixed reads (`ls`, `config`, and `logs` to propose a log format) and the
confirmed `up` (compose.py), and never prints a token.
"""

from __future__ import annotations

import time
import webbrowser
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from bounded_agent import agents, compose, draft, identities, locate, systems
from bounded_agent.ask import Asker
from bounded_agent.systems import Attached
from integrations.contract import settings as contract_settings
from integrations.contract.conformance import verify
from integrations.contract.manifest import load
from product import paths
from product.integration import Check

OPT_IN = ("bounded-response.agent", "read")  # D21's label: Bounded Response may read this service's runtime
LABEL = "bounded-response.attach"            # Q18d's label: how a service attaches
LOG_FORMATS = ("access", "json", "auth")
CONTROLS = [("http", "over HTTP, with Bounded Response's control token (the contract's way)"),
            ("exec", "through the system's own control program, run in one of its services")]
READY_WAIT = 120  # seconds the contract has to answer after attach started the project


class Stop(Exception):
    """A step can't go on; its message says what to fix, then to run attach again."""


def contract_settings_for(record: Attached) -> contract_settings.ContractSettings:
    secrets = identities.secrets_folder(record)
    return contract_settings.ContractSettings(
        record.system, record.read_url, record.control_url,
        secrets / "read.token" if systems.uses_read_token(record) else None,
        secrets / "control.token" if record.control_via == "http" else None, manifest=record.manifest)


def committed_manifest(system: str):
    """This build's reviewed, pinned manifest for the system, or None."""
    try:
        manifest = load(system)
    except ValueError:
        return None
    return manifest if manifest.pinned else None


# ----- the steps -----

def locate_step(text: str | None, asker: Asker, say: Callable[[str], None],
                runner=compose.docker_local.run) -> locate.Location:
    location = locate.resolve(text, asker, runner=runner, say=say)
    if location.kind == "compose":
        project, summary = location.compose_parts()
        say(f"Found the Compose project {project.name} ({project.status}): "
            f"{len(summary.services)} services, in {project.directory}.")
    else:
        say(f"Looking for the agent contract at {location.url}.")
    return location


def contract_step(location: locate.Location, asker: Asker, say: Callable[[str], None], *,
                  name: str | None, container: bool, prober=locate.probe, label: "Labeled | None" = None,
                  runner=compose.docker_local.run) -> Attached:
    """The record of a system that serves the contract (Q3 handles one that doesn't). A label's
    contract port (Q18d) says which listener serves it; a labeled system is attached watching only."""
    found = locate.find_contract(location, prober=prober)
    if label is not None and label.contract_port is not None:
        url = f"http://127.0.0.1:{label.contract_port}"
        found = [item for item in found if item.url == url]
        if not found:
            raise Stop(f"{location.compose_parts()[0].name}'s label says its contract is on port {label.contract_port}, but nothing "
                       f"there answers the agent contract's GET /ready. Start the project, or fix the label.")
    if not found:
        if location.kind == "compose":
            raise NoContract(location)
        raise Stop(f"Nothing at {location.url} answers the agent contract's GET /ready.")
    if len(found) > 1:
        url = asker.choose("read_url", "Several ports answer the agent contract. Which one serves its reads?",
                           [(item.url, item.service or "") for item in found])
        chosen = next(item for item in found if item.url == url)
    else:
        chosen = found[0]
    if chosen.ready is not None:
        system = chosen.ready["system"]
        if name and name != system:
            raise Stop(f"The system there calls itself {system}, not {name}: attach it as {system}.")
        say(f"{chosen.url} serves the agent contract {chosen.ready['contract_version']} for the system {system}; "
            f"reads {'need the read token' if chosen.ready['read_identity'] == 'bearer' else 'are open on loopback'}.")
    else:
        # FIX-8: a project still running with the override of a system attached before names that system.
        earlier = location.project.overridden_by if location.project else ()
        default = name or (earlier[0] if len(earlier) == 1 else
                           locate.system_name(location.project.name if location.project else "system"))
        system = asker.text("system", "The system wants a read token before it says its name. Its short name",
                            default=default, check=_system)
        say(f"{chosen.url} serves the agent contract and wants Bounded Response's read token first.")
    _not_elsewhere(system, location)
    record = Attached(system=system, kind=location.kind, read_url=chosen.url, control_url=chosen.url,
                      service=chosen.service, read_identity=(chosen.ready or {}).get("read_identity", "bearer"),
                      mode="container" if container else "host")
    if location.kind == "compose":
        project, summary = location.compose_parts()
        record.project = project.name
        record.directory = str(project.directory)
        record.files = [str(path) for path in project.files]
        record.overridden = bool(project.overridden_by) and project.status.startswith("running")
        if any(service.labels.get(OPT_IN[0]) == OPT_IN[1] for service in summary.services.values()):
            record.docker_project = project.name
            say(f"The project opted in to read-only container counters ({OPT_IN[0]}={OPT_IN[1]}): Bounded Response reads them.")
    _controls(record, location, asker, say, runner=runner)
    if location.kind == "compose":
        internal(record, location)
    # A label never adds a pin (Q18d): a labeled system's manifest is drafted, for a person to review.
    record.manifest = "committed" if label is None and committed_manifest(system) and asker.yes(
        "committed_manifest", f"This build ships a reviewed, pinned manifest for {system}. Use it?", default=True
    ) else "local"
    return record


def reads_open(url: str) -> bool:
    """Whether the system's reads answer with no token: one `GET /events?after=0&limit=1` (Q18a)."""
    return locate.read(url, "/events?after=0&limit=1")[0] == 200


def watches_first(record: Attached, reads: Callable[[str], bool] = reads_open) -> bool:
    """Q18a (D38): a contract system whose reads answer with no token, whose manifest attach drafts
    and whose controls go over HTTP is watched at once, with no token, no override and no restart;
    its tokens come when a person lets Bounded Response act (Q19). One whose reads need a token, one that
    needs the adapter (its output reaches Bounded Response through the override) and one with a manifest
    this build ships keep today's order."""
    return (not record.adapter and record.read_identity != "bearer" and record.manifest == "local"
            and record.control_via == "http" and not (identities.secrets_folder(record) / "control.token").exists()
            and reads(record.read_url))


# ----- systems that announce themselves (Q18d) -----

@dataclass(frozen=True)
class Labeled:
    """A Compose project whose services say how they attach: the loopback port one serves the
    contract on, or each service's log format for the adapter."""
    project: compose.Project
    summary: compose.Summary
    contract_port: int | None = None
    logs: dict[str, str] = field(default_factory=dict)

    @property
    def location(self) -> locate.Location:
        return locate.Location("compose", project=self.project, summary=self.summary)


def label_of(service: compose.Service) -> tuple[Any, ...] | None:
    """A service's `bounded-response.attach` label: ("contract", port, program) for a loopback port it
    publishes, with the control program that runs in it when the label names one (`contract:8769
    exec:contract-control`, EASE-5) or None; ("logs", format); or None when it has none. Anything else is
    ("ignored", value) (T39)."""
    value = service.labels.get(LABEL)
    if value is None:
        return None
    first, *more = value.split()
    kind, _, rest = first.partition(":")
    if kind == "contract" and rest.isdigit() and any(
            port.published == int(rest) and port.loopback and port.protocol == "tcp" for port in service.ports):
        if not more:
            return ("contract", int(rest), None)
        program = more[0].partition(":")[2] if more[0].startswith("exec:") else ""
        if len(more) == 1 and contract_settings.PROGRAM.fullmatch(program):
            return ("contract", int(rest), program)
    if kind == "logs" and rest in LOG_FORMATS and not more:
        return ("logs", rest)
    return ("ignored", value)


def labeled_projects(say: Callable[[str], None], *, runner=compose.docker_local.run) -> list[Labeled]:
    """This computer's Compose projects with a labeled service (`docker compose ls`, then each one's
    `config`). A label that names anything else is ignored, with a note: it never makes attach reach
    beyond the project's own loopback ports."""
    found = []
    for project in compose.projects(runner):
        try:
            summary = compose.config(project=project, runner=runner)
        except compose.DockerUnavailable:
            continue
        port: int | None = None
        logs: dict[str, str] = {}
        for service in sorted(summary.services.values(), key=lambda item: item.name):
            label = label_of(service)
            if label is None:
                continue
            if label[0] == "contract" and port is None:
                port = label[1]
            elif label[0] == "logs":
                logs[service.name] = label[1]
            else:
                say(f"{project.name}: ignored {LABEL} on {service.name}; it is contract:<a loopback port the service "
                    "publishes>, with exec:<its control program> if it has one, or logs:access, logs:json or logs:auth.")
        if port is not None or logs:
            found.append(Labeled(project, summary, port, logs if port is None else {}))
    return found


def internal(record: Attached, location: locate.Location) -> None:
    """The contract's URLs on the project's own network, for an instance in a container (Q2e)."""
    service = location.compose_parts()[1].services.get(record.service or "")
    if service is None:
        return
    record.networks = list(service.networks)

    def inside(url: str) -> str | None:
        port = int(url.rsplit(":", 1)[1])
        target = next((item.target for item in service.ports if item.published == port), None)
        return f"http://{service.name}:{target}" if target else None
    record.agent_read_url = inside(record.read_url)
    record.agent_control_url = inside(record.control_url) if record.control_via == "http" else None


def _system(value: str) -> str:
    systems.folder(value)  # raises with what a name may be
    return value


def _not_elsewhere(system: str, location: locate.Location) -> None:
    record = systems.load(system)
    if record is None:
        return
    here = location.compose_parts()[0].name if location.kind == "compose" else location.url
    there = record.project if record.kind == "compose" else record.read_url
    if here != there:
        raise Stop(f"{system} is already attached, at {there}. Detach it first: bounded-agent detach {system}.")


def _controls(record: Attached, location: locate.Location, asker: Asker, say: Callable[[str], None], *,
              runner=compose.docker_local.run) -> None:
    default_service = record.service
    program = None
    question = ("control_via", f"How does Bounded Response send controls to {record.system}?", CONTROLS)
    if location.kind == "url":
        # FIX-11: found live, a contract URL got HTTP controls with tokens its system never holds (the warehouse's
        # adapter, whose controls go through contract-control). The project publishing the port, if one does, is
        # the place a control program would run, so the person is asked.
        published = locate.publisher(record.read_url, runner)
        if published is None:
            record.control_via = "http"
            return
        location, default_service = published
        say(f"{record.read_url} is published by the Compose project {location.compose_parts()[0].name} (its service "
            f"{default_service}): its controls go over HTTP, with tokens it must hold, or through a program in one of "
            "its services.")
        via = asker.choose(*question, default="http")
    else:
        # EASE-5 (D67): a Compose project's controls go over HTTP unless the service's label names the control
        # program that runs in it, or the answers say otherwise; nobody is asked.
        service = location.compose_parts()[1].services.get(record.service or "")
        label = label_of(service) if service is not None else None
        program = label[2] if label is not None and label[0] == "contract" else None
        via = asker.choose(*question) if asker.has("control_via") else "exec" if program else "http"
        if program and via == "exec":
            say(f"{record.service}'s label says its controls go through its program {program}.")
    record.control_via = via
    if via == "exec":
        if record.mode == "container":
            raise Stop("An instance in a container reaches no Docker: choose controls over HTTP for it.")
        if program and not asker.has("exec_service") and not asker.has("exec_program"):
            record.exec_service, record.exec_program = default_service, program
            return
        if record.kind == "url":
            record.directory = str(location.compose_parts()[0].directory)  # where `docker compose exec` runs (exec_dir)
        services = sorted(location.compose_parts()[1].services)
        record.exec_service = asker.choose("exec_service", "Which service runs the control program?",
                                           [(name, "") for name in services], default=default_service)
        record.exec_program = asker.text("exec_program", "The control program's name", default="contract-control",
                                         check=_program)
        return
    candidates = [record.read_url, *locate.other_ports(location, record.service, record.read_url)]
    record.control_url = candidates[0] if len(candidates) == 1 else asker.choose(
        "control_url", "Where does it serve the contract's controls?",
        [(url, "the read listener too" if url == record.read_url else "") for url in candidates],
        default=record.read_url)


def _program(value: str) -> str:
    if not contract_settings.PROGRAM.fullmatch(value):
        raise ValueError("A program name is lowercase letters, digits, - and _.")
    return value


def identities_step(record: Attached, say: Callable[[str], None]) -> list[list[str]]:
    """The tokens, and the override command; returns the commands that start the project with it."""
    if record.read_identity != "bearer" and record.control_via != "http" and not record.adapter:
        say(f"Bounded Response needs no token for {record.system}: its reads are open on loopback and its controls go "
            "through its own control program.")
        return []
    made = identities.make(record)
    say(f"Made Bounded Response's {' and '.join(made)} for {record.system} (kept in its private folder, never shown)."
        if made else f"Kept Bounded Response's tokens for {record.system}.")
    if record.adapter:
        return []  # the adapter's own override mounts them (Q3)
    if record.kind != "compose" or record.service is None:
        say(f"Give the system the tokens in {identities.secrets_folder(record)} its own way: read.token for reads, "
            "control.token for controls. Until it holds control.token, no control reaches it; if its controls go "
            "through a program in one of its services instead, attach it again with \"control_via\": \"exec\" in "
            "--answers (FIX-11).")
        return []
    path = identities.write_override(record)
    command = identities.up_command(record, path)
    say(f"To mount them into {record.service}, start the project with the override attach wrote:\n"
        f"  {compose.shown(command)}\n"
        f"If the system ships its own identities override instead, point its secrets folder at "
        f"{identities.secrets_folder(record)}.")
    return [command]


def start_project(record: Attached, commands: list[list[str]], asker: Asker, say: Callable[[str], None], *,
                  runner=compose.docker_local.run, visible=compose.run_visible, prober=locate.probe,
                  sleep: Callable[[float], None] = time.sleep) -> bool:
    """Start the project with Bounded Response's override: attach runs the printed command once the person
    says yes (D26, amended by Q7), or the person has run it. False: stop here, and continue later."""
    # A script runs it only when its answers say so; one that answered `started` ran it itself.
    if asker.yes("run_up", f"Run {'it' if len(commands) == 1 else 'them'} now? (it starts {record.project} with "
                           "Bounded Response's override on this computer's Docker)",
                 default=asker.assume_yes or (asker.interactive and not asker.has("started"))):
        for command in commands:
            say(f"Running: {compose.shown(command)}")
            compose.up(command, Path(record.directory or "."), runner=runner, visible=visible,
                       recreate=identities.recreated(record))
        say(f"Waiting for {record.read_url} to answer the agent contract ...")
        if not wait_ready(record.read_url, prober=prober, sleep=sleep):
            raise Stop(f"{record.project} started, but nothing answers the contract at {record.read_url} after "
                       f"{READY_WAIT} seconds. Check `docker compose -p {record.project} ps` and its logs, then: "
                       f"bounded-agent attach {record.system}")
        return True
    if asker.yes("started", "Has the project been started with that command? (attach checks it next)", default=True):
        return True
    say(f"Run it, then: bounded-agent attach {record.system}")
    return False


def wait_ready(url: str, *, prober=locate.probe, sleep: Callable[[float], None] = time.sleep,
               seconds: int = READY_WAIT) -> bool:
    """True once the contract's GET /ready answers at the URL (a read token may still be wanted)."""
    for _ in range(seconds):
        if prober(url) is not None:
            return True
        sleep(1)
    return False


def check_step(record: Attached, say: Callable[[str], None], *, client=None) -> bool:
    """The system against the contract, read-only; False when a check failed."""
    settings = contract_settings_for(record)
    manifest = committed_manifest(record.system) if record.manifest == "committed" else None
    results = verify(settings, client=client, manifest=manifest)
    report(results, say)
    failed = [result for result in results if result.status == "FAIL"]
    if failed and record.read_identity == "bearer" and any("unauthorized" in result.detail for result in failed):
        say("The system refuses Bounded Response's read token: start it with the identities override first.")
    return not failed


def report(results: list[Check], say: Callable[[str], None]) -> None:
    for result in results:
        say(f"[{result.status:^4}] {result.name}: {result.detail}")
        if result.fix and result.status != "OK":
            say(f"       Fix: {result.fix}")


def manifest_step(record: Attached, say: Callable[[str], None], *, client=None, asker: Asker | None = None) -> str:
    """The committed manifest, or a local one: kept when it exists, drafted from the system otherwise.
    Where a targeted action's target comes from, when the system's standard events don't say, is
    asked (answers-file key `target_from.<action>`, Q17b)."""
    if record.manifest == "committed":
        say(f"Using the reviewed manifest this build ships for {record.system}, pinned in manifests/lock.json.")
        return "committed"
    folder = record.folder
    if (folder / "manifest.json").exists():
        say(f"Kept the manifest in {folder} (a draft, or one you reviewed).")
        return "kept"
    from integrations.contract.client import ContractClient
    from integrations.contract.manifest import validate

    def ask_target(item: dict) -> str:
        if asker is None:
            raise draft.NeedsTargetFrom(item["name"], item.get("carried"))
        return asker.text(f"target_from.{item['name']}", draft.question(item), check=draft.answer_check(item))

    seen: dict[str, str] = {}
    comparison: dict[str, Any] = {}
    manifest, reference = draft.draft(client or ContractClient(contract_settings_for(record)), ask_target=ask_target,
                                      seen=seen, comparison=comparison)
    if record.recipes:  # USE-4 (D76): what each recipe adds to the draft, which the review pins or not
        from bounded_agent import recipes
        for line in recipes.draft_parts(manifest, reference, record.recipes):
            say(f"Recipe for {line}")
    validate(manifest)
    if manifest["system"] != record.system:
        raise Stop(f"The system now calls itself {manifest['system']}, not {record.system}.")
    draft.write(folder, manifest, reference, seen, comparison)
    say(f"Drafted the manifest and reference in {folder}: {len(manifest['actions'])} actions, "
        f"{len(manifest['probes'])} probes. It observes only until you review and pin it "
        f"(bounded-agent review {record.system}; TODO.md there lists what to decide).")
    return "drafted"


def consent_step(record: Attached, asker: Asker, say: Callable[[str], None]) -> str:
    """REAL-1a (D78): whether the system's data is synthetic or real, and for a real one its owner's consent, recorded
    before attach starts or changes anything (`bounded-agent consent`, answers-file key `system_data`, or
    `--synthetic`/`--real`). A shipped manifest's system is synthetic unless the person says otherwise, which it
    refuses; any other has no default. A system already recorded isn't asked again."""
    from bounded_agent import consent_command
    return consent_command.ask(record, asker, say, noted=real_said(asker))


def real_said(asker: Asker) -> bool:
    """Whether attach was told the system is real (`--real`, or `system_data` in `--answers`): it then says first that
    real-system support is experimental (FINAL-07, D84)."""
    return str(asker.answers.get("system_data", "")).strip().lower() == "real"


def setup_step(asker: Asker, say: Callable[[str], None]) -> None:
    """`bounded-agent setup`, once per computer, when attach finds it hasn't run (Q7)."""
    from integrations.contract import local_lock

    if (paths.config_dir() / local_lock.KEY).is_file():
        return
    from bounded_agent import firstrun

    say("This computer isn't set up for Bounded Response yet: setting it up first (bounded-agent setup).")
    if firstrun.setup(asker, say=say):
        raise Stop("Setup couldn't finish: fix what it says, then run bounded-agent attach again.")


def run_step(record: Attached, say: Callable[[str], None], *, port: int | None = None,
             start: Callable[..., agents.Status] = agents.start) -> agents.Status | None:
    if systems.write_settings(record):
        say(f"Wrote {record.folder / 'integrations.toml'}.")
    else:
        stale = systems.stale_settings(record)
        if stale:
            raise Stop(f"Kept your {record.folder / 'integrations.toml'}, but {stale}. Fix it, or remove the file and "
                       f"run bounded-agent attach {record.system} again to write it for this instance.")
    if record.mode == "container":
        from bounded_agent import container
        command = container.prepare(record, port=port)
        say(f"The instance runs on {record.project}'s network. Start it with:\n  {command}\n"
            f"Then its dashboard is http://127.0.0.1:{record.port}.")
        return None
    state = start(record, port=port)
    say(f"The instance for {record.system} runs: {state.url}" if state.running else
        f"The instance for {record.system} didn't start: {state.detail}")
    return state


def has_map(record: Attached) -> bool:
    """A map beside the system's manifest (pinned or not yet), or the Mapper agent's draft for it."""
    from integrations.contract.manifest import MANIFESTS

    folder = record.folder if record.manifest == "local" else MANIFESTS / record.system
    return (folder / "map.json").is_file() or (paths.config_dir() / "drafts" / record.system / "map.json").is_file()


def map_step(record: Attached, say: Callable[[str], None], *, connect=None, model=None) -> str:
    """Q24a (D41): attaching asks the Mapper agent for the system's map, once, when it has none. With a model
    set up, the running instance is asked now; without one, its store remembers, and Bounded Response maps the
    system at its first start with a model. Returns what happened."""
    from bounded_agent import pausing, terminal
    from product import investigation

    if has_map(record):
        return "has_map"
    if not (model or investigation.model_configured)():
        pausing.store_setting(record, "map_at_attach", "wanted")
        say(f"No model is set up yet: the Mapper agent maps {record.system} the first time its instance starts with one "
            "(bounded-agent setup adds one).")
        return "wanted"
    agent = (connect or terminal.connect)(record)
    status, reply = agent.call("POST", "/api/map/start", {"map": True}) if agent is not None else (0, None)
    if status != 202:
        say(f"The Mapper agent couldn't start for {record.system} now"
            + (f": {reply.get('error')}" if type(reply) is dict and reply.get("error") else "")
            + ". Ask for it from its dashboard's System tab.")
        return "not_started"
    say(f"The Mapper agent maps {record.system} now, from what it already holds (up to 4 model calls); "
        f"bounded-agent review {record.system} shows its draft.")
    return "started"


# ----- the guided command -----

class NoContract(Stop):
    def __init__(self, location: locate.Location) -> None:
        super().__init__(f"No service of {location.compose_parts()[0].name} answers the agent contract.")
        self.location = location


def no_contract(missing: NoContract, asker: Asker, say: Callable[[str], None], *, name: str | None,
                container: bool, label: Labeled | None = None, runner=None) -> Attached | None:
    """A project that serves no agent contract: Q3's adapter, if the person wants one (or its
    services' labels name their log formats, Q18d)."""
    from bounded_agent import adapter
    return adapter.offer(missing.location, asker, say, name=name, container=container,
                         labeled=label.logs if label is not None and label.logs else None, runner=runner)


def attach(text: str | None, asker: Asker, *, name: str | None = None, port: int | None = None,
           container: bool = False, say: Callable[[str], None] = print, runner=compose.docker_local.run,
           prober=locate.probe, start: Callable[..., agents.Status] = agents.start, client=None,
           visible=compose.run_visible, sleep: Callable[[float], None] = time.sleep,
           open_page: Callable[[str], object] = webbrowser.open, reads: Callable[[str], bool] = reads_open) -> int:
    options = dict(name=name, port=port, container=container, say=say, runner=runner, prober=prober, start=start,
                   client=client, visible=visible, sleep=sleep, open_page=open_page, reads=reads)
    if real_said(asker):  # FINAL-07 (D84): attach --real says first that real-system support is experimental
        from product import consent
        say(consent.EXPERIMENTAL)
    if text is None:
        try:
            setup_step(asker, say)
            labeled = labeled_projects(say, runner=runner)
        except (Stop, ValueError, compose.DockerUnavailable) as problem:
            say(str(problem))
            return 1
        if labeled:
            say(f"{len(labeled)} Compose project(s) say how they attach ({LABEL}):")
            for item in labeled:
                how = (f"contract on 127.0.0.1:{item.contract_port}" if item.contract_port is not None else
                       "output read as " + ", ".join(f"{service} {form}" for service, form in sorted(item.logs.items())))
                say(f"  {item.project.name}: {how}")
            # EASE-3: Enter takes yes at a terminal too, as attach's other questions do.
            if asker.yes("attach_labeled", f"Attach these {len(labeled)} projects, watching only?",
                         default=asker.assume_yes or asker.interactive):
                # EASE-3 (D67): every project attached first, then each reviewed in turn, then the dashboards.
                attached = [_attach_one(item.project.name, asker, label=item, **options) for item in labeled]
                return max([_finish(item, asker, say, open_page, runner=runner, visible=visible)
                            if isinstance(item, Attaching) else item for item in attached])
            if asker.assume_yes:
                return 1
        elif asker.assume_yes:
            say(f"No Compose project on this computer has a {LABEL} label: name the project to attach, "
                "such as bounded-agent attach <project> --yes --synthetic.")
            return 1
    done = _attach_one(text, asker, **options)
    return _finish(done, asker, say, open_page, runner=runner, visible=visible) if isinstance(done, Attaching) else done


@dataclass(frozen=True)
class Attaching:
    """A system attach has attached, watched and asked the Mapper agent to map, before its review."""
    record: Attached
    state: agents.Status | None
    watching: bool


def _finish(done: Attaching, asker: Asker, say: Callable[[str], None], open_page: Callable[[str], object], *,
            runner=None, visible=None) -> int:
    """EASE-3 (D67): attach goes on into the review of a draft it attached, at a terminal: `--yes` and a
    script stop before it, as before. Then the dashboard opens, and one line says where the system stands."""
    from bounded_agent.detach import pin_state

    record, state = done.record, done.state
    pinned, reviewed = pin_state(record), False
    if record.manifest == "local" and asker.interactive and not pinned.startswith("pinned"):
        from bounded_agent import review
        say(f"\nReview {record.system}'s draft: until you say yes, Bounded Response only watches it.")
        reviewed = review.review(record.system, asker, say, runner=runner, visible=visible) == 0
        pinned = pin_state(record)
    if state is not None and state.running:
        say(f"Dashboard: {state.url}")
        if asker.interactive and state.url:
            open_page(state.url)  # the dashboard, on loopback; its page carries no secret
    from bounded_agent import consent_command
    from product import consent

    standing = consent_command.standing_of(record)
    if not standing.synthetic:  # REAL-1b (D78): what its standing allows comes first
        say(f"{record.system}: {consent.line(standing)}. " + (standing.reason or "") + ".")
    elif pinned.startswith("pinned") and (reviewed or not done.watching):
        say(f"{record.system}: manifest {pinned}; its controls run only after your approval, or automatically "
            "where its pinned policy allows it.")
    else:
        say(f"{record.system}: watching; not yet allowed to act. Let it act: bounded-agent review {record.system}")
    return 0


def _attach_one(text: str | None, asker: Asker, *, name: str | None, port: int | None, container: bool,
                say: Callable[[str], None], runner, prober, start: Callable[..., agents.Status], client, visible,
                sleep: Callable[[float], None], open_page: Callable[[str], object], reads: Callable[[str], bool],
                label: Labeled | None = None) -> "int | Attaching":
    try:
        record = systems.load(text) if text and paths.SYSTEM_NAME.fullmatch(text) else None
    except ValueError as error:
        say(str(error))
        return 1
    try:
        setup_step(asker, say)
        if record is None:
            location = label.location if label is not None else locate_step(text, asker, say, runner=runner)
            try:
                record = contract_step(location, asker, say, name=name, container=container, prober=prober,
                                       label=label, runner=runner)
            except NoContract as missing:
                record = no_contract(missing, asker, say, name=name, container=container, label=label, runner=runner)
                if record is None:
                    return 1
            consent_step(record, asker, say)  # REAL-1a: before attach starts or changes anything
            systems.save(record)
            say(f"Attached {record.system}'s folder: {record.folder}.")
        else:
            say(f"Continuing with {record.system}, attached at {record.project or record.read_url}.")
            consent_step(record, asker, say)
        watching = watches_first(record, reads)
        if watching:
            say(f"{record.system}'s reads answer with no token: Bounded Response watches it now, with no token, no override "
                "and no restart. Its tokens, and one restart, come when you let it act.")
            commands = []
        else:
            commands = identities_step(record, say)
        if record.adapter:
            from bounded_agent import adapter
            commands = adapter.commands(record, say)
        if commands and not start_project(record, commands, asker, say, runner=runner, visible=visible,
                                          prober=prober, sleep=sleep):
            return 0
        if not check_step(record, say, client=client):
            raise Stop(f"Fix what the check reports, then: bounded-agent attach {record.system}")
        if record.adapter:
            from bounded_agent import adapter
            if adapter.built(record) is None:  # EASE-7: the adapter.json the running adapter was built from
                adapter.mark_built(record)
        manifest_step(record, say, client=client, asker=asker)
        state = run_step(record, say, port=port, start=start)
        if record.mode != "container":
            from bounded_agent import autostart
            record.autostart = asker.yes("autostart", "Start this instance when you log in?", default=True)
            systems.save(record)
            autostart.sync(say)
            if state is not None and state.running:
                map_step(record, say)
    except (Stop, ValueError, compose.DockerUnavailable) as problem:
        say(str(problem))
        return 1
    return Attaching(record, state, watching)
