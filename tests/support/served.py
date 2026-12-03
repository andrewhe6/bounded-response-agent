"""A dashboard served on a loopback port for the browser checks (DASH-1): the in-process sign-in app, with the
scripted agents of signin_dashboard.py, under a real HTTP server in a thread of its own. Tests drive the watch on
the server's own event loop; nothing else of this computer is reached."""

from __future__ import annotations

import asyncio
import socket
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Iterator

import uvicorn

from integrations.contract import tools as contract_tools
from product.runtime_store import RuntimeJournal
from signin_dashboard import connect, scripted
from webapp import create_app


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


@contextmanager
def serving(app: Any, port: int) -> Iterator[asyncio.AbstractEventLoop]:
    """`app` on 127.0.0.1:`port` until the block ends; yields the server's event loop."""
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", lifespan="on"))
    loop = asyncio.new_event_loop()
    thread = threading.Thread(target=lambda: loop.run_until_complete(server.serve()), daemon=True)
    thread.start()
    deadline = time.monotonic() + 20
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.05)
    try:
        yield loop
    finally:
        server.should_exit = True
        thread.join(15)


class Served(SimpleNamespace):
    """The served dashboard: its URL, its app, the sign-in app behind it, and the scripted agents' calls."""

    def run(self, work: Any, seconds: float = 30) -> Any:
        return asyncio.run_coroutine_threadsafe(work, self.loop).result(seconds)

    def tick(self) -> None:
        """One scan of the watch, and the analysis it starts, to its end."""
        self.run(self.app.state.watch.tick())
        for name in ("analysis_task", "executor_task"):
            task = getattr(self.app.state, name, None)
            if task is not None and not task.done():
                self.run(_wait(task))


async def _wait(task: Any) -> None:
    await asyncio.wait({task})


@contextmanager
def served_signin(tmp_path: Path, monkeypatch: Any) -> Iterator[Served]:
    env = connect(tmp_path)
    calls, choice = scripted(env, RuntimeJournal(tmp_path / "journal"), monkeypatch)
    port = free_port()
    app = create_app(port=port, watch_loop=False, connector=env.connector)
    app.state.watch.reader = env.connector.reader()
    contract_tools.captures._captures.clear()
    with serving(app, port) as loop:
        yield Served(url=f"http://127.0.0.1:{port}/", app=app, loop=loop, system=env.system, calls=calls,
                     choice=choice, env=env)
    contract_tools.captures._captures.clear()
