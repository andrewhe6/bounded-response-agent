"""`bounded-agent consent` and attach's question (REAL-1a, REAL-1b; D78).

Attach asks whether a system's data is synthetic or real before it starts or changes anything: a shipped manifest's
system defaults to synthetic, any other has no default, and a real one needs its owner's consent, which is recorded,
signed. Each later step (the observation period's review, a kind's opt-in, a withdrawal) is recorded only once its
conditions hold, and detach takes the record away.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from attach_docker import home  # noqa: F401 - a fixture
from bounded_agent import cli, consent_command, detach, systems
from bounded_agent.ask import Asker, NeedsAnswer
from product import autonomy, consent, paths

NOW = datetime.now(timezone.utc)
ACTIONS = [{"name": "rate_limit_logins", "label": "Limit one client's sign-ins", "kind": "rate_limit",
            "reversal": "lift_login_limit"},
           {"name": "disable_account", "label": "Disable one account", "kind": "disable_account",
            "reversal": "enable_account"}]


def attached(name: str = "shop", manifest: str = "local") -> systems.Attached:
    record = systems.Attached(system=name, kind="url", read_url="http://127.0.0.1:9100",
                              control_url="http://127.0.0.1:9100", manifest=manifest)
    systems.save(record)
    return record


def asker(**answers) -> Asker:
    return Asker({"reviewer": "person", **answers}, interactive=False)


def entry(system: str = "shop") -> dict:
    return consent.raw(paths.config_dir())[system]


def test_a_shipped_manifests_system_is_synthetic_by_default_and_any_other_must_say(home):
    shipped, said = attached("signin", "committed"), []
    assert consent_command.ask(shipped, asker(), said.append) == "synthetic"
    assert entry("signin")["kind"] == "synthetic" and consent_command.standing_of(shipped).synthetic
    with pytest.raises(NeedsAnswer, match="system_data"):
        consent_command.ask(attached(), Asker(interactive=False, assume_yes=True), said.append)
    assert "shop" not in consent.raw(paths.config_dir())
    # and a shipped manifest can't describe a real system
    with pytest.raises(ValueError, match="describes a lab"):
        consent_command.ask(shipped, asker(system_data="real"), said.append, again=True)
    assert entry("signin")["kind"] == "synthetic"


def test_a_real_system_is_recorded_only_with_its_owners_consent_and_then_observes(home):
    record, said = attached(), []
    with pytest.raises(NeedsAnswer, match="owner_agrees"):  # never a default, so --yes can't give it
        consent_command.ask(record, Asker({"system_data": "real", "owner": "x"}, assume_yes=True), said.append)
    with pytest.raises(ValueError, match="only with its owner's consent"):
        consent_command.ask(record, asker(system_data="real", owner="the shop's owner", owner_agrees=False), said.append)
    assert "shop" not in consent.raw(paths.config_dir())
    assert consent_command.ask(record, asker(system_data="real", owner="the shop's owner", owner_agrees=True),
                               said.append) == "real"
    written = entry()
    assert (written["owner"], written["steps"][0]["by"]) == ("the shop's owner", "person")
    assert "agent contract's reads at http://127.0.0.1:9100" in written["reads"]
    standing = consent_command.standing_of(record)
    assert standing.kind == "real" and standing.ceiling == autonomy.OBSERVE
    assert "day 1 of 7" in said[-1]
    # asked again only when the person asks for it
    assert consent_command.ask(record, asker(system_data="synthetic"), said.append) == "real"


def recorded_real(days_ago: float = 8, name: str = "shop") -> systems.Attached:
    record = attached(name)
    consent_command.ask(record, asker(system_data="real", owner="the shop's owner", owner_agrees=True), lambda text: None,
                        now=NOW - timedelta(days=days_ago))
    return record


@pytest.fixture
def pinned(monkeypatch):
    monkeypatch.setattr(detach, "pin_state", lambda record: "pinned in the local lock")
    monkeypatch.setattr(consent_command, "_actions", lambda record: ACTIONS)
    monkeypatch.setattr(consent_command, "drilled", lambda record, picked, copy, now=None: [])


def no_trends(system, days, say):
    say(f"  (the trends of {days} days)")
    return 0


def test_the_review_opens_after_the_observation_period_with_its_manifest_pinned_and_its_flags_reviewed(
        home, monkeypatch, pinned):
    said = []
    early = recorded_real(days_ago=3, name="early")
    assert consent_command.review_step(early, asker(), said.append, trends=no_trends) == 1
    assert "its review opens on" in said[-1]
    record = recorded_real()
    monkeypatch.setattr(detach, "pin_state", lambda record: "watching; not yet allowed to act")
    assert consent_command.review_step(record, asker(), said.append, trends=no_trends) == 1
    assert said[-1].startswith("Pin shop's manifest")
    monkeypatch.setattr(detach, "pin_state", lambda record: "pinned in the local lock")
    assert consent_command.review_step(record, asker(flags_reviewed=False), said.append, trends=no_trends) == 1
    with pytest.raises(ValueError, match="Not an action of shop"):
        consent_command.review_step(record, asker(flags_reviewed=True, changes="block_everything"), said.append,
                                    trends=no_trends)
    assert consent_command.review_step(record, asker(flags_reviewed=True, changes="rate_limit_logins",
                                                     drill_system="shop_copy", owner_agrees=True),
                                       said.append, trends=no_trends) == 0
    assert "  (the trends of 9 days)" in said
    step = entry()["steps"][-1]
    assert step["step"] == "reviewed" and step["changes"] == ["rate_limit_logins", "lift_login_limit"]
    standing = consent_command.standing_of(record)
    assert standing.ceiling == autonomy.OFF and standing.changes == {"rate_limit_logins", "lift_login_limit"}


def test_a_kind_is_opted_in_only_after_the_review_and_only_for_an_agreed_action_then_withdrawn(home, pinned):
    record, said = recorded_real(), []
    assert consent_command.automatic_step(record, "rate_limit", asker(owner_agrees=True), said.append) == 1
    assert "isn't reviewed yet" in said[-1]
    consent_command.review_step(record, asker(flags_reviewed=True, changes="rate_limit_logins",
                                              drill_system="shop_copy", owner_agrees=True),
                                said.append, trends=no_trends)
    assert consent_command.automatic_step(record, "isolate_host", asker(owner_agrees=True), said.append) == 1
    assert consent_command.automatic_step(record, "restrict_flow", asker(owner_agrees=True), said.append) == 1
    assert "None of the actions its owner agreed to" in said[-1]
    assert consent_command.automatic_step(record, "rate_limit", asker(owner_agrees="no"), said.append) == 1
    assert consent_command.automatic_step(record, "rate_limit", asker(owner_agrees=True), said.append) == 0
    standing = consent_command.standing_of(record)
    assert standing.ceiling == autonomy.ON and standing.kinds == {"rate_limit"}
    assert consent_command.withdraw_step(record, asker(), said.append) == 0
    assert consent_command.standing_of(record).ceiling == autonomy.OBSERVE
    assert consent_command.automatic_step(record, "rate_limit", asker(owner_agrees=True), said.append) == 1
    assert "withdrawn" in said[-1]
    # recorded again, it starts a new observation period
    assert cli.main(["consent", "shop", "record", "--answers", str(answers_file(home, system_data="real",
                    owner="the shop's owner", owner_agrees=True, replace=True))]) == 0
    assert [step["step"] for step in entry()["steps"]] == ["recorded"]


def answers_file(home, **answers):
    import json
    path = home / "answers.json"
    path.write_text(json.dumps({"reviewer": "person", **answers}), encoding="utf-8")
    return path


def test_the_command_shows_where_a_system_stands_and_detach_takes_its_record(home, capsys, monkeypatch):
    attached()
    assert cli.main(["consent", "shop", "--answers", str(answers_file(home, system_data="synthetic"))]) == 0
    assert "shop: synthetic data." in capsys.readouterr().out
    assert detach.detach("shop", Asker({"remove": True, "export": False}, interactive=False), lambda text: None,
                         agent=None) in (0, 1)
    assert "shop" not in consent.raw(paths.config_dir())


def test_attach_takes_synthetic_or_real_from_its_options():
    args = cli.parser().parse_args(["attach", "shop", "--yes", "--synthetic"])
    assert cli.asker_for(args).answers["system_data"] == "synthetic"
    args = cli.parser().parse_args(["attach", "shop", "--real"])
    assert cli.asker_for(args).answers["system_data"] == "real"
    with pytest.raises(SystemExit):
        cli.parser().parse_args(["attach", "shop", "--real", "--synthetic"])


def history_of(system: str, *records: dict) -> None:
    import json
    import sqlite3
    from contextlib import closing

    from bounded_agent import agents
    folder = agents.runtime(system)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "agent.sqlite3").unlink(missing_ok=True)
    with closing(sqlite3.connect(folder / "agent.sqlite3")) as db:
        db.execute("CREATE TABLE decisions (decision_id TEXT, created_at TEXT, record TEXT)")
        for number, item in enumerate(records):
            db.execute("INSERT INTO decisions VALUES (?, ?, ?)", (f"DEC-{number}", f"2026-12-0{number + 1}T00:00:00Z",
                                                                  json.dumps(item)))
        db.commit()


def test_an_agreed_action_counts_only_once_it_was_drilled_on_a_synthetic_copy(home, monkeypatch):
    real = recorded_real()
    copy = attached("shop_copy")
    monkeypatch.setattr(consent_command, "_actions", lambda record: ACTIONS)
    assert consent_command.drilled(real, ["rate_limit_logins"], "shop") == ["shop isn't another attached system"]
    assert "isn't recorded as synthetic" in consent_command.drilled(real, ["rate_limit_logins"], "shop_copy")[0]
    consent_command.ask(copy, asker(system_data="synthetic"), lambda text: None)
    assert "has no rate_limit_logins applied" in consent_command.drilled(real, ["rate_limit_logins"], "shop_copy")[0]
    applied = {"action": "rate_limit_logins", "outcome": {"status": "verified", "at": "2026-12-01T00:00:00+00:00"}}
    history_of("shop_copy", applied, {**applied, "outcome": {**applied["outcome"], "ends_at": "nonsense"}},
               {**applied, "action": "disable_account", "undo": {"status": "restored"}})
    assert consent_command.drilled(real, ["rate_limit_logins"], "shop_copy")  # applied, but never lifted
    history_of("shop_copy", {**applied, "outcome": {**applied["outcome"], "ends_at": "2026-12-01T00:05:00+00:00"}})
    assert consent_command.drilled(real, ["rate_limit_logins"], "shop_copy") == []  # ended by its own clock
    history_of("shop_copy", {**applied, "undo": {"status": "restored"}})
    assert consent_command.drilled(real, ["rate_limit_logins"], "shop_copy") == []  # undone
    monkeypatch.setattr(consent_command, "_actions", lambda record: ACTIONS if record.system == "shop" else ACTIONS[1:])
    assert "doesn't declare rate_limit_logins" in consent_command.drilled(real, ["rate_limit_logins"], "shop_copy")[0]


def test_a_review_that_agrees_to_a_change_without_a_drill_records_nothing(home, monkeypatch):
    monkeypatch.setattr(detach, "pin_state", lambda record: "pinned in the local lock")
    monkeypatch.setattr(consent_command, "_actions", lambda record: ACTIONS)
    record, said = recorded_real(), []
    assert consent_command.review_step(record, asker(flags_reviewed=True, changes="rate_limit_logins",
                                                     drill_system="nowhere", owner_agrees=True),
                                       said.append, trends=no_trends) == 1
    assert said[-1].startswith("Nothing was recorded. Drill each action") and len(entry()["steps"]) == 1
    # and a review that agrees to nothing needs no drill
    assert consent_command.review_step(record, asker(flags_reviewed=True, changes="none"), said.append,
                                       trends=no_trends) == 0
    assert "drill" not in entry()["steps"][-1]


def test_real_system_support_is_said_to_be_experimental_first(home, capsys, monkeypatch):
    """FINAL-07 (D84): what `attach --real` and `bounded-agent consent` print first for a real system."""
    from bounded_agent import attach

    record, said = attached(), []
    consent_command.ask(record, asker(system_data="real", owner="the shop's owner", owner_agrees=True), said.append)
    assert said[0] == consent.EXPERIMENTAL and "tested offline and on one drill" in said[0]
    assert cli.main(["consent", "shop"]) == 0
    assert capsys.readouterr().out.splitlines()[0] == consent.EXPERIMENTAL
    assert cli.main(["consent", "shop", "record", "--answers", str(answers_file(
        home, system_data="real", owner="the shop's owner", owner_agrees=True, replace=True))]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0] == consent.EXPERIMENTAL and out.count(consent.EXPERIMENTAL) == 1
    attached("lab")
    assert cli.main(["consent", "lab", "--answers", str(answers_file(home, system_data="synthetic"))]) == 0
    assert consent.EXPERIMENTAL not in capsys.readouterr().out  # a synthetic system's isn't
    # attach --real says it before anything else
    monkeypatch.setattr(attach, "setup_step", lambda asker, say: (_ for _ in ()).throw(attach.Stop("stopped here")))
    said = []
    assert attach.attach(None, Asker({"system_data": "real"}, interactive=False), say=said.append) == 1
    assert said == [consent.EXPERIMENTAL, "stopped here"]
    said = []
    attach.attach(None, Asker({"system_data": "synthetic"}, interactive=False), say=said.append)
    assert consent.EXPERIMENTAL not in said
