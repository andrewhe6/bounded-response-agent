"""C6c: the operator may approve another eligible option; trusted code builds its proposal."""

import asyncio
import json

import pytest
from starlette.testclient import TestClient

import server
from integrations.warehouse import actions
from fakes import settings
from warehouse_reviews import audit, propose
from warehouse_reviews import review  # noqa: F401 - a fixture
from warehouse_lab import lab  # noqa: F401 - a fixture
from warehouse_e2e import propose as lab_propose, sent_controls
from webapp import deps
from integrations.warehouse import deps as warehouse_deps


def choose(browser, proposal, action):
    return browser.post("/api/response/choose", json={"proposal_id": proposal["proposal_id"], "action": action,
                                                      "target": actions.REGISTRY[action].target})


def test_operator_choice_builds_a_proposal_from_the_same_evidence(review):
    browser, app, reads, ref, journal = review
    propose(review, "block_one_destination")
    model = app.state.response_state["proposal"]
    reply = choose(browser, model, "restrict_network_flow")
    assert reply.status_code == 200, reply.text
    chosen = reply.json()["proposal"]
    assert chosen["proposal_id"] != model["proposal_id"] and chosen["replaces_proposal_id"] == model["proposal_id"]
    assert chosen["replaces_selected_by"] == "model"
    assert chosen["action"] == "restrict_network_flow" and chosen["target"] == actions.FLOW
    assert chosen["selected_by"] == "operator" and chosen["approval_required"] is True
    for key in ("run_id", "report_id", "evidence_digest", "policy_sha256", "policy_version", "event_sequence",
                "window_start", "window_end", "expires_at", "observed_comparison"):
        assert chosen[key] == model[key], key
    assert set(chosen["event_ids"]) <= set(chosen["observed_comparison"]["suspicious_request_ids"])
    assert {item["action"] for item in chosen["alternatives"]} == set(actions.REGISTRY[a].name
        for a in ("continue_monitoring", "block_one_destination", "disable_account", "activate_backup",
                  "isolate_workstation"))
    assert chosen["less_disruptive_eligible"] == []
    # SKILL-3: its rationale, other options and open questions are trusted code's, from the comparison, never the
    # replaced proposal's; the text fields are written from them.
    picked = next(item for item in chosen["observed_comparison"]["candidates"] if item["action"] == chosen["action"])
    assert chosen["rationale"]["stops"] == picked["could_stop"] != model["rationale"]["stops"]
    assert "Operator selected restrict_network_flow" in chosen["rationale"]["why_this_option"]
    assert {item["action"] for item in chosen["other_options"]} == {item["action"] for item in chosen["alternatives"]}
    assert "block_one_destination" in {item["action"] for item in chosen["other_options"]}
    assert chosen["open_questions"][0]["question"].startswith("No model weighed this option")
    assert chosen["reason"].startswith("Stops: ") and chosen["uncertainties"][0] == chosen["open_questions"][0]["question"]
    record = audit(journal)[-1]
    assert record["event_type"] == "warehouse_operator_selected" and record["subject_id"] == chosen["proposal_id"]
    assert json.loads(record["details"])["selected_by"] == "operator"
    # Nothing is approved yet; the old proposal is gone, and the new one needs the normal approval.
    assert app.state.grants._grants == {}
    assert browser.post("/api/response/review", json={"proposal_id": model["proposal_id"], "action": model["action"],
                                                      "target": model["target"], "choice": "approve"}).status_code == 409
    approved = browser.post("/api/response/review", json={"proposal_id": chosen["proposal_id"],
        "action": chosen["action"], "target": chosen["target"], "choice": "approve"})
    assert approved.status_code == 200, approved.text
    assert len(app.state.grants._grants) == 1
    details = json.loads(audit(journal)[-1]["details"])
    assert details["selected_by"] == "operator" and details["grant_issued"] is True


@pytest.mark.parametrize("action,why", [
    ("isolate_workstation", "rule C12: intake on the workstation"),
    ("continue_monitoring", "monitoring is a rejection, not a choice"),
    ("block_one_destination", "the model's own action"),
    ("unblock_one_destination", "a reversal is never a candidate"),
    ("revoke_credentials", "unregistered")])
