"""A contract system's reviewed manifest, and its pinning (decisions D20; O5a, O5b).

What Bounded Response knows about a system that serves the agent contract is reviewed data, never code:
`manifests/<system>/manifest.json` and the system's reviewed reference beside it. Their SHA-256
digests are pinned in `manifests/lock.json`, which a test recomputes. A system `bounded-agent
attach` connected has its manifest in its own folder of the private folder instead
(`systems/<system>/`, Q2), pinned only by the local lock a person's review writes (D27). A manifest
that isn't pinned, or whose bytes changed since, still loads (Bounded Response watches and analyzes) but
`pinned` is false: the connector then refuses every grant, human or policy, and says why.

The manifest, strictly validated here (unknown keys are refused, so is any scenario name):

- `system`, `title`, `contract_major`, `event_id_pattern`: which system, what the dashboard calls
  it, the agent contract MAJOR it serves, and the event IDs a report may cite.
- `reference`: the reviewed reference's file beside the manifest, and its policy and baseline IDs.
- `business`, `mission`: the business count's name and unit, and the mission in one sentence.
- `instructions`: Investigation's and Response's instructions for this system.
- `actions`: the forward controls Bounded Response may compare, each with its kind, exact target, reversal,
  disruption rank, labels, whether this build may run it, and whether the manifest lists it for
  bounded autonomy (decision D23: only `restrict_flow` may be; the pinned policy must agree).
- `probes`, `functions`, `labels`, `map`: verification probes, business functions, plain words for
  rules and preconditions, and the dashboard's map.
- `checks`, `computed`, `rules`, `counters` (O6, detection.py): the named checks a rule pack may
  use, its computed summary fields, the default rule pack, and the anomaly detector's counters.
- `repair_rules`: the rules a repair answers at once, with no analysis (a failed service).
- `analyze_at_once` (SPEED-2): the reviewed rules whose flag starts an analysis without waiting for the
  activity to settle (a burst a person wants answered within seconds); every other flag settles first.
- `data` (REAL-1a, D78): `"synthetic"` when the system is a lab whose data is synthetic, as this build's lab
  manifests say. A system with no consent record is a lab only when its manifest says so; a draft never does.
- `comparison`, and each action's `stops`, `needs_suspicious`, `requires` and `target_observed`
  (O7, product/comparison.py): the units suspicious activity groups into, what each control stops,
  needs and enables, the mission and the business functions, and covering changes.

The standard library only.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

MANIFESTS = Path(__file__).resolve().parents[2] / "manifests"
MAX_BYTES = 128 * 1024
MAP_FILE, MAX_MAP_BYTES = "map.json", 256 * 1024  # S3: the reviewed map beside the manifest
OPTIONS_FILE, MAX_OPTIONS = "options.json", 10     # Q13d: the reviewed saved options beside the manifest
NAME = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
SYSTEM = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
FUNCTION = re.compile(r"^[a-z][a-z0-9-]{0,39}$")
FORWARD_KINDS = frozenset({"restrict_flow", "block_destination", "revoke_credential", "disable_account",
                           "isolate_host", "rate_limit", "failover", "degrade", "repair",
                           # agent contract 1.3.0 (T9, D52): each needs approval; none is a kind that runs automatically
                           "block_client", "end_sessions", "reset_credential", "quarantine_file",
                           # agent contract 1.5.0 (D74): a change with no undo; never automatic
                           "purge", "rotate_credential"})
from product.autonomy import AUTONOMY_KINDS  # noqa: E402 - decision D23: the kinds the code allows
from product import option_kinds, paths  # noqa: E402
from product.detection.rules import PATH  # noqa: E402
from product.techniques import countermeasure_tags  # noqa: E402
from contract_kit.system import FORMATS, PERMANENT_KINDS  # noqa: E402 - target formats (1.1.0); purges and rotations (1.5.0)
TOP_KEYS = {"manifest_version", "system", "title", "contract_major", "event_id_pattern", "reference", "business",
            "mission", "instructions", "actions", "probes", "functions", "labels", "map"}
# Optional sections: detection (O6).
OPTIONAL_KEYS = {"map", "checks", "computed", "rules", "counters", "comparison", "repair_rules", "analyze_at_once",
                 "data", "container_controls"}  # OPT-3 (D80): one opted-in service's container-level controls
ACTION_KEYS = {"name", "kind", "target", "reversal", "disruption", "executable", "autonomy", "label",
               "reversal_label", "could_stop", "mission_disruption"}
# An action's effect for the comparison (O7, product/comparison.py): optional, with `comparison`.
EFFECT_KEYS = {"stops", "needs_suspicious", "requires", "target_observed", "verify"}
# A targeted action (Q11, contract 1.1.0): it takes its target from the evidence (`target_from`, an
# event path), in one format, with bounded parameters and, if temporary, a longest and a usual
# duration; its `target` then describes what it may take.
TARGETED_KEYS = {"target_type", "target_format", "target_from", "parameters", "max_duration_seconds",
                 "default_duration_seconds",
                 # OPT-2: the flagged events that may name its target, when not every one may (a share link's reads)
                 "target_when"}
# T4 (D50): the D3FEND techniques an action applies, from the vetted subset; without it, its kind's.
KNOWLEDGE_KEYS = {"d3fend"}
# OPT-4: the scope of an action, in a few words ("one flow", "whole destination"), and, for a wider one, the narrower
# action of the same control it widens (`same_as`), which the comparison lists first.
SCOPE_KEYS = {"scope", "same_as"}
# OPT-7 (D74, contract 1.5.0): a change with no undo gives why (`permanent_reason`) and may name the reversible action of
# the same target that must be in effect first (`required_step`, the contract's `requires`).
PERMANENT_KEYS = {"permanent_reason", "required_step"}
# OPT-2: an exact action the system holds for a time and lifts itself (contract 1.1.0) names that time, which every
# apply sends: a reversible control's, never a repair's, a permanent one's or a targeted one's (which names its longest).
TIMED_KEYS = {"duration_seconds"}
OUTCOMES = {"allowed", "denied", "failed"}
MONITORING = "continue_monitoring"
# Words a reviewed manifest never holds: what the lab's operators call their attacks and scenarios.
SCENARIO_WORDS = re.compile(r"\b(scenarios?|attacks?|answer[_ ]key|expected[_ ]answers?)\b", re.IGNORECASE)


@dataclass(frozen=True)
class Manifest:
    """One loaded manifest: its data, its digests, and whether the lock pins exactly these bytes."""
    data: dict[str, Any]
    folder: Path
    digest: str
    reference_digest: str
    pinned: bool
    problem: str | None = None
    lock_entry: dict[str, Any] | None = None  # the entry that pins it, when one does
    lock_name: str = "manifests/lock.json"    # which lock that is, as messages name it

    @property
    def system(self) -> str:
        return self.data["system"]

    @property
    def reference_path(self) -> Path:
        return self.folder / self.data["reference"]["file"]

    @property
    def actions(self) -> list[dict[str, Any]]:
        return self.data["actions"]

    @property
    def synthetic(self) -> bool:
        """Whether the manifest says the system is a lab whose data is synthetic (REAL-1a, D78)."""
        return self.data.get("data") == "synthetic"


def _text(value: Any, maximum: int, key: str) -> None:
    if type(value) is not str or not 0 < len(value) <= maximum:
        raise ValueError(f"Manifest field {key} must be text of at most {maximum} characters.")


def _strings_map(value: Any, key: str, pattern: re.Pattern[str] | None = None) -> None:
    if type(value) is not dict or len(value) > 64:
        raise ValueError(f"Manifest field {key} must be a map of at most 64 entries.")
    for name, text in value.items():
        if pattern is not None and not pattern.fullmatch(name):
            raise ValueError(f"Manifest field {key} has a malformed name.")
        _text(text, 200, f"{key}.{name}")


def validate(data: Any) -> None:
    """The manifest's shape and its internal consistency; ValueError says what is wrong."""
    if type(data) is not dict or set(data) - TOP_KEYS - OPTIONAL_KEYS or TOP_KEYS - OPTIONAL_KEYS - set(data):
        raise ValueError("A manifest has missing or unknown fields.")
    if data["manifest_version"] != 1 or type(data["manifest_version"]) is not int:
        raise ValueError("This build reads manifest version 1.")
    if type(data["system"]) is not str or not SYSTEM.fullmatch(data["system"]):
        raise ValueError("A manifest's system is a short lowercase name.")
    _text(data["title"], 80, "title")
    if data["contract_major"] != 1 or type(data["contract_major"]) is not int:
        raise ValueError("This build speaks agent contract 1.")
    pattern = data["event_id_pattern"]
    if type(pattern) is not str or not 0 < len(pattern) <= 100 or not (pattern.startswith("^") and pattern.endswith("$")):
        raise ValueError("event_id_pattern is an anchored regular expression.")
    try:
        re.compile(pattern)
    except re.error:
        raise ValueError("event_id_pattern doesn't compile.") from None
    reference = data["reference"]
    if (type(reference) is not dict or set(reference) != {"file", "policy_id", "baseline_id"}
            or type(reference["file"]) is not str or not re.fullmatch(r"[a-z0-9_-]{1,40}\.json", reference["file"])
            or type(reference["policy_id"]) is not str or not re.fullmatch(r"POL-[A-Z0-9-]{1,40}", reference["policy_id"])
            or type(reference["baseline_id"]) is not str
            or not re.fullmatch(r"BASE-[A-Z0-9-]{1,40}", reference["baseline_id"])):
        raise ValueError("reference names its file beside the manifest, its POL- policy and its BASE- baseline.")
    business = data["business"]
    if type(business) is not dict or set(business) != {"label", "unit"}:
        raise ValueError("business has a label and a unit.")
    _text(business["label"], 80, "business.label")
    if type(business["unit"]) is not str or not NAME.fullmatch(business["unit"]):
        raise ValueError("business.unit is a short lowercase name.")
    _text(data["mission"], 200, "mission")
    if "data" in data and data["data"] != "synthetic":
        raise ValueError("data, when a manifest has it, is \"synthetic\": the system is a lab.")
    instructions = data["instructions"]
    if type(instructions) is dict and set(instructions) == {"monitor", "decision"}:
        # A manifest written before revision 9, when Investigation and Response were Monitor and
        # Decision (D37): read under the new names; its digest covers its bytes, unchanged.
        instructions = data["instructions"] = {"investigation": instructions["monitor"],
                                               "response": instructions["decision"]}
    if type(instructions) is not dict or set(instructions) != {"investigation", "response"}:
        raise ValueError("instructions has investigation and response.")
    for key in ("investigation", "response"):
        _text(instructions[key], 4000, f"instructions.{key}")
    _actions(data["actions"])
    if "container_controls" in data:
        _containers(data)
    probes = data["probes"]
    if type(probes) is not list or len(probes) > 16 or len(set(probes)) != len(probes) or not all(
            type(name) is str and NAME.fullmatch(name) for name in probes):
        raise ValueError("probes is a list of at most 16 distinct probe names.")
    functions = data["functions"]
    if (type(functions) is not list or len(functions) > 16
            or any(type(item) is not dict or set(item) != {"id", "label"} or type(item["id"]) is not str
                   or not FUNCTION.fullmatch(item["id"]) for item in functions)
            or len({item["id"] for item in functions}) != len(functions)):
        raise ValueError("functions is a list of at most 16 {id, label} with distinct IDs.")
    for item in functions:
        _text(item["label"], 80, "functions.label")
    labels = data["labels"]
    if type(labels) is not dict or set(labels) - {"rules", "preconditions"}:
        raise ValueError("labels has rules and preconditions.")
    _strings_map(labels.get("rules", {}), "labels.rules", re.compile(r"[A-Z][0-9]{1,2}"))
    _strings_map(labels.get("preconditions", {}), "labels.preconditions", re.compile(r"[A-Za-z_ ()0-9]{1,60}"))
    if "map" in data:
        _map(data["map"])
    from integrations.contract.detection import Detection
    Detection(data, lambda name: str(name))  # its checks, computed fields, default rules and counters
    repairs = data.get("repair_rules", [])
    if (type(repairs) is not list or len(repairs) > 8 or not all(type(rule) is str and re.fullmatch(r"[A-Z][0-9]{1,2}", rule)
                                                              for rule in repairs)
            or (repairs and not any(action["kind"] == "repair" for action in data["actions"]))):
        raise ValueError("repair_rules names the rules a repair answers, and needs a repair action.")
    at_once = data.get("analyze_at_once", [])
    if (type(at_once) is not list or len(at_once) > 8 or len(set(map(str, at_once))) != len(at_once)
            or not all(type(rule) is str and re.fullmatch(r"[A-Z][0-9]{1,2}", rule) and rule not in repairs
                       for rule in at_once)):
        raise ValueError("analyze_at_once names at most 8 distinct rules, none a repair answers.")
    for action in data["actions"]:
        probe = (action.get("verify") or {}).get("probe")
        if probe is not None and probe not in data["probes"]:
            raise ValueError(f"Action {action['name']!r} is verified by a probe the manifest doesn't list.")
    if "comparison" in data:
        from product.comparison import Model
        Model(data["comparison"], [action for action in data["actions"] if "target_type" not in action],
              monitoring=MONITORING, policy_id=data["reference"]["policy_id"])
    elif any(set(action) & (EFFECT_KEYS - {"verify"}) for action in data["actions"]):
        raise ValueError("An action's effect needs the manifest's comparison.")
    if SCENARIO_WORDS.search(json.dumps(data)):
        raise ValueError("A manifest names no scenario, attack or expected answer.")


