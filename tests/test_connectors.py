"""The connector interface and registry (N2, decision D15), with the warehouse and a fake kiosk.

The kiosk (tests/fake_connector.py) shares no code with the warehouse; the generic grant authority,
the autonomy gate and the registry run over it unchanged.
"""

import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from fake_connector import FEED, PAUSE, POLICY, RESUME, KioskCatalog, KioskConnector, KioskSystem
from integrations.warehouse import actions
from integrations.warehouse.connector import WarehouseConnector
from product import autonomy, registry
from product.grants import GrantAuthority
from product.integration import Connector, Evidence, Executor, GrantChecks

NOW = datetime.now(timezone.utc)


@pytest.fixture
def kiosk_registered():
    registry.register("kiosk", "fake_connector:KioskConnector")
    yield
    registry.unregister("kiosk")


# ----- the interface and the registry -----

@pytest.mark.parametrize("connector", [WarehouseConnector(), KioskConnector()], ids=["warehouse", "kiosk"])
def test_each_connector_implements_the_interface(connector):
    assert isinstance(connector, Connector)
    assert isinstance(connector.grant_checks(), GrantChecks)
    assert isinstance(connector.executor(GrantAuthority(connector.grant_checks()), None), Executor)
    described = connector.describe()
    assert described["id"] == connector.id and described["status"] == "waiting for the first scan"


def test_the_kiosk_capture_is_evidence():
    evidence = asyncio.run(KioskConnector().capture(5))
    assert isinstance(evidence, Evidence) and evidence.mode == "kiosk" and len(evidence.digest()) == 64


def test_the_registry_builds_the_warehouse_by_default():
    assert registry.configured_name() == "warehouse"
    connector = registry.load()
    assert isinstance(connector, WarehouseConnector) and connector.catalog is actions
    assert "warehouse" in registry.names()


def test_the_registry_loads_a_registered_connector_by_name(kiosk_registered):
    connector = registry.load("kiosk")
    assert isinstance(connector, KioskConnector) and "kiosk" in registry.names()


def test_the_registry_refuses_unknown_names_bad_paths_and_replaced_built_ins():
    with pytest.raises(ValueError, match="Unknown connector"):
        registry.load("orders")
    for name, path in (("Kiosk", "fake_connector:KioskConnector"), ("kiosk", "fake_connector"),
                       ("kiosk", "fake connector:KioskConnector"), ("warehouse", "fake_connector:KioskConnector")):
        with pytest.raises(ValueError):
            registry.register(name, path)
    registry.unregister("warehouse")  # a built-in stays
    assert "warehouse" in registry.names()


def test_the_registry_checks_the_interface_and_the_id(kiosk_registered):
    registry.register("impostor", "fake_connector:KioskConnector")
    try:
        with pytest.raises(ValueError, match="reports the id"):
            registry.load("impostor")
    finally:
        registry.unregister("impostor")
    registry.register("broken", "fake_connector:KioskSystem")
    try:
        with pytest.raises(TypeError, match="does not implement"):
            registry.load("broken")
    finally:
        registry.unregister("broken")


# ----- the warehouse connector delegates to the warehouse modules -----

def test_the_warehouse_connector_classifies_and_describes():
    connector = WarehouseConnector()
    event = {"event_id": "evt-000003", "event_type": "network_connection", "source_asset": "gateway",
             "workstation_id": "workstation-07", "outcome": "observed",
             "detail": {"process": "warehouse-helper", "destination": "drop.example.test"}}
    rule, kind, summary = connector.classify(event, connector.baseline_view(connector.reviewed_baseline()))
    assert (rule, kind) == ("R2", "alert") and "drop.example.test" in summary
    described = connector.describe({"run_id": "a" * 24}, None)
    assert described["deployment"] == "a" * 24 and described["compatible"] and described["status"] == "connected"
    assert connector.describe(None, "incompatible")["compatible"] is False
    assert connector.flagged_rows([{"event": event, "rule": "R2"}]) == [
        {"event_id": "evt-000003", "rule": "R2", "host": "workstation-07", "destination": "drop.example.test"}]


def test_the_warehouse_connector_lists_restore_candidates_most_urgent_first():
    connector = WarehouseConnector()
    record = {"proposal_id": "DEC-1", "run_id": "r" * 24, "action": "restrict_network_flow", "target": actions.FLOW,
              "reversal": "allow_network_flow", "control_event_id": "evt-000010"}
    scan = {"run_id": "r" * 24, "sequence": 12, "applied": ["restrict_network_flow", "block_one_destination"],
            "service_down_event": "evt-000011", "outside_events": {"block_one_destination": "evt-000009"}}
    live = connector.live_executions(scan, [record])
    found = connector.restore_candidates(scan, live)
    assert [(item["kind"], item["origin"], item["action"]) for item in found] == [
        ("repair", "agent", "restart_order_service"), ("rollback", "agent", "allow_network_flow"),
        ("rollback", "outside", "unblock_one_destination")]
    gone = {**scan, "applied": [], "sequence": 12}
    assert connector.live_executions(gone, [record]) == []  # the scan saw the control removed


