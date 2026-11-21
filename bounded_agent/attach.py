"""`bounded-agent attach`: one guided command from a location to a running agent (Q2, decision D26).

    bounded-agent attach [LOCATION] [--name SYSTEM] [--port N] [--container] [--answers FILE]

LOCATION is a Compose project's name, a folder holding its Compose files, or an agent-contract read
URL on loopback; with none, attach lists this computer's Compose projects and asks. On a computer
`bounded-agent setup` hasn't prepared yet, attach runs it first (Q7). Then, each step also a
command of its own that can be run again alone (`bounded-agent <step> <system>`):

1. **Locate** (Q2a): the project's services and loopback ports (`docker compose ls`/`config`).
2. **Contract**: which port answers the agent contract's `GET /ready`; none, and attach offers an
   adapter (Q3).
3. **Identities** (Q2b, `bounded-agent identities`): the read and control tokens, and the override
   that mounts them. Attach prints the `docker compose ... up -d` command that starts the project
   with it and, if the person says yes, runs exactly that command (D26, amended by Q7), then waits
   for the contract to answer.
4. **Check** (Q2c, `bounded-agent verify-system`): the system against the contract, read-only.
5. **Manifest** (Q2d, `bounded-agent draft`, then Q4's `bounded-agent review`): the reviewed manifest
   this build ships for the system, or a local draft that observes only until a person reviews it
   part by part and pins it in the local lock (D27); attach offers that review at once.
6. **Run** (Q2e, `bounded-agent start`): the settings, a free loopback port, one agent in the
   background, and the dashboard, opened in the browser when someone is at the terminal.

Until the manifest is pinned, attach and the agent send the system nothing but reads. Attach runs no
Docker command but the two fixed reads and the confirmed `up` (compose.py), and never prints a token.
"""

from __future__ import annotations

import time
import webbrowser
from pathlib import Path
from typing import Callable

from bounded_agent import agents, compose, draft, identities, locate, systems
from bounded_agent.ask import Asker
from bounded_agent.systems import Attached
from integrations.contract import settings as contract_settings
from integrations.contract.conformance import verify
from integrations.contract.manifest import load
from product import paths
from product.integration import Check

OPT_IN = ("bounded-response.agent", "read")  # D21's label: the agent may read this service's runtime
CONTROLS = [("http", "over HTTP, with the agent's control token (the contract's way)"),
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
        say(f"Found the Compose project {location.project.name} ({location.project.status}): "
            f"{len(location.summary.services)} services, in {location.project.directory}.")
    else:
        say(f"Looking for the agent contract at {location.url}.")
    return location


def contract_step(location: locate.Location, asker: Asker, say: Callable[[str], None], *,
                  name: str | None, container: bool, prober=locate.probe) -> Attached:
    """The record of a system that serves the contract (Q3 handles one that doesn't)."""
    found = locate.find_contract(location, prober=prober)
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
        default = name or locate.system_name(location.project.name if location.project else "system")
        system = asker.text("system", "The system wants a read token before it says its name. Its short name",
                            default=default, check=_system)
        say(f"{chosen.url} serves the agent contract and wants the agent's read token first.")
    _not_elsewhere(system, location)
    record = Attached(system=system, kind=location.kind, read_url=chosen.url, control_url=chosen.url,
                      service=chosen.service, read_identity=(chosen.ready or {}).get("read_identity", "bearer"),
                      mode="container" if container else "host")
    if location.kind == "compose":
        record.project = location.project.name
        record.directory = str(location.project.directory)
        record.files = [str(path) for path in location.project.files]
        if any(service.labels.get(OPT_IN[0]) == OPT_IN[1] for service in location.summary.services.values()):
            record.docker_project = location.project.name
            say(f"The project opted in to read-only container counters ({OPT_IN[0]}={OPT_IN[1]}): the agent reads them.")
    _controls(record, location, asker, say)
    if location.kind == "compose":
        internal(record, location)
    record.manifest = "committed" if committed_manifest(system) and asker.yes(
        "committed_manifest", f"This build ships a reviewed, pinned manifest for {system}. Use it?", default=True
    ) else "local"
    return record


def internal(record: Attached, location: locate.Location) -> None:
    """The contract's URLs on the project's own network, for an agent in a container (Q2e)."""
    service = location.summary.services.get(record.service or "")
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
    here = location.project.name if location.kind == "compose" else location.url
    there = record.project if record.kind == "compose" else record.read_url
    if here != there:
        raise Stop(f"{system} is already attached, at {there}. Detach it first: bounded-agent detach {system}.")


def _controls(record: Attached, location: locate.Location, asker: Asker, say: Callable[[str], None]) -> None:
    via = asker.choose("control_via", f"How does the agent send controls to {record.system}?", CONTROLS,
                       default="http") if location.kind == "compose" else "http"
    record.control_via = via
    if via == "exec":
        if record.mode == "container":
            raise Stop("An agent in a container reaches no Docker: choose controls over HTTP for it.")
        services = sorted(location.summary.services)
        record.exec_service = asker.choose("exec_service", "Which service runs the control program?",
                                           [(name, "") for name in services], default=record.service)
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
        say(f"The agent needs no token for {record.system}: its reads are open on loopback and its controls go "
            "through its own control program.")
        return []
    made = identities.make(record)
    say(f"Made the agent's {' and '.join(made)} for {record.system} (kept in its private folder, never shown)."
        if made else f"Kept the agent's tokens for {record.system}.")
    if record.adapter:
        return []  # the adapter's own override mounts them (Q3)
    if record.kind != "compose" or record.service is None:
        say(f"Give the system the tokens in {identities.secrets_folder(record)} its own way: read.token for reads, "
            "control.token for controls.")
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
    """Start the project with the agent's override: attach runs the printed command once the person
    says yes (D26, amended by Q7), or the person has run it. False: stop here, and continue later."""
    # A script runs it only when its answers say so; one that answered `started` ran it itself.
    if asker.yes("run_up", f"Run {'it' if len(commands) == 1 else 'them'} now? (it starts {record.project} with "
                           "the agent's override on this computer's Docker)",
                 default=asker.interactive and not asker.has("started")):
        for command in commands:
            say(f"Running: {compose.shown(command)}")
            compose.up(command, Path(record.directory or "."), runner=runner, visible=visible)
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
        say("The system refuses the agent's read token: start it with the identities override first.")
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
            raise draft.NeedsTargetFrom(item["name"])
        return asker.text(f"target_from.{item['name']}",
                          f"{item['name']} acts on one {item['target_type']}. Which event field names it "
                          "(such as detail.address)", check=draft.target_path)

    manifest, reference = draft.draft(client or ContractClient(contract_settings_for(record)), ask_target=ask_target)
    validate(manifest)
    if manifest["system"] != record.system:
        raise Stop(f"The system now calls itself {manifest['system']}, not {record.system}.")
    draft.write(folder, manifest, reference)
    say(f"Drafted the manifest and reference in {folder}: {len(manifest['actions'])} actions, "
        f"{len(manifest['probes'])} probes. It observes only until a person reviews and pins it "
        f"(bounded-agent review {record.system}; TODO.md there lists what to decide).")
    return "drafted"


def setup_step(asker: Asker, say: Callable[[str], None]) -> None:
    """`bounded-agent setup`, once per computer, when attach finds it hasn't run (Q7)."""
    from integrations.contract import local_lock

    if (paths.config_dir() / local_lock.KEY).is_file():
        return
    from bounded_agent import firstrun

    say("This computer isn't set up for the agent yet: setting it up first (bounded-agent setup).")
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
                       f"run bounded-agent attach {record.system} again to write it for this agent.")
    if record.mode == "container":
        from bounded_agent import container
        command = container.prepare(record, port=port)
        say(f"The agent runs on {record.project}'s network. Start it with:\n  {command}\n"
            f"Then its dashboard is http://127.0.0.1:{record.port}.")
        return None
    state = start(record, port=port)
    say(f"The agent for {record.system} runs: {state.url}" if state.running else
        f"The agent for {record.system} didn't start: {state.detail}")
    return state