def _targeted(action: dict[str, Any]) -> None:
    """A targeted action's own fields: its target's type, format and the event path it comes from;
    its parameters, each with bounds and a usual value; and, if temporary, its durations. It has no
    effect for the comparison model: its option comes from the evidence (Q11)."""
    name = action.get("name")
    if not {"target_type", "target_format", "target_from", "parameters"} <= set(action):
        raise ValueError(f"Targeted action {name!r} names its target_type, target_format, target_from and parameters.")
    if (type(action["target_type"]) is not str or not NAME.fullmatch(action["target_type"])
            or action["target_format"] not in FORMATS or action["kind"] == "repair"
            or type(action["target_from"]) is not str or not PATH.fullmatch(action["target_from"])
            or set(action) & (EFFECT_KEYS - {"verify"})):
        raise ValueError(f"Targeted action {name!r} has a short target type, a contract target format and an event "
                         "path, and no comparison effect.")
    parameters = action["parameters"]
    if type(parameters) is not dict or len(parameters) > 4 or not all(
            NAME.fullmatch(key) and type(value) is dict and set(value) == {"minimum", "maximum", "default"}
            and all(type(value[bound]) is int for bound in value)
            and 0 <= value["minimum"] <= value["default"] <= value["maximum"] <= 1000000
            for key, value in parameters.items()):
        raise ValueError(f"Targeted action {name!r}'s parameters each have integer minimum <= default <= maximum.")
    if "target_when" in action:
        from product.comparison_state import _match
        _match(action["target_when"], f"{name}.target_when")
    longest, usual = action.get("max_duration_seconds"), action.get("default_duration_seconds")
    if (longest is None) != (usual is None) or (longest is not None and (
            type(longest) is not int or type(usual) is not int or not 1 <= usual <= longest <= 86400)):
        raise ValueError(f"Targeted action {name!r} names both a longest and a usual duration, 1 to 86400 seconds, "
                         "or neither.")


