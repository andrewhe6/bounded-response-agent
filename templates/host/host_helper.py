"""A host helper that serves the agent contract for a Linux host without containers (REAL-3, decision D79).

Copy this folder to the host (`/opt/bounded-response-host/`), vendor `contract_kit` beside it
(`python dev/vendor_kit.py <folder>` from a clone of Bounded Response), write `host.json` from
`host.example.json`, load `setup.nft` once as root, and install `bounded-response-host.service`. The helper then:

- **reads** the host's sign-ins: sshd's lines from the auth log (`"source": {"auth_log": "/var/log/auth.log"}`) or
  from journald (`"source": {"journal": "ssh.service"}`, through `journalctl` with a fixed argument list), each
  failed or accepted sign-in a standard `login` event with the account tried, the client's address and how;
- **controls** one thing: it refuses one client address (`block_client`, temporary) by adding it, with a timeout, to
  one of the two nftables sets `setup.nft` makes, and lets it in again (`unblock_client`) by deleting it. It runs
  `nft` with a fixed argument list for those sets alone, never through a shell; the address is checked as one IP
  address before it is placed;
- **refuses** loopback, link-local, multicast and unspecified addresses, every address or network `protected`
  names (the operator's own), and every address with an SSH session to the host when a request comes (read with
  `ss`, a fixed argument list). If the sessions can't be read, every address is refused.

At its start it empties the two sets, so no block outlives the run that applied it, as a lab adapter lifts its
temporary controls on its next start. It runs as its own user, with only `CAP_NET_ADMIN` (the unit file says how),
listens on loopback only, and prints nothing a token could be in. Standard library and `contract_kit` only.
"""

from __future__ import annotations

import ipaddress
import json
import os
import re
import socket
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Callable, Iterable

from contract_kit.listener import serve
from contract_kit.system import ContractSystem, Health, TargetedAction

CONFIG = Path(os.environ.get("HOST_HELPER_CONFIG", "/etc/bounded-response-host/host.json"))
CONFIG_KEYS = {"system", "event_prefix", "business_unit", "listen", "secrets", "source", "firewall", "protected",
               "max_duration_seconds", "ssh_port", "commands"}
MAX_LINE = 8192
MAX_DURATION = 3600       # a block lasts at most an hour, whatever a request asks
SET_GRACE = 30            # nft's own timeout outlasts the kit's by this much, so the kit lifts it first
UNIT = re.compile(r"^[A-Za-z0-9@_.:-]{1,64}\.service$")
NAME = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
COMMANDS = {"nft": "/usr/sbin/nft", "ss": "/usr/bin/ss", "journalctl": "/usr/bin/journalctl"}

# sshd's lines, as syslog or journald writes them (the same forms `bounded-agent attach` reads as "auth").
_USER = r"(?P<user>[A-Za-z0-9._@-]{1,40})"
_FROM = r" from (?P<address>[0-9A-Fa-f.:]{2,45})"
AUTH_FORMS = (
    ("denied", re.compile(r"sshd\[\d{1,7}\]: Failed (?P<method>password|publickey|keyboard-interactive/pam) for "
                          r"(?:invalid user )?" + _USER + _FROM)),
    ("denied", re.compile(r"sshd\[\d{1,7}\]: Invalid user " + _USER + _FROM)),
    ("allowed", re.compile(r"sshd\[\d{1,7}\]: Accepted (?P<method>password|publickey|keyboard-interactive/pam) for "
                           + _USER + _FROM)),
)

Runner = Callable[[list[str]], tuple[int, str]]


def run(argv: list[str]) -> tuple[int, str]:
    """One fixed argument list, no shell, a short time limit; its output, never shown to anyone."""
    try:
        done = subprocess.run(argv, capture_output=True, text=True, timeout=10, check=False, shell=False)
    except (OSError, subprocess.TimeoutExpired):
        return 1, ""
    return done.returncode, done.stdout


