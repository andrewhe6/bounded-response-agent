"""`bounded-agent demo`: try Bounded Response with no Docker and no lab clone (USE-1, D43, D67).

`bounded-agent demo` runs the lab's sign-in app, vendored in this package (`demo_app/`, its bytes
pinned by `SOURCE.json`), in a process of its own on loopback only (its contract on 127.0.0.1:8771, its
web app on 127.0.0.1:8773), with synthetic accounts and test clients from the documentation range. It
makes the system's tokens first, so the app holds them from its start; then it attaches to it with the
manifest this build ships for it, reviewed and pinned in `manifests/lock.json`, starts its instance, and
opens the dashboard. `bounded-agent demo attack` sends a burst of failed sign-ins from one test client;
`bounded-agent demo stop` detaches the system, stops the app and removes what the demo wrote.

With a model, the whole loop runs: an analysis, the automatic rate limit the shipped policy allows, and
its follow-up. With none, the flag. Nothing here reaches beyond loopback, runs Docker or changes a file
outside the private and runtime folders.
"""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import time
import webbrowser
from pathlib import Path
from typing import Any, Callable

from bounded_agent import agents, identities, systems
from bounded_agent.ask import Asker
from product import localhost, paths

SYSTEM = "signin"  # the vendored app calls itself so
CONTRACT_PORT, WEB_PORT = 8771, 8773
URL = f"http://127.0.0.1:{CONTRACT_PORT}"
APP = Path(__file__).resolve().parent / "demo_app" / "signin.py"
STOP, STATE, LOG = "stop", "app.json", "app.log"
WAIT = 30  # seconds the app has to answer
BURST, EVERY = 8, 1.0


def folder() -> Path:
    """The demo app's own runtime folder: its state, its log and its process ID."""
    return paths.runtime_root() / "demo-app"


def app_module(state: Path) -> Any:
    """The vendored sign-in app, loaded with its state in the demo's folder and no secrets folder of its own."""
    os.environ["SIGNIN_STATE_DIR"] = str(state)
    os.environ["SIGNIN_SECRETS_DIR"] = str(state / "none")
    spec = importlib.util.spec_from_file_location("bounded_agent_demo_signin", APP)
    if spec is None or spec.loader is None:
        raise ImportError(f"{APP} can't be loaded")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def record() -> systems.Attached:
    return systems.Attached(system=SYSTEM, kind="url", read_url=URL, control_url=URL)


def _token(path: Path) -> str | None:
    try:
        value = path.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return value or None


def serve(contract_port: int = CONTRACT_PORT, web_port: int = WEB_PORT, *, state: Path | None = None,
          until: Callable[[], bool] | None = None) -> int:
    """The app's process: the sign-in app on loopback, holding the demo system's tokens, until its stop file."""
    state = state or folder()
    state.mkdir(parents=True, exist_ok=True)
    module = app_module(state)
    secrets = identities.secrets_folder(record())
    app = module.SignInApp(read_token=_token(secrets / "read.token"), control_token=_token(secrets / "control.token"),
                           deployment_id=module._deployment())
    contract, web = module.run(app, contract_port=contract_port, web_port=web_port, host="127.0.0.1",
                               names=(f"127.0.0.1:{contract_port}", f"localhost:{contract_port}"))
    print(f"The demo's sign-in app: its contract on 127.0.0.1:{contract_port}, its web app on 127.0.0.1:{web_port}",
          flush=True)
    stop = until or (lambda: (state / STOP).exists())
    try:
        while not stop():
            time.sleep(0.5)
    finally:
        contract.shutdown()
        web.shutdown()
    return 0


def running() -> bool:
    return localhost.listening(CONTRACT_PORT)


def _environment() -> dict[str, str]:
    env = dict(os.environ)
    env["PYTHONUNBUFFERED"] = "1"
    env[paths.ENV] = str(paths.config_dir().resolve())
    env[paths.RUNTIME_ROOT_ENV] = str(paths.runtime_root().resolve())
    if paths.CLONE:  # a clone run without `pip install -e .`: its packages are beside paths.ROOT
        env["PYTHONPATH"] = os.pathsep.join([str(paths.ROOT), *filter(None, [env.get("PYTHONPATH")])])
    return env