def _actions(actions: Any) -> None:
    if type(actions) is not list or not 0 <= len(actions) <= 16:
        raise ValueError("actions lists 0 to 16 forward controls (none: the system is observed only).")
    names: set[str] = set()
    for action in actions:
        if (type(action) is not dict or not ACTION_KEYS <= set(action)
                or set(action) - ACTION_KEYS - EFFECT_KEYS - TARGETED_KEYS - KNOWLEDGE_KEYS - SCOPE_KEYS
                - PERMANENT_KEYS - TIMED_KEYS):
            raise ValueError("An action has missing or unknown fields.")
        if "duration_seconds" in action and (
                type(action["duration_seconds"]) is not int or not 1 <= action["duration_seconds"] <= 86400
                or set(action) & TARGETED_KEYS or action["reversal"] is None):
            raise ValueError(f"Action {action.get('name')!r}'s duration_seconds is 1 to 86400 seconds, for an exact "
                             "control with a reversal.")
        if "d3fend" in action:
            countermeasure_tags(action["d3fend"], where=f"Action {action.get('name')!r}")
        if set(action) & TARGETED_KEYS:
            _targeted(action)
        name, reversal = action["name"], action["reversal"]
        # OPT-1: monitoring and the core's own options (product/option_kinds.py) are never a system's action names
        if (type(name) is not str or not NAME.fullmatch(name) or name == MONITORING or name in option_kinds.CORE
                or action["kind"] not in FORWARD_KINDS
                or (reversal is not None and (type(reversal) is not str or not NAME.fullmatch(reversal)
                                              or reversal in option_kinds.CORE))
                or (action["kind"] == "repair" or "permanent_reason" in action) != (reversal is None)
                or type(action["disruption"]) is not int or not 1 <= action["disruption"] <= 9
                or type(action["executable"]) is not bool or type(action["autonomy"]) is not bool):
            raise ValueError(f"Action {name!r} is malformed (a repair and a permanent action alone have no reversal).")
        verify = action.get("verify")
        if verify is not None and (type(verify) is not dict or set(verify) - {"probe", "applied", "lifted"}
                                   or any(verify.get(key) not in OUTCOMES | {None} for key in ("applied", "lifted"))
                                   or (action["kind"] == "repair" and verify.get("lifted") is not None)):
            raise ValueError(f"Action {name!r}'s verify names a probe and the outcome expected once applied and "
                             "once lifted.")
        if action["autonomy"] and action["kind"] not in AUTONOMY_KINDS:
            raise ValueError(f"Action {name!r} may run automatically, which only the "
                             f"{' and '.join(sorted(AUTONOMY_KINDS))} kinds may have.")
        _text(action["target"], 200, f"{name}.target")
        for key in ("label", "could_stop", "mission_disruption"):
            _text(action[key], 200, f"{name}.{key}")
        if reversal is not None:
            _text(action["reversal_label"], 200, f"{name}.reversal_label")
        elif action["reversal_label"] is not None:
            raise ValueError(f"Action {name!r} has a reversal label but no reversal.")
        for item in (name, reversal):
            if item is not None and item in names:
                raise ValueError(f"Action name {item!r} is used twice.")
            names.add(item) if item is not None else None
    _scopes(actions)
    _permanent(actions)


