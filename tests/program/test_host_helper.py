"""The host helper (REAL-3, D79): a Linux host's sign-ins as contract events, and one firewall control.

`nft` and `ss` are faked: the fake keeps the two sets as nftables would and answers `-j list set` as nft's JSON, so
the helper's whole path runs through the contract kit, as Bounded Response reaches it, with no host touched.
"""

from __future__ import annotations

import importlib.util
import json
import threading
from pathlib import Path

import pytest

HELPER = Path(__file__).resolve().parents[2] / "templates" / "host" / "host_helper.py"
_spec = importlib.util.spec_from_file_location("host_helper", HELPER)
host_helper = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(host_helper)

READ, CONTROL = "host-read-token-0123456789", "host-control-token-9876543210"
CONFIG = {"system": "myhost", "event_prefix": "host", "listen": {"port": 8795},
          "secrets": {"read_token": "/nowhere/read", "control_token": "/nowhere/control"},
          "source": {"journal": "ssh.service"},
          "firewall": {"table": "bounded_response", "set4": "blocked4", "set6": "blocked6"},
          "protected": ["192.0.2.10", "10.9.0.0/16"], "max_duration_seconds": 600}
ATTACKER, OPERATOR, SESSION = "203.0.113.9", "192.0.2.10", "198.51.100.20"


class FakeHost:
    """nft's two sets and ss's sessions, as the commands would answer; every argument list is kept."""

    def __init__(self) -> None:
        self.sets = {"blocked4": {}, "blocked6": {}}
        self.sessions = [SESSION]
        self.calls: list[list[str]] = []
        self.nft_broken = self.ss_broken = False

    def __call__(self, argv: list[str]) -> tuple[int, str]:
        self.calls.append(list(argv))
        if argv[0].endswith("/ss"):
            if self.ss_broken:
                return 1, ""
            lines = [f"0      0      10.0.0.5:22      {peer}:5{index}000" for index, peer in enumerate(self.sessions)]
            lines.append("0 0 [::ffff:10.0.0.5]:22 [::ffff:198.51.100.21]:6000")
            return 0, "\n".join(lines)
        assert argv[0].endswith("/nft") and argv[3:5] == ["inet", "bounded_response"] or argv[1] == "-j"
        if self.nft_broken:
            return 1, ""
        if argv[1] == "-j":
            name = argv[-1]
            elements = [{"elem": {"val": value, "timeout": seconds}} for value, seconds in self.sets[name].items()]
            return 0, json.dumps({"nftables": [{"metainfo": {}}, {"set": {"name": name, "elem": elements}}]})
        verb, name = argv[1], argv[5]
        if verb == "flush":
            self.sets[name].clear()
        elif verb == "add":
            assert argv[6] == "{" and argv[8] == "timeout" and argv[10] == "}"
            self.sets[name][argv[7]] = int(argv[9].rstrip("s"))
        elif verb == "delete":
            if argv[7] not in self.sets[name]:
                return 1, ""
            del self.sets[name][argv[7]]
        return 0, ""


@pytest.fixture
def host():
    fake = FakeHost()
    fake.sets["blocked4"]["192.0.2.99"] = 30  # left by an earlier run: emptied at the start
    helper = host_helper.HostHelper(dict(CONFIG), runner=fake, tokens={"read_token": READ, "control_token": CONTROL},
                                    hostname="bastion")
    helper.reading = True
    return helper, fake


def control(helper, action: str, target: str, operation: str, duration: int | None = 120) -> tuple[int, dict]:
    body = {"operation_id": operation, "run_id": helper.contract.run_id, "target": target, "parameters": {}}
    if duration is not None:
        body["duration_seconds"] = duration
    return helper.contract.handle("POST", f"/controls/{action}", {"Authorization": f"Bearer {CONTROL}"},
                                  json.dumps(body).encode("utf-8"))


def read(helper, path: str) -> dict:
    status, body = helper.contract.handle("GET", path, {"Authorization": f"Bearer {READ}"})
    assert status == 200, body
    return body


def test_sshd_lines_become_login_events_and_counts(host):
    helper, _ = host
    lines = ["2026-12-06T10:00:00+0000 bastion sshd[812]: Failed password for invalid user admin from 203.0.113.9 port "
             "4242 ssh2",
             "2026-12-06T10:00:01+0000 bastion sshd[813]: Invalid user oracle from 203.0.113.9 port 4243",
             "2026-12-06T10:00:02+0000 bastion sshd[814]: Accepted publickey for dana from 198.51.100.20 port 5000 ssh2",
             "2026-12-06T10:00:03+0000 bastion sshd[815]: Failed password for root from not-an-address port 1",
             "2026-12-06T10:00:04+0000 bastion CRON[99]: session opened for user root"]
    helper.follow(lines)
    events = read(helper, "/events")["events"]
    assert [(event["outcome"], event["detail"].get("user"), event["detail"].get("address")) for event in events] == [
        ("denied", "admin", ATTACKER), ("denied", "oracle", ATTACKER), ("allowed", "dana", SESSION)]
    assert all(event["event_type"] == "login" and event["source_asset"] == "bastion" for event in events)
    assert helper.reading is False  # the source ended


