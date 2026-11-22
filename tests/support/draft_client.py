"""A contract client over the sign-in app, for drafting its manifest."""

from __future__ import annotations
from integrations.contract.settings import ContractSettings


def signin_client(tmp_path):
    """The vendored sign-in app (contract 1.2.0) behind a contract client, its reads open on loopback."""
    from urllib.parse import urlsplit

    from integrations.contract.client import ContractClient
    from signin_system import SignInSystem

    system = SignInSystem(read_token=None)

    def transport(method, url, headers, body):
        parts = urlsplit(url)
        return system.contract.handle(method, parts.path + (f"?{parts.query}" if parts.query else ""), headers, body)
    return ContractClient(ContractSettings("signin", "http://127.0.0.1:8780", "http://127.0.0.1:8780", None, None),
                          transport)
