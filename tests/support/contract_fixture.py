"""The notes service (tests/support/notes_system.py) behind the contract connector, in process (O5).

`connected(tmp_path)` gives a notes system, its tokens in files, settings that name it, and a
`ContractConnector` over an in-process transport that hands each request to the system's
contract kit, exactly as its HTTP listener would. The manifest and reference are the test
fixtures' (tests/fixtures/manifests/notes/), pinned by their own lock.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

from integrations.contract.connector import ContractConnector
from integrations.contract.settings import ContractSettings
from notes_system import CONTROL_TOKEN, READ_TOKEN, NotesSystem

MANIFESTS = Path(__file__).resolve().parents[1] / "fixtures" / "manifests"
READ_URL, CONTROL_URL = "http://127.0.0.1:8790", "http://127.0.0.1:8791"


def transport_for(notes: NotesSystem):
    """A transport that answers from the system's contract kit, as its listeners would."""
    def call(method: str, url: str, headers: dict, body: bytes):
        parts = urlsplit(url)
        assert f"{parts.scheme}://{parts.netloc}" in (READ_URL, CONTROL_URL)
        target = parts.path + (f"?{parts.query}" if parts.query else "")
        return notes.contract.handle(method, target, headers, body)
    return call


def connected(tmp_path: Path, notes: NotesSystem | None = None, *, manifests: Path = MANIFESTS) -> SimpleNamespace:
    notes = notes or NotesSystem()
    secrets = tmp_path / "secrets"
    secrets.mkdir(parents=True, exist_ok=True)
    (secrets / "read.token").write_text(READ_TOKEN + "\n", encoding="utf-8")
    (secrets / "control.token").write_text(CONTROL_TOKEN + "\n", encoding="utf-8")
    settings = ContractSettings(system="notes", read_url=READ_URL, control_url=CONTROL_URL,
                                read_token_file=secrets / "read.token", control_token_file=secrets / "control.token")
    connector = ContractConnector(settings, transport=transport_for(notes), manifests=manifests)
    return SimpleNamespace(notes=notes, settings=settings, connector=connector, secrets=secrets)
