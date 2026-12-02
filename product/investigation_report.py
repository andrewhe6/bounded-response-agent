"""The Investigation agent's report (CODE-4, from product/investigation.py): its JSON schema, and its check, by
which every fact, explanation, technique and follow-up finding cites the evidence it rests on."""

from __future__ import annotations

import copy
import re
from typing import Any

from product import techniques
from product.model_calls import MAX_MODEL_JSON_BYTES, _json_object


FINDINGS = ("contained", "continuing", "side_effect")
FOLLOW_UP_SCHEMA: dict[str, Any] = {
    "type": "object", "additionalProperties": False,
    "properties": {"finding": {"type": "string", "enum": list(FINDINGS)},
                   "units": {"type": "array", "maxItems": 12, "items": {"type": "string", "minLength": 1,
                                                                        "maxLength": 120}},
                   "evidence_ids": {"type": "array", "maxItems": 12,
                                    "items": {"type": "string", "minLength": 1, "maxLength": 300}},
                   "summary": {"type": "string", "minLength": 1, "maxLength": 500}},
    "required": ["finding", "units", "evidence_ids", "summary"]}


# The event IDs a report may cite, when the capture's analysis profile names no pattern of its own
# (O3a: the connector's profile gives its system's, `event_id_pattern`).
EVENT_ID_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,63}$"

# SKILL-2 (D66): what the model writes where it wrote observations and hypotheses. Each fact rests on the events
# that show it; each explanation is routine or concerning, on its events (none when it rests on what is missing).
# Trusted code checks them and writes `observations` and `hypotheses` from them, so every reader keeps working.
MAX_FACTS, MAX_EXPLANATIONS, MAX_CITED, STATED_MAX = 8, 6, 6, 240
KINDS = ("routine", "concerning")
STATED = {"type": "string", "minLength": 1, "maxLength": STATED_MAX}
FACT_SCHEMA = {"type": "object", "additionalProperties": False,
               "properties": {"text": STATED,
                              "event_ids": {"type": "array", "minItems": 1, "maxItems": MAX_CITED,
                                            "items": {"type": "string", "pattern": EVENT_ID_PATTERN}}},
               "required": ["text", "event_ids"]}
EXPLANATION_SCHEMA = {"type": "object", "additionalProperties": False,
                      "properties": {"kind": {"type": "string", "enum": list(KINDS)}, "text": STATED,
                                     "event_ids": {"type": "array", "maxItems": MAX_CITED,
                                                   "items": {"type": "string", "pattern": EVENT_ID_PATTERN}}},
                      "required": ["kind", "text", "event_ids"]}

REPORT_SCHEMA: dict[str, Any] = {"type": "object", "additionalProperties": False,
    "properties": {
        "assessment": {"type": "string", "minLength": 1, "maxLength": 500},
        "risk_level": {"type": "string", "enum": ["routine", "needs_review", "insufficient_evidence"]},
        "confidence": {"type": "string", "enum": ["low", "medium", "high"]},
        "facts": {"type": "array", "maxItems": MAX_FACTS, "items": FACT_SCHEMA},
        "explanations": {"type": "array", "maxItems": MAX_EXPLANATIONS, "items": EXPLANATION_SCHEMA},
        "missing_evidence": {"type": "array", "maxItems": 12,
                             "items": {"type": "string", "minLength": 1, "maxLength": 300}},
        "event_ids": {"type": "array", "maxItems": 12,
                      "items": {"type": "string", "pattern": EVENT_ID_PATTERN}},
        "reference_ids": {"type": "array", "maxItems": 12,
                          "items": {"type": "string",
                                    "pattern": "^(ASSET|BASE|BEH)-[A-Z0-9-]{1,40}$"}},
        # The capture's anomalies in the system's counters (N5c) that the report relies on; often none.
        "anomaly_ids": {"type": "array", "maxItems": 12,
                        "items": {"type": "string", "pattern": "^ANOM-[0-9A-F]{12}$"}},
        "response_review": {"type": "boolean",
                            "description": "true when risk_level is needs_review, false when it is routine"},
        # T3 (D50): ATT&CK techniques of the vetted subset the activity is consistent with, each on its events.
        "techniques": {"type": "array", "maxItems": 4, "items": {
            "type": "object", "additionalProperties": False,
            "properties": {"id": {"type": "string", "pattern": r"^T[0-9]{4}(\.[0-9]{3})?$"},
                           "event_ids": {"type": "array", "minItems": 1, "maxItems": 6,
                                         "items": {"type": "string", "pattern": EVENT_ID_PATTERN}},
                           "why": {"type": "string", "minLength": 1, "maxLength": 300}},
            "required": ["id", "event_ids", "why"]}},
    },
    "required": ["assessment", "risk_level", "confidence", "facts", "explanations",
                 "missing_evidence", "event_ids", "reference_ids", "anomaly_ids", "response_review", "techniques"]}
