"""The warehouse lab and its agent-contract adapter, both vendored and in process (O16b).

The lab (tests/fixtures/warehouse_lab/, lab 3.2.0) runs as tests/support/lab_fixture.py runs it, with its
scoped adapter identity in a file; the adapter (tests/fixtures/warehouse_adapter/, from the same lab
commit) reaches the coordinator through the lab's real request handler, so the scoped identity is
enforced as in Docker. Bounded Response reaches the adapter through a ContractConnector over an in-process
transport, with the reviewed, pinned manifest in manifests/warehouse/.
"""

from __future__ import annotations

import importlib.util
import io
import json
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

from integrations.contract.connector import ContractConnector
from integrations.contract.settings import ContractSettings
from lab_fixture import load_service, start_lab

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "warehouse_adapter"
READ_URL, CONTROL_URL = "http://127.0.0.1:8769", "http://127.0.0.1:8770"


def adapter_module():
    """The vendored adapter, under a name of its own (the template's adapter is another module)."""
    spec = importlib.util.spec_from_file_location("warehouse_contract_adapter", FIXTURE / "adapter.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class _Connection:
    def __init__(self, incoming: bytes) -> None:
        self.incoming, self.outgoing = io.BytesIO(incoming), bytearray()

    def makefile(self, *_args):
        return self.incoming

    def sendall(self, value: bytes) -> None:
        self.outgoing.extend(value)

    def settimeout(self, _seconds) -> None:
        pass


def start_adapted_lab(tmp_path: Path, monkeypatch) -> SimpleNamespace:
    service = load_service(monkeypatch)
    monkeypatch.setattr(service, "ADAPTER_TOKEN_PATH", tmp_path / "adapter-identity" / "adapter-token")
    service, labs, request = start_lab(tmp_path, monkeypatch)
    labs["orders"].first_run()
    module = adapter_module()

    def lab_call(url, body=None, token=None):
        """One request through the coordinator's real handler, as the adapter's HTTP would make it."""
        parts = urlsplit(url)
        payload = b"" if body is None else json.dumps(body).encode()
        target = parts.path + (f"?{parts.query}" if parts.query else "")
        head = f"{'GET' if body is None else 'POST'} {target} HTTP/1.0\r\nContent-Length: {len(payload)}\r\n"
        if token:
            head += f"Authorization: Bearer {token}\r\n"
        connection = _Connection(head.encode() + b"\r\n" + payload)
        service.handler(labs["orders"], parts.port == 8001)(connection, ("127.0.0.1", 1), None)
        raw_head, data = bytes(connection.outgoing).split(b"\r\n\r\n", 1)
        status, answer = int(raw_head.split(b" ")[1]), json.loads(data)
        if status != 200:
            raise module.LabError(status, answer.get("code", "unavailable") if type(answer) is dict else "unavailable")
        return answer

    monkeypatch.setattr(module, "lab_call", lab_call)
    adapter = module.Adapter("http://orders:8000", "http://orders:8001", service.ADAPTER_TOKEN_PATH,
                             tmp_path / "adapter-state")

    def transport(method: str, url: str, headers: dict, body: bytes):
        parts = urlsplit(url)
        assert f"{parts.scheme}://{parts.netloc}" in (READ_URL, CONTROL_URL)
        return adapter.handle(method, parts.path + (f"?{parts.query}" if parts.query else ""), headers, body)

    settings = ContractSettings(system="warehouse", read_url=READ_URL, control_url=CONTROL_URL, read_token_file=None,
                                control_token_file=tmp_path / "adapter-state" / "control-token")
    connector = ContractConnector(settings, transport=transport)
    return SimpleNamespace(service=service, labs=labs, request=request, adapter=adapter, module=module,
                           connector=connector, settings=settings)
