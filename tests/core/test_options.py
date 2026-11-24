"""The Response agent's own options (Q13, decision D35), on a real dashboard over the sign-in system.

Response may propose an option it made itself: steps of declared operations (now, after an earlier
step, or only if the activity goes on), with operations no connector declares as recommendations.
Such an option needs the operator's approval the first time, even where a step could run alone; it
is saved as a draft; its later steps are proposed again from fresh evidence; a person may pin it as
a listed option.
"""

from __future__ import annotations

import hashlib
import json
import shutil

import pytest

from integrations.contract.manifest import load, load_options, validate_options
from dashboard import tick
from signin_dashboard import analyze, ATTACKER, MANIFESTS
from signin_dashboard import s  # noqa: F401 - a fixture

STEP_ONE = {"operation": "rate_limit_logins", "target": ATTACKER, "parameters": [], "duration_seconds": None,
            "when": "now", "within_seconds": None}
STEP_TWO = {"operation": "disable_account", "target": "dana", "parameters": [], "duration_seconds": None,
            "when": "if_continues", "within_seconds": 120}
MFA = {"operation": "require_mfa", "target": "dana", "why": "A second factor would stop password guessing."}


def approve_in_slot(s):
    made = s.browser.get("/api/response").json()["proposal"]
    reply = s.browser.post("/api/response/review", json={**{key: made[key] for key in ("proposal_id", "action",
                                                                                          "target")},
                                                         "choice": "approve", "execute": True})
    assert reply.status_code == 200, reply.text
    s.browser.portal.call(lambda: s.app.state.executor_task)
    tick(s.browser, s.app)  # the watch's next scan, two seconds later in real time
    return made


def test_an_own_plan_needs_approval_first_and_goes_on_only_if_the_activity_does(s, tmp_path, monkeypatch):
    drafts = tmp_path / "options.draft.json"
    monkeypatch.setattr(type(s.app.state.dashboard), "draft_options_path", lambda self: drafts)
    tick(s.browser, s.app)
    s.choice.update(action="rate_limit_logins", target=ATTACKER, option="own", steps=[STEP_ONE, STEP_TWO],
                    recommendations=[MFA])
    s.system.failures(ATTACKER, 6)
    analyze(s)
    made = s.browser.get("/api/response").json()["proposal"]
    # A rate limit alone would run automatically; as the first step of Response's own plan it waits.
    assert made["option"] == "own" and made["gate"]["outcome"] == "approval", made["gate"]
    assert any("made itself" in reason for reason in made["gate"]["reasons"]) and s.system.limits == {}
    assert [(item["operation"], item["state"]) for item in s.app.state.store.requests(("recommendation",))] == [
        ("require_mfa", "recommendation")]
    saved = json.loads(drafts.read_text(encoding="utf-8"))["options"]
    assert [[step["operation"] for step in item["steps"]] for item in saved] == [["rate_limit_logins", "disable_account"]]
    assert "target" not in saved[0]["steps"][0]  # a draft keeps no target: each run's evidence names it
    approve_in_slot(s)
    assert s.system.limits == {ATTACKER: 3}
    plan = s.browser.get("/api/overview").json()["inbox"]["plan"]
    assert (plan["step"], plan["operation"], plan["target"], plan["when"]) == ("2 of 2", "disable_account", "dana",
                                                                               "if_continues")
    # The activity goes on: a new flag, a new analysis from fresh evidence, and Response proposes the
    # plan's next step, which still needs approval (the option is Response's own).
    s.choice.clear()
    s.choice.update(follow_plan=True)
    s.system.failures(ATTACKER, 65)
    analyze(s)
    step = s.browser.get("/api/response").json()["proposal"]
    assert (step["action"], step["target"], step["step"], step["plan_id"]) == ("disable_account", "dana", 2,
                                                                              made["action_id"])
    assert step["gate"]["outcome"] == "approval"
    approve_in_slot(s)
    assert s.system.disabled == {"dana"}
    assert s.browser.get("/api/overview").json()["inbox"]["plan"] is None  # the plan is done


