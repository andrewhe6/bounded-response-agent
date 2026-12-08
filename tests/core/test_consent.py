"""Synthetic or real, the owner's consent, and the authority a real system earns (REAL-1, D78): product/consent.py.

A system's standing caps the operator's mode. Synthetic data (a consent record that says so, or, with none, a manifest
that does) allows every mode. A real system observes only until its observation period is reviewed, then needs
approval for every control, and runs a kind automatically only after that kind's own opt-in, under limits stricter
than any shipped policy. A record edited by hand, copied, unsigned or unreadable, and a system nobody recorded,
observe only.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from product import aliases, autonomy, consent

NOW = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)
KEY = "ab" * 32


def at(days: float) -> str:
    return (NOW - timedelta(days=days)).isoformat(timespec="seconds")


def real_entry(*steps) -> dict:
    return {"kind": "real", "owner": "the shop's owner", "reads": "its access log",
            "steps": [{"step": "recorded", "at": at(10), "by": "person"}, *steps]}


def written(folder, entries: dict, *, sign: bool = True) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "lock.key").write_text(KEY + "\n", encoding="utf-8")
    signed = {system: {**entry, "signature": consent.sign(bytes.fromhex(KEY), system, entry) if sign else "0" * 64}
              for system, entry in entries.items()}
    (folder / consent.FILE).write_text(consent.serialize(signed), encoding="utf-8")


def standing(folder, system: str = "shop", lab_manifest: bool = False) -> consent.Standing:
    return consent.read(system, lab_manifest=lab_manifest, folder=folder)


def test_with_no_record_a_manifest_that_says_synthetic_allows_every_mode_and_any_other_observes(tmp_path):
    assert standing(tmp_path, lab_manifest=True) == consent.SYNTHETIC_STANDING
    unknown = standing(tmp_path)
    assert (unknown.kind, unknown.ceiling) == ("unknown", autonomy.OBSERVE)
    assert "bounded-agent consent shop" in unknown.reason
    assert consent.clamp(autonomy.ON, unknown) == autonomy.OBSERVE
    assert consent.next_step(unknown, "shop") == "bounded-agent consent shop"


def test_a_synthetic_record_allows_every_mode(tmp_path):
    written(tmp_path, {"shop": {"kind": "synthetic", "steps": [{"step": "recorded", "at": at(1), "by": "person"}]}})
    found = standing(tmp_path)
    assert found.synthetic and found.ceiling == autonomy.ON and consent.clamp(autonomy.ON, found) == autonomy.ON


def test_a_real_system_earns_its_authority_one_recorded_step_at_a_time(tmp_path):
    written(tmp_path, {"shop": real_entry()})
    observing = standing(tmp_path)
    assert (observing.kind, observing.ceiling, observing.owner) == ("real", autonomy.OBSERVE, "the shop's owner")
    assert consent.line(observing, NOW - timedelta(days=7)) == "real: observing, day 4 of 7"
    assert consent.line(observing, NOW).endswith("(ready for its review)")
    assert [mode for mode in autonomy.MODES if observing.allows(mode)] == [autonomy.OBSERVE]

    reviewed = {"step": "reviewed", "at": at(2), "by": "person", "changes": ["rate_limit_logins", "lift_login_limit"],
                "flags_reviewed": True, "drill": "shop_copy"}
    written(tmp_path, {"shop": real_entry(reviewed)})
    approving = standing(tmp_path)
    assert approving.ceiling == autonomy.OFF and approving.changes == {"rate_limit_logins", "lift_login_limit"}
    assert consent.clamp(autonomy.ON, approving) == autonomy.OFF  # the operator's switch stays capped
    assert consent.clamp(autonomy.OBSERVE, approving) == autonomy.OBSERVE  # and may always step down
    assert "automatic <kind>" in consent.next_step(approving, "shop")

    opted = {"step": "automatic", "at": at(1), "by": "person", "kind": "rate_limit"}
    written(tmp_path, {"shop": real_entry(reviewed, opted)})
    automatic = standing(tmp_path)
    assert automatic.ceiling == autonomy.ON and automatic.kinds == {"rate_limit"}
    assert consent.line(automatic) == "real: automatic only for rate_limit"

    # A later review replaces the earlier changes and the opt-ins made before it.
    again = {**reviewed, "at": at(0.5), "changes": []}
    written(tmp_path, {"shop": real_entry(reviewed, opted, again)})
    assert standing(tmp_path).ceiling == autonomy.OFF and standing(tmp_path).changes == frozenset()

    withdrawn = {"step": "withdrawn", "at": at(0.1), "by": "person"}
    written(tmp_path, {"shop": real_entry(reviewed, opted, withdrawn)})
    gone = standing(tmp_path)
    assert gone.ceiling == autonomy.OBSERVE and "withdrew" in gone.reason
    assert consent.line(gone) == "real: consent withdrawn, observes only"


@pytest.mark.parametrize("change", ["edited", "copied", "unsigned", "no key", "unreadable", "bad step", "out of order",
                                    "not ascii", "lone surrogate"])
def test_a_record_that_doesnt_verify_observes_only_even_with_a_synthetic_manifest(tmp_path, change):
    entry = {"kind": "synthetic", "steps": [{"step": "recorded", "at": at(1), "by": "person"}]}
    written(tmp_path, {"other" if change == "copied" else "shop": entry}, sign=change != "unsigned")
    data = json.loads((tmp_path / consent.FILE).read_text(encoding="utf-8"))
    if change == "edited":
        data["systems"]["shop"]["steps"][0]["by"] = "someone else"
    if change == "copied":
        data["systems"]["shop"] = data["systems"].pop("other")
    if change == "bad step":
        data["systems"]["shop"]["steps"].append({"step": "automatic", "at": at(0), "by": "x", "kind": "isolate_host"})
    if change in ("not ascii", "lone surrogate"):  # FINAL-08: refused like any other signature, never an error
        data["systems"]["shop"]["signature"] = "é" * 64 if change == "not ascii" else "\ud800" * 64
    if change == "out of order":
        data["systems"]["shop"] = real_entry({"step": "withdrawn", "at": at(20), "by": "x"})
        data["systems"]["shop"]["signature"] = consent.sign(bytes.fromhex(KEY), "shop", data["systems"]["shop"])
    (tmp_path / consent.FILE).write_text(json.dumps(data), encoding="utf-8")
    if change == "no key":
        (tmp_path / "lock.key").unlink()
    if change == "unreadable":
        (tmp_path / consent.FILE).write_text("{not json", encoding="utf-8")
    found = standing(tmp_path, lab_manifest=True)
    assert (found.kind, found.ceiling) == ("unknown", autonomy.OBSERVE), found


def test_a_real_system_using_a_manifest_that_says_synthetic_observes_only(tmp_path):
    written(tmp_path, {"shop": real_entry({"step": "reviewed", "at": at(2), "by": "p", "changes": [],
                                           "flags_reviewed": True})})
    found = standing(tmp_path, lab_manifest=True)
    assert found.ceiling == autonomy.OBSERVE and "says its data is synthetic" in found.reason


POLICY = {"id": "POL-SHOP", "allowed_actions": ["continue_monitoring", "rate_limit_logins", "lift_login_limit",
                                                 "disable_account", "enable_account"],
          "approval_required_for": ["rate_limit_logins", "lift_login_limit", "disable_account", "enable_account"],
          "autonomy": {"eligible_actions": ["rate_limit_logins"], "max_in_flight": 2, "max_per_window": 5,
                       "window_seconds": 900, "cooldown_seconds": 0, "review_due": "2027-05-20",
                       "contain_first_rules": ["R1"]},
          "limits": {"actions": {"rate_limit_logins": {"automatic": {"targets": ["198.51.100.0/24"],
                                                                     "max_duration_seconds": 300}}}}}
CONTROLS = ["rate_limit_logins", "lift_login_limit", "disable_account", "enable_account"]
KINDS = {"rate_limit_logins": "rate_limit", "disable_account": "disable_account"}


def test_a_real_systems_policy_allows_only_what_its_owner_agreed_and_never_more_than_real_limits():
    synthetic = consent.stricter(POLICY, consent.SYNTHETIC_STANDING, controls=CONTROLS, kind_of=KINDS.get)
    assert synthetic is POLICY
    approving = consent.Standing("real", autonomy.OFF, changes=frozenset({"rate_limit_logins", "lift_login_limit"}))
    tight = consent.stricter(POLICY, approving, controls=CONTROLS, kind_of=KINDS.get)
    assert tight["allowed_actions"] == POLICY["allowed_actions"]  # it still covers the registry
    assert tight["consented_actions"] == ["continue_monitoring", "rate_limit_logins", "lift_login_limit"]
    assert tight["autonomy"]["eligible_actions"] == []  # no kind opted in yet
    assert "contain_first_rules" not in tight["autonomy"] and autonomy.contain_rules(tight) == []
    assert (tight["autonomy"]["max_in_flight"], tight["autonomy"]["max_per_window"], tight["autonomy"]["window_seconds"],
            tight["autonomy"]["cooldown_seconds"]) == (1, 1, 3600, 600)
    assert tight["limits"]["actions"]["rate_limit_logins"]["automatic"]["max_duration_seconds"] == 120
    automatic = consent.Standing("real", autonomy.ON, changes=approving.changes, kinds=frozenset({"rate_limit"}))
    assert consent.stricter(POLICY, automatic, controls=CONTROLS, kind_of=KINDS.get)["autonomy"][
        "eligible_actions"] == ["rate_limit_logins"]
    observing = consent.Standing("real", autonomy.OBSERVE, changes=frozenset())
    assert consent.stricter(POLICY, observing, controls=CONTROLS, kind_of=KINDS.get)["consented_actions"] == [
        "continue_monitoring"]
    assert POLICY["autonomy"]["contain_first_rules"] == ["R1"]  # the reviewed policy itself is unchanged


def test_a_real_systems_evidence_reaches_a_hosted_model_aliased_and_redacted_and_a_local_one_aliased():
    hosted = SimpleNamespace(base_url="https://api.example.test/v1", aliases=False)
    local = SimpleNamespace(base_url="http://127.0.0.1:1234/v1", aliases=False)
    real = consent.Standing("real", autonomy.OBSERVE)
    assert consent.model_settings(hosted, consent.SYNTHETIC_STANDING) is hosted
    assert (consent.model_settings(hosted, real).aliases, consent.model_settings(hosted, real).redact) == (True, True)
    assert (consent.model_settings(local, real).aliases, consent.model_settings(local, real).redact) == (True, False)
    try:
        consent.serve(lambda: real)
        table = aliases.table(hosted)
        assert table is not None and table.redact
        consent.serve(lambda: consent.SYNTHETIC_STANDING)
        assert aliases.table(hosted) is None
        consent.serve(lambda: 1 / 0)  # a reader that fails: treated as real
        assert consent.served().ceiling == autonomy.OBSERVE and aliases.table(hosted).redact
    finally:
        consent.serve(None)
    assert aliases.table(hosted) is None


SYNTHETIC_STEP = {"step": "recorded", "at": at(1), "by": "person"}


@pytest.mark.parametrize("entry,why", [
    ([], "its fields aren't"),
    ({"kind": "synthetic", "steps": [SYNTHETIC_STEP], "signature": "x", "extra": 1}, "its fields aren't"),
    ({"kind": "synthetic", "owner": "o", "steps": [SYNTHETIC_STEP], "signature": "x"}, "one step and no owner"),
    ({"kind": "synthetic", "steps": "one", "signature": "x"}, "one step and no owner"),
    ({"kind": "real", "owner": "o", "reads": "", "steps": [SYNTHETIC_STEP], "signature": "x"}, "names its owner"),
    ({"kind": "lab", "steps": [SYNTHETIC_STEP], "signature": "x"}, "neither synthetic nor real"),
    ({"kind": "real", "owner": "o", "reads": "r", "steps": [], "signature": "x"}, "steps are missing"),
    ({"kind": "real", "owner": "o", "reads": "r", "steps": "x", "signature": "x"}, "steps are missing"),
    ({"kind": "synthetic", "steps": [{**SYNTHETIC_STEP, "at": 5}], "signature": "x"}, "isn't one consent writes"),
    ({"kind": "synthetic", "steps": [{**SYNTHETIC_STEP, "at": "yesterday"}], "signature": "x"}, "isn't one consent"),
    ({"kind": "synthetic", "steps": [{**SYNTHETIC_STEP, "at": "2026-12-01T00:00:00"}], "signature": "x"},
     "isn't one consent"),
    ({"kind": "synthetic", "steps": [{**SYNTHETIC_STEP, "by": ""}], "signature": "x"}, "isn't one consent"),
    ({"kind": "synthetic", "steps": [{"step": "recorded", "at": at(1)}], "signature": "x"}, "isn't one consent"),
    ({"kind": "synthetic", "steps": [{**SYNTHETIC_STEP, "step": "withdrawn"}], "signature": "x"}, "isn't one consent"),
    ({"kind": "real", "owner": "o", "reads": "r", "signature": "x",
      "steps": [SYNTHETIC_STEP, {"step": "reviewed", "at": at(0), "by": "p", "changes": ["a", "a"],
                                 "flags_reviewed": True}]}, "isn't one consent"),
    ({"kind": "synthetic", "steps": [SYNTHETIC_STEP], "signature": 7}, "isn't signed"),
    ({"kind": "synthetic", "steps": ["recorded"], "signature": "x"}, "isn't one consent"),
    ({"kind": "synthetic", "steps": [{**SYNTHETIC_STEP, "step": "erased"}], "signature": "x"}, "isn't one consent"),
    # REAL-2 (D79): a review that agrees to a change names the copy it was drilled on
    ({"kind": "real", "owner": "o", "reads": "r", "signature": "x",
      "steps": [SYNTHETIC_STEP, {"step": "reviewed", "at": at(0), "by": "p", "changes": ["a"], "flags_reviewed": True}]},
     "isn't one consent"),
    ({"kind": "real", "owner": "o", "reads": "r", "signature": "x",
      "steps": [SYNTHETIC_STEP, {"step": "reviewed", "at": at(0), "by": "p", "changes": ["a"], "flags_reviewed": True,
                                 "drill": "Not A System"}]}, "isn't one consent"),
])
def test_an_entry_consent_didnt_write_is_named_and_observes(entry, why):
    assert why in consent.shape(entry)
    found = consent.judge("shop", entry, bytes.fromhex(KEY), lab_manifest=True)
    assert (found.kind, found.ceiling) == ("unknown", autonomy.OBSERVE)


@pytest.mark.parametrize("content", [b"\xff\xfe", b"[]", b'{"consent_version": 2, "systems": {}}',
                                     b'{"consent_version": 1, "systems": []}', None, "large"])
def test_a_consent_file_that_cant_be_read_observes_only(tmp_path, content):
    if content is None:
        (tmp_path / consent.FILE).mkdir()
    else:
        (tmp_path / consent.FILE).write_bytes(b" " * (consent.MAX_BYTES + 1) if content == "large" else content)
    assert consent.load(tmp_path) is None and consent.raw(tmp_path) == {}
    assert standing(tmp_path, lab_manifest=True).ceiling == autonomy.OBSERVE
    assert consent.key(tmp_path) is None


def test_a_connector_without_a_standing_of_its_own_is_read_for_its_system(tmp_path, monkeypatch):
    monkeypatch.setenv("BRA_CONFIG_DIR", str(tmp_path))
    assert consent.of(SimpleNamespace(system="shop", synthetic_data=True)) == consent.SYNTHETIC_STANDING
    assert consent.of(SimpleNamespace(id="shop", standing=lambda: "not a standing")).ceiling == autonomy.OBSERVE
    assert consent.of(SimpleNamespace(standing=lambda: consent.SYNTHETIC_STANDING)) is consent.SYNTHETIC_STANDING


def test_a_policy_without_automatic_settings_or_limits_is_tightened_all_the_same():
    approving = consent.Standing("real", autonomy.OFF, changes=frozenset({"rate_limit_logins"}))
    bare = {"id": "POL", "allowed_actions": "not a list", "autonomy": {"eligible_actions": ["rate_limit_logins"]},
            "limits": {"actions": {"rate_limit_logins": {"approval": {}}, "x": "odd"}}}
    tight = consent.stricter(bare, approving, controls=CONTROLS, kind_of=KINDS.get)
    assert tight["consented_actions"] == [] and tight["autonomy"]["max_in_flight"] == 1
    assert tight["autonomy"]["window_seconds"] == 3600 and tight["limits"] == bare["limits"]
    assert consent.stricter({"id": "POL", "allowed_actions": []}, approving, controls=CONTROLS, kind_of=KINDS.get) == {
        "id": "POL", "allowed_actions": [], "consented_actions": []}
    assert consent.stricter({"limits": []}, approving, controls=CONTROLS, kind_of=KINDS.get)["limits"] == []
    assert consent.stricter(None, approving, controls=CONTROLS, kind_of=KINDS.get) is None


@pytest.mark.parametrize("url,local", [("http://localhost:1234/v1", True), ("http://[::1]:8000", True),
                                       ("https://api.example.test", False), ("http://[::1", False), (None, False)])
def test_only_a_loopback_model_keeps_evidence_on_this_computer(url, local):
    assert consent.loopback(url) is local
