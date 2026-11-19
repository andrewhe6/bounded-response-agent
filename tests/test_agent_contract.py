"""The agent contract 1.0.0 (O4, decision D19): its schemas, its examples and the validator.

The canonical contract is docs/contracts/agent-contract-v1/; contract_kit/schemas is its copy for
systems and the agent's contract connector. Every schema stays inside the validator's subset,
every example validates, and the shapes the contract refuses are refused.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

import contract_kit
from contract_kit.validate import check_schema, validate

REPO = Path(__file__).resolve().parents[1]
DOCS = REPO / "docs" / "contracts" / "agent-contract-v1"


def example(name: str) -> dict:
    return json.loads((DOCS / "examples" / f"{name}.json").read_text(encoding="utf-8"))


def test_the_kit_carries_the_canonical_schemas_unchanged():
    canonical = sorted(path.name for path in (DOCS / "schemas").glob("*.schema.json"))
    assert canonical == sorted(f"{name}.schema.json" for name in contract_kit.ROUTES)
    for name in canonical:
        assert (contract_kit.SCHEMAS / name).read_bytes() == (DOCS / "schemas" / name).read_bytes(), name


@pytest.mark.parametrize("name", contract_kit.ROUTES)
def test_every_schema_is_in_the_subset_and_its_example_validates(name):
    schema = contract_kit.schema(name)
    assert schema["$id"] == f"agent-contract-v1/{name}.schema.json" and schema["additionalProperties"] is False
    assert contract_kit.check(example(name), name) == example(name)


def test_the_readme_names_every_route_and_schema():
    readme = (DOCS / "README.md").read_text(encoding="utf-8")
    for route in ("GET /ready", "GET /capabilities", "GET /events", "GET /health", "GET /controls", "GET /metrics",
                  "GET /operations/{operation_id}", "POST /controls/{action}", "POST /probes/{probe}"):
        assert route in readme, route
    for name in contract_kit.ROUTES:
        assert f"`{name}`" in readme or f"{name}.schema.json" in readme, name
    assert "Agent contract 1.0.0" in readme and contract_kit.CONTRACT_VERSION == "1.0.0"


BAD = [
    ("ready", lambda d: d.update(contract_version="2.0.0")),
    ("ready", lambda d: d.update(read_identity="basic")),
    ("ready", lambda d: d.update(extra=True)),
    ("ready", lambda d: d.update(run_id="short")),
    ("capabilities", lambda d: d["actions"][0].update(kind="delete_everything")),
    ("capabilities", lambda d: d["actions"][0].update(disruption=True)),  # a boolean is not an integer
    ("capabilities", lambda d: d.update(actions=[])),
    ("events", lambda d: d["events"][0].update(event_id="prt-1")),
    ("events", lambda d: d["events"][0].update(event_id="prt-000001\n")),  # anchored: no trailing newline
    ("events", lambda d: d["events"][0]["detail"].update(nested={"a": 1})),
    ("events", lambda d: d["events"][0]["detail"].update({f"k{i}": i for i in range(16)})),
    ("events", lambda d: d["events"][0]["detail"].update(note="x" * 201)),
    ("events", lambda d: d["events"][0].update(outcome="suspicious")),
    ("events", lambda d: d.update(events=d["events"] * 34)),
    ("events", lambda d: d.update(run_id=None)),
    ("health", lambda d: d.update(services={})),
    ("health", lambda d: d["business"].update(count=-1)),
    ("controls", lambda d: d["controls"]["revoke_reporting_key"].update(in_effect="no")),
    ("metrics", lambda d: d["series"][0]["labels"].update({f"l{i}": "v" for i in range(6)})),
    ("operation", lambda d: d.update(state="done")),
    ("control-request", lambda d: d.update(operation_id="OP-1a2b3c4d5e6f")),
    ("control-request", lambda d: d.update(command="rm -rf /")),
    ("control-result", lambda d: d.update(status="maybe")),
    ("probe-result", lambda d: d.update(event_ids=["prt-000005"] * 9)),
    ("error", lambda d: d.update(trace="Traceback (most recent call last)")),
]


@pytest.mark.parametrize("name,change", BAD, ids=[f"{name}-{i}" for i, (name, _) in enumerate(BAD)])
def test_shapes_outside_the_contract_are_refused(name, change):
    broken = copy.deepcopy(example(name))
    change(broken)
    with pytest.raises(ValueError):
        contract_kit.check(broken, name)


def test_the_validator_keeps_json_types_apart_and_never_echoes_odd_field_names():
    schema = {"type": "object", "additionalProperties": False, "required": ["flag"],
              "properties": {"flag": {"enum": [True]}, "n": {"const": 1}}}
    validate({"flag": True, "n": 1}, schema)
    for bad in ({"flag": 1}, {"flag": True, "n": True}, {"flag": True, "n": 1.0}):
        with pytest.raises(ValueError):
            validate(bad, schema)
    with pytest.raises(ValueError) as refused:
        validate({"flag": True, "token=SECRET value": 1}, schema)
    assert "SECRET" not in str(refused.value) and "'?'" in str(refused.value)


@pytest.mark.parametrize("schema", [
    {"type": "object", "oneOf": []},                      # a keyword outside the subset
    {"type": "string", "pattern": "abc"},                 # an unanchored pattern
    {"type": "string", "pattern": "^(abc$"},              # a malformed one
    {"type": "number"},                                   # a type outside the subset
    {"$ref": "#/$defs/missing"},                          # a reference to nothing
    {"$ref": "other.json#/x", "$defs": {"x": {}}},        # a reference outside this document
    {"type": "object", "properties": {"a": {"format": "email"}}},
])
def test_schemas_outside_the_subset_are_refused(schema):
    with pytest.raises(ValueError):
        check_schema(schema)