def _containers(data: dict[str, Any]) -> None:
    """OPT-3 (D80): container-level controls on one opted-in service, only on a system whose data is synthetic; their
    names are the catalog's own, and a change with no undo still ranks above them."""
    from integrations.contract import containers
    spec = data["container_controls"]
    containers.validate(spec)
    if data.get("data") != "synthetic":
        raise ValueError("container_controls are only for a system whose manifest says its data is synthetic.")
    if any(name in containers.NAMES for action in data["actions"] for name in (action["name"], action["reversal"])):
        raise ValueError("An action uses a name of the container-level controls.")
    if any("permanent_reason" in action and action["disruption"] <= spec["disruption"] + 1 for action in data["actions"]):
        raise ValueError("A change with no undo ranks above the container-level controls too.")


def _permanent(actions: list[dict[str, Any]]) -> None:
    """OPT-7 (D74): a purge or a rotation, and only one, is permanent: it says why in at most 200 characters, never runs
    automatically, isn't temporary, ranks above every reversible action, and its `required_step` is a reversible forward
    action of the same target (or target type and format) in this manifest."""
    reversible = [action for action in actions if action["reversal"] is not None]
    by_name = {action["name"]: action for action in reversible}
    for action in actions:
        name, reason = action["name"], action.get("permanent_reason")
        if "permanent_reason" not in action:
            if action["kind"] in PERMANENT_KINDS or "required_step" in action:
                raise ValueError(f"Action {name!r}: a purge or a rotation, and an action with a required_step, is "
                                 "permanent and gives its permanent_reason.")
            continue
        _text(reason, 200, f"{name}.permanent_reason")
        if (action["kind"] not in PERMANENT_KINDS or action["autonomy"] or "max_duration_seconds" in action
                or "same_as" in action
                or any(other["disruption"] >= action["disruption"] for other in reversible)):
            raise ValueError(f"Permanent action {name!r} is a purge or a rotation, never automatic or temporary, ranked "
                             "above every reversible action.")
        if "required_step" not in action:
            continue
        step = by_name.get(action["required_step"]) if type(action["required_step"]) is str else None
        same = step is not None and (
            ("target_type" in step) == ("target_type" in action)
            and ((step.get("target_type"), step.get("target_format")) == (action.get("target_type"),
                                                                          action.get("target_format"))
                 if "target_type" in action else step["target"] == action["target"]))
        if not same:
            raise ValueError(f"Permanent action {name!r}'s required_step is a reversible action of this manifest with "
                             "the same target.")
        # in the comparison, an exact one's precondition is that step, and it never ends a plan
        effect = action.get("requires")
        if set(action) & (EFFECT_KEYS - {"verify"}) and (
                type(effect) is not dict or effect.get("when") != {"control": action["required_step"]}
                or "enabled_by" in effect):
            raise ValueError(f"Permanent action {name!r}'s comparison requires its required_step in effect, with no "
                             "plan.")


