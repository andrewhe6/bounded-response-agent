"""Records out (FINAL-06): the `[forward]` table, the lines that leave (each with its stream's chain, an audit record
with its place in the journal's own), at least once with a cursor in the store and never twice without saying so,
a gap said, a real system's records redacted, and each destination's shape: signed JSON lines, Splunk's HTTP Event
Collector, Elastic's bulk API, a JSON-lines file and syslog (RFC 5424). Everything on loopback, in this test's folders."""

from __future__ import annotations

import json
import socket
import socketserver
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from product import chain, integration_settings, notify, paths, records_out
from product.agent_store import AgentStore
from product.records_out import FileOut, ForwardSettings, Forwarder, Syslog, Webhook
from product.runtime_store import RuntimeJournal

KEY = "k" * 32


def private(tmp_path, monkeypatch) -> Path:
    folder = tmp_path / "private"
    (folder / "systems" / "signin" / "secrets").mkdir(parents=True)
    monkeypatch.setenv(paths.ENV, str(folder))
    return folder


def write_settings(folder: Path, text: str) -> Path:
    path = folder / "systems" / "signin" / "integrations.toml"
    path.write_text('[contract]\nsystem = "signin"\nread_url = "http://127.0.0.1:8780"\n\n' + text, encoding="utf-8")
    return path


def audit(journal: RuntimeJournal, number: int, details: str = "synthetic") -> None:
    journal.append("audit", {"audit_id": f"AUD-{number:06d}", "created_at": f"2026-12-07T10:{number % 60:02d}:00+00:00",
                             "event_type": "watch_switched", "subject_id": "watch", "details": details})


def incident(number: int, closed: str | None = "2026-12-07T11:00:00+00:00") -> dict:
    return {"incident_id": f"INC-{number:08d}", "status": "closed" if closed else "open", "closed_at": closed,
            "opened_at": "2026-12-07T10:00:00+00:00"}


def report_of(incident_id: str) -> dict:
    return {"report_version": 1, "incident": {"incident_id": incident_id, "title": "Repeated failed sign-ins"},
            "decisions": [], "timeline": [{"text": "an operator wrote to ops@example.com"}]}


class Lines:
    """A destination that keeps what it took, or fails while `failing` is set."""

    def __init__(self) -> None:
        self.taken: list[dict] = []
        self.failing: str | None = None

    def __call__(self, name, destination, lines):
        if self.failing:
            raise ValueError(self.failing)
        self.taken.extend(json.loads(json.dumps(line)) for line in lines)


def forwarder(tmp_path, sender, **changes) -> tuple[Forwarder, RuntimeJournal, AgentStore]:
    settings = ForwardSettings(file=FileOut(tmp_path / "out.jsonl"), **changes)
    store = AgentStore.in_memory()
    return Forwarder(settings, "signin", store, version="5.0.0", sender=sender), RuntimeJournal(tmp_path / "journal"), store


def round_(made: Forwarder, journal: RuntimeJournal, incidents=(), redacted=False) -> None:
    made.round(journal.directory / "audit.jsonl", list(incidents), report_of, redacted)


