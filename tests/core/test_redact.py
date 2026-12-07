"""Redaction (REAL-1c, D78): what a hosted model, a report or an export reads of a real system's evidence.

Secrets, tokens and email addresses are replaced by marks that carry nothing of what they replaced; event IDs,
digests, addresses and hosts stay, and the aliases still map clients, accounts and documents back.
"""

from __future__ import annotations

import json

import pytest

from product import aliases, redact

SECRET, EMAIL = redact.SECRET_MARK, redact.EMAIL_MARK


@pytest.mark.parametrize("given,expected", [
    ("password=hunter22 user=dana", f"password={SECRET} user=dana"),
    ('{"api_key": "abc123secretvalue", "user": "dana"}', f'{{"api_key": "{SECRET}", "user": "dana"}}'),
    ('{\\"password\\": \\"x1y2z3\\"}', f'{{\\"password\\": \\"{SECRET}\\"}}'),
    ("GET /login?token=abc.def&next=/home", f"GET /login?token={SECRET}&next=/home"),
    ("session_id: 77aa88bb", f"session_id: {SECRET}"),
    ("mail dana.smith@example.com now", f"mail {EMAIL} now"),
    ("key AKIAABCDEFGHIJKLMNOP used", f"key {SECRET} used"),
    ("token ghp_" + "a" * 36, f"token {SECRET}"),
    ("eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0In0.abcdEFGH", SECRET),
    ("-----BEGIN RSA PRIVATE KEY-----\nMIIE\n-----END RSA PRIVATE KEY----- after", f"{SECRET} after"),
])
def test_secrets_tokens_and_email_addresses_are_replaced(given, expected):
    assert redact.text(given) == expected


def test_a_bearer_credential_leaves_nothing_of_itself():
    found = redact.text("Authorization: Bearer abcdefghijklmnop")
    assert "abcdefghijklmnop" not in found and SECRET in found


@pytest.mark.parametrize("kept", [
    "EVT-000123 from 198.51.100.7 to backup.example.test",
    "sha256 " + "0123456789abcdef" * 4,
    "auth failure for user root from 203.0.113.9",
    "tokens: 5",
    "a password spray: 40 accounts, one password each",
])
def test_what_the_analysis_needs_stays(kept):
    assert redact.text(kept) == kept


def test_deep_keeps_the_shape():
    value = {"events": [{"event_id": "EVT-1", "fields": {"email": "dana@example.com", "token": "t0k3n-value"}}],
             "count": 2, "ok": True}
    assert redact.deep(value) == {"events": [{"event_id": "EVT-1", "fields": {"email": EMAIL, "token": "t0k3n-value"}}],
                                  "count": 2, "ok": True}
    assert redact.text(json.dumps(value)).count(SECRET) == 1  # as JSON text, the token's value goes too


def test_a_model_reads_aliases_then_redaction_and_its_reply_maps_back_only_through_the_aliases():
    table = aliases.Table(redact=True)
    request = {"instructions": "unchanged", "input": json.dumps({"events": [
        {"event_id": "EVT-1", "user": "dana@example.com", "client": "198.51.100.7",
         "message": "login for dana@example.com with password=hunter22, cc ops@example.com"}]})}
    sent = aliases.hide_request(request, table)
    assert sent["instructions"] == "unchanged"
    text = sent["input"]
    assert "dana@example.com" not in text and "hunter22" not in text and "198.51.100.7" not in text
    assert "account-1" in text and "client-1" in text and EMAIL in text and SECRET in text and "EVT-1" in text
    assert table.show('{"target": "account-1"}') == '{"target": "dana@example.com"}'
