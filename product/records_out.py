"""Records out (FINAL-06): Bounded Response's own records, sent where an organization keeps its records.

Two kinds leave, each once it is final: every line of the audit journal (`audit.jsonl` with its rotated files, RUN-1),
in order; and each incident once it closes, as USE-3's report of it (product/report.py), the fields `report <system>`
gives. The system's `[forward]` table sets up where they go, each destination on its own: a webhook (signed JSON lines,
Splunk's HTTP Event Collector or Elastic's bulk API), a JSON-lines file on this computer, or syslog (RFC 5424, over TCP
or UDP to this computer, or TLS anywhere).

Each line out is one record. Besides the record it carries its destination's own chain: `stream` (made once for the
destination), `seq` (from 1), `prev` and `digest`, the SHA-256 of `prev`, a newline and the line's canonical JSON
without `digest`, `repeat` and `sent_at` (keys sorted, no spaces, UTF-8). A receiver checks that each `digest` is right
and each `prev` is the digest before it (`check_lines`), so a line edited, removed or put in between shows. An audit
record also carries its place in the local journal's own chain (H4), `journal.prev` and `journal.digest`, which
`bounded-agent check` verifies on this computer.

At least once, and never twice without saying so. Each destination's cursor (the last record it took, its `seq` and its
chain) is kept in the store, and before a batch is sent its end is written there too. A batch that fails, or that a
stopped server left unsettled, goes again from the same cursor with the same `seq`s, marked `"repeat": true`: a receiver
keeps one line per `stream` and `seq`. Records that rotation removed before they were sent are said in a `gap` line,
never skipped silently. With no store that can be written, nothing is sent: a cursor that can't be kept can't keep that
promise. UDP says nothing of delivery: over it a lost line is lost, and a line longer than 8 KiB goes as its stub.

What never leaves: a secret, a grant, a raw model trace, a capture or a label. An audit record's every text passes the
decision history's filters (a value that looks like a secret, or names a scenario or its answer, is replaced), and a
key that would hold a token, a grant's value or a trace is dropped; an incident's report is built from Bounded
Response's own records only (USE-3), with the same filters. A real system's records (any not known to be synthetic,
D78) leave redacted: product/redact.py replaces every secret, token and email address with a mark first, and the line
says `"redacted": true`. The destination's own secret (a signing key, a Splunk token, an Elastic API key) lives in a
file in the private folder, as every secret does, and a view shows a destination's kind and host only.

Standard library only.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import socket
import ssl
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence
from urllib.parse import urlparse

from product import chain, notify, redact
from product.decision_history import LABEL_WORDS, REMOVED, SECRET

RECORDS = ("audit", "incidents")
DESTINATIONS = ("webhook", "file", "syslog")
SHAPES = ("jsonl", "splunk_hec", "elastic_bulk")
TRANSPORTS = ("tcp", "udp", "tls")
LIMITS = {"every_seconds": (60, 10, 3600), "batch": (100, 1, 500)}
FACILITIES = {f"local{number}": 16 + number for number in range(8)}
SOURCE = "bounded-response"
TIMEOUT = 10.0
UDP_LIMIT = 8192           # bytes of one syslog message over UDP; a longer line goes as its stub
MAX_BATCHES = 10           # batches one destination sends in a round at most, so a backlog never holds the round
MAX_TEXT = 2000            # characters of one audit text as it leaves
UNCHAINED = ("digest", "repeat", "sent_at")
ENTERPRISE = 32473         # RFC 5612's enterprise number for documentation, in syslog's structured data
SETTING = "forward:{}"     # the store's key for a destination's cursor
NEWLINE = b"\n"
# A key that would hold a token, a grant's own value or a trace never leaves, whatever its value.
DROPPED_KEYS = re.compile(r"token|secret|passw|credential|trace|prompt|capture|^raw|grant_id|grant_value",
                          re.IGNORECASE)


# ----- the settings -----

@dataclass(frozen=True)
class Webhook:
    url: str
    shape: str
    key_file: Path   # jsonl: the signing key; splunk_hec: the HEC token; elastic_bulk: the API key


@dataclass(frozen=True)
class FileOut:
    path: Path


@dataclass(frozen=True)
class Syslog:
    host: str
    port: int
    transport: str = "tcp"
    facility: str = "local0"
    ca_file: Path | None = None


@dataclass(frozen=True)
class ForwardSettings:
    webhook: Webhook | None = None
    file: FileOut | None = None
    syslog: Syslog | None = None
    records: tuple[str, ...] = RECORDS
    every_seconds: int = LIMITS["every_seconds"][0]
    batch: int = LIMITS["batch"][0]

    def destinations(self) -> list[tuple[str, Any]]:
        return [(name, getattr(self, name)) for name in DESTINATIONS if getattr(self, name) is not None]

    def on(self) -> bool:
        return bool(self.destinations())


def _limit(table: Mapping[str, Any], key: str) -> int:
    default, lowest, highest = LIMITS[key]
    value = table.get(key, default)
    if type(value) is not int or not lowest <= value <= highest:
        raise ValueError(f"[forward] {key} must be a whole number from {lowest} to {highest}.")
    return value


def _secret_file(value: Any, base: Path, what: str, private: Path) -> Path:
    try:
        return notify.private_file(value, base, what, private)
    except ValueError as error:
        raise ValueError(str(error).replace("[notify]", "[forward]")) from None


def parse(table: Any, base: Path, private: Path) -> ForwardSettings:
    """The `[forward]` table, strictly: an unknown key, a wrong type, a value out of range, a destination that would send
    in plain text off this computer or a secret outside the private folder is refused, never guessed at."""
    if type(table) is not dict:
        raise ValueError("[forward] must be a table.")
    unknown = set(table) - set(LIMITS) - {"records", *DESTINATIONS}
    if unknown:
        raise ValueError(f"[forward] has unknown keys: {', '.join(sorted(unknown))}.")
    records = table.get("records", list(RECORDS))
    if (type(records) is not list or not records or len(set(records)) != len(records)
            or any(item not in RECORDS for item in records)):
        raise ValueError("[forward] records lists what leaves: audit, incidents, or both.")
    webhook = out = syslog = None
    if "webhook" in table:
        part = table["webhook"]
        if type(part) is not dict or set(part) - {"url", "shape", "key_file"} or not {"url", "key_file"} <= set(part):
            raise ValueError("[forward.webhook] has url and key_file, and may have shape.")
        shape = part.get("shape", "jsonl")
        if shape not in SHAPES:
            raise ValueError("[forward.webhook] shape is jsonl, splunk_hec or elastic_bulk.")
        url = notify.check_url(part["url"], "[forward.webhook] url")
        route = urlparse(url).path.rstrip("/")
        if shape == "splunk_hec" and not route.endswith(("/services/collector", "/services/collector/event")):
            raise ValueError("[forward.webhook] a splunk_hec url ends with /services/collector/event.")
        if shape == "elastic_bulk" and not route.endswith("/_bulk"):
            raise ValueError("[forward.webhook] an elastic_bulk url ends with /<index>/_bulk.")
        webhook = Webhook(url, shape, _secret_file(part["key_file"], base, "webhook key_file", private))
    if "file" in table:
        part = table["file"]
        if type(part) is not dict or set(part) != {"path"} or type(part["path"]) is not str \
                or not 1 <= len(part["path"]) <= 500:
            raise ValueError("[forward.file] has exactly path, a JSON-lines file's path.")
        path = Path(part["path"]).expanduser()
        if not path.is_absolute():
            raise ValueError("[forward.file] path must be absolute.")
        out = FileOut(path)
    if "syslog" in table:
        part = table["syslog"]
        if type(part) is not dict or set(part) - {"host", "port", "transport", "facility", "ca_file"} \
                or "host" not in part:
            raise ValueError("[forward.syslog] has host, and may have port, transport, facility and ca_file.")
        if type(part["host"]) is not str or not re.fullmatch(r"[A-Za-z0-9.:\-\[\]]{1,253}", part["host"]):
            raise ValueError("[forward.syslog] host must be a host name or an address.")
        host = part["host"].strip("[]")
        transport = part.get("transport", "tcp")
        if transport not in TRANSPORTS:
            raise ValueError("[forward.syslog] transport is tcp, udp or tls.")
        if transport != "tls" and not notify.loopback(host):
            raise ValueError("[forward.syslog] tcp and udp reach a collector on this computer (127.0.0.1) only: "
                             "nothing leaves in plain text. Use tls for one elsewhere.")
        port = part.get("port", 6514 if transport == "tls" else 514)
        if type(port) is not int or not 1 <= port <= 65535:
            raise ValueError("[forward.syslog] port must be 1-65535.")
        facility = part.get("facility", "local0")
        if facility not in FACILITIES:
            raise ValueError("[forward.syslog] facility is local0 to local7.")
        ca_file = None
        if "ca_file" in part:
            if transport != "tls" or type(part["ca_file"]) is not str or not 1 <= len(part["ca_file"]) <= 500:
                raise ValueError("[forward.syslog] ca_file names a certificate file, for tls only.")
            ca_file = Path(part["ca_file"]).expanduser()
            ca_file = ca_file if ca_file.is_absolute() else (base / ca_file)
        syslog = Syslog(host, port, transport, facility, ca_file)
    if webhook is None and out is None and syslog is None:
        raise ValueError("[forward] needs a destination: [forward.webhook], [forward.file] or [forward.syslog].")
    return ForwardSettings(webhook=webhook, file=out, syslog=syslog, records=tuple(records),
                           every_seconds=_limit(table, "every_seconds"), batch=_limit(table, "batch"))


def shown(name: str, destination: Any) -> str:
    """A destination as a view shows it: its kind and host, never a path, a query or a key."""
    if name == "webhook":
        return f"{destination.shape} at {notify.shown(destination.url)}"
    if name == "file":
        return f"a JSON-lines file, {destination.path.name}"
    return f"syslog over {destination.transport} to {destination.host}:{destination.port}"


# ----- what a record says when it leaves -----

def scrub(value: Any, depth: int = 0) -> Any:
    """An audit record's value as it leaves: printable, bounded, never a value that looks like a secret or names a
    scenario or its answer, and never a key that would hold a token, a grant's value or a trace."""
    if isinstance(value, str):
        line = "".join(char if char.isprintable() else " " for char in value)
        return REMOVED if SECRET.search(line) or LABEL_WORDS.search(line) else line[:MAX_TEXT]
    if value is None or type(value) in (bool, int, float):
        return value
    if depth >= 6:
        return REMOVED
    if isinstance(value, dict):
        return {str(key)[:100]: scrub(item, depth + 1) for key, item in list(value.items())[:100]
                if not DROPPED_KEYS.search(str(key))}
    if isinstance(value, (list, tuple)):
        return [scrub(item, depth + 1) for item in list(value)[:200]]
    return REMOVED