# ----- the core over the kiosk: grants, the gate and the executor -----

def proposal_for(evidence, **changes):
    entry = KioskCatalog.REGISTRY[PAUSE]
    return {"proposal_id": "DEC-K1", "mode": "kiosk", "action": PAUSE, "target": entry.target,
            "run_id": evidence.run_id, "evidence_digest": evidence.digest(),
            "expires_at": (datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat(), **changes}


def test_a_human_grant_over_the_kiosk_is_spent_once():
    async def scenario():
        connector = KioskConnector()
        connector.system.emit("login", "till-1", user="stranger")
        evidence = await connector.capture(5)
        proposal = proposal_for(evidence)
        report = {"mode": "kiosk", "run_id": evidence.run_id, "evidence_digest": evidence.digest()}
        grants = GrantAuthority(connector.grant_checks())
        grant = await grants.issue(proposal, report, evidence)
        executor = connector.executor(grants, None)
        first = await executor.execute(grant, proposal, report, evidence)
        replay = await executor.execute(grant, proposal, report, evidence)
        return connector, first, replay

    connector, first, replay = asyncio.run(scenario())
    assert first["status"] == "verified" and connector.system.paused and connector.system.writes == [PAUSE]
    assert replay["status"] == "denied" and connector.system.writes == [PAUSE]


def test_a_policy_grant_over_the_kiosk_needs_the_switch_and_an_eligible_action():
    async def scenario():
        connector = KioskConnector()
        evidence = await connector.capture(5)
        report = {"mode": "kiosk", "run_id": evidence.run_id, "evidence_digest": evidence.digest()}
        grants = GrantAuthority(connector.grant_checks())
        off = await grants.issue(proposal_for(evidence), report, evidence, kind="policy")
        grants.autonomy_allowed = lambda: True
        on = await grants.issue(proposal_for(evidence), report, evidence, kind="policy")
        held = grants.kind(on)
        grants.autonomy_allowed = lambda: False  # the kill switch, read again at consumption
        spent = await grants.consume(on, proposal_for(evidence), report, evidence)
        stale = await grants.issue(proposal_for(evidence, evidence_digest="0" * 64), report, evidence)
        return off, held, spent, stale

    off, held, spent, stale = asyncio.run(scenario())
    assert off is None and held == "policy" and spent is False and stale is None


def test_the_autonomy_gate_reads_the_kiosk_catalog():
    assert autonomy.eligible_actions(POLICY, KioskCatalog) == [PAUSE]
    assert autonomy.policy_refusal(RESUME, POLICY, NOW.date(), KioskCatalog).startswith(f"{RESUME} always needs")
    candidate = {"action": PAUSE, "target": FEED, "disruption_rank": 1, "preconditions_hold": True,
                 "failed_preconditions": [], "executable": True, "would_stop_observed_activity": True,
                 "leaves_open": []}
    result = autonomy.gate(
        mode=autonomy.ON, store_available=True, policy=POLICY, policy_pinned=True,
        proposal={"action": PAUSE, "observed_comparison": {"candidates": [candidate], "full_run_in_window": True,
                                                           "mission": {"mission_supported": True}}},
        report={"risk_level": "needs_review"}, current=True, executing=False, ledger=[], now=NOW,
        catalog=KioskCatalog)
    assert result["authorized"] is True


def test_the_kiosk_flags_and_restores_through_the_interface():
    connector = KioskConnector(KioskSystem())
    connector.system.emit("login", "till-1", user="clerk")
    connector.system.emit("login", "till-1", user="stranger")
    connector.system.emit("upload", "till-1", destination="paste.example.test")
    scan = connector.scanner().scan(connector.reader())
    view = connector.baseline_view(connector.reviewed_baseline())
    rules = [connector.classify(event, view) for event in scan["new"]]
    assert [rule[0] if rule else None for rule in rules] == [None, "K1", "K2"]
    record = {"proposal_id": "DEC-K1", "run_id": scan["run_id"], "action": PAUSE, "target": FEED,
              "reversal": RESUME, "control_event_id": "evt-000004"}
    connector.system.control(PAUSE)
    scan = {**connector.scanner().scan(connector.reader()), "applied": [PAUSE]}
    assert connector.restore_candidates(scan, connector.live_executions(scan, [record]))[0]["action"] == RESUME
