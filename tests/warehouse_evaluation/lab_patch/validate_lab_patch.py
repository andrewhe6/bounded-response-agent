"""Validate the proposed lab patch on a temporary copy. The repository's lab is never modified.

1. Writes the committed lab files to a temporary directory and applies the patch there.
2. Runs the lab's own verify.py in --in-process and --local modes. This shows backward
   compatibility, plus the assertions the patch adds.
3. Runs the patched services as loopback child processes and checks that each proposed
   observation closes its contract gap:
   - G1: a restarted peer appears in /ready.
   - G2: control and step responses carry the range of events they produced.
   - G4: rejections carry machine-readable codes, including across a peer chain.

No Docker, no image build, no host network change. The local services generate a throwaway
credential in the temporary directory; it is used only by this script and never printed.

Usage (repository root):  py -B tests\\warehouse_evaluation\\lab_patch\\validate_lab_patch.py
"""
from __future__ import annotations

import contextlib
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
PATCH = HERE / "proposed_lab_changes.patch"
# Independent one-line fix: the unpatched lab's verify.py --local fails because the verifying
# process never receives the local peer URLs, so its stale-write checks reach Docker hostnames.
LOCAL_FIX = HERE / "fix_verify_local_mode.patch"
OUTPUT = HERE / "validation_output.txt"
LAB_FILES = ("service.py", "demo.py", "verify.py", "README.md")
NAMES = ("orders", "workstation", "gateway", "external")
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
LOG: list[str] = []


def say(line: str) -> None:
    print(line)
    LOG.append(line)


def check(condition: bool, message: str, observed=None) -> None:
    if not condition:
        say(f"FAIL: {message} (observed {observed!r})")
        OUTPUT.write_text("\n".join(LOG) + "\n", encoding="utf-8", newline="\n")
        raise SystemExit(1)
    say(f"PASS: {message}")


def patched_copy(root: Path) -> Path:
    lab = root / "environments" / "docker_demo"
    lab.mkdir(parents=True)
    for name in LAB_FILES:
        blob = subprocess.run(["git", "show", f"HEAD:environments/docker_demo/{name}"], cwd=REPO,
                              capture_output=True, check=True).stdout
        (lab / name).write_bytes(blob)
    for patch in (PATCH, LOCAL_FIX):
        subprocess.run(["git", "apply", str(patch)], cwd=root, check=True)
    return lab


class Services:
    """The four patched services as loopback child processes, restartable one at a time."""

    def __init__(self, lab: Path, state: Path) -> None:
        with contextlib.ExitStack() as stack:
            sockets = [stack.enter_context(socket.socket()) for _ in range(5)]
            for item in sockets:
                item.bind(("127.0.0.1", 0))
            ports = [item.getsockname()[1] for item in sockets]
        self.lab, self.ports, self.control_port = lab, dict(zip(NAMES, ports)), ports[4]
        self.token_path = state / "control-token"
        self.env = {**os.environ, "TOKEN_PATH": str(self.token_path), "BIND": "127.0.0.1",
                    "CONTROL_PORT": str(self.control_port), "PYTHONDONTWRITEBYTECODE": "1",
                    **{name.upper() + "_URL": f"http://127.0.0.1:{port}" for name, port in self.ports.items()}}
        self.processes: dict[str, subprocess.Popen] = {}

    def start(self, name: str) -> None:
        self.processes[name] = subprocess.Popen(
            [sys.executable, "-B", str(self.lab / "service.py")],
            env={**self.env, "ROLE": name, "PORT": str(self.ports[name])},
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            if self.get(name, "/ready")[0] is not None:
                return
            time.sleep(0.1)
        raise SystemExit(f"{name} did not start")

    def stop(self, name: str) -> None:
        process = self.processes.pop(name)
        process.terminate()
        process.wait(timeout=10)

    def restart(self, name: str) -> None:
        self.stop(name)
        self.start(name)

    def close(self) -> None:
        for name in list(self.processes):
            self.stop(name)

    def get(self, name: str, path: str):
        return self._send(f"http://127.0.0.1:{self.ports[name]}{path}", None, None)

    def post(self, path: str, body: dict, credential: bool = True):
        header = "Bearer " + self.token_path.read_text(encoding="utf-8").strip() if credential else None
        return self._send(f"http://127.0.0.1:{self.control_port}{path}", body, header)

    @staticmethod
    def _send(url: str, body, header):
        headers = {"Content-Type": "application/json"}
        if header:
            headers["Authorization"] = header
        data = None if body is None else json.dumps(body).encode()
        try:
            with OPENER.open(urllib.request.Request(url, data=data, headers=headers), timeout=5) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read() or b"{}")
        except OSError:
            return None, {}