def secret(path: str) -> str:
    """A token from a file: one line, at least 16 characters."""
    token = Path(path).read_text(encoding="utf-8").strip()
    if len(token) < 16 or any(character.isspace() for character in token):
        raise ValueError("A token file holds one token of 16 characters or more.")
    return token


def address(text: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    try:
        found = ipaddress.ip_address(text)
    except ValueError:
        return None
    return found if str(found) == text else None


def validated(config: Any) -> dict[str, Any]:
    """The configuration, checked; ValueError names what is wrong."""
    if type(config) is not dict or set(config) - CONFIG_KEYS:
        raise ValueError(f"host.json takes only {sorted(CONFIG_KEYS)}.")
    for key in ("system", "event_prefix", "listen", "secrets", "source", "firewall"):
        if key not in config:
            raise ValueError(f"host.json needs {key!r}.")
    if not NAME.fullmatch(str(config["system"])):
        raise ValueError("system is a short lowercase name.")
    listen = config["listen"]
    if type(listen) is not dict or type(listen.get("port")) is not int or not 1024 <= listen["port"] <= 65535:
        raise ValueError("listen.port is a port from 1024 to 65535; the helper listens on 127.0.0.1 only.")
    source = config["source"]
    if type(source) is not dict or len(source) != 1:
        raise ValueError('source is {"auth_log": "<file>"} or {"journal": "<unit>.service"}.')
    if "auth_log" in source and not (type(source["auth_log"]) is str and source["auth_log"].startswith("/")):
        raise ValueError("source.auth_log is an absolute path.")
    if "journal" in source and not (type(source["journal"]) is str and UNIT.fullmatch(source["journal"])):
        raise ValueError("source.journal is a systemd unit, such as ssh.service.")
    if not {"auth_log", "journal"} & set(source):
        raise ValueError('source is {"auth_log": "<file>"} or {"journal": "<unit>.service"}.')
    firewall = config["firewall"]
    if (type(firewall) is not dict or set(firewall) != {"table", "set4", "set6"}
            or not all(type(value) is str and NAME.fullmatch(value) for value in firewall.values())):
        raise ValueError("firewall names the nftables table and its two sets, as setup.nft makes them.")
    protected = config.get("protected", [])
    if type(protected) is not list or len(protected) > 20:
        raise ValueError("protected lists at most 20 addresses or networks.")
    for item in protected:
        try:
            ipaddress.ip_network(str(item), strict=False)
        except ValueError:
            raise ValueError(f"protected: {item!r} isn't an address or a network.") from None
    duration = config.get("max_duration_seconds", 600)
    if type(duration) is not int or not 60 <= duration <= MAX_DURATION:
        raise ValueError(f"max_duration_seconds is from 60 to {MAX_DURATION}.")
    port = config.get("ssh_port", 22)
    if type(port) is not int or not 1 <= port <= 65535:
        raise ValueError("ssh_port is a port.")
    commands = config.get("commands", {})
    if type(commands) is not dict or set(commands) - set(COMMANDS) or not all(
            type(path) is str and path.startswith("/") and " " not in path for path in commands.values()):
        raise ValueError("commands names absolute paths for nft, ss and journalctl.")
    return config


class Firewall:
    """One nftables set per address family, made by setup.nft; the helper only adds and deletes their elements."""

    def __init__(self, table: str, set4: str, set6: str, nft: str, runner: Runner = run) -> None:
        self.table, self.sets, self.nft, self.runner = table, {4: set4, 6: set6}, nft, runner

    def _argv(self, verb: str, kind: str, name: str, *rest: str) -> list[str]:
        return [self.nft, verb, kind, "inet", self.table, name, *rest]

    def add(self, target: str, seconds: int) -> None:
        found = address(target)
        if found is None:
            raise ValueError("not one address")
        code, _ = self.runner(self._argv("add", "element", self.sets[found.version], "{", str(found), "timeout",
                                         f"{int(seconds)}s", "}"))
        if code != 0:
            raise RuntimeError("nft refused the element")

    def remove(self, target: str) -> None:
        found = address(target)
        if found is None:
            raise ValueError("not one address")
        if not self.holds(target):
            return  # nft's own timeout ended it first
        code, _ = self.runner(self._argv("delete", "element", self.sets[found.version], "{", str(found), "}"))
        if code != 0:
            raise RuntimeError("nft refused the deletion")

    def held(self, version: int) -> set[str] | None:
        """The addresses one set holds now, or None when nft can't list it."""
        code, output = self.runner([self.nft, "-j", "list", "set", "inet", self.table, self.sets[version]])
        if code != 0:
            return None
        try:
            items = json.loads(output)["nftables"]
        except (ValueError, KeyError, TypeError):
            return None
        found: set[str] = set()
        for item in items if type(items) is list else []:
            entry = item.get("set") if type(item) is dict else None
            for element in (entry or {}).get("elem") or []:
                value = element.get("elem", {}).get("val") if type(element) is dict else element
                if type(value) is str and address(value) is not None:
                    found.add(value)
        return found

    def holds(self, target: str) -> bool:
        found = address(target)
        held = self.held(found.version) if found is not None else None
        if held is None:
            raise RuntimeError("nft can't list the set")
        return target in held

    def flush(self) -> bool:
        return all(self.runner([self.nft, "flush", "set", "inet", self.table, name])[0] == 0
                   for name in self.sets.values())


def sessions(ss: str, port: int, runner: Runner = run) -> set[str] | None:
    """The client addresses with an established TCP connection to the SSH port now, or None when `ss` can't say."""
    code, output = runner([ss, "-H", "-t", "-n", "state", "established", "(", "sport", "=", f":{port}", ")"])
    if code != 0:
        return None
    found = set()
    for line in output.splitlines():
        parts = line.split()
        if not parts:
            continue
        peer = parts[-1]
        host = peer.rsplit(":", 1)[0].strip("[]")
        host = host.split("%", 1)[0]
        if host.startswith("::ffff:") and address(host[7:]) is not None:
            host = host[7:]
        if address(host) is not None:
            found.add(host)
    return found


class HostHelper:
    """The host's side of the agent contract: its sign-ins as events, and one firewall control."""

    def __init__(self, config: dict[str, Any], *, runner: Runner = run, tokens: dict[str, str] | None = None,
                 hostname: str | None = None) -> None:
        self.config = validated(config)
        self.runner = runner
        commands = {**COMMANDS, **config.get("commands", {})}
        self.ss, self.journalctl = commands["ss"], commands["journalctl"]
        firewall = config["firewall"]
        self.firewall = Firewall(firewall["table"], firewall["set4"], firewall["set6"], commands["nft"], runner)
        self.protected = [ipaddress.ip_network(str(item), strict=False) for item in config.get("protected", [])]
        self.duration = config.get("max_duration_seconds", 600)
        self.ssh_port = config.get("ssh_port", 22)
        self.host = hostname or socket.gethostname()
        self.reading = False
        if tokens is None:
            tokens = {name: secret(path) for name, path in config["secrets"].items()}
        deployment = re.sub(r"[^A-Za-z0-9-]", "-", f"host-{self.host}")[:64].strip("-")
        self.contract = ContractSystem(
            system=config["system"], event_prefix=config["event_prefix"],
            deployment_id=deployment if len(deployment) >= 4 else "host-helper", health=self.health,
            business_unit=config.get("business_unit", "the host's sign-ins"), control_token=tokens["control_token"],
            read_token=tokens.get("read_token"), event_types=["login"],
            functions=[{"name": "ssh_sign_in", "description": "People sign in to the host over SSH"}],
            counters=[{"series": "login_attempts", "description": "SSH sign-ins by outcome"}])
        singles = tuple(sorted({str(network.network_address) for network in self.protected
                                if network.num_addresses == 1}))[:20]
        self.contract.add_action(TargetedAction(
            name="block_client", kind="block_client", target_type="client", target_format="ip_address",
            target_description="one client address", disruption=3,
            description="Refuse one client address at this host's firewall, for a while",
            switch=self.switch, state=self.state, eligible=self.eligible, max_duration_seconds=self.duration,
            reversal="unblock_client", reversal_description="Let the client address in again",
            protected_targets=singles))
        self.flushed = self.firewall.flush()
        self.contract.new_run()

    # ----- the control

    def eligible(self, target: str) -> bool:
        """Whether an address may be refused now: never a special address, a protected one, or one with an SSH session
        to this host (unknown sessions refuse every address)."""
        found = address(target)
        if found is None or found.is_loopback or found.is_link_local or found.is_multicast or found.is_unspecified \
                or found.is_reserved:
            return False
        if any(found.version == network.version and found in network for network in self.protected):
            return False
        open_sessions = sessions(self.ss, self.ssh_port, self.runner)
        return open_sessions is not None and target not in open_sessions

    def switch(self, on: bool, target: str, parameters: dict[str, int]) -> None:
        if on:
            self.firewall.add(target, self.duration + SET_GRACE)
        else:
            self.firewall.remove(target)

    def state(self, target: str) -> bool:
        return self.firewall.holds(target)

    def health(self) -> Health:
        listed = self.firewall.held(4) is not None and self.firewall.held(6) is not None
        return Health(healthy=listed and self.reading and self.flushed,
                      requirement="Sign-ins are read and the firewall set answers",
                      services={"sign_ins": self.reading, "firewall": listed and self.flushed})

    # ----- the reads

    def line(self, text: str) -> dict[str, Any] | None:
        """One auth line as a `login` event, or None for a line no form reads."""
        text = text[:MAX_LINE]
        for outcome, pattern in AUTH_FORMS:
            match = pattern.search(text)
            if match is None or address(match["address"]) is None:
                continue
            detail = {name: value for name, value in match.groupdict().items() if value}
            self.contract.count("login_attempts", outcome=outcome)
            return self.contract.record("login", self.host, outcome, **detail)
        return None

    def follow(self, lines: Iterable[str]) -> None:
        self.reading = True
        try:
            for text in lines:
                self.line(text)
        finally:
            self.reading = False

    def source_lines(self) -> Iterable[str]:
        source = self.config["source"]
        if "journal" in source:
            return journal_lines(self.journalctl, source["journal"])
        return file_lines(Path(source["auth_log"]))


def journal_lines(journalctl: str, unit: str) -> Iterable[str]:
    """journald's lines for one unit from now on, through `journalctl` with a fixed argument list."""
    with subprocess.Popen([journalctl, "--follow", "--lines=0", "--output=short-iso", "--unit", unit],
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, shell=False) as process:
        assert process.stdout is not None
        yield from process.stdout


def file_lines(path: Path, *, poll: float = 1.0, stop: threading.Event | None = None,
               from_end: bool = True) -> Iterable[str]:
    """An auth log's new lines from now on (`from_end`), following it across a rotation or a truncation."""
    stop = stop or threading.Event()
    handle, inode, first = None, None, True
    while not stop.is_set():
        text = ""
        try:
            status = path.stat()
            if handle is None or status.st_ino != inode:
                if handle is not None:
                    handle.close()
                handle, inode = path.open("r", encoding="utf-8", errors="replace"), status.st_ino
                if first and from_end:
                    handle.seek(0, os.SEEK_END)
                first = False
            elif status.st_size < handle.tell():
                handle.seek(0)  # truncated in place (copytruncate)
            text = handle.readline()
        except OSError:
            if handle is not None:
                handle.close()
            handle = None
        if text:
            yield text
        else:
            stop.wait(poll)
    if handle is not None:
        handle.close()


def main() -> None:
    helper = HostHelper(json.loads(CONFIG.read_text(encoding="utf-8")))
    serve(helper.contract, "127.0.0.1", helper.config["listen"]["port"])
    while True:
        try:
            helper.follow(helper.source_lines())
        except Exception:  # noqa: BLE001 - the source is opened again; its text could carry the host's data
            pass
        time.sleep(5)


if __name__ == "__main__":
    main()
