"""Conformance (O12): every connector passes the same tests, and a running system can be checked
against the agent contract, read-only.

O12b runs the warehouse (through its own connector, and through its agent-contract adapter, O16b),
the kiosk and two more contract systems (the notes service, and the document portal from its pinned
manifest, O15e) through the same parametrized checks: the interface and its
version, no grant in anything shown, a malformed or refused read classified honestly, an
idempotent lookup that only reads, and a map consistent with its topology. O12a checks the notes
service with `bounded-agent verify-system`'s checks, and a system that leaks a token or names a
scenario; tests/systems/test_portal.py checks the portal the same way.
"""

from __future__ import annotations

import asyncio
import json

import pytest

from contract_fixture import connected
from fake_connector import KioskConnector, KioskSystem
from integrations.contract.conformance import verify
from integrations.warehouse.connector import WarehouseConnector
from notes_system import NotesSystem
from portal_fixture import start_portal
from product import flowgraph
from product.integration import INTERFACE, Connector
from warehouse_adapter_fixture import start_adapted_lab


def connectors(tmp_path, monkeypatch, name):
    if name == "portal":
        return start_portal(tmp_path, monkeypatch).connector
    if name == "warehouse-contract":  # the lab through its agent-contract adapter (O16b)
        return start_adapted_lab(tmp_path, monkeypatch).connector
    return {"warehouse": WarehouseConnector, "kiosk": lambda: KioskConnector(KioskSystem()),
            "contract": lambda: connected(tmp_path).connector}[name]()


@pytest.fixture(params=["warehouse", "kiosk", "contract", "portal", "warehouse-contract"])
def connector(request, tmp_path, monkeypatch):
    return connectors(tmp_path, monkeypatch, request.param)


def test_the_interface_and_its_version(connector):
    assert isinstance(connector, Connector) and connector.interface == INTERFACE
    described = connector.describe()
    assert {"id", "title", "contract", "deployment", "compatible", "status"} <= set(described)
    assert described["id"] == connector.id and type(connector.system_key()) is str


def test_no_grant_in_anything_shown(connector):
    shown = {"describe": connector.describe(), "topology": connector.topology(),
             "map": connector.map_view(scan=None, components=None, flagged=[], proposal=None, effect=None,
                                       business_per_minute=None),
             "rows": connector.flagged_rows([]), "restore": connector.restore_candidates({}, [])}
    assert "grant" not in json.dumps(shown).lower()


def test_a_refused_or_malformed_read_is_classified_honestly(connector):
    for error in (ValueError("malformed"), OSError("refused"), KeyError("x")):
        problem = connector.read_problem(error)
        assert isinstance(problem, Exception) and getattr(problem, "kind", None) in connector.problem_kinds
        assert "Traceback" not in str(problem)


def test_the_lookup_only_reads_and_gives_the_same_answer_twice(connector):
    operation = {"operation_id": "OP-00000000CC01", "run_id": "a" * 24, "kind": "control",
                 "action": "x", "dispatches": [{"action": "x", "sequence": 0}]}

    def ask():
        try:
            return asyncio.run(connector.lookup(operation))
        except (ValueError, OSError):
            return "can't tell now"
    first, second = ask(), ask()
    assert first == second
    if first != "can't tell now":
        assert first["verdict"] in {"applied", "reversed", "not_applied", "unknown"}


def test_the_map_is_consistent_with_its_topology(connector):
    drawn = connector.topology()
    state = connector.map_view(scan=None, components=None, flagged=[], proposal=None, effect=None,
                               business_per_minute=None)
    assert {"title", "view_box", "node_size", "nodes", "edges", "legend"} <= set(drawn)
    assert set(state["now"]["nodes"]) <= set(drawn["nodes"])
    assert set(state["now"]["edges"]) <= {edge["id"] for edge in drawn["edges"]}


def test_the_flow_evidence_builds_a_bounded_graph(connector):
    # S1: every connector's evidence passes the core's checks, even with no event, and every
    # action it scopes is one it can compare.
    graph = flowgraph.build("conformance", "run-1", connector.flow_evidence([], None, None))
    assert graph["fields"] and graph["source"] in graph["fields"] and graph["target"] in graph["fields"]
    assert set(graph["scopes"]) <= {entry.name for entry in connector.catalog.FORWARD}
    assert "grant" not in json.dumps(graph).lower()
    reviewed = connector.pinned_map()
    assert reviewed["status"] in {"pinned", "none", "unpinned", "invalid"} and type(reviewed["detail"]) is str
    assert (reviewed["map"] is None) == (reviewed["status"] != "pinned")


def test_a_running_system_passes_the_contract_check(tmp_path):
    env = connected(tmp_path)
    env.notes.read("key-staff")
    env.notes.export(2048)
    results = verify(env.settings, env.connector.client, env.connector.manifest)
    assert [(item.name, item.status) for item in results if item.status != "OK"] == []
    assert {"GET /ready", "GET /events", "Binding", "Paging", "Read identity", "No secret", "No scenario",
            "Manifest"} <= {item.name for item in results}


def test_a_leak_a_scenario_or_an_open_read_fails_the_check(tmp_path):
    notes = NotesSystem()
    env = connected(tmp_path, notes)
    notes.read("key-staff")
    notes.contract.record("key_use", "notes-api", "allowed", key="notes-control-token-9876543210")
    notes.contract.record("key_use", "notes-api", "allowed", key="the expected answer")
    failed = {item.name for item in verify(env.settings, env.connector.client, env.connector.manifest)
              if item.status == "FAIL"}
    assert {"No secret", "No scenario"} <= failed
    open_reads = NotesSystem(read_token=None)
    env = connected(tmp_path / "open", open_reads)
    results = {item.name: item.status for item in verify(env.settings, env.connector.client)}
    assert "Read identity" not in results  # it says reads are open, and they are