def targeted_checks(services: Services) -> None:
    for name in NAMES:  # orders first: it writes the throwaway credential at boot
        services.start(name)
    status, reset = services.post("/operator/reset", {"run_id": None})
    run = reset["run_id"]
    status, ready = services.get("orders", "/ready")
    check(status == 200 and ready["peers"] == dict.fromkeys(NAMES[1:], run),
          "G1 /ready reports every peer bound to the current run", ready)
    services.post("/operator/step", {"run_id": run, "activity": "helper"})

    cursor = services.get("orders", "/events?limit=1")[1]["latest_sequence"]
    status, control = services.post("/control", {"run_id": run, "action": "block_one_destination",
                                                 "target": "archive.example.test"})
    events = services.get("orders", f"/events?limit=100&after={cursor}&run_id={run}")[1]["events"]
    check(control["event_sequence"] == {"after": cursor, "last": cursor + 1}
          and [e["event_type"] for e in events] == ["control_changed"],
          "G2 /control returns the exact range of the events it produced", control.get("event_sequence"))
    cursor += 1
    status, step = services.post("/operator/step", {"run_id": run, "activity": "helper"})
    latest = services.get("orders", "/events?limit=1")[1]["latest_sequence"]
    check(step["requests"] == ["denied"] and step["event_sequence"] == {"after": cursor, "last": latest},
          "G2 /operator/step returns the exact range of the probe's events", step.get("event_sequence"))

    for body, credential, expected in (
            ({"run_id": "0" * 24, "action": "block_one_destination", "target": "archive.example.test"},
             True, (409, "run_stale")),
            ({"run_id": run, "action": "block_one_destination", "target": "other.example.test"},
             True, (400, "target_out_of_scope")),
            ({"run_id": run, "action": "block_all", "target": "archive.example.test"},
             True, (400, "unsupported_action")),
            ({"run_id": run, "action": "block_one_destination", "target": "archive.example.test"},
             False, (401, "unauthorized"))):
        status, error = services.post("/control", body, credential)
        check((status, error.get("code")) == expected, f"G4 /control rejection carries code {expected[1]}",
              (status, error))
    status, error = services.get("orders", "/events?run_id=" + "0" * 24)
    check((status, error.get("code")) == (409, "run_changed"), "G4 stale event read carries code run_changed",
          (status, error))

    services.restart("external")
    status, ready = services.get("orders", "/ready")
    check(status == 200 and ready["peers"]["external"] is None and ready["peers"]["gateway"] == run,
          "G1 a restarted receiver is visible in /ready (RC-20 gap closed)", ready)

    services.restart("gateway")
    status, ready = services.get("orders", "/ready")
    check(ready["peers"]["gateway"] is None, "G1 a restarted gateway is visible in /ready (RC-08 gap)", ready)
    status, error = services.post("/operator/step", {"run_id": run, "activity": "helper"})
    check((status, error.get("code"), error.get("peer"), error.get("cause"))
          == (409, "peer_rejected", "gateway", "run_stale"),
          "G4 a probe rejected deep in the chain names the gateway and its cause (RC-08 gap closed)", error)

    services.stop("gateway")
    status, error = services.post("/control", {"run_id": run, "action": "block_one_destination",
                                               "target": "archive.example.test"})
    check((status, error.get("code"), error.get("peer")) == (503, "peer_unavailable", "gateway"),
          "G4 an unreachable gateway is named in the error (RC-10)", error)


def main() -> None:
    for patch in (PATCH, LOCAL_FIX):
        subprocess.run(["git", "apply", "--check", str(patch)], cwd=REPO, check=True)
        say(f"PASS: {patch.name} applies cleanly to the repository (check only; nothing modified)")
    with tempfile.TemporaryDirectory(prefix="warehouse-lab-patch-") as directory:
        root = Path(directory)
        lab = patched_copy(root)
        say("PASS: both patches applied to a temporary copy of the committed lab")
        for mode in ("--in-process", "--local"):
            done = subprocess.run([sys.executable, "-B", "verify.py", mode], cwd=lab, capture_output=True,
                                  text=True, timeout=300)
            for line in done.stdout.splitlines():
                say(f"  [{mode}] {line}")
            check(done.returncode == 0, f"patched lab verify.py {mode} passes", done.stderr[-500:])
        state = root / "state"
        state.mkdir()
        services = Services(lab, state)
        try:
            targeted_checks(services)
        finally:
            services.close()
    say("All proposed lab changes validated.")
    OUTPUT.write_text("\n".join(LOG) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