def _scopes(actions: list[dict[str, Any]]) -> None:
    """OPT-4: a scope is a few words; `same_as` names another forward action of this manifest, with a scope, that is
    no more disruptive, and never itself (one step: a chain of widenings names its narrowest)."""
    by_name = {action["name"]: action for action in actions}
    for action in actions:
        name, scope, same = action["name"], action.get("scope"), action.get("same_as")
        if "scope" in action and (type(scope) is not str or not re.fullmatch(r"[a-z][a-z0-9 ',-]{1,59}", scope)):
            raise ValueError(f"Action {name!r}'s scope is a few lowercase words.")
        if "same_as" not in action:
            continue
        narrower = by_name.get(same) if type(same) is str else None
        if (scope is None or narrower is None or same == name or narrower.get("scope") is None
                or "same_as" in narrower or narrower["kind"] == "repair"
                or narrower["disruption"] > action["disruption"]):
            raise ValueError(f"Action {name!r}'s same_as names a narrower action of this manifest, with its own scope "
                             "and no wider rank.")


def _map(value: Any) -> None:
    if type(value) is not dict or set(value) != {"title", "view_box", "node_size", "nodes", "edges", "legend"}:
        raise ValueError("map has title, view_box, node_size, nodes, edges and legend.")
    nodes = value["nodes"]
    if type(nodes) is not dict or not 1 <= len(nodes) <= 24:
        raise ValueError("map.nodes holds 1 to 24 nodes.")
    for node in nodes.values():
        if (type(node) is not dict or set(node) != {"label", "x", "y", "external"} or type(node["external"]) is not bool
                or any(type(node[key]) is not int or not 0 <= node[key] <= 2000 for key in ("x", "y"))):
            raise ValueError("A map node has a label, integer x and y, and external.")
    edges = value["edges"]
    if type(edges) is not list or len(edges) > 32 or any(
            type(edge) is not dict or set(edge) != {"id", "from", "to", "label", "sides"}
            or edge["from"] not in nodes or edge["to"] not in nodes for edge in edges):
        raise ValueError("A map edge joins two of its nodes.")


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_map(manifest: Manifest, folder: Path | None = None) -> dict[str, Any]:
    """The system's reviewed map beside its manifest (S3): pinned only when the manifest is pinned
    and the lock's `map` digest is exactly the file's. product/flowmap.py checks it."""
    from product.flowmap import validate_map

    path = manifest.folder / MAP_FILE
    absent = {"map": None, "digest": None}
    try:
        raw = path.read_bytes()
    except OSError:
        return {"status": "none", **absent, "detail": f"No reviewed map beside the {manifest.system} manifest."}
    try:
        if len(raw) > MAX_MAP_BYTES:
            raise ValueError("The map exceeds its size limit.")
        data = validate_map(json.loads(raw.decode("utf-8")))
        if data["system"] != manifest.system:
            raise ValueError("The map names another system than its manifest.")
    except (UnicodeError, ValueError) as error:
        return {"status": "invalid", **absent, "detail": f"The {manifest.system} map is refused: {str(error)[:200]}"}
    digest = hashlib.sha256(raw).hexdigest()
    entry = (manifest.lock_entry if folder is None else lock(Path(folder)).get(manifest.system)) or {}
    if not manifest.pinned or entry.get("map") != digest:
        return {"status": "unpinned", **absent,
                "detail": f"The {manifest.system} map isn't pinned in {manifest.lock_name} (or changed since): it "
                          "only adds caution, like no map."}
    return {"status": "pinned", "map": data, "digest": digest,
            "detail": f"The {manifest.system} map reviewed on {data['reviewed_on']}, pinned in {manifest.lock_name}."}