def test_ineligible_choices_are_refused(review, action, why):
    browser, app, *_ = review
    propose(review, "block_one_destination")
    model = app.state.response_state["proposal"]
    target = actions.REGISTRY[action].target if action in actions.REGISTRY else "x"
    reply = browser.post("/api/response/choose", json={"proposal_id": model["proposal_id"], "action": action,
                                                           "target": target})
    assert reply.status_code == 409, why
    assert app.state.response_state["proposal"] is model


def test_choice_needs_the_exact_target_and_a_current_unreviewed_proposal(review):
    browser, app, reads, *_ = review
    propose(review, "block_one_destination")
    model = app.state.response_state["proposal"]
    wrong = browser.post("/api/response/choose", json={"proposal_id": model["proposal_id"],
                                                       "action": "disable_account", "target": "root"})
    assert wrong.status_code == 409
    assert browser.post("/api/response/choose", json={"proposal_id": model["proposal_id"]}).status_code == 400
    reads.rules["blocked"] = True  # the evidence changed
    assert choose(browser, model, "disable_account").status_code == 409
    assert app.state.response_state["proposal"] is model


def test_choice_after_monitoring_and_after_a_review(review):
    browser, app, *_ = review
    exact = propose(review, "continue_monitoring")
    model = app.state.response_state["proposal"]
    assert choose(browser, model, "disable_account").status_code == 200  # the model proposed monitoring
    chosen = app.state.response_state["proposal"]
    assert browser.post("/api/response/review", json={"proposal_id": chosen["proposal_id"], "action": chosen["action"],
        "target": chosen["target"], "choice": "reject"}).status_code == 200
    assert choose(browser, chosen, "restrict_network_flow").status_code == 409  # already reviewed
    assert app.state.grants._grants == {}
    assert exact["action"] == "continue_monitoring"


def test_an_operator_chosen_backup_then_isolation_runs_on_the_vendored_lab(lab, monkeypatch):
    """P2.7b's fourth run, offline: backup first, then isolation, both chosen by the operator."""
    def through_dashboard(action):
        proposal, report, evidence = asyncio.run(lab_propose(lab, "continue_monitoring"))
        from integrations.warehouse.executor import WarehouseExecutor
        from warehouse_grants import WarehouseGrantAuthority
        grants = WarehouseGrantAuthority()
        executor = WarehouseExecutor(grants, lab.transport, lab.journal)
        monkeypatch.setattr(deps, "grant_authority", lambda connector: grants)
        monkeypatch.setattr(warehouse_deps, "WarehouseExecutor", lambda *a, **k: executor)
        monkeypatch.setattr(deps, "RuntimeJournal", lambda: lab.journal)
        monkeypatch.setattr(warehouse_deps, "WarehouseResponseEvidence", lambda: evidence)
        monkeypatch.setattr(deps, "load_settings", settings)
        async def response(*_):
            return {"status": "completed", "message": "Reviewed", "proposal": proposal, "trace": [],
                    "api_rounds": 1, "model_tool_calls": 0, "model": "test"}
        monkeypatch.setattr(deps, "run_live_response", response)
        app = server.create_app()
        app.state.investigation_state.update(status="completed", mode="warehouse", report=report)
        with TestClient(app, base_url="http://127.0.0.1:8000") as browser:
            browser.headers["X-Dashboard-Token"] = app.state.dashboard_token
            assert browser.portal.call(app.state.response_only).status_code == 202
            browser.portal.call(lambda: app.state.response_task)
            chosen = choose(browser, proposal, action)
            assert chosen.status_code == 200, chosen.text
            p = chosen.json()["proposal"]
            assert browser.post("/api/response/review", json={"proposal_id": p["proposal_id"], "action": p["action"],
                "target": p["target"], "choice": "approve", "execute": True}).status_code == 200
            browser.portal.call(lambda: app.state.executor_task)
            return browser.get("/api/executor").json()
    assert through_dashboard("activate_backup")["status"] == "verified"
    result = through_dashboard("isolate_workstation")
    assert result["status"] == "verified", result
    assert result["result"]["control_took_effect"] is True and result["result"]["mission_requirements_met"] is True
    assert sent_controls(lab) == ["activate_backup", "isolate_workstation"]
    assert lab.labs["workstation"].backup and not lab.labs["workstation"].connected