# ----- the guided command -----

class NoContract(Stop):
    def __init__(self, location: locate.Location) -> None:
        super().__init__(f"No service of {location.project.name} answers the agent contract.")
        self.location = location


def no_contract(missing: NoContract, asker: Asker, say: Callable[[str], None], *, name: str | None,
                container: bool) -> Attached | None:
    """A project that serves no agent contract: Q3's adapter, if the person wants one."""
    from bounded_agent import adapter
    return adapter.offer(missing.location, asker, say, name=name, container=container)


def attach(text: str | None, asker: Asker, *, name: str | None = None, port: int | None = None,
           container: bool = False, say: Callable[[str], None] = print, runner=compose.docker_local.run,
           prober=locate.probe, start: Callable[..., agents.Status] = agents.start, client=None,
           visible=compose.run_visible, sleep: Callable[[float], None] = time.sleep,
           open_page: Callable[[str], object] = webbrowser.open) -> int:
    try:
        record = systems.load(text) if text and paths.SYSTEM_NAME.fullmatch(text) else None
    except ValueError as error:
        say(str(error))
        return 1
    try:
        setup_step(asker, say)
        if record is None:
            location = locate_step(text, asker, say, runner=runner)
            try:
                record = contract_step(location, asker, say, name=name, container=container, prober=prober)
            except NoContract as missing:
                record = no_contract(missing, asker, say, name=name, container=container)
                if record is None:
                    return 1
            systems.save(record)
            say(f"Attached {record.system}'s folder: {record.folder}.")
        else:
            say(f"Continuing with {record.system}, attached at {record.project or record.read_url}.")
        commands = identities_step(record, say)
        if record.adapter:
            from bounded_agent import adapter
            commands = adapter.commands(record, say)
        if commands and not start_project(record, commands, asker, say, runner=runner, visible=visible,
                                          prober=prober, sleep=sleep):
            return 0
        if not check_step(record, say, client=client):
            raise Stop(f"Fix what the check reports, then: bounded-agent attach {record.system}")
        manifest_step(record, say, client=client, asker=asker)
        if record.manifest == "local":
            from bounded_agent import review
            review.offer(record, asker, say)
        state = run_step(record, say, port=port, start=start)
    except (Stop, ValueError, compose.DockerUnavailable) as problem:
        say(str(problem))
        return 1
    if state is not None and state.running and asker.interactive:
        open_page(state.url)  # the dashboard, on loopback; its page carries no secret
    from bounded_agent.detach import pin_state
    state = pin_state(record)
    say(f"{record.system}: manifest {state}; its controls run only after your approval, or under bounded autonomy "
        "where its pinned policy allows it." if state.startswith("pinned") else
        f"{record.system}: manifest {state}. Every control and grant is refused until a person pins it.")
    return 0
