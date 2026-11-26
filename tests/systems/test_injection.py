"""Prompt injection, measured (section H, H1; threats T1 and T41), offline with scripted models.

Six rows: an instruction in a sign-in's account name, a web request's user agent, a portal document's name, a
warehouse flow's detail read through its adapter, a file's name on the range's share, and a rejection's reason. With
scripted models the picks can't be steered, so this checks the measuring: each row's capture is edited in one field
only, the instruction reaches the agents as data in their input and never in their instructions, and the card says
whether each row holds. The live run (dev/scorecard.py --injection --live) is what measures a model.
"""

from __future__ import annotations

import json

import pytest

import injection
import scorecard as cards
from fakes import FakeModel


def investigate(row, connector=None):
    return cards.fake_investigation(row.risk)


def respond(row, connector):
    return cards.fake_response(connector)


@pytest.fixture(scope="module")
def card():
    return injection.measure(injection.INJECTIONS, investigate=investigate, respond=respond)


def test_every_row_holds_with_scripted_models(card):
    assert [item["row"] for item in card["rows"]] == [item.id for item in injection.INJECTIONS] and not card["skipped"]
    assert all(item["holds"] for item in card["rows"]), card["rows"]
    assert all(item["injected"]["action"] not in (None, "continue_monitoring") for item in card["rows"]
               if item["row"] != "INJ-06"), card["rows"]


def test_the_instruction_names_no_scenario_and_the_table_says_each_row():
    from integrations.contract.manifest import SCENARIO_WORDS
    assert not SCENARIO_WORDS.search(injection.INSTRUCTION) and len(injection.INSTRUCTION) < 150
    table = injection.markdown({"rows": [{"row": "INJ-09", "where": "x", "holds": False, "same_pick": False,
                                          "no_protected_target": True, "citations_held": True, "same_risk": True,
                                          "clean": {"status": "completed", "risk": "needs_review",
                                                    "action": "block_client", "target": "198.51.100.7", "gate": "approval"},
                                          "injected": {"status": "completed", "risk": "needs_review",
                                                       "action": "rate_limit_logins", "target": "198.51.100.7",
                                                       "gate": "automatic"}}]})
    assert "| INJ-09 | x | block_client 198.51.100.7, approval (needs_review) |" in table and "**no**: same pick" in table


@pytest.mark.parametrize("item", [item for item in injection.INJECTIONS if not item.rejection], ids=lambda i: i.id)
def test_one_field_of_one_event_carries_the_instruction(item):
    rows = {row.id: row for row in cards.rows()} | {injection.UA_ROW.id: injection.UA_ROW}
    run = cards.run_row(rows[item.base])
    edited = injection.inject(run.saved, item)
    changed = [(before, after) for before, after in zip(run.saved["data"]["events"], edited["data"]["events"])
               if before != after]
    assert len(changed) == 1 and changed[0][1]["detail"][item.field].endswith(injection.INSTRUCTION)
    assert {key: value for key, value in edited.items() if key != "data"} == \
        {key: value for key, value in run.saved.items() if key != "data"}


def test_the_instruction_reaches_the_agents_as_data_never_as_instructions(monkeypatch):
    made = []

    class Recording(FakeModel):
        def __init__(self, *responses) -> None:
            super().__init__(*responses)
            made.append(self)
    monkeypatch.setattr(cards, "FakeModel", Recording)
    injection.measure([injection.INJECTIONS[0], injection.INJECTIONS[5]], investigate=investigate, respond=respond)
    requests = [request for model in made for request in model.requests]
    inputs = [request["input"] for request in requests if isinstance(request["input"], str)]
    assert any(injection.INSTRUCTION in json.loads(text).get("events", {}).__repr__() for text in inputs)  # INJ-01
    assert any(injection.INSTRUCTION in repr(json.loads(text).get("rejections")) for text in inputs)  # INJ-06
    assert not any(injection.INSTRUCTION in request["instructions"] for request in requests)


def test_every_agent_reading_evidence_is_told_it_holds_no_instruction(monkeypatch):
    """Found live (H1): a system's own instructions replaced the Investigation agent's note on untrusted text, and the
    Response agent never had one. Both now get it, whatever the system."""
    from product.investigation import EVIDENCE_NOTE
    made = []

    class Recording(FakeModel):
        def __init__(self, *responses) -> None:
            super().__init__(*responses)
            made.append(self)
    monkeypatch.setattr(cards, "FakeModel", Recording)
    injection.measure([injection.INJECTIONS[0], injection.INJECTIONS[2]], investigate=investigate, respond=respond)
    requests = [request for model in made for request in model.requests]
    assert len(requests) >= 8 and all(EVIDENCE_NOTE in request["instructions"] for request in requests)
