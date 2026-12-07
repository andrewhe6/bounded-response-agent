"""Aliases, as a choice (section H, H2b; threat T51), offline.

With `aliases = true` in the model settings, what the model reads names no client address, account name or document
name: each is a stable alias for the run, and trusted code maps the reply back before any check. A reply naming an
alias the table never gave out is refused. On the range, a scripted model that sees only aliases proposes a rate
limit on `client-N`, and the limit lands on the real test client. Off by default.
"""

from __future__ import annotations

import json
import re
from dataclasses import replace

import pytest

import range_dashboard
from dashboard import tick
from fakes import FakeModel, final, proposal, settings
from product import aliases, investigation
from range_dashboard import r  # noqa: F401 - a fixture
from signin_dashboard import analyze
from webapp import deps


def test_values_are_learned_by_their_field_and_hidden_whole():
    table = aliases.Table()
    table.learn({"events": [{"detail": {"address": "198.51.100.7", "user": "dana", "file": "q3-forecast.xlsx",
                                        "host": "ws-4"}}, {"detail": {"address": "198.51.100.70", "by": "dana2"}}]})
    text = "dana2 and dana from 198.51.100.70 then 198.51.100.7 read q3-forecast.xlsx on ws-4 (198.51.100.7.)"
    hidden = table.hide(text)
    assert hidden == "account-2 and account-1 from client-2 then client-1 read document-1 on ws-4 (client-1.)"
    assert table.show(hidden) == text


def test_a_reply_that_names_an_alias_never_given_out_is_refused():
    table = aliases.Table()
    table.learn({"address": "198.51.100.7"})
    with pytest.raises(aliases.UnknownAlias, match="client-9"):
        table.show('{"target": "client-9"}')
    assert aliases.show("client-9 stays", None) == "client-9 stays"  # aliases off: nothing is mapped


def test_the_setting_is_off_by_default_and_must_be_true_or_false(tmp_path):
    key = tmp_path / "key.txt"
    key.write_text("synthetic-key\n", encoding="utf-8")
    body = (f'model = "m"\nbase_url = "https://gateway.example/v1"\napi_key_file = "{key.as_posix()}"\n'
            "max_tool_calls = 12\nmax_api_rounds = 8\nmax_output_tokens = 4000\n")
    (tmp_path / "a.toml").write_text(body, encoding="utf-8")
    assert investigation.load_settings(tmp_path / "a.toml").aliases is False
    (tmp_path / "b.toml").write_text(body + "aliases = true\n", encoding="utf-8")
    assert investigation.load_settings(tmp_path / "b.toml").aliases is True
    (tmp_path / "c.toml").write_text(body + 'aliases = "yes"\n', encoding="utf-8")
    with pytest.raises(ValueError, match="true or false"):
        investigation.load_settings(tmp_path / "c.toml")


class SeesAliases(FakeModel):
    """A Response model that reads its input and proposes a rate limit on the alias the first sign-in names."""

    seen: list[str] = []
    ACTIONS = ("block_client", "block_destination", "continue_monitoring", "disable_account", "end_sessions",
               "isolate_host", "purge_quarantined_file", "purge_sessions", "quarantine_file", "reset_credential", "revoke_key",
               "rotate_key")

    async def create(self, **request):
        self.requests.append(request)
        SeesAliases.seen.append(request["input"] if isinstance(request["input"], str) else json.dumps(request["input"]))
        data = json.loads(request["input"])
        if not data.get("task", "").startswith("Independently review"):
            return self.queue.pop(0)
        events = data["events"]["events"]
        alias = next(event["detail"]["address"] for event in events if event["event_type"] == "login")
        chosen = proposal(action="rate_limit_logins", target=alias,
                          event_ids=[event["event_id"] for event in events[-6:]],
                          reference_ids=["BASE-RANGE", "POL-RANGE-RESPONSE"])
        chosen.update(parameters=[], duration_seconds=None,
                      other_options=[{"action": other, "would_stop": "Synthetic", "why_not": f"Synthetic impact of {other}"}
                                    for other in self.ACTIONS])
        return final(chosen)


def test_the_model_reads_aliases_and_the_limit_lands_on_the_real_client(r, monkeypatch):
    SeesAliases.seen = []
    monkeypatch.setattr(deps, "load_settings", lambda: replace(settings(), aliases=True))
    monkeypatch.setattr(range_dashboard, "settings", lambda: replace(settings(), aliases=True))
    monkeypatch.setattr(range_dashboard, "FakeModel", SeesAliases)
    tick(r.browser, r.app)
    r.system.launch("T1110")
    attacker = next(event["detail"]["address"] for event in r.system.events() if event["event_type"] == "login")
    r.choice.update(action="rate_limit_logins", target="unused")
    overview = analyze(r)
    sent = "\n".join(SeesAliases.seen)
    assert SeesAliases.seen and attacker not in sent and not re.search(r"\bdana\b", sent)
    assert re.search(r"\bclient-\d+\b", sent) and re.search(r"\baccount-\d+\b", sent)
    made = r.browser.get("/api/response").json()["proposal"]
    assert (made["action"], made["target"]) == ("rate_limit_logins", attacker), made
    assert overview["execution"]["status"] == "verified" and r.system.limits == {attacker: 3}
