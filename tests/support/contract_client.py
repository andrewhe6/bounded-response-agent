"""A contract client over an in-process contract system."""

from __future__ import annotations
from urllib.parse import urlsplit
from integrations.contract.client import ContractClient
from integrations.contract.settings import ContractSettings
from notes_system import CONTROL_TOKEN, READ_TOKEN

READ_URL, CONTROL_URL = "http://127.0.0.1:8790", "http://127.0.0.1:8791"


def client_for(tmp_path, handle):
    secrets = tmp_path / "secrets"
    secrets.mkdir(exist_ok=True)
    (secrets / "read.token").write_text(READ_TOKEN + "\n", encoding="utf-8")
    (secrets / "control.token").write_text(CONTROL_TOKEN + "\n", encoding="utf-8")
    settings = ContractSettings(system="signin", read_url=READ_URL, control_url=CONTROL_URL,
                                read_token_file=secrets / "read.token", control_token_file=secrets / "control.token")

    def transport(method, url, headers, body):
        parts = urlsplit(url)
        return handle(method, parts.path + (f"?{parts.query}" if parts.query else ""), headers, body)
    return settings, ContractClient(settings, transport)