MAX_TECHNIQUES = 4


def report_schema(event_id_pattern: Any = None, *, follow_up: bool = False) -> dict[str, Any]:
    """The report schema, with the event IDs the capture's system uses (a short regular expression
    from its analysis profile); the generic pattern when it names none or a malformed one. A
    follow-up's report also says what the action did (Q27b)."""
    pattern = EVENT_ID_PATTERN
    if type(event_id_pattern) is str and 0 < len(event_id_pattern) <= 200:
        try:
            re.compile(event_id_pattern)
            pattern = event_id_pattern
        except re.error:
            pass
    schema = copy.deepcopy(REPORT_SCHEMA)
    schema["properties"]["event_ids"]["items"]["pattern"] = pattern
    for key in ("techniques", "facts", "explanations"):
        schema["properties"][key]["items"]["properties"]["event_ids"]["items"]["pattern"] = pattern
    if follow_up:
        schema["properties"]["follow_up"] = copy.deepcopy(FOLLOW_UP_SCHEMA)
        schema["required"].append("follow_up")
    return schema


class ReportCitationError(ValueError):
    """A report cites evidence outside the records available to this run."""


class ReportRuleError(ReportCitationError):
    """A report whose risk level and response_review disagree: corrected once, as a citation is
    (found live, revision 12: the model reported needs_review with response_review false)."""


def _validate_report(raw: str, events: set[str], references: set[str],
                     anomalies: set[str] | frozenset[str] = frozenset(), *, follow_up: bool = False) -> dict[str, Any]:
    report = _json_object(raw, MAX_MODEL_JSON_BYTES)
    if type(report) is dict:
        report.setdefault("techniques", [])  # a reply with no technique names none
    if set(report) != set(REPORT_SCHEMA["properties"]) | ({"follow_up"} if follow_up else set()):
        raise ValueError("The model report has missing or unknown fields.")
    if follow_up:
        found = report["follow_up"]
        if (type(found) is not dict or set(found) != set(FOLLOW_UP_SCHEMA["properties"])
                or found["finding"] not in FINDINGS or type(found["summary"]) is not str
                or not 1 <= len(found["summary"]) <= 500
                or any(type(found[key]) is not list or len(found[key]) > 12
                       or any(type(item) is not str or not 1 <= len(item) <= 300 for item in found[key])
                       for key in ("units", "evidence_ids"))):
            raise ValueError("Invalid follow_up: a finding, its units, its evidence IDs and a summary.")
    if (type(report["risk_level"]) is not str
            or report["risk_level"] not in {"routine", "needs_review", "insufficient_evidence"}):
        raise ValueError("Invalid risk level.")
    if (type(report["confidence"]) is not str or report["confidence"] not in {"low", "medium", "high"}
            or type(report["response_review"]) is not bool):
        raise ValueError("Invalid confidence or review value.")
    if type(report["assessment"]) is not str or not 1 <= len(report["assessment"]) <= 500:
        raise ValueError("Invalid assessment.")
    for key in ("missing_evidence", "event_ids", "reference_ids", "anomaly_ids"):
        values = report[key]
        if (type(values) is not list or len(values) > 12
                or any(type(item) is not str or not 1 <= len(item) <= 300 for item in values)
                or len(values) != len(set(values))):
            raise ValueError(f"Invalid report field: {key}.")
    if not set(report["event_ids"]) <= events:
        raise ReportCitationError("The model cited event IDs outside the retrieved events.")
    if not set(report["reference_ids"]) <= references:
        raise ReportCitationError("The model cited reference IDs it did not open.")
    if not set(report["anomaly_ids"]) <= set(anomalies):
        raise ReportCitationError("The model cited anomaly IDs the capture does not hold.")
    report["techniques"] = _techniques(report["techniques"], events)
    if report["risk_level"] != "insufficient_evidence" and (not report["event_ids"] or not report["reference_ids"]):
        raise ReportCitationError("The model must cite events and opened reference records.")
    if report["risk_level"] == "routine" and report["response_review"]:
        raise ReportRuleError("Routine assessment cannot request Response review.")
    if report["risk_level"] == "needs_review" and not report["response_review"]:
        raise ReportRuleError("A needs-review assessment must request Response review.")
    _stated(report, events)
    return report