def test_the_forward_table_is_read_strictly_and_nothing_leaves_in_plain_text(tmp_path, monkeypatch):
    folder = private(tmp_path, monkeypatch)
    path = write_settings(folder, """
[forward]
records = ["audit"]
every_seconds = 30
batch = 50

[forward.webhook]
url = "https://splunk.example.com:8088/services/collector/event"
shape = "splunk_hec"
key_file = "secrets/hec.token"

[forward.syslog]
host = "logs.example.com"
transport = "tls"
""")
    found = integration_settings.load_forward_settings(path)
    assert found.records == ("audit",) and found.every_seconds == 30 and found.batch == 50
    assert found.webhook == Webhook("https://splunk.example.com:8088/services/collector/event", "splunk_hec",
                                    (folder / "systems" / "signin" / "secrets" / "hec.token").resolve())
    assert found.syslog == Syslog("logs.example.com", 6514, "tls", "local0", None) and found.file is None
    assert [name for name, _ in found.destinations()] == ["webhook", "syslog"]
    assert integration_settings.load_forward_settings(write_settings(folder, "")) == ForwardSettings()
    out = (tmp_path / "x.jsonl").as_posix()
    refused = {
        "[forward]\n": "needs a destination",
        f"[forward]\nlevel = 1\n[forward.file]\npath = '{out}'\n": "unknown keys",
        f"[forward]\nrecords = ['traces']\n[forward.file]\npath = '{out}'\n": "records lists",
        f"[forward]\nbatch = 0\n[forward.file]\npath = '{out}'\n": "batch must be",
        "[forward.webhook]\nurl = 'http://logs.example.com/in'\nkey_file = 'secrets/k'\n": "HTTPS",
        "[forward.webhook]\nurl = 'https://x.example.com/in'\nkey_file = '/etc/k'\n": "private folder",
        "[forward.webhook]\nurl = 'https://x.example.com/in'\nshape = 'elastic_bulk'\nkey_file = 'secrets/k'\n": "_bulk",
        "[forward.webhook]\nurl = 'https://x.example.com/in'\nshape = 'xml'\nkey_file = 'secrets/k'\n": "shape is",
        "[forward.file]\npath = 'records.jsonl'\n": "absolute",
        "[forward.syslog]\nhost = 'logs.example.com'\n": "nothing leaves in plain text",
        "[forward.syslog]\nhost = 'logs.example.com'\ntransport = 'udp'\n": "nothing leaves in plain text",
        "[forward.syslog]\nhost = '127.0.0.1'\nfacility = 'kern'\n": "facility",
        "[forward.syslog]\nhost = '127.0.0.1'\nca_file = 'ca.pem'\n": "for tls only",
    }
    for text, words in refused.items():
        with pytest.raises(ValueError, match=words):
            integration_settings.load_forward_settings(write_settings(folder, text))
    syslog = integration_settings.load_forward_settings(write_settings(folder, "[forward.syslog]\nhost = '127.0.0.1'\n"))
    assert syslog.syslog == Syslog("127.0.0.1", 514, "tcp", "local0", None)
    shown = Forwarder(found, "signin", AgentStore.in_memory()).view()
    assert [row["to"] for row in shown["destinations"]] == [
        "splunk_hec at https://splunk.example.com:8088", "syslog over tls to logs.example.com:6514"]
    assert "hec.token" not in json.dumps(shown) and "/services/collector" not in json.dumps(shown)


def test_each_line_carries_its_streams_chain_and_its_place_in_the_journals(tmp_path):
    taken = Lines()
    made, journal, store = forwarder(tmp_path, taken)
    for number in range(1, 4):
        audit(journal, number)
    round_(made, journal, [incident(1), incident(2, closed=None)])
    assert [(line["seq"], line["type"]) for line in taken.taken] == [(1, "audit"), (2, "audit"), (3, "audit"),
                                                                       (4, "incident")]
    assert records_out.check_lines(taken.taken) is None
    assert {line["stream"] for line in taken.taken} == {store.get_setting("forward:file")["stream"]}
    assert all(line["source"] == "bounded-response" and line["system"] == "signin" and line["repeat"] is False
               and line["redacted"] is False and line["sent_at"] for line in taken.taken)
    # An audit line's journal digest is the journal's own chain: the last one is its head now.
    head = chain.read_head(journal.directory / "audit.jsonl")
    assert taken.taken[2]["journal"]["digest"] == head["head"]
    assert taken.taken[1]["journal"]["prev"] == taken.taken[0]["journal"]["digest"]
    assert taken.taken[0]["record"]["audit_id"] == "AUD-000001" and "prev" not in taken.taken[0]["record"]
    assert taken.taken[3]["record"]["incident"]["incident_id"] == "INC-00000001"
    # The next round sends only what is new, and goes on with the same chain.
    audit(journal, 4)
    round_(made, journal, [incident(1), incident(3, closed="2026-12-07T12:00:00+00:00")])
    assert [(line["seq"], line["type"]) for line in taken.taken[4:]] == [(5, "audit"), (6, "incident")]
    assert taken.taken[5]["record"]["incident"]["incident_id"] == "INC-00000003"
    assert records_out.check_lines(taken.taken) is None
    round_(made, journal, [incident(1), incident(3, closed="2026-12-07T12:00:00+00:00")])
    assert len(taken.taken) == 6
    # An edit, a line taken out or one put in shows.
    edited = [dict(line) for line in taken.taken]
    edited[1]["record"] = {**edited[1]["record"], "details": "changed"}
    assert "edited" in records_out.check_lines(edited)
    assert "missing" in records_out.check_lines(taken.taken[:2] + taken.taken[3:])
    view = made.view()["destinations"][0]
    assert view["seq"] == 6 and view["sent"] == 6 and view["in_flight"] is False and view["last_error"] is None


