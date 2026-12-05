"""An attached system's folder in the private folder, and what attach recorded there (Q2).

    <private folder>/systems/<system>/
        attach.json               where the system is and how Bounded Response reaches it (no secret)
        integrations.toml         Bounded Response's [contract] table for it
        secrets/read.token, control.token (and app-admin.token for an adapter): never printed
        compose.identities.yaml   the override that mounts the tokens into the system (Q2b)
        adapter/, compose.adapter.yaml   the generated adapter and its override (Q3)
        manifest.json, reference.json, TODO.md   the draft, until a person reviews and pins it (Q4)

The record holds where the system is (a Compose project, or a contract URL), the service that
serves the contract, the URLs, the control transport, which manifest describes it, and the port
and mode its instance runs with. Standard library only.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any

from bounded_agent import private
from product import paths

RECORD = "attach.json"
VERSION = 1


@dataclass
class Attached:
    system: str
    kind: str                       # "compose" (a local Compose project) or "url" (a contract URL alone)
    read_url: str
    control_url: str
    project: str | None = None
    directory: str | None = None
    files: list[str] = field(default_factory=list)
    service: str | None = None      # the service that serves the contract (the adapter, for one)
    read_identity: str = "none"     # what /ready said: "bearer" or "none"
    control_via: str = "http"       # or "exec": the system's own control program, in `exec_service`
    exec_service: str | None = None
    exec_program: str | None = None
    adapter: bool = False           # Q3 generated an adapter for it
    manifest: str = "local"         # "committed" (this build's reviewed manifests/) or "local"
    docker_project: str | None = None  # D21's opt-in container counters, when the project opted in
    mode: str = "host"              # where its instance runs: "host" or "container"
    port: int | None = None
    # How an instance on the project's own network reaches the contract (Q2e's container mode).
    agent_read_url: str | None = None
    agent_control_url: str | None = None
    networks: list[str] = field(default_factory=list)
    # Q3: the adapter's loopback ports on this computer (read, control, gelf) and the services whose
    # output it reads.
    adapter_ports: dict[str, int] = field(default_factory=dict)
    log_services: list[str] = field(default_factory=list)
    autostart: bool = False         # Q21c: its instance starts when the person logs in
    overridden: bool = False        # FIX-8: its project ran with an override attach wrote, when it was attached
    recipes: dict[str, str] = field(default_factory=dict)  # USE-4 (D76): each service a reviewed recipe reads

    @property
    def folder(self) -> Path:
        return folder(self.system)

    def compose_args(self) -> list[str]:
        """`-p <project> -f <file> ...` for the commands attach prints."""
        args = ["-p", self.project] if self.project else []
        for name in self.files:
            args += ["-f", name]
        return args


def folder(system: str) -> Path:
    if not paths.SYSTEM_NAME.fullmatch(system or ""):
        raise ValueError("A system is named by a short lowercase name (letters, digits, _).")
    return paths.systems_dir() / system


def load(system: str) -> Attached | None:
    """The system's record, or None when it isn't attached."""
    path = folder(system) / RECORD
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        raise ValueError(f"{path} can't be read; detach the system and attach it again.") from None
    known = {item.name for item in fields(Attached)}
    if type(data) is not dict or data.get("attach_version") != VERSION:
        raise ValueError(f"{path} is from another version of Bounded Response; detach and attach again.")
    return Attached(**{key: value for key, value in data.items() if key in known})


def save(record: Attached) -> Path:
    path = record.folder / RECORD
    text = json.dumps({"attach_version": VERSION, **asdict(record)}, indent=2) + "\n"
    private.write(path, text, replace=True)
    return path


def attached() -> list[Attached]:
    """Every attached system, by name."""
    found = []
    try:
        names = sorted(child.name for child in paths.systems_dir().iterdir() if child.is_dir())
    except OSError:
        return []
    for name in names:
        try:
            record = load(name)
        except ValueError:
            continue
        if record is not None:
            found.append(record)
    return found


def toml_string(value: str) -> str:
    return json.dumps(value)  # a TOML basic string is a JSON string for these values


def agent_url(record: Attached, which: str) -> str:
    """The URL the system's instance uses: on the project's network in a container, else on loopback."""
    if record.mode == "container":
        url = record.agent_read_url if which == "read" else record.agent_control_url
        if url:
            return url
    return record.read_url if which == "read" else record.control_url


def uses_read_token(record: Attached) -> bool:
    """Whether Bounded Response sends its read token: when the system asks for one, and whenever attach made
    one, since the override that mounts it may make the system ask (found live, Q16: the sign-in app
    opens its reads only until its tokens are made). A read token sent to open reads is
    accepted."""
    return record.read_identity == "bearer" or (record.folder / "secrets" / "read.token").is_file()


def settings_text(record: Attached) -> str:
    """The `[contract]` table for the system's instance (integrations/contract/settings.py), and its
    `[watch]` table: an attached system's instance analyzes with no dashboard open (Q18e, D39). A system
    watched before its tokens exist (Q18a) names no token file yet; the review adds them (Q19c)."""
    lines = [f"# Written by bounded-agent attach for {record.system}; `bounded-agent check {record.system}` checks it.",
             "# Edit it freely: attach never overwrites it. Token files resolve beside this file.",
             "[contract]",
             f"system = {toml_string(record.system)}",
             f"read_url = {toml_string(agent_url(record, 'read'))}"]
    if uses_read_token(record):
        lines.append('read_token_file = "secrets/read.token"')
    lines.append(f"manifest = {toml_string(record.manifest)}")
    if record.control_via == "exec":
        lines += ['control_via = "exec"', f"exec_dir = {toml_string(record.directory or '')}",
                  f"exec_service = {toml_string(record.exec_service or '')}",
                  f"exec_program = {toml_string(record.exec_program or '')}"]
    else:
        lines.append(f"control_url = {toml_string(agent_url(record, 'control'))}")
        if (record.folder / "secrets" / "control.token").is_file():
            lines.append('control_token_file = "secrets/control.token"')
    if record.docker_project and record.mode != "container":  # an instance in a container reaches no Docker
        lines.append(f"docker_project = {toml_string(record.docker_project)}")
    lines += ["", "# Analyses run with no dashboard open; automatic actions stay within the pinned policy's",
              "# limits, and every other control waits for you (decision D39).", "[watch]",
              "analyze_headless = true"]
    return "\n".join(lines) + "\n"


def write_settings(record: Attached) -> bool:
    """The system's integrations.toml, when it has none yet (a person's edits are kept)."""
    return private.write(record.folder / "integrations.toml", settings_text(record))


def add_token_files(record: Attached) -> bool:
    """Q19c: name the tokens the review made in the system's integrations.toml, after its URL lines,
    keeping the rest of the file as the person left it. False when there was nothing to add."""
    path = record.folder / "integrations.toml"
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except OSError:
        return False
    wanted = [line for line, name in (('read_token_file = "secrets/read.token"', "read.token"),
                                      ('control_token_file = "secrets/control.token"', "control.token"))
              if (record.folder / "secrets" / name).is_file()
              and not any(item.split("=", 1)[0].strip() == line.split(" =", 1)[0] for item in lines)]
    if not wanted:
        return False
    keys = [item.split("=", 1)[0].strip() for item in lines]
    after = max((index for index, key in enumerate(keys) if key in {"read_url", "control_url"}), default=None)
    if after is None:
        return False
    lines[after + 1:after + 1] = wanted
    private.write(path, "\n".join(lines) + "\n", replace=True)
    return True


def stale_settings(record: Attached) -> str | None:
    """Why the kept integrations.toml doesn't fit this instance (its mode or URLs changed), or None."""
    import tomllib

    try:
        table = tomllib.loads((record.folder / "integrations.toml").read_text(encoding="utf-8-sig")).get("contract")
    except (OSError, UnicodeError, tomllib.TOMLDecodeError):
        return "it can't be read"
    if type(table) is not dict:
        return "it has no [contract] table"
    if table.get("read_url") != agent_url(record, "read"):
        return f"it names read_url {table.get('read_url')}, while this instance reaches the system at {agent_url(record, 'read')}"
    if record.mode == "container" and table.get("control_via") == "exec":
        return "it sends controls through docker compose exec, which an instance in a container can't"
    return None


def describe(record: Attached) -> dict[str, Any]:
    return {"system": record.system, "kind": record.kind, "project": record.project, "read_url": record.read_url,
            "manifest": record.manifest, "mode": record.mode, "port": record.port}