def test_a_plan_whose_activity_stops_ends(s):
    tick(s.browser, s.app)
    s.choice.update(option="own", steps=[STEP_ONE, STEP_TWO])
    s.system.failures(ATTACKER, 6)
    analyze(s)
    approve_in_slot(s)
    dashboard = s.app.state.dashboard
    assert dashboard.plan_progress["next"] == 2
    dashboard.plan_progress["deadline"] = "2000-01-01T00:00:00+00:00"  # the 120 seconds passed quietly
    assert s.browser.get("/api/overview").json()["inbox"]["plan"] is None and dashboard.plan_progress is None


@pytest.mark.parametrize("steps,recommendations", [
    ([STEP_ONE, {**STEP_TWO, "operation": "require_mfa"}], []),           # an undeclared operation is no step
    ([STEP_ONE, {**STEP_TWO, "target": "erin"}], []),                     # a target the evidence doesn't name
    ([STEP_ONE, {**STEP_TWO, "when": "now"}], []),                        # only the first step runs now
    ([STEP_ONE, {**STEP_TWO, "within_seconds": None}], []),               # if_continues names its time
    ([{**STEP_ONE, "target": "198.51.100.99"}], []),                      # the first step is the proposal itself
    ([STEP_ONE], [{"operation": "disable_account", "target": "dana", "why": "x"}]),  # declared: not a recommendation
])
def test_a_malformed_own_option_is_refused(s, steps, recommendations):
    tick(s.browser, s.app)
    s.choice.update(option="own", steps=steps, recommendations=recommendations)
    s.system.failures(ATTACKER, 6)
    analyze(s)
    held = s.browser.get("/api/response").json()  # trusted code answers instead, for approval (Z1a)
    assert held["proposal"]["fixed_order"] and held["proposal"]["steps"] == [] and s.system.limits == {}


def test_a_refused_step_names_the_targets_the_evidence_does(s):
    """Seen live twice: the refusal of a step's target didn't say which targets were possible."""
    tick(s.browser, s.app)
    s.choice.update(option="own", steps=[STEP_ONE, {**STEP_TWO, "target": "erin"}])
    s.system.failures(ATTACKER, 6)
    analyze(s)
    response = s.browser.get("/api/response").json()
    assert response["proposal"]["selected_by"] == "application"
    assert "Step 2's target must be one the evidence names for disable_account: dana" in response["message"]


def test_a_pinned_saved_option_is_listed_and_an_unpinned_one_never_is(tmp_path):
    folder = tmp_path / "manifests"
    shutil.copytree(MANIFESTS, folder)
    manifest = load("signin", folder)
    option = {"name": "opt-limit-then-disable", "reason": "Limit the client, then disable the account if it goes on.",
              "steps": [{"operation": "rate_limit_logins", "parameters": {"per_minute": 3}, "duration_seconds": 300,
                         "when": "now", "within_seconds": None},
                        {"operation": "disable_account", "parameters": {}, "duration_seconds": None,
                         "when": "if_continues", "within_seconds": 120}]}
    data = {"system": "signin", "reviewed_on": "2026-11-20", "options": [option]}
    assert validate_options(data, manifest) == [option]
    for bad in ({**data, "system": "other"}, {**data, "options": []},
                {**data, "options": [{**option, "steps": [{**option["steps"][0], "operation": "require_mfa"}]}]},
                {**data, "options": [{**option, "steps": [option["steps"][1]]}]}):
        with pytest.raises(ValueError):
            validate_options(bad, manifest)
    raw = (json.dumps(data, indent=2) + "\n").encode()
    (folder / "signin" / "options.json").write_bytes(raw)
    assert load_options(load("signin", folder))["status"] == "unpinned"  # beside the manifest, but not pinned
    lock = json.loads((folder / "lock.json").read_text(encoding="utf-8"))
    lock["systems"]["signin"]["options"] = hashlib.sha256(raw).hexdigest()
    (folder / "lock.json").write_text(json.dumps(lock, indent=2) + "\n", encoding="utf-8")
    pinned = load_options(load("signin", folder))
    assert pinned["status"] == "pinned" and pinned["options"] == [option]
