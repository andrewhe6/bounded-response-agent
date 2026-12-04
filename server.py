"""Start the local dashboard and its MCP endpoint on loopback, for the configured connector.

The app itself lives in the `webapp` package; this module keeps the command line and re-exports
`create_app` and `mcp` for callers that import `server`.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
from typing import Sequence

from webapp import create_app

__all__ = ["create_app", "main", "mcp"]  # noqa: F822 - `mcp` comes from __getattr__ below


def __getattr__(name: str):
    """`mcp`, the configured connector's MCP server, built on first use (webapp/mcp_tools.py)."""
    if name == "mcp":
        import webapp
        return webapp.mcp
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000, help="Loopback HTTP port (default: 8000)")
    parser.add_argument("--listen-all", action="store_true",
                        help="listen on every interface; only in Bounded Response's container, which Compose publishes on "
                             "127.0.0.1 (deploy/compose.agent.yaml)")
    args = parser.parse_args(argv)
    if args.listen_all and not os.environ.get("BRA_IN_CONTAINER"):
        raise SystemExit("--listen-all is only for Bounded Response's container: on a host the dashboard stays on loopback.")
    host = "0.0.0.0" if args.listen_all else "127.0.0.1"
    try:
        app = create_app(port=args.port)
    except ValueError as error:  # e.g. settings that name no connector this build can run (O1)
        raise SystemExit(f"The dashboard can't start: {error} Run `bounded-agent check` for the fix.") from None
    import uvicorn
    print(f"{app.state.connector.title} dashboard: http://127.0.0.1:{args.port}", flush=True)
    print(f"MCP endpoint: http://127.0.0.1:{args.port}/mcp (it needs the local API token)", flush=True)
    server = uvicorn.Server(uvicorn.Config(app, host=host, port=args.port, access_log=False))
    watch_stop_request(server)
    # Q20a: the per-run local API token the terminal and the hub send, for this user alone; removed
    # when the instance stops. Never printed.
    from product import paths
    from webapp.routes import remove_api_token, write_api_token

    folder = Path(paths.runtime_dir())
    keep_log_bounded(folder, server)
    write_api_token(folder, app.state.api_token)
    try:
        server.run()
    finally:
        remove_api_token(folder)


STOP_FILE = "stop"


def keep_log_bounded(folder: Path, server) -> bool:
    """RUN-1: an instance `bounded-agent start` began writes `agent.log` through a handle of its own and keeps it
    within `[storage] log_megabytes`, rotating it while it runs. One run in a terminal writes no log."""
    from product import integration_settings, storage

    log = (folder / storage.LOG).resolve()
    if os.environ.get(storage.LOG_ENV) != str(log) or not storage.adopt_log(log):
        return False
    storage.keep_log_bounded(log, integration_settings.storage_settings, lambda: bool(server.should_exit))
    return True


def watch_stop_request(server, interval: float = 1.0) -> None:
    """Stop gracefully (the lease released, the journal settled) when `bounded-agent stop` leaves a
    `stop` file in this instance's runtime folder (Q2e): a background agent has no terminal to stop it."""
    import threading
    from pathlib import Path

    from product import paths

    request = Path(paths.runtime_dir()) / STOP_FILE
    try:
        request.unlink()  # a request left from an earlier run doesn't stop this one
    except OSError:
        pass

    def watch() -> None:
        while not server.should_exit:
            if request.exists():
                server.should_exit = True
                try:
                    request.unlink()
                except OSError:
                    pass
                return
            threading.Event().wait(interval)

    threading.Thread(target=watch, name="stop-request", daemon=True).start()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