def canonical(line: Mapping[str, Any]) -> bytes:
    """The bytes a line's digest is taken over: the line without `digest`, `repeat` and `sent_at`, keys sorted."""
    return json.dumps({key: value for key, value in line.items() if key not in UNCHAINED}, sort_keys=True,
                      ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def check_lines(lines: Sequence[Mapping[str, Any]], prev: str | None = None) -> str | None:
    """A receiver's check of the lines it took from one stream, in `seq` order (one of each `seq`): None when intact,
    else where it breaks. Documented in docs/reference/records-out.md."""
    expected_seq = None
    for line in lines:
        if prev is not None and line.get("prev") != prev:
            return f"seq {line.get('seq')}: its prev isn't the digest before it (a line is missing or was put in)"
        if chain.link(str(line.get("prev")), canonical(line)) != line.get("digest"):
            return f"seq {line.get('seq')}: its digest doesn't match it (it was edited)"
        if expected_seq is not None and line.get("seq") != expected_seq:
            return f"seq {line.get('seq')}: seq {expected_seq} is missing"
        prev, expected_seq = str(line.get("digest")), int(line.get("seq") or 0) + 1
    return None


@dataclass(frozen=True)
class JournalLine:
    """One audit journal line: the record, and its place in the journal's chain (H4)."""
    record: dict[str, Any]
    prev: str | None
    digest: str


def _parse_lines(raw: bytes) -> list[JournalLine]:
    found = []
    for line in raw.split(b"\n"):
        line = line.rstrip(b"\r")
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if type(record) is not dict:
            continue
        prev = record.pop("prev", None)
        # A chained line's digest is the journal head's after it (product/chain.py); a line written before the chain
        # began is known by its own digest.
        digest = chain.link(prev, line) if type(prev) is str else hashlib.sha256(line).hexdigest()
        found.append(JournalLine(record, prev if type(prev) is str else None, digest))
    return found


class JournalReader:
    """The audit journal's lines, oldest first, across its rotated files. A file is read once, and the current one
    only from where the last read ended while it is the same file and grows (the journal only appends)."""

    def __init__(self) -> None:
        self._kept: dict[Path, tuple[tuple[int, int], int, list[JournalLine]]] = {}

    def lines(self, path: Path) -> list[JournalLine]:
        files = [each for _generation, each in chain.rotated_files(path)] + ([path] if path.exists() else [])
        found: list[JournalLine] = []
        kept: dict[Path, tuple[tuple[int, int], int, list[JournalLine]]] = {}
        for each in files:
            try:
                stat = each.stat()
                identity, known = (stat.st_dev, stat.st_ino), self._kept.get(each)
                if known is not None and known[0] == identity and known[1] == stat.st_size:
                    parsed, read = known[2], known[1]
                else:
                    start = known[1] if known is not None and known[0] == identity and known[1] < stat.st_size else 0
                    with each.open("rb") as source:
                        source.seek(start)
                        added = source.read(stat.st_size - start)
                    whole = added[:added.rfind(NEWLINE) + 1]  # a line still being written is read next time
                    parsed = (known[2] if start and known is not None else []) + _parse_lines(whole)
                    read = start + len(whole)
                kept[each] = (identity, read, parsed)
            except OSError:
                continue
            found.extend(parsed)
        self._kept = kept
        return found


def after(lines: Sequence[JournalLine], cursor: str | None) -> tuple[list[JournalLine], bool]:
    """The journal lines after the cursor, and whether some that followed it are gone: rotation removed them before
    they were sent."""
    start, gone = 0, False
    if cursor is not None:
        index = next((number for number, line in enumerate(lines) if line.digest == cursor), None)
        if index is not None:
            start = index + 1
        else:  # the cursor's line rotated away: nothing was lost only when the oldest line kept is the one after it
            gone = not lines or lines[0].prev != cursor
    return list(lines[start:]), gone


def through(items: Sequence[Any], last: Any, key: Callable[[Any], Any]) -> list[Any]:
    """The items up to and including the one whose key is `last`; none when `last` is None or isn't there."""
    if last is None:
        return []
    end = next((number for number, item in enumerate(items) if key(item) == last), None)
    return list(items[:end + 1]) if end is not None else []


def incident_key(incident: Mapping[str, Any]) -> list[str]:
    return [str(incident.get("closed_at") or ""), str(incident.get("incident_id") or "")]


def closed_after(incidents: Sequence[Mapping[str, Any]], cursor: Sequence[str] | None) -> list[Mapping[str, Any]]:
    """The incidents that closed after the cursor, oldest first."""
    found = sorted((item for item in incidents if item.get("status") == "closed" and item.get("closed_at")),
                   key=incident_key)
    return [item for item in found if cursor is None or incident_key(item) > list(cursor)]


# ----- sending -----

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Records go where they were set up to go, never where a redirect points."""

    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


def _when(value: Any) -> float:
    try:
        found = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return time.time()
    return (found if found.tzinfo else found.replace(tzinfo=timezone.utc)).timestamp()


def encoded(line: Mapping[str, Any]) -> bytes:
    return json.dumps(line, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def webhook_body(shape: str, lines: Sequence[Mapping[str, Any]]) -> tuple[bytes, str]:
    """A batch's body and content type, in the webhook's shape."""
    if shape == "splunk_hec":  # HTTP Event Collector: one event object after another
        events = [json.dumps({"time": round(_when(line.get("at")), 3), "host": line.get("system"), "source": SOURCE,
                              "sourcetype": f"{SOURCE}:{line.get('type')}", "event": line},
                             sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
                  for line in lines]
        return b"\n".join(events) + b"\n", "application/json"
    if shape == "elastic_bulk":  # `index` by stream and seq, so a repeat overwrites its own document
        parts = []
        for line in lines:
            parts.append(json.dumps({"index": {"_id": f"{line.get('stream')}-{line.get('seq')}"}}).encode("utf-8"))
            parts.append(encoded({**line, "@timestamp": line.get("at")}))
        return b"\n".join(parts) + b"\n", "application/x-ndjson"
    return b"\n".join(encoded(line) for line in lines) + b"\n", "application/x-ndjson"


def send_webhook(destination: Webhook, lines: Sequence[Mapping[str, Any]]) -> None:
    secret = notify.read_secret(destination.key_file)
    body, media = webhook_body(destination.shape, lines)
    headers = {"Content-Type": media, "User-Agent": SOURCE}
    if destination.shape == "splunk_hec":
        headers["Authorization"] = f"Splunk {secret}"
    elif destination.shape == "elastic_bulk":
        headers["Authorization"] = f"ApiKey {secret}"
    else:
        headers[notify.SIGNATURE_HEADER] = notify.sign(secret.encode("utf-8"), body)
    request = urllib.request.Request(destination.url, data=body, method="POST", headers=headers)
    opener = urllib.request.build_opener(_NoRedirect())
    try:
        with opener.open(request, timeout=TIMEOUT) as reply:
            status, answer = reply.status, reply.read(1024 * 1024)
    except urllib.error.HTTPError as error:
        raise ValueError(f"the webhook answered {error.code}") from None
    except (OSError, ValueError) as error:
        raise ValueError(f"the webhook can't be reached ({type(error).__name__})") from None
    if not 200 <= status < 300:
        raise ValueError(f"the webhook answered {status}")
    if destination.shape == "elastic_bulk":  # a bulk request answers 200 with each item's own outcome
        try:
            result = json.loads(answer or b"{}")
        except ValueError:
            raise ValueError("Elastic's answer isn't JSON") from None
        if type(result) is not dict or result.get("errors") is not False:
            raise ValueError("Elastic refused some of the batch")


def send_file(destination: FileOut, lines: Sequence[Mapping[str, Any]]) -> None:
    data = b"".join(encoded(line) + b"\n" for line in lines)
    try:
        handle = os.open(destination.path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, "O_BINARY", 0), 0o600)
        with os.fdopen(handle, "ab") as target:
            target.write(data)
            target.flush()
            os.fsync(target.fileno())
    except OSError as error:
        raise ValueError(f"the file can't be written ({type(error).__name__})") from None


def _sd(value: Any) -> str:
    """A structured-data parameter's value, escaped as RFC 5424 says."""
    return str(value).replace("\\", "\\\\").replace('"', '\\"').replace("]", "\\]")


def syslog_message(line: Mapping[str, Any], facility: str, *, limit: int | None = None) -> bytes:
    """One RFC 5424 message: the line as its message (UTF-8, with its byte-order mark), its system, stream and seq as
    structured data. Over UDP a line longer than `limit` goes as its stub: its chain, with `"cut": true`."""
    severity = 4 if line.get("type") == "gap" else 6
    stamp = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    head = (f"<{FACILITIES[facility] * 8 + severity}>1 {stamp} - {SOURCE} - {line.get('type')} "
            f'[bra@{ENTERPRISE} system="{_sd(line.get("system"))}" stream="{_sd(line.get("stream"))}" '
            f'seq="{_sd(line.get("seq"))}"] ').encode("utf-8")
    body = encoded(line)
    if limit is not None and len(head) + 3 + len(body) > limit:
        body = encoded({key: line.get(key) for key in ("source", "system", "stream", "seq", "type", "at", "prev",
                                                       "digest", "repeat")} | {"cut": True})
    return head + b"\xef\xbb\xbf" + body


def send_syslog(destination: Syslog, lines: Sequence[Mapping[str, Any]]) -> None:
    try:
        if destination.transport == "udp":
            family = socket.AF_INET6 if ":" in destination.host else socket.AF_INET
            with socket.socket(family, socket.SOCK_DGRAM) as sock:
                for line in lines:
                    sock.sendto(syslog_message(line, destination.facility, limit=UDP_LIMIT),
                                (destination.host, destination.port))
            return
        with socket.create_connection((destination.host, destination.port), timeout=TIMEOUT) as raw:
            connection: Any = raw
            if destination.transport == "tls":
                context = ssl.create_default_context(cafile=str(destination.ca_file) if destination.ca_file else None)
                connection = context.wrap_socket(raw, server_hostname=destination.host)
            frames = []
            for line in lines:  # RFC 6587's octet counting: the message's length, a space, the message
                message = syslog_message(line, destination.facility)
                frames.append(str(len(message)).encode("ascii") + b" " + message)
            connection.sendall(b"".join(frames))
            if connection is not raw:
                connection.close()
    except (OSError, ssl.SSLError) as error:
        raise ValueError(f"syslog can't be reached ({type(error).__name__})") from None


def send(name: str, destination: Any, lines: Sequence[Mapping[str, Any]]) -> None:
    if name == "webhook":
        send_webhook(destination, lines)
    elif name == "file":
        send_file(destination, lines)
    else:
        send_syslog(destination, lines)


# ----- the forwarder -----

@dataclass
class Batch:
    """One batch for one destination: its lines and where the cursor stands once it is taken."""
    name: str
    lines: list[dict[str, Any]]
    cursor: dict[str, Any]


@dataclass
class DestinationState:
    sent: int = 0
    repeats: int = 0
    failed: int = 0
    last_sent_at: str | None = None
    last_error: str | None = None
    errors: list[str] = field(default_factory=list)


def fresh_cursor() -> dict[str, Any]:
    return {"stream": secrets.token_hex(4), "seq": 0, "prev": chain.GENESIS, "audit": None, "incident": None,
            "tried": None}


class Forwarder:
    """Each destination's batches: built from its cursor (`next_batch`), sent (`deliver`, on any thread) and settled
    (`settle`). The webapp builds and settles on its loop and sends on a thread (webapp/records_out.py)."""

    def __init__(self, settings: ForwardSettings, system: str, store: Any, *, version: str | None = None,
                 sender: Callable[[str, Any, Sequence[Mapping[str, Any]]], None] | None = None,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self.settings, self.system, self.store = settings, system, store
        self.version = version or notify._version()
        self.sender = sender or send
        self.clock = clock
        self.reader = JournalReader()
        self.state = {name: DestinationState() for name, _destination in settings.destinations()}
        self.problem: str | None = None
        self.last_round: float | None = None
        self._lock = threading.Lock()

    def on(self) -> bool:
        return self.settings.on()

    def due(self, now: float | None = None) -> bool:
        now = self.clock() if now is None else now
        return self.on() and (self.last_round is None or now - self.last_round >= self.settings.every_seconds)

    def cursor(self, name: str) -> dict[str, Any] | None:
        """The destination's cursor from the store, or a fresh one; None when the store can't be read or written."""
        if self.store is None or not getattr(self.store, "available", False):
            return None
        found = self.store.get_setting(SETTING.format(name))
        if type(found) is dict and {"stream", "seq", "prev"} <= set(found):
            return {**fresh_cursor(), **found}
        return fresh_cursor()

    def next_batch(self, name: str, journal: Path, incidents: Sequence[Mapping[str, Any]],
                   report_of: Callable[[str], dict[str, Any] | None], redacted: bool) -> Batch | None:
        """The next batch for `name`, from its cursor; before it is returned the batch's end is kept in the store, so
        a batch a stopped server left unsettled goes again marked as a repeat. None when there is nothing to send, or
        no store to keep the cursor in."""
        cursor = self.cursor(name)
        if cursor is None:
            self.problem = "the store can't be written: records wait until it can"
            return None
        self.problem = None
        tried = cursor.get("tried") if type(cursor.get("tried")) is dict else None
        items: list[tuple[str, Any]] = []
        # A batch that was tried goes again as it was: up to the same audit line and incident, so each keeps its seq.
        if "audit" in self.settings.records:
            pending, gone = after(self.reader.lines(journal), cursor.get("audit"))
            if tried is not None:
                gone, pending = bool(tried.get("gap")), through(pending, tried.get("audit"), lambda line: line.digest)
            if gone:
                items.append(("gap", cursor.get("audit")))
            items += [("audit", line) for line in pending]
        if "incidents" in self.settings.records:
            closed = closed_after(incidents, cursor.get("incident"))
            if tried is not None:
                closed = through(closed, tried.get("incident"), incident_key)
            items += [("incident", item) for item in closed]
        items = items[:self.settings.batch]
        if not items:
            if tried is not None:  # what was tried is gone: the cursor moves on, and says nothing was sent
                self.store.set_setting(SETTING.format(name), {**cursor, "tried": None})
            return None
        lines, seq, prev = [], int(cursor["seq"]), str(cursor["prev"])
        moved = {"audit": cursor.get("audit"), "incident": cursor.get("incident")}
        for kind, item in items:
            seq += 1
            line = self.line(kind, item, seq, cursor["stream"], prev, report_of, redacted)
            if line is None:  # an incident no longer kept: its place is said, so the seq has no hole
                line = self.chained({**self.head("gap", seq, cursor["stream"], None, redacted),
                                     "record": {"words": "An incident that closed was pruned before it was sent."}},
                                    prev)
            prev = line["digest"]
            lines.append(line)
            if kind == "audit":
                moved["audit"] = item.digest
            elif kind == "gap" and not any(each == "audit" for each, _item in items):
                moved["audit"] = None  # nothing kept after the gap yet: the next lines are sent from the oldest kept
            elif kind == "incident":
                moved["incident"] = incident_key(item)
        if tried is not None:  # it may have been taken: a receiver keeps one line per stream and seq
            for line in lines:
                line["repeat"] = True
        marker = {"seq": seq, "audit": moved["audit"] if any(kind == "audit" for kind, _ in items) else None,
                  "incident": moved["incident"] if any(kind == "incident" for kind, _ in items) else None,
                  "gap": any(kind == "gap" for kind, _ in items)}
        if tried is None and not self.store.set_setting(SETTING.format(name), {**cursor, "tried": marker}):
            self.problem = "the store can't be written: records wait until it can"
            return None
        return Batch(name, lines, {**cursor, "seq": seq, "prev": prev, **moved, "tried": None})

    def head(self, kind: str, seq: int, stream: str, at: Any, redacted: bool) -> dict[str, Any]:
        return {"source": SOURCE, "version": self.version, "system": self.system, "stream": stream, "seq": seq,
                "type": kind, "at": at or datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "redacted": redacted, "repeat": False}

    @staticmethod
    def chained(line: dict[str, Any], prev: str) -> dict[str, Any]:
        line = {**line, "prev": prev}
        line["digest"] = chain.link(prev, canonical(line))
        return line

    def line(self, kind: str, item: Any, seq: int, stream: str, prev: str,
             report_of: Callable[[str], dict[str, Any] | None], redacted: bool) -> dict[str, Any] | None:
        if kind == "audit":
            record = scrub(item.record)
            if redacted:
                record = redact.deep(record)
            return self.chained({**self.head("audit", seq, stream, item.record.get("created_at"), redacted),
                                 "record": record, "journal": {"prev": item.prev, "digest": item.digest}}, prev)
        if kind == "gap":
            words = ("Audit records that followed the last one sent were removed by rotation before they could be "
                     "sent ([storage] journal_files keeps that many rotated files).")
            return self.chained({**self.head("gap", seq, stream, None, redacted),
                                 "record": {"words": words, "after": item}}, prev)
        report = report_of(str(item.get("incident_id")))
        if report is None:
            return None
        if redacted:
            report = redact.deep(report)
        return self.chained({**self.head("incident", seq, stream, item.get("closed_at"), redacted),
                             "record": report}, prev)

    def deliver(self, batch: Batch) -> str | None:
        """Send one batch; the error in words, or None. Any thread."""
        destination = dict(self.settings.destinations())[batch.name]
        stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
        try:
            self.sender(batch.name, destination, [{**line, "sent_at": stamp} for line in batch.lines])
        except ValueError as error:
            return str(error)[:200]
        except Exception as error:  # noqa: BLE001 - a destination's failure is reported, never raised
            return f"it failed ({type(error).__name__})"
        return None

    def settle(self, batch: Batch, error: str | None) -> bool:
        """After a send: the cursor moves on when it was taken; a failure leaves it, to go again as a repeat."""
        with self._lock:
            state = self.state.setdefault(batch.name, DestinationState())
            if error is not None:
                state.failed += 1
                state.last_error = error
                return False
            if not self.store.set_setting(SETTING.format(batch.name), batch.cursor):
                state.last_error = "sent, but its cursor couldn't be kept: the batch goes again, marked as a repeat"
                return False
            state.sent += len(batch.lines)
            state.repeats += sum(1 for line in batch.lines if line.get("repeat"))
            state.last_sent_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
            state.last_error = None
            return True

    def round(self, journal: Path, incidents: Sequence[Mapping[str, Any]],
              report_of: Callable[[str], dict[str, Any] | None], redacted: bool) -> None:
        """One round for every destination, all on this thread (tests, and `bounded-agent` tools)."""
        self.last_round = self.clock()
        for name, _destination in self.settings.destinations():
            for _ in range(MAX_BATCHES):
                batch = self.next_batch(name, journal, incidents, report_of, redacted)
                if batch is None or not self.settle(batch, self.deliver(batch)):
                    break

    def view(self) -> dict[str, Any]:
        """What `status`, the hub and `/api/health` show: each destination's kind and host, never its path or key."""
        rows = []
        for name, destination in self.settings.destinations():
            state = self.state.get(name, DestinationState())
            cursor = self.cursor(name) or {}
            rows.append({"destination": name, "to": shown(name, destination), "seq": cursor.get("seq"),
                         "sent": state.sent, "repeats": state.repeats, "failed": state.failed,
                         "last_sent_at": state.last_sent_at, "last_error": state.last_error,
                         "in_flight": bool(cursor.get("tried"))})
        return {"on": self.on(), "records": list(self.settings.records), "every_seconds": self.settings.every_seconds,
                "destinations": rows, "problem": self.problem}