def validate_options(data: Any, manifest: Manifest) -> list[dict[str, Any]]:
    """Saved options (Q13d): each a name, a reason and 1 to 4 steps of the manifest's forward
    operations (the first now; each later one after an earlier step, or if the activity goes on
    within 30 to 3600 seconds), with values but never a target: each run's evidence names it."""
    # OPT-7 (D74): a change with no undo is never a saved option's step
    forward = {action["name"] for action in manifest.actions
               if action["kind"] != "repair" and "permanent_reason" not in action}
    if (type(data) is not dict or set(data) != {"system", "reviewed_on", "options"} or data["system"] != manifest.system
            or type(data["options"]) is not list or not 0 < len(data["options"]) <= MAX_OPTIONS):
        raise ValueError(f"Saved options name their system, their review date and 1 to {MAX_OPTIONS} options.")
    for option in data["options"]:
        steps = option.get("steps") if type(option) is dict else None
        if (type(option) is not dict or set(option) != {"name", "reason", "steps"}
                or type(option["name"]) is not str or not re.fullmatch(r"[a-z][a-z0-9-]{0,39}", option["name"])
                or type(option["reason"]) is not str or len(option["reason"]) > 300
                or type(steps) is not list or not 1 <= len(steps) <= 4):
            raise ValueError("A saved option has a name, a reason and 1 to 4 steps.")
        for index, step in enumerate(steps):
            if (type(step) is not dict
                    or set(step) != {"operation", "parameters", "duration_seconds", "when", "within_seconds"}
                    or step["operation"] not in forward or type(step["parameters"]) is not dict
                    or step["when"] != ("now" if index == 0 else step["when"])
                    or step["when"] not in (("now",) if index == 0 else ("after", "if_continues"))
                    or (step["when"] == "if_continues") != (type(step["within_seconds"]) is int
                                                           and 30 <= step["within_seconds"] <= 3600)):
                raise ValueError(f"Step {index + 1} of saved option {option['name']!r} is malformed.")
    return data["options"]