def test_a_batch_that_failed_or_was_left_goes_again_with_its_seqs_marked_as_a_repeat(tmp_path):
    taken = Lines()
    made, journal, store = forwarder(tmp_path, taken)
    audit(journal, 1)
    audit(journal, 2)
    taken.failing = "the webhook answered 503"
    round_(made, journal, [incident(1)])
    assert taken.taken == [] and made.view()["destinations"][0]["last_error"] == "the webhook answered 503"
    assert store.get_setting("forward:file")["tried"]["seq"] == 3  # its end was kept before it was sent
    # More happens before it goes again: the batch that was tried goes first, as it was, marked as a repeat.
    audit(journal, 3)
    taken.failing = None
    round_(made, journal, [incident(1), incident(2, closed="2026-12-07T12:00:00+00:00")])
    assert [(line["seq"], line["type"], line["repeat"]) for line in taken.taken] == [
        (1, "audit", True), (2, "audit", True), (3, "incident", True), (4, "audit", False), (5, "incident", False)]
    assert taken.taken[2]["record"]["incident"]["incident_id"] == "INC-00000001"
    assert records_out.check_lines(taken.taken) is None  # a repeat's digest is the line's own
    # A server that stopped while sending: a new forwarder over the same store sends that batch again, marked.
    audit(journal, 4)
    batch = made.next_batch("file", journal.directory / "audit.jsonl", [], report_of, False)
    assert batch is not None and [line["seq"] for line in batch.lines] == [6]
    again = Forwarder(made.settings, "signin", store, version="5.0.0", sender=taken)
    round_(again, journal)
    assert [(line["seq"], line["repeat"]) for line in taken.taken[5:]] == [(6, True)]
    assert records_out.check_lines(taken.taken) is None


def test_records_rotation_removed_before_they_were_sent_are_said_in_a_gap(tmp_path):
    taken = Lines()
    made, journal, store = forwarder(tmp_path, taken)
    for number in range(1, 4):
        audit(journal, number)
    lines = made.reader.lines(journal.directory / "audit.jsonl")
    # The cursor's line rotated away, but the oldest line kept follows it: nothing was lost.
    assert records_out.after(lines[1:], lines[0].digest) == (lines[1:], False)
    # The cursor names a line no longer kept, and the one after it is gone too: a gap, then the oldest kept.
    store.set_setting("forward:file", {**records_out.fresh_cursor(), "audit": "f" * 64})
    round_(made, journal)
    assert [line["type"] for line in taken.taken] == ["gap", "audit", "audit", "audit"]
    assert "removed by rotation" in taken.taken[0]["record"]["words"]
    assert records_out.check_lines(taken.taken) is None


def test_nothing_leaves_without_a_store_and_no_secret_label_or_grant_leaves_with_one(tmp_path):
    taken = Lines()
    made, journal, store = forwarder(tmp_path, taken)
    audit(journal, 1, details="rotated with token=abcdefghijklmnop")
    audit(journal, 2, details="the scenario's expected response")
    audit(journal, 3, details="an operator wrote to ops@example.com")
    store.close()
    round_(made, journal)
    assert taken.taken == [] and "store can't be written" in made.view()["problem"]
    made.store = AgentStore.in_memory()
    round_(made, journal, [incident(1)], redacted=True)
    first, second, third, report = (line["record"] for line in taken.taken)
    assert first["details"] == second["details"] == "[removed]"
    assert third["details"] == "an operator wrote to [redacted-email]"  # a real system's records leave redacted
    assert "ops@example.com" not in json.dumps(report) and all(line["redacted"] for line in taken.taken)
    assert records_out.scrub({"grant_id": "GRT-1", "api_token": "x", "trace": [], "kept": 1}) == {"kept": 1}


class Receiver(BaseHTTPRequestHandler):
    received: list = []
    answer = (200, b"{}")

    def do_POST(self):
        length = int(self.headers["Content-Length"])
        Receiver.received.append((self.path, dict(self.headers), self.rfile.read(length)))
        self.send_response(Receiver.answer[0])
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(Receiver.answer[1])

    def log_message(self, *args):
        pass


@pytest.fixture
def receiver():
    server = HTTPServer(("127.0.0.1", 0), Receiver)
    Receiver.received, Receiver.answer = [], (200, b"{}")
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


