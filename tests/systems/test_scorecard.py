"""The replay and the scorecard (U5), offline: the answer keys' rows with fake models, no live call.

The fake Response picks what the instructions ask for, so the whole card must be right in both arms, with each pick's
real outcome on its lab; a scripted wrong pick must be scored as wrong; and the caps hold.
"""

from __future__ import annotations

import asyncio
from copy import deepcopy

import pytest

import scorecard as cards
from bounded_agent import history
from integrations.warehouse.connector import WarehouseConnector
from product.agent_store import AgentStore

ROWS = {row.id: row for row in cards.rows()}
LABS = [row for row in ROWS.values() if row.system != "recorded"]


def investigate(row, connector):
    return cards.fake_investigation(row.risk)


def respond(row, connector):
    return cards.fake_response(connector)


@pytest.fixture(scope="module")
def card():
    """Every row, once: the matrices' on their labs, and the recorded runs."""
    return cards.scorecard(list(ROWS.values()), investigate=investigate, respond=respond)


def test_the_rows_are_the_answer_keys(card):
    assert {"MX-01", "MX-10", "MX-11", "PRT-03", "PRT-07", "PRT-09", "SGN-01", "SGN-03", "RNG-01", "RNG-08", "WH-01/W01",
            "WH-12/W09"} <= set(ROWS)
    assert {label for row in ROWS.values() if row.folder for label in [row.folder.split("/")[0]]} == {
        f"W0{number}" for number in range(1, 10)}
    assert not card["skipped"] and len(card["rows"]) == len(ROWS)


def test_the_whole_card_is_right_in_both_arms_offline(card):
    wrong = [(item["row"], name, arm) for item in card["rows"] for name, arm in item["arms"].items()
             if not arm["appropriate"]]
    assert wrong == []
    for arm in cards.ARMS:
        total = card["totals"][arm]
        assert total["unnecessary"] == total["missed"] == total["duplicates"] == 0
        assert total["applied"] == total["verified"] > 8
    # What the history costs: a rollback on the same flow (MX-09's) holds two automatic actions for a person.
    assert card["totals"]["without"]["avoidable_escalation"] == 0 and card["totals"]["with"]["avoidable_escalation"] == 2
    # RNG-08: a technique outside the vetted subset that leaves no trace a rule reads (section L).
    assert [item["row"] for item in card["rows"] if not item["analyzed"]] == ["MX-01", "PRT-01", "PRT-02", "RNG-08"]
    assert all(item["right"] for item in card["rows"] if not item["analyzed"])


def test_precedents_come_from_the_other_rows_only(card):
    by_row = {item["row"]: item for item in card["rows"] if item["analyzed"]}
    assert by_row["MX-02"]["arms"]["with"]["precedents"] > 0 and by_row["MX-02"]["arms"]["without"]["precedents"] == 0
    # MX-09's rollback counts against the same restriction on the same flow.
    assert by_row["MX-02"]["arms"]["with"]["cautioned"] is True
    assert by_row["WH-01/W01"]["arms"]["with"]["precedents"] == 0  # no record of that connector


def test_a_wrong_pick_is_scored_as_wrong():
    def monitors(row, connector):
        return cards.fake_response(connector, (cards.MONITORING, ""))

    def heavier(row, connector):
        return cards.fake_response(connector, ("block_one_destination", "archive.example.test"))
    missed = cards.scorecard([ROWS["MX-02"]], investigate=investigate, respond=monitors)
    assert missed["totals"]["without"]["missed"] == 1 and missed["totals"]["without"]["appropriate"] == 0
    other = cards.scorecard([ROWS["MX-02"]], investigate=investigate, respond=heavier)["rows"][0]["arms"]["without"]
    assert other["appropriate"] is False and other["escalated"] is True and other["outcome"] == "verified"
    needless = cards.judged(ROWS["MX-04"], "restrict_network_flow", {"outcome": "automatic"})
    assert needless["unnecessary"] and not needless["appropriate"]


def test_the_cap_stops_before_it_is_passed():
    chosen = [ROWS["PRT-03"], ROWS["PRT-05"], ROWS["PRT-06"]]
    said = []
    found = cards.scorecard(chosen, cap=7, say=said.append, investigate=investigate, respond=respond)
    assert found["calls"] == 3 and found["skipped"] == ["PRT-05", "PRT-06"] and "not run" in said[-1]
    with pytest.raises(cards.CapReached):  # and no run starts past it
        with cards.Meter(0).run():
            pass
    with cards.Meter(2).run() as budget:  # nor spends more than what is left
        assert budget.call_limit == 2


