"""A fake Mapper run for attach."""

from __future__ import annotations
from fakes import FakeModel, final, settings
from product import mapper
from product.investigation import RunBudget


def naming_for(graph):
    flows = [edge["id"] for edge in graph["edges"] if edge["kind"] == "flow" and not edge["suspicious"]]
    return {"functions": [{"function": "sign-in", "label": "Signing in", "criticality": "mission", "nodes": [],
                           "flows": flows, "reason": "People sign in to the demo app."}],
            "routine_flows": flows, "unsure": [], "summary": "People sign in."}


def fake_mapper(calls):
    async def run(client, progress=None, budget=None):
        calls.append("mapper")
        graph = mapper.maps.get(client.map_id)["graph"]
        return await mapper.MapperRunner(FakeModel(final(naming_for(graph))), client, settings(), progress,
                                         budget or RunBudget(mapper.MAPPER_CALLS, mapper.MAPPER_TOKENS)).run()
    return run
