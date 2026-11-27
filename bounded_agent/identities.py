"""One attached system's tokens (Q2b): a read token and a control token.

Both are random, made once in the system's folder (`secrets/`), and
never printed, logged or returned. The override written beside them mounts them into the service
that serves the contract as the Compose secrets `agent_read_token` and `agent_control_token` (the
contract kit's and the adapter template's names). Attach prints the command that starts the project
with that override, and runs it only if the person says yes (decision D26, amended by Q7).
"""

from __future__ import annotations

from pathlib import Path

from bounded_agent import private
from bounded_agent.systems import Attached

TOKENS = ("read.token", "control.token")
OVERRIDE = "compose.identities.yaml"


def secrets_folder(record: Attached) -> Path:
    return record.folder / "secrets"


def make(record: Attached) -> list[str]:
    """Make the tokens that don't exist yet; return the names of those made now."""
    made = []
    for name in TOKENS:
        # Readable by the container user its Compose secret mounts it for; the folder stays 0700.
        if private.write(secrets_folder(record) / name, private.token() + "\n", mode=0o644):
            made.append(name)
    return made


def yaml_path(path: Path) -> str:
    """A host path as Compose reads it, quoted."""
    return '"' + path.resolve().as_posix().replace('"', '') + '"'


def override_text(record: Attached) -> str:
    folder = secrets_folder(record)
    return "\n".join([
        f"# Written by bounded-agent attach (Q2b): the tokens for {record.system}, mounted into",
        f"# {record.service} as Compose secrets. Attach starts the project with it once you say yes, or run:",
        f"#   docker compose {' '.join(record.compose_args())} -f {OVERRIDE} up -d",
        "# The tokens stay in the private folder; never copy them into a repository.",
        "services:",
        f"  {record.service}:",
        "    secrets: [agent_read_token, agent_control_token]",
        "secrets:",
        "  agent_read_token:",
        f"    file: {yaml_path(folder / 'read.token')}",
        "  agent_control_token:",
        f"    file: {yaml_path(folder / 'control.token')}",
        ""])


def write_override(record: Attached) -> Path:
    path = record.folder / OVERRIDE
    private.write(path, override_text(record), replace=True)
    return path


def recreated(record: Attached) -> tuple[str, ...]:
    """D63 (FIX-8): the service recreated with the override, when the project already ran with one attach wrote:
    Compose keeps the old tokens mounted otherwise, and the system refuses the new ones."""
    return (record.service,) if record.overridden and record.service else ()


def up_command(record: Attached, *overrides: Path, build: bool = False) -> list[str]:
    """The command that starts the project with Bounded Response's override(s), as an argument list."""
    from bounded_agent import compose

    return compose.up_command(record.project or "", list(record.files), list(overrides), build=build,
                              recreate=recreated(record))
