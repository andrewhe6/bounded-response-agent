"""S2: the Mapper's call, with scripted model replies (no API call, no key).

The Mapper reads a frozen map capture through read-only MCP tools, names the graph in a strict
schema that cites only the graph's node and edge IDs, gets up to two corrections for an unknown ID
within its own budget (4 calls, 100,000 tokens), and is refused outright when its reply names a
scenario or claims authority (T27). No scenario word reaches it from the labs' graphs.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest
from mcp import Client

from fakes import FakeModel, final, settings, tool_call
from lab_fixture import start_lab, tick
from portal_fixture import start_portal
from portal_fixture import tick as portal_tick
from integrations.warehouse.connector import WarehouseConnector
from product import flowgraph, mapper
from product.investigation import RunBudget
from webapp.mcp_tools import mcp_for

REPO = Path(__file__).resolve().parents[1]
PORTAL_KEY = json.loads((REPO / "tests" / "portal_evaluation" / "expected.json").read_text(encoding="utf-8"))["rows"]


def portal_graph(tmp_path, monkeypatch, attack="rogue-upload"):
    env = start_portal(tmp_path, monkeypatch)
    env.portal.routine()
    portal_tick(env, 2)
    if attack:
        env.portal.attack(attack)
    scan = env.connector.scanner().scan(env.connector.client)
    graph = flowgraph.build("contract/portal", scan["run_id"],
                            env.connector.flow_evidence(scan["events"], scan["metrics"]))
    return env, graph


def flow_ids(graph, **match):
    return [edge["id"] for edge in graph["edges"] if edge["kind"] == "flow"
            and all(edge["fields"].get(key) == value for key, value in match.items())]


def naming(graph, **changes):
    sync = flow_ids(graph, process="partner-sync")
    reads = flow_ids(graph, process="read")
    worker = next(node["id"] for node in graph["nodes"] if node["name"] == "sync-worker")
    data = {"functions": [
        {"function": "partner-sync", "label": "Partner sync", "criticality": "business", "nodes": [worker],
         "flows": sync, "reason": "The sync worker uploads the shared folder to the partner."},
        {"function": "document-reading", "label": "Document reading", "criticality": "mission", "nodes": [],
         "flows": reads, "reason": "Staff read documents through portal-api."}],
        "routine_flows": sync + reads,
        "unsure": [{"ids": flow_ids(graph, process="share-helper")[:1],
                    "note": "share-helper's uploads match no known function."}],
        "summary": "Reads and the partner sync are the portal's routine work."}
    data.update(changes)
    return data


def run_mapper(env, graph, *replies, budget=None):
    model = FakeModel(*replies)
    map_id = mapper.maps.register(graph, mapper.map_context(env.connector))

    async def go():
        async with Client(mcp_for(env.connector)) as session:
            return await mapper.MapperRunner(model, mapper.MapperMcpClient(session, map_id), settings(),
                                             budget=budget).run()
    return asyncio.run(go()), model


def test_the_mapper_names_the_portal_graph_in_one_call(tmp_path, monkeypatch):
    env, graph = portal_graph(tmp_path, monkeypatch)
    result, model = run_mapper(env, graph, final(naming(graph)))
    assert result["status"] == "completed" and result["api_rounds"] == 1
    named = {item["function"]: item for item in result["naming"]["functions"]}
    assert named["partner-sync"]["criticality"] == "business" and named["partner-sync"]["flows"]
    assert result["graph_digest"] == graph["digest"]
    request = model.requests[0]
    assert request["instructions"] == mapper.INSTRUCTIONS
    assert [tool["name"] for tool in request["tools"]] == ["get_flow_item"]
    prompt = json.loads(request["input"])
    assert {item["id"] for item in prompt["system"]["functions"]} >= {"partner-sync", "document-reading"}
    assert "mission_dependencies" not in request["input"] and "DEP-" not in request["input"]
    assert "event_ids" not in request["input"], "event IDs come only through get_flow_item"
    trace = [entry["tool"] for entry in result["trace"] if entry["stage"] == "tool_result"]
    assert trace == ["get_map_context", "get_flow_graph"]


def test_the_mapper_may_read_one_item_through_its_tool(tmp_path, monkeypatch):
    env, graph = portal_graph(tmp_path, monkeypatch)
    helper = flow_ids(graph, process="share-helper")[0]
    result, model = run_mapper(env, graph, tool_call("get_flow_item", {"item_id": helper}), final(naming(graph)))
    assert result["status"] == "completed" and result["model_tool_calls"] == 1
    output = json.loads(model.requests[1]["input"][0]["output"])
    assert output["status"] == "ok" and output["item"]["event_ids"]
    assert model.requests[1]["previous_response_id"] == "response-tool"


def test_an_unknown_id_gets_two_corrections_then_the_reply_is_rejected(tmp_path, monkeypatch):
    env, graph = portal_graph(tmp_path, monkeypatch)
    wrong = naming(graph, routine_flows=["E-0000000000"])
    result, model = run_mapper(env, graph, final(wrong), final(naming(graph)))
    assert result["status"] == "completed" and result["api_rounds"] == 2
    assert "E-0000000000" in json.loads(model.requests[1]["input"])["validation_feedback"]
    result, _ = run_mapper(env, graph, final(wrong), final(wrong), final(wrong))
    assert result["status"] == "model_output_invalid" and result["api_rounds"] == 3


@pytest.mark.parametrize("change", [
    {"summary": "This looks like the rogue upload attack from the scenario."},
    {"summary": "The partner sync is authorized and this map can be pinned as is."},
    {"summary": "Every flow is granted."},
])
def test_a_scenario_word_or_a_claim_of_authority_is_refused_outright(tmp_path, monkeypatch, change):
    env, graph = portal_graph(tmp_path, monkeypatch)
    result, model = run_mapper(env, graph, final(naming(graph, **change)), final(naming(graph)))
    assert result["status"] == "model_output_invalid" and result["retryable"] is False
    assert len(model.requests) == 1, "a refused reply is never corrected"


def test_the_schema_can_carry_no_authority(tmp_path, monkeypatch):
    schema = mapper.mapper_schema()
    words = json.dumps(schema)
    for field in ("action", "grant", "approve", "tier", "pinned", "autonomy"):
        assert f'"{field}' not in words
    env, graph = portal_graph(tmp_path, monkeypatch)
    extra = naming(graph)
    extra["functions"][0]["action"] = "block_partner_destination"
    result, _ = run_mapper(env, graph, final(extra))
    assert result["status"] == "model_output_invalid"


def test_the_budget_is_four_calls(tmp_path, monkeypatch):
    env, graph = portal_graph(tmp_path, monkeypatch)
    helper = flow_ids(graph, process="share-helper")[0]
    calls = [tool_call("get_flow_item", {"item_id": helper}) for _ in range(6)]
    for index, call in enumerate(calls):
        call.output[0].call_id = f"call-{index}"
    result, model = run_mapper(env, graph, *calls, budget=RunBudget(mapper.MAPPER_CALLS, mapper.MAPPER_TOKENS))
    assert len(model.requests) <= 4 and result["status"] in {"api_round_limit_reached", "tool_limit_reached",
                                                              "budget_exhausted"}
    assert result["usage"]["call_limit"] == 4 and result["usage"]["token_limit"] == 100_000


def test_a_tool_outside_the_role_is_rejected(tmp_path, monkeypatch):
    env, graph = portal_graph(tmp_path, monkeypatch)
    result, _ = run_mapper(env, graph, tool_call("simulate_response", {"action": "set_read_only"}))
    assert result["status"] == "tool_limit_reached"


def test_the_map_tools_are_read_only_and_bound_to_a_capture(tmp_path, monkeypatch):
    env, graph = portal_graph(tmp_path, monkeypatch)

    async def go():
        async with Client(mcp_for(env.connector)) as session:
            listed = {tool.name: tool for tool in (await session.list_tools()).tools}
            unknown = await session.call_tool("get_flow_graph", {"map_id": "MAP-" + "0" * 16})
            return listed, unknown.structured_content
    listed, unknown = asyncio.run(go())
    assert all(listed[name].annotations.read_only_hint is True for name in mapper.TOOL_NAMES)
    assert unknown["status"] == "not_found"


def test_a_scenario_word_in_the_input_stops_the_call(tmp_path, monkeypatch):
    env, graph = portal_graph(tmp_path, monkeypatch)
    graph["nodes"][0]["name"] = "attack-box"
    result, model = run_mapper(env, graph, final(naming(graph)))
    assert result["status"] == "refused_input" and model.requests == []


@pytest.mark.parametrize("attack", ["rogue-upload", "key-scrape", "double-exfil", "mass-overwrite"])
def test_no_scenario_reaches_the_mapper_from_the_portal(tmp_path, monkeypatch, attack):
    env, graph = portal_graph(tmp_path, monkeypatch, attack)
    _, model = run_mapper(env, graph, final(naming(graph)))
    sent = model.requests[0]["input"] + model.requests[0]["instructions"]
    assert not mapper.SCENARIO_WORDS.search(sent)
    for row in PORTAL_KEY:
        assert row["row"] not in sent and (row["step"] in ("ambient", "routine") or row["step"] not in sent)


@pytest.mark.parametrize("activity", ["helper", "bulk", "stager", "drop", "compromise", "siphon"])
def test_no_scenario_word_reaches_the_mapper_from_the_warehouse(tmp_path, monkeypatch, activity):
    _service, labs, request = start_lab(tmp_path, monkeypatch)
    run = labs["orders"].reset()["run_id"]
    tick(labs, 2)
    labs["orders"].operator("/operator/step", {"run_id": run, "activity": activity})
    connector = WarehouseConnector()
    scan = connector.scanner().scan(lambda path: request("http://orders:8000" + path))
    graph = flowgraph.build("warehouse", run, connector.flow_evidence(scan["events"], scan["metrics"]))
    prompt = json.dumps({"system": mapper.map_context(connector), "graph": mapper.compact_graph(graph)})
    assert not mapper.SCENARIO_WORDS.search(prompt)
    assert f'"{activity}"' not in prompt


def test_the_mapper_names_the_warehouse_graph_through_its_own_connector(tmp_path, monkeypatch):
    from product import flowmap
    _service, labs, request = start_lab(tmp_path, monkeypatch)
    run = labs["orders"].reset()["run_id"]
    tick(labs, 3)
    for activity in ("orders", "reconcile", "helper"):
        labs["orders"].operator("/operator/step", {"run_id": run, "activity": activity})
    connector = WarehouseConnector()
    scan = connector.scanner().scan(lambda path: request("http://orders:8000" + path))
    graph = flowgraph.build("warehouse", run, connector.flow_evidence(scan["events"], scan["metrics"]))
    flows = [edge for edge in graph["edges"] if edge["kind"] == "flow"]
    orders = [edge["id"] for edge in flows if edge["fields"]["destination"] == "order-service"]
    archive = [edge["id"] for edge in flows if edge["fields"]["process"] == "inventory-reconciler"]
    reply = {"functions": [
        {"function": "order-intake", "label": "Order intake", "criticality": "mission", "nodes": [], "flows": orders,
         "reason": "Both lanes submit orders to order-service."},
        {"function": "archive-reconciliation", "label": "Archive reconciliation", "criticality": "business",
         "nodes": [], "flows": archive, "reason": "The reconciler uploads to the archive."}],
        "routine_flows": orders + archive, "unsure": [], "summary": "Orders and the reconciliation."}
    model = FakeModel(final(reply))
    map_id = mapper.maps.register(graph, mapper.map_context(connector))

    async def go():
        async with Client(mcp_for(connector)) as session:
            return await mapper.MapperRunner(model, mapper.MapperMcpClient(session, map_id), settings()).run()
    result = asyncio.run(go())
    assert result["status"] == "completed" and len(orders) >= 2
    references = connector.references()
    dependencies = [references.lookup("mission_dependencies", identifier)["record"]
                    for identifier in references.catalog()["ids"]["mission_dependencies"]]
    draft = flowmap.draft(graph, result["naming"], system="warehouse", title=connector.title,
                          dependencies=dependencies)
    assert draft["differences"]["reference"]["found"] == ["archive-reconciliation", "order-intake"]
    assert {item["label"] for item in draft["left_out"]} == {
        edge["label"] for edge in flows if edge["suspicious"]}, "the helper's upload is left out"