def test_a_webhook_gets_signed_json_lines_splunks_events_or_elastics_bulk(tmp_path, monkeypatch, receiver):
    folder = private(tmp_path, monkeypatch)
    key = folder / "systems" / "signin" / "secrets" / "forward.key"
    key.write_text(KEY + "\n", encoding="utf-8")
    lines = [Forwarder.chained({"seq": 1, "stream": "ab12cd34", "type": "audit", "system": "signin",
                                "at": "2026-12-07T10:00:00+00:00", "record": {"audit_id": "AUD-1"}}, chain.GENESIS)]
    records_out.send_webhook(Webhook(f"{receiver}/in", "jsonl", key), lines)
    path, headers, body = Receiver.received[-1]
    assert headers["Content-Type"] == "application/x-ndjson" and json.loads(body)["seq"] == 1
    assert notify.verify(KEY.encode(), body, headers[notify.SIGNATURE_HEADER])
    records_out.send_webhook(Webhook(f"{receiver}/services/collector/event", "splunk_hec", key), lines)
    path, headers, body = Receiver.received[-1]
    event = json.loads(body)
    assert headers["Authorization"] == f"Splunk {KEY}" and event["sourcetype"] == "bounded-response:audit"
    assert event["event"]["digest"] == lines[0]["digest"] and event["host"] == "signin"
    Receiver.answer = (200, b'{"errors": false, "items": []}')
    records_out.send_webhook(Webhook(f"{receiver}/records/_bulk", "elastic_bulk", key), lines)
    path, headers, body = Receiver.received[-1]
    action, document = (json.loads(part) for part in body.splitlines())
    assert headers["Authorization"] == f"ApiKey {KEY}" and action == {"index": {"_id": "ab12cd34-1"}}
    assert document["@timestamp"] == "2026-12-07T10:00:00+00:00" and path == "/records/_bulk"
    Receiver.answer = (200, b'{"errors": true, "items": []}')
    with pytest.raises(ValueError, match="refused some"):
        records_out.send_webhook(Webhook(f"{receiver}/records/_bulk", "elastic_bulk", key), lines)
    Receiver.answer = (302, b"{}")
    with pytest.raises(ValueError, match="302"):
        records_out.send_webhook(Webhook(f"{receiver}/in", "jsonl", key), lines)


def test_a_file_and_syslog_take_the_same_lines(tmp_path):
    lines = [Forwarder.chained({"seq": number, "stream": "ab12cd34", "type": "audit", "system": "signin",
                                "record": {"n": number}}, chain.GENESIS) for number in (1, 2)]
    out = tmp_path / "records.jsonl"
    records_out.send_file(FileOut(out), lines)
    records_out.send_file(FileOut(out), lines[:1])
    assert [json.loads(line)["seq"] for line in out.read_text(encoding="utf-8").splitlines()] == [1, 2, 1]
    got: list[bytes] = []

    class Collector(socketserver.BaseRequestHandler):
        def handle(self):
            data = b""
            while chunk := self.request.recv(65536):
                data += chunk
            got.append(data)

    with socketserver.TCPServer(("127.0.0.1", 0), Collector) as server:
        thread = threading.Thread(target=server.handle_request, daemon=True)
        thread.start()
        records_out.send_syslog(Syslog("127.0.0.1", server.server_address[1], "tcp", "local3"), lines)
        thread.join(5)
    frames, data = [], got[0]
    while data:  # RFC 6587's octet counting
        length, _, rest = data.partition(b" ")
        frames.append(rest[:int(length)])
        data = rest[int(length):]
    assert len(frames) == 2
    head, _, message = frames[0].partition(b"\xef\xbb\xbf")
    assert head.startswith(b"<158>1 ") and b" - bounded-response - audit " in head  # local3 (19) * 8 + info (6)
    assert b'[bra@32473 system="signin" stream="ab12cd34" seq="1"]' in head
    assert json.loads(message)["digest"] == lines[0]["digest"]
    # Over UDP a line longer than 8 KiB goes as its stub, with its chain.
    long = Forwarder.chained({"seq": 3, "stream": "ab12cd34", "type": "incident", "record": {"x": "y" * 9000}},
                             chain.GENESIS)
    stub = records_out.syslog_message(long, "local0", limit=records_out.UDP_LIMIT)
    assert len(stub) < records_out.UDP_LIMIT
    cut = json.loads(stub.partition(b"\xef\xbb\xbf")[2])
    assert cut["cut"] is True and cut["digest"] == long["digest"] and "record" not in cut
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sink:
        sink.bind(("127.0.0.1", 0))
        sink.settimeout(5)
        records_out.send_syslog(Syslog("127.0.0.1", sink.getsockname()[1], "udp", "local0"), [long])
        assert json.loads(sink.recv(65536).partition(b"\xef\xbb\xbf")[2])["cut"] is True