def start_app(say: Callable[[str], None], *, spawn: Callable[..., Any] = subprocess.Popen,
              ready: Callable[[], bool] = running, sleep: Callable[[float], None] = time.sleep) -> bool:
    """The app's process, in the background, unless it already answers; True once its contract answers."""
    if ready():
        say(f"The demo's sign-in app already answers on {URL}.")
        return True
    for port in (CONTRACT_PORT, WEB_PORT):
        if localhost.listening(port):
            say(f"Port {port} is taken by another program: the demo needs 127.0.0.1:{CONTRACT_PORT} and :{WEB_PORT}.")
            return False
    state = folder()
    state.mkdir(parents=True, exist_ok=True)
    (state / STOP).unlink(missing_ok=True)
    options: dict[str, Any] = {"stdin": subprocess.DEVNULL, "close_fds": True, "env": _environment(), "cwd": str(state)}
    if os.name == "nt":
        options["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS
    else:
        options["start_new_session"] = True
    with (state / LOG).open("ab") as log:
        process = spawn([sys.executable, "-m", "bounded_agent.demo", "serve"], stdout=log, stderr=subprocess.STDOUT,
                        **options)
    (state / STATE).write_text(json.dumps({"pid": process.pid}) + "\n", encoding="utf-8")
    for _ in range(int(WAIT / 0.5)):
        if ready():
            say(f"Started the demo's sign-in app on loopback: {URL} (its web app on 127.0.0.1:{WEB_PORT}).")
            return True
        sleep(0.5)
    say(f"The demo's sign-in app didn't answer within {WAIT} s: see {state / LOG}.")
    return False


def start(say: Callable[[str], None] = print, *, asker: Asker | None = None, attach_it=None, launch=None,
          status: Callable[[systems.Attached], agents.Status] = agents.status,
          open_page: Callable[[str], object] = webbrowser.open) -> int:
    """`bounded-agent demo`: the app, its tokens first, then attach with the shipped manifest and the dashboard."""
    from bounded_agent import attach

    existing = systems.load(SYSTEM)
    if existing is not None and existing.read_url != URL:
        say(f"A system named {SYSTEM} is attached already, at {existing.project or existing.read_url}, and the demo "
            f"uses that name. Detach it first (bounded-agent detach {SYSTEM}).")
        return 1
    try:
        attach.setup_step(asker or Asker(), say)
    except (attach.Stop, ValueError) as problem:
        say(str(problem))
        return 1
    made = identities.make(record())  # before the app starts, so it holds them from its start
    if made:
        say("Made Bounded Response's tokens for the demo (kept in its private folder, never shown).")
    if not (launch or start_app)(say):
        return 1

    def shown(line: str) -> None:  # the app holds the tokens already: attach's advice for others doesn't apply
        if not line.startswith("Give the system the tokens"):
            say(line)
    answers = Asker({"committed_manifest": True, "autostart": False}, interactive=False)
    done = (attach_it or attach.attach)(URL, answers, say=shown, name=SYSTEM)  # its reads want the token first
    attached = systems.load(SYSTEM)
    state = status(attached) if attached is not None else None
    if done != 0 or state is None or not state.running:
        say("The demo didn't start: see above. bounded-agent demo stop removes what it wrote.")
        return 1
    if (asker or Asker()).interactive and state.url:  # attach printed its link
        open_page(state.url)  # the dashboard, on loopback; its page carries no secret
    say("Next: bounded-agent demo attack sends failed sign-ins from a test client; bounded-agent demo stop ends it.")
    return 0


def attack(say: Callable[[str], None] = print, *, count: int = BURST, every: float = EVERY,
           sleep: Callable[[float], None] = time.sleep, post=None) -> int:
    """`bounded-agent demo attack`: failed sign-ins as one demo account from one test client."""
    if post is None and not running():
        say("The demo isn't running: bounded-agent demo starts it.")
        return 1
    module = app_module(folder())
    post = post or (lambda payload: module._post("/login", payload, module.ATTACKER, port=WEB_PORT))
    outcomes = []
    for _ in range(count):
        outcomes.append((post({"user": "dana", "password": "not-the-password"})[1] or {}).get("outcome"))
        sleep(every)
    say(f"{len(outcomes)} failed sign-ins as dana from the test client {module.ATTACKER}: {outcomes.count('denied')} "
        "denied. The dashboard shows the flag and what Bounded Response does about it.")
    return 0


def stop(say: Callable[[str], None] = print, *, sleep: Callable[[float], None] = time.sleep) -> int:
    """`bounded-agent demo stop`: detach the demo system, stop the app, remove what the demo wrote."""
    from bounded_agent import detach

    attached = systems.load(SYSTEM)
    if attached is not None and attached.read_url == URL:
        detach.detach(SYSTEM, Asker({"remove": True, "export": False}, interactive=False), say)
    elif attached is not None:
        say(f"{SYSTEM} is attached at {attached.project or attached.read_url}, not to the demo: it is left alone.")
    else:  # a demo that stopped before attach: only the tokens it made are there
        leftover = paths.systems_dir() / SYSTEM
        if leftover.is_dir() and {path.name for path in leftover.iterdir()} <= {"secrets"}:
            shutil.rmtree(leftover, ignore_errors=True)
    state = folder()
    if state.is_dir():
        (state / STOP).write_text("stop\n", encoding="utf-8")
        pid = None
        try:
            pid = json.loads((state / STATE).read_text(encoding="utf-8")).get("pid")
        except (OSError, ValueError):
            pass
        for _ in range(40):
            if not running():
                break
            sleep(0.5)
        if type(pid) is int and pid > 0:
            agents.exited(pid, 10.0)
        shutil.rmtree(state, ignore_errors=True)
    say("The demo's sign-in app is stopped." if not running() else
        f"The demo's sign-in app still answers on {URL}: stop it from the task manager.")
    return 0 if not running() else 1


def main(argv: list[str] | None = None) -> int:
    """`python -m bounded_agent.demo serve`: what `bounded-agent demo` runs in the background."""
    args = sys.argv[1:] if argv is None else argv
    if args == ["serve"]:
        return serve()
    print("Run bounded-agent demo instead.")
    return 2


if __name__ == "__main__":
    sys.exit(main())