def load_options(manifest: Manifest) -> dict[str, Any]:
    """The system's saved options beside its manifest (Q13d): listed only when the manifest is pinned
    and its lock's `options` digest is exactly the file's; an option the Response agent made counts
    only once a person reviewed and pinned it."""
    path = manifest.folder / OPTIONS_FILE
    try:
        raw = path.read_bytes()
    except OSError:
        return {"status": "none", "options": []}
    try:
        options = validate_options(json.loads(raw.decode("utf-8")), manifest)
    except (UnicodeError, ValueError) as error:
        return {"status": "invalid", "options": [], "detail": str(error)[:200]}
    entry = manifest.lock_entry or {}
    if not manifest.pinned or entry.get("options") != hashlib.sha256(raw).hexdigest():
        return {"status": "unpinned", "options": []}
    return {"status": "pinned", "options": options}


def lock(folder: Path = MANIFESTS) -> dict[str, Any]:
    """The pinned digests: {system: {"manifest": sha256, "reference": sha256, and "map" when one is
    pinned}}."""
    try:
        data = json.loads((folder / "lock.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if type(data) is not dict or data.get("lock_version") != 1 or type(data.get("systems")) is not dict:
        return {}
    return data["systems"]


def local_entries() -> tuple[dict[str, Any], dict[str, str]]:
    """The local lock's entries that verify (D27, local_lock.py), and why each other one doesn't."""
    from integrations.contract import local_lock

    return local_lock.entries(paths.config_dir())


def _local_name(entry: dict[str, Any] | None) -> str:
    if not entry:
        return "the local lock"
    return f"the local lock (reviewed by {entry['reviewer']} on {str(entry['reviewed_at'])[:10]})"


def load(system: str, folder: Path | None = None, *, local: bool = False) -> Manifest:
    """The system's manifest, validated, with whether the lock pins it; ValueError when it is
    missing or malformed (the connector then can't describe the system at all). `local` reads an
    attached system's own manifest from the private folder (Q2), which only the
    local lock pins."""
    folder = Path(folder or (paths.systems_dir() if local else MANIFESTS))
    if not SYSTEM.fullmatch(system or ""):
        raise ValueError("A manifest is named by a short lowercase system name.")
    path = folder / system / "manifest.json"
    try:
        raw = path.read_bytes()
    except OSError:
        raise ValueError(f"No manifest for {system} in {folder.name}/.") from None
    if len(raw) > MAX_BYTES:
        raise ValueError("The manifest exceeds its size limit.")
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeError, ValueError):
        raise ValueError("The manifest isn't JSON.") from None
    validate(data)
    if data["system"] != system:
        raise ValueError("The manifest names another system than its folder.")
    reference = path.parent / data["reference"]["file"]
    try:
        reference_digest = _digest(reference)
    except OSError:
        raise ValueError("The manifest's reviewed reference is missing.") from None
    digest = hashlib.sha256(raw).hexdigest()
    refused: dict[str, str] = {}
    if local:
        entries, refused = local_entries()
        lock_name = _local_name(entries.get(system))
    else:
        entries, lock_name = lock(folder), f"{folder.name}/lock.json"
    entry = entries.get(system)
    pinned = (type(entry) is dict and {"manifest", "reference"} <= set(entry)
              and (local or set(entry) <= {"manifest", "reference", "map", "options"})
              and entry.get("manifest") == digest and entry.get("reference") == reference_digest)
    if pinned:
        problem = None
    elif system in refused:  # T24: an entry edited outside the review, or copied from elsewhere
        problem = f"The {system} manifest isn't pinned: {refused[system]}. Bounded Response observes only."
    elif local and entry:
        problem = (f"The {system} manifest or its reference changed since {lock_name}: Bounded Response observes only "
                   f"until it is reviewed again (bounded-agent review {system}).")
    else:
        problem = (f"The {system} manifest or its reference isn't pinned in {lock_name}: Bounded Response observes only."
                   + (f" Review it to pin it: bounded-agent review {system}." if local else ""))
    return Manifest(data, path.parent, digest, reference_digest, pinned, problem, entry if pinned else None, lock_name)
