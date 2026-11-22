"""The one Docker Bounded Response may use: this computer's, from the host (decisions D19, D21; O9, O10).

The instance runs `docker` only as fixed argument lists, never through a shell, and only when the
engine is local: no `DOCKER_HOST`, a current context whose endpoint is a local socket or named pipe,
and never from inside a container (Bounded Response's image sets `BRA_IN_CONTAINER`; a container never
gets the Docker socket). Anything else is refused with the reason, before a command runs.
"""

from __future__ import annotations

import os
import subprocess
from typing import Callable

Runner = Callable[..., subprocess.CompletedProcess]


def run(command: list[str], **options) -> subprocess.CompletedProcess:
    return subprocess.run(command, check=False, text=True, capture_output=True, **options)


def refusal(runner: Runner = run) -> str | None:
    """Why Bounded Response may not use Docker here, or None when the engine is this computer's."""
    if os.environ.get("BRA_IN_CONTAINER"):
        return "The instance runs in a container: it never reaches the Docker engine (no socket is mounted)."
    if os.environ.get("DOCKER_HOST") or os.environ.get("DOCKER_CONTEXT", "default") not in {"default", "desktop-linux"}:
        return "DOCKER_HOST or DOCKER_CONTEXT points at another engine: only this computer's is allowed."
    try:
        found = runner(["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"], timeout=30)
    except (OSError, subprocess.SubprocessError):
        return "The docker CLI isn't available."
    endpoint = (found.stdout or "").strip()
    if found.returncode != 0 or not endpoint.startswith(("unix://", "npipe://")):
        return "The current Docker context isn't this computer's engine."
    return None
