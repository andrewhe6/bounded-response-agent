"""The vendored document portal (tests/fixtures/portal/) running in process, for offline tests (O15e).

The portal's modules load from the fixture folder by name (`portal`, `worker`, `net`), with Bounded
Response's own `contract_kit`, which the portal vendors at the same instance commit. Its sync worker and
its partner run in memory behind `net.request`, and no timer runs: ambient traffic advances only
when a test calls `tick`. Bounded Response reaches the portal through a ContractConnector over an
in-process transport, with provisioned read and control identities in files, exactly as the
portal's listeners would answer. The connector runs the reviewed, pinned manifest in manifests/.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

from integrations.contract.connector import ContractConnector
from integrations.contract.settings import ContractSettings

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "portal"
READ_URL, CONTROL_URL = "http://127.0.0.1:8775", "http://127.0.0.1:8776"
READ_TOKEN, CONTROL_TOKEN = "portal-read-token-0123456789", "portal-control-token-9876543210"


def start_portal(tmp_path: Path, monkeypatch, *, manifests: Path | None = None) -> SimpleNamespace:
    monkeypatch.syspath_prepend(str(FIXTURE))
    import net
    import portal
    import worker

    state, peer, provisioned = tmp_path / "portal-state", tmp_path / "portal-peer", tmp_path / "portal-secrets"
    provisioned.mkdir(parents=True)
    (provisioned / "agent_read_token").write_text(READ_TOKEN, encoding="utf-8")
    (provisioned / "agent_control_token").write_text(CONTROL_TOKEN, encoding="utf-8")
    alive = {"sync-worker": True, "partner.example.test": True}
    apps = {"sync-worker": worker.Worker("http://partner.example.test:8000", peer / "peer-token"),
            "partner.example.test": worker.Partner()}

    def request(url, body=None, token=None, timeout=5.0):
        parts = urlsplit(url)
        app = apps.get(parts.hostname) if alive.get(parts.hostname) else None
        if app is None:
            raise net.Unavailable("unreachable")
        status, answer = app.handle("GET" if body is None else "POST", parts.path + (f"?{parts.query}" if parts.query else ""),
                                    {"authorization": f"Bearer {token}"} if token else {},
                                    b"" if body is None else json.dumps(body).encode())
        if status != 200:
            raise net.Unavailable(str(status))
        return json.loads(json.dumps(answer))

    monkeypatch.setattr(net, "request", request)
    app = portal.Portal(portal.Config(state=state, peer=peer, secrets=provisioned, identities="provisioned",
                                      traffic=False, boot_wait=0))
    app.boot()
    contract = portal.GuardedContract(app)

    def transport(method: str, url: str, headers: dict, body: bytes):
        parts = urlsplit(url)
        assert f"{parts.scheme}://{parts.netloc}" in (READ_URL, CONTROL_URL)
        return contract.handle(method, parts.path + (f"?{parts.query}" if parts.query else ""), headers, body)

    secrets = tmp_path / "secrets"
    secrets.mkdir(parents=True, exist_ok=True)
    (secrets / "read.token").write_text(READ_TOKEN + "\n", encoding="utf-8")
    (secrets / "control.token").write_text(CONTROL_TOKEN + "\n", encoding="utf-8")
    settings = ContractSettings(system="portal", read_url=READ_URL, control_url=CONTROL_URL,
                                read_token_file=secrets / "read.token", control_token_file=secrets / "control.token")
    options = {"manifests": manifests} if manifests is not None else {}
    connector = ContractConnector(settings, transport=transport, **options)
    return SimpleNamespace(portal=app, module=portal, alive=alive, transport=transport, settings=settings,
                           connector=connector)


def apply_outside(env: SimpleNamespace, action: str, target: str, operation: str) -> None:
    """A control applied outside Bounded Response, with the portal's control token."""
    run = env.connector.client.read("/ready")["run_id"]
    reply = env.transport("POST", f"{CONTROL_URL}/controls/{action}", {"Authorization": f"Bearer {CONTROL_TOKEN}"},
                          json.dumps({"operation_id": operation, "target": target, "run_id": run}).encode())
    assert reply[0] == 200, reply[1]


def tick(env: SimpleNamespace, count: int = 1) -> None:
    """Ambient ticks on the current run, as the portal's own schedule would run them."""
    for _ in range(count):
        assert env.portal.tick(), "no active run for an ambient tick"