def test_a_client_is_refused_for_a_while_through_one_set_and_let_in_again(host):
    helper, fake = host
    assert fake.sets["blocked4"] == {}  # the start emptied what an earlier run left
    status, answer = control(helper, "block_client", ATTACKER, "OP-00000000000A")
    assert status == 200 and answer["status"] == "applied", answer
    assert fake.sets["blocked4"] == {ATTACKER: 600 + host_helper.SET_GRACE}
    held = read(helper, "/controls")["controls"]["block_client"]
    assert [item["target"] for item in held["targets"] if item["in_effect"]] == [ATTACKER]
    status, answer = control(helper, "unblock_client", ATTACKER, "OP-00000000000B", duration=None)
    assert status == 200 and fake.sets["blocked4"] == {}
    nft = [call for call in fake.calls if call[0].endswith("/nft")]
    assert all(call[0] == "/usr/sbin/nft" for call in nft) and not any(";" in part or "|" in part
                                                                         for call in nft for part in call)
    # an element nft's own timeout ended first is no error
    control(helper, "block_client", "2001:db8::9", "OP-00000000000C")
    assert fake.sets["blocked6"] == {"2001:db8::9": 630}
    fake.sets["blocked6"].clear()
    helper.switch(False, "2001:db8::9", {})


@pytest.mark.parametrize("target,why", [
    (OPERATOR, "protected"), ("10.9.4.4", "a protected network"), (SESSION, "an SSH session open"),
    ("198.51.100.21", "a session over IPv4 in IPv6"), ("127.0.0.1", "loopback"), ("::1", "loopback"),
    ("fe80::1", "link-local"), ("224.0.0.1", "multicast"), ("0.0.0.0", "unspecified"),
    ("240.0.0.1", "reserved"), ("2001:db8::1 ", "not one address")])
def test_the_helper_never_refuses_its_operator_a_session_or_a_special_address(host, target, why):
    helper, fake = host
    status, answer = control(helper, "block_client", target, "OP-00000000000D")
    assert status != 200 or answer.get("status") != "applied", why
    assert fake.sets == {"blocked4": {}, "blocked6": {}}


def test_unknown_sessions_refuse_every_address_and_a_broken_nft_applies_nothing(host):
    helper, fake = host
    fake.ss_broken = True
    assert not helper.eligible(ATTACKER)
    fake.ss_broken = False
    fake.nft_broken = True
    status, answer = control(helper, "block_client", ATTACKER, "OP-00000000000E")
    assert answer.get("status") != "applied" and fake.sets["blocked4"] == {}
    assert helper.health().healthy is False
    fake.nft_broken = False
    assert helper.health().healthy is True


@pytest.mark.parametrize("change,message", [
    ({"extra": 1}, "takes only"), ({"listen": {"port": 80}}, "listen.port"),
    ({"source": {"journal": "ssh; rm -rf /"}}, "systemd unit"), ({"source": {"auth_log": "auth.log"}}, "absolute"),
    ({"source": {}}, "source is"), ({"firewall": {"table": "t"}}, "firewall"),
    ({"protected": ["not-an-address"]}, "isn't an address"), ({"max_duration_seconds": 86400}, "max_duration"),
    ({"commands": {"nft": "nft"}}, "absolute paths"), ({"system": "My Host"}, "short lowercase"),
    ({"ssh_port": 0}, "ssh_port")])
def test_a_configuration_the_helper_doesnt_take_names_what_is_wrong(change, message):
    with pytest.raises(ValueError, match=message):
        host_helper.validated({**CONFIG, **change})


def test_an_auth_log_is_followed_from_its_end_across_a_truncation(tmp_path):
    log = tmp_path / "auth.log"
    log.write_text("old line\n", encoding="utf-8")
    stop = threading.Event()
    lines = host_helper.file_lines(log, poll=0.01, stop=stop)

    def later(write) -> None:
        threading.Timer(0.2, write).start()

    def append() -> None:
        with log.open("a", encoding="utf-8") as handle:
            handle.write("new line\n")

    later(append)
    assert next(lines) == "new line\n"  # what was there before it started is left out
    later(lambda: log.write_text("after\n", encoding="utf-8"))  # truncated in place, then written
    assert next(lines) == "after\n"
    stop.set()
    assert list(lines) == []


def test_sessions_read_ipv4_ipv6_and_mapped_peers():
    fake = FakeHost()
    fake.sessions = ["198.51.100.20", "[2001:db8::7]"]
    assert host_helper.sessions("/usr/bin/ss", 22, fake) == {"198.51.100.20", "2001:db8::7", "198.51.100.21"}
    assert fake.calls[-1][1:] == ["-H", "-t", "-n", "state", "established", "(", "sport", "=", ":22", ")"]