def _cited(item: Any, keys: set[str], *, least: int) -> bool:
    """One fact or explanation: its fields, its text, and its event IDs (unique, at most six)."""
    return (type(item) is dict and set(item) == keys and type(item["text"]) is str
            and 1 <= len(item["text"]) <= STATED_MAX and type(item["event_ids"]) is list
            and least <= len(item["event_ids"]) <= MAX_CITED
            and all(type(event) is str and 1 <= len(event) <= 300 for event in item["event_ids"])
            and len(set(item["event_ids"])) == len(item["event_ids"]))


def observation(fact: dict[str, Any]) -> str:
    """The text field a fact becomes (`observations`): its text and, where they fit, its events."""
    cited = f"{fact['text']} ({', '.join(fact['event_ids'])})"
    return cited if len(cited) <= 300 else fact["text"]


def _stated(report: dict[str, Any], events: set[str]) -> None:
    """SKILL-2 (D66): the report's facts and explanations, checked, and the text fields written from them. Each
    cites only events the run retrieved; unless the evidence is insufficient, there is a fact and both a routine
    and a concerning explanation (a miss is corrected once, as a citation is)."""
    facts, explanations = report["facts"], report["explanations"]
    if (type(facts) is not list or len(facts) > MAX_FACTS
            or not all(_cited(item, {"text", "event_ids"}, least=1) for item in facts)
            or len({item["text"] for item in facts}) != len(facts)):
        raise ValueError("Invalid report field: facts, each a text and the one to six event IDs it rests on.")
    if (type(explanations) is not list or len(explanations) > MAX_EXPLANATIONS
            or not all(_cited(item, {"kind", "text", "event_ids"}, least=0) and item["kind"] in KINDS
                       for item in explanations)
            or len({item["text"] for item in explanations}) != len(explanations)):
        raise ValueError("Invalid report field: explanations, each routine or concerning, a text and its event IDs.")
    if not {event for item in (*facts, *explanations) for event in item["event_ids"]} <= events:
        raise ReportCitationError("A fact or an explanation cites event IDs outside the retrieved events.")
    if report["risk_level"] != "insufficient_evidence":
        if not facts:
            raise ReportRuleError("State at least one fact, with the event IDs it rests on.")
        if {item["kind"] for item in explanations} != set(KINDS):
            raise ReportRuleError("Weigh at least one routine and one concerning explanation, each on its events.")
    report["observations"] = [observation(item) for item in facts]
    report["hypotheses"] = [f"{item['kind'].capitalize()}: {item['text']}" for item in explanations]


def _techniques(found: Any, events: set[str]) -> list[dict[str, Any]]:
    """T3 (D50): the report's techniques, each vetted and resting on events the run retrieved."""
    vetted = techniques.knowledge()
    if (type(found) is not list or len(found) > MAX_TECHNIQUES
            or any(type(item) is not dict or set(item) != {"id", "event_ids", "why"} for item in found)):
        raise ValueError("Invalid report field: techniques.")
    out: list[dict[str, Any]] = []
    for item in found:
        if (type(item["id"]) is not str or type(item["why"]) is not str or not 1 <= len(item["why"]) <= 300
                or type(item["event_ids"]) is not list or not 1 <= len(item["event_ids"]) <= 6
                or any(type(event) is not str for event in item["event_ids"])):
            raise ValueError("Invalid report field: techniques.")
        if vetted is None or not vetted.is_attack(item["id"]):
            raise ReportCitationError(f"{item['id']} isn't a technique of the vetted subset: name one it lists.")
        if not set(item["event_ids"]) <= events:
            raise ReportCitationError(f"The technique {item['id']} cites events outside the retrieved events.")
        if item["id"] in {entry["id"] for entry in out}:
            raise ValueError("Invalid report field: techniques name one technique once.")
        out.append({"id": item["id"], "event_ids": list(dict.fromkeys(item["event_ids"])), "why": item["why"]})
    return out