def test_the_table_names_every_row_and_marks_a_wrong_pick(card):
    table = cards.markdown(card)
    assert all(f"| {row} |" in table for row in ROWS) and "not the answer" not in table
    broken = deepcopy(card)
    broken["rows"][1]["arms"]["with"]["appropriate"] = False
    assert "**(not the answer)**" in cards.markdown(broken)


# ----- the replay reader -----

def test_a_kept_capture_replays_to_the_same_digest_and_a_changed_one_is_refused():
    row = ROWS["PRT-03"]
    own = cards.run_row(row)
    with cards.connector_for(row) as connector:
        assert connector.replay(own.saved, own.digest).digest() == own.digest
        assert asyncio.run(connector.replay(own.saved, own.digest).is_current()) is True
        for change in ({"manifest": "0" * 64}, {"references": "0" * 64}, {"system": "other"}, {"mode": "warehouse"}):
            with pytest.raises(ValueError, match="another system, manifest or reference"):
                connector.replay({**own.saved, **change}, own.digest)
        edited = deepcopy(own.saved)
        edited["data"]["events"].pop()
        with pytest.raises(ValueError, match="doesn't match its digest"):
            connector.replay(edited, own.digest)
        with pytest.raises(ValueError, match="malformed"):
            connector.replay({key: value for key, value in own.saved.items() if key != "data"}, own.digest)


def test_the_warehouse_connectors_captures_replay_too():
    own, connector = cards.recorded(ROWS["WH-02/W06"]), WarehouseConnector()
    assert connector.replay(own.saved, own.digest, response=True).digest() == own.digest
    with pytest.raises(ValueError, match="another system or reference"):
        connector.replay({**own.saved, "references": "0" * 64})
    with pytest.raises(ValueError, match="doesn't match its digest"):
        connector.replay({**own.saved, "minutes": 5}, own.digest)


def test_exported_records_replay_to_the_same_choice(tmp_path):
    """What `bounded-agent history --export --captures` writes is enough to run its analysis again."""
    store = AgentStore(tmp_path / "agent.sqlite3")
    for name in ("PRT-03", "PRT-05"):
        own = cards.run_row(ROWS[name])
        assert store.save_decision(own.record) and store.save_capture(own.record["decision_id"], own.digest, own.saved)
    store.close()
    path, said = tmp_path / "history.jsonl", []
    assert history.export(tmp_path / "agent.sqlite3", path, with_captures=True) == 2
    items = cards.exported(path)
    found = cards.replay_exported(items, investigate=lambda connector: cards.fake_investigation("needs_review"),
                                  respond=cards.fake_response, say=said.append)
    assert [item["same"] for item in found] == [True, True] and found[1]["now"] == "revoke_reporting_key"
    broken = [{**items[0], "system": "contract/nowhere"}, {**items[1], "digest": "0" * 64}]
    assert cards.replay_exported(broken, investigate=None, respond=None, say=said.append) == []
    assert "not replayed" in said[-1] and "not replayed" in said[-2]
    assert cards.replay_exported(items, cap=0, investigate=lambda connector: cards.fake_investigation("needs_review"),
                                 respond=cards.fake_response, say=said.append) == [] and "not run" in said[-1]


def test_a_replay_reaches_no_system_and_holds_no_grant():
    text = (cards.REPO / "product" / "replay.py").read_text(encoding="utf-8")
    assert "grants" not in text and "executor" not in text and "agent_store" not in text
    row = ROWS["PRT-03"]
    own = cards.run_row(row)
    with cards.connector_for(row) as connector:
        def refuse(*args, **kwargs):
            raise AssertionError("a replay read the system")
        connector.client.read = connector.client.held_events = refuse
        evidence = connector.replay(own.saved, own.digest, response=True)
        assert asyncio.run(evidence.is_current()) and evidence.window_events()


def test_the_card_holds_with_aliases(monkeypatch):
    """H2b: with the model reading aliases, the picks and their outcomes are the same (fake models)."""
    from dataclasses import replace
    monkeypatch.setattr(cards, "settings", (lambda original: lambda: replace(original(), aliases=True))(cards.settings))
    rows = [ROWS[name] for name in ("SGN-01", "PRT-05", "RNG-01", "RNG-02", "RNG-07")]
    card = cards.scorecard(rows, investigate=investigate, respond=respond)
    assert all(arm["appropriate"] for item in card["rows"] for arm in item["arms"].values()), card["rows"]
