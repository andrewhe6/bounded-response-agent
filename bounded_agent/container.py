"""An attached system's instance as a container on the system's own network (Q2e, O13d, decision D22).

`prepare` writes, and never runs:

- the image's build context in the system's runtime folder: Bounded Response's own files, copied from this
  install (a clone's or a wheel's), its pinned requirements and `deploy/Dockerfile`;
- `compose.agent.yaml` in the system's private folder: one service, `bounded-agent-<system>`, on
  the networks of the service that serves the contract, its dashboard published on loopback only,
  read-only, non-root, with every capability dropped and no Docker socket. It mounts only what this
  one instance needs, read-only: the model settings and key, the system's own folder and the local lock.

The person runs the `docker compose ... up -d --build` command it returns (decision D26).
"""

from __future__ import annotations

import shutil
from pathlib import Path

from bounded_agent import agents, systems
from bounded_agent.identities import yaml_path
from bounded_agent.systems import Attached
from product import __version__, paths

OVERRIDE = "compose.agent.yaml"
COPIED = ["server.py", "product", "integrations", "webapp", "contract_kit", "manifests", "reference", "skills"]
# The local lock, the consent record (REAL-1a, D78) and the key that checks both (D27), read-only: the instance never
# writes them.
LOCK_FILES = ["lock.json", "consent.json", "lock.key"]


def service_name(record: Attached) -> str:
    return f"bounded-agent-{record.system.replace('_', '-')}"


def build_context(record: Attached) -> Path:
    """Bounded Response's files, fresh, in the system's runtime folder (no secret is ever copied there)."""
    from bounded_agent.check_setup import pinned_requirements

    context = agents.runtime(record.system) / "image"
    if context.exists():
        shutil.rmtree(context)
    context.mkdir(parents=True)
    skip = shutil.ignore_patterns("__pycache__", "*.pyc")
    for name in COPIED:
        source = paths.ROOT / name
        if source.is_dir():
            shutil.copytree(source, context / name, ignore=skip)
        else:
            shutil.copy2(source, context / name)
    shutil.copy2(paths.shipped("deploy/Dockerfile"), context / "Dockerfile")
    # H3a: the image installs the release's lock, every runtime dependency with its hashes; without one (an
    # old install), the four runtime pins.
    from bounded_agent import lockfile
    if lockfile.path().is_file():
        shutil.copy2(lockfile.path(), context / "requirements.txt")
    else:
        pins = pinned_requirements()
        (context / "requirements.txt").write_text(
            "".join(f"{name}=={version}\n" for name, version in sorted(pins.items())
                    if name in {"mcp", "openai", "starlette", "uvicorn"}), encoding="utf-8")
    return context


def key_mount(config: Path) -> str | None:
    """The model key file's mount: beside overrides.toml in the container, as the settings name it."""
    from bounded_agent.firstrun import key_path

    try:
        key = key_path(config / "overrides.toml")
    except ValueError:
        return None
    if key.parent.resolve() != config.resolve() or not key.is_file():
        return None  # a key elsewhere isn't mounted: name it beside overrides.toml for a container
    return f"      - \"{key.resolve().as_posix()}:/config/{key.name}:ro\""


def override_text(record: Attached, context: Path) -> str:
    config = paths.config_dir()
    mounts = []
    if (config / "overrides.toml").is_file():  # a missing file would be mounted as a new folder
        mounts.append(f"      - \"{(config / 'overrides.toml').resolve().as_posix()}:/config/overrides.toml:ro\"")
    key = key_mount(config)
    if key:
        mounts.append(key)
    mounts.append(f"      - \"{record.folder.resolve().as_posix()}:/config/systems/{record.system}:ro\"")
    for name in LOCK_FILES:
        if (config / name).is_file():  # a missing file would be mounted as a new folder
            mounts.append(f"      - \"{(config / name).resolve().as_posix()}:/config/{name}:ro\"")
    volume = f"{service_name(record)}-runtime"
    networks = record.networks or ["default"]
    lines = [
        f"# Written by bounded-agent attach (Q2e): the instance for {record.system}, on {record.project}'s own network.",
        f"#   docker compose {' '.join(record.compose_args())} -f {OVERRIDE} up -d --build {service_name(record)}",
        "# Built locally from Bounded Response's files and never pushed. No Docker socket, no host network, no",
        "# capability: Bounded Response reaches the system only over the contract's HTTP. Its dashboard is on 127.0.0.1.",
        "services:",
        f"  {service_name(record)}:",
        "    build:",
        f"      context: {yaml_path(context)}",
        "      dockerfile: Dockerfile",
        f"    image: bounded-response-agent:{__version__}",
        "    read_only: true",
        '    user: "10002"',
        "    cap_drop: [ALL]",
        '    security_opt: ["no-new-privileges:true"]',
        "    tmpfs: [/tmp]",
        "    environment:",
        f"      BRA_SYSTEM: {record.system}",
        "    # The same port inside and out: the dashboard answers only the Host it listens on.",
        f"    command: [\"python\", \"server.py\", \"--port\", \"{record.port}\", \"--listen-all\"]",
        "    ports:",
        f"      - \"127.0.0.1:{record.port}:{record.port}\"",
        "    volumes:",
        *mounts,
        f"      - {volume}:/runtime",
        f"    networks: [{', '.join(networks)}]",
        "volumes:",
        f"  {volume}: {{}}",
        ""]
    return "\n".join(lines)


def prepare(record: Attached, *, port: int | None = None) -> str:
    """Write the build context and the override; return the command the person runs."""
    if not record.agent_read_url:
        raise ValueError("Bounded Response's container reaches the contract only on the project's network, and attach "
                         "found no published port of the contract's service to map: attach on the host instead.")
    record.port = agents.free_port(record.system, port or record.port)
    systems.save(record)
    context = build_context(record)
    path = record.folder / OVERRIDE
    path.write_text(override_text(record, context), encoding="utf-8")
    parts = ["docker", "compose", *record.compose_args(), "-f", str(path), "up", "-d", "--build",
             service_name(record)]
    return " ".join(f'"{part}"' if " " in part else part for part in parts)
