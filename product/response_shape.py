"""What a Response agent's reply may hold (CODE-4, from product/response.py): its fields and their limits, the
report and the anomalies it reads, and the JSON schema its reply follows."""

from __future__ import annotations

import re
from typing import Any



REASON_MAX_CHARS = 2000
MISSION_IMPACT_MAX_CHARS = 1000


# A proposal may leave out plan_next, which then means no next step, and anomaly_ids, which then
# means it cites no anomaly; parameters and duration_seconds, which then mean the option's usual
# ones (Q11: a targeted action's; an action with an exact target takes neither).
# Q13 (D35): `option` says whether the proposal is a listed option or one Response made itself; an
# own option's `steps` (the first is the proposal itself) and `recommendations` (operations no
# connector declares, for a person) may be left out too.
# Q26 (D41): `why_more_disruptive` may be left out too; after a rejection it says why a pick isn't less
# disruptive than the least disruptive option the operator rejected.
OPTIONAL_FIELDS = {"plan_next", "anomaly_ids", "parameters", "duration_seconds", "option", "steps", "recommendations",
                   "why_more_disruptive"}
# SKILL-3 (D66): `rationale`, `other_options` and `open_questions` where a reply held reason, alternatives and
# uncertainties. Trusted code checks them and writes `reason`, `alternatives` and `uncertainties` from them, so every
# reader and every older proposal keeps working; its own proposals carry the same fields, from the comparison.
FIELDS = ("action", "target", "rationale", "other_options", "mission_impact", "open_questions", "preconditions",
          "event_ids", "reference_ids", "anomaly_ids", "plan_next", "parameters", "duration_seconds", "option",
          "steps", "recommendations", "why_more_disruptive")
STOPS_MAX, LEAVES_OPEN_MAX, WHY_THIS_MAX, OPTION_TEXT_MAX = 400, 400, 1000, 135
QUESTION_MAX, SETTLED_MAX, MAX_QUESTIONS, MAX_STOPS_CITED = 300, 200, 8, 6
RATIONALE_KEYS = {"stops", "stops_event_ids", "leaves_open", "why_this_option"}
WHEN = ("now", "after", "if_continues")
MAX_STEPS, MAX_RECOMMENDATIONS = 4, 4
OPERATION = re.compile(r"^[a-z][a-z0-9_]{0,39}$")


WHY_MAX_CHARS = 500


# How past decisions are weighed is the `precedents` skill (D66).
# T4, T8 (D50, D51): the countermeasures beside the comparison, when the input holds them; how they are weighed
# is the `proposal-techniques` skill (D66).
PARAMETER = {"type": "object", "additionalProperties": False,
             "properties": {"name": {"type": "string"}, "value": {"type": "integer"}}, "required": ["name", "value"]}
ANOMALY_ID = {"type": "string", "pattern": "^ANOM-[0-9A-F]{12}$"}
ANOMALY_ID_RE = re.compile(r"ANOM-[0-9A-F]{12}")


def report_view(report: dict[str, Any]) -> dict[str, Any]:
    """The Investigation report as the Response agent reads it: a report with facts and explanations (SKILL-2,
    D66) without the text fields trusted code wrote from them, which only repeat them; an older one as it is."""
    if "facts" in report and "explanations" in report:
        return {key: value for key, value in report.items() if key not in {"observations", "hypotheses"}}
    return report


def captured_anomalies(context: dict[str, Any]) -> set[str]:
    """The IDs of the anomalies the capture froze (N5c): the only ones a proposal may cite."""
    return {item["anomaly_id"] for item in context.get("anomalies") or []
            if type(item) is dict and type(item.get("anomaly_id")) is str}


def response_schema(profile: Any, core: Any = ()) -> dict[str, Any]:
    """The proposal's JSON schema for one connector: its comparable actions (C4e), the core's own options the pinned
    policy offers (`core`, OPT-1), and the next steps a two-step plan may name (M3d), which the comparison must also
    say are enabled."""
    names = [*profile.actions, *(name for name in core if name not in profile.actions)]
    other = {"type": "object", "additionalProperties": False,
             "properties": {"action": {"type": "string", "enum": names},
                            "would_stop": {"type": "string", "description": "What this option would stop."},
                            "why_not": {"type": "string", "description": "Why it wasn't picked."}},
             "required": ["action", "would_stop", "why_not"]}
    rationale = {"type": "object", "additionalProperties": False,
                 "properties": {"stops": {"type": "string", "description": "What the picked option stops."},
                                "stops_event_ids": {"type": "array", "maxItems": MAX_STOPS_CITED,
                                                    "items": {"type": "string"},
                                                    "description": "The event IDs of what it stops; none for "
                                                                   "monitoring."},
                                "leaves_open": {"type": "string",
                                                "description": "What it leaves open; empty when nothing."},
                                "why_this_option": {"type": "string"}},
                 "required": sorted(RATIONALE_KEYS)}
    question = {"type": "object", "additionalProperties": False,
                "properties": {"question": {"type": "string"},
                               "settled_by": {"type": "string", "description": "What would settle it."}},
                "required": ["question", "settled_by"]}
    return {"type": "object", "additionalProperties": False,
            "properties": {
                "action": {"type": "string", "enum": names},
                "target": {"type": "string"},
                "rationale": rationale,
                "other_options": {"type": "array", "items": other},
                "mission_impact": {"type": "string"},
                "open_questions": {"type": "array", "maxItems": MAX_QUESTIONS, "items": question},
                "preconditions": {"type": "array", "items": {"type": "string"}},
                "event_ids": {"type": "array", "minItems": 1, "maxItems": 12,
                              "items": {"type": "string", "minLength": 1, "maxLength": 300}},
                "reference_ids": {"type": "array", "items": {"type": "string"}},
                "anomaly_ids": {"type": "array", "maxItems": 12, "items": ANOMALY_ID},
                "plan_next": {"type": ["string", "null"], "enum": [*profile.plan_next_options, None]},
                "parameters": {"type": "array", "maxItems": 4, "items": PARAMETER},
                "duration_seconds": {"type": ["integer", "null"]},
                "option": {"type": "string", "enum": ["listed", "own"],
                           "description": "listed: one of the compared options, with steps []. own: a plan "
                                          "you made from the system's declared operations, its steps below."},
                "steps": {"type": "array", "maxItems": MAX_STEPS,
                          "description": "Only for an own option: the first step is this proposal, now; each "
                                         "later one runs after an earlier step is verified, or only if the "
                                         "activity goes on within within_seconds. Empty for a listed option.",
                          "items": {
                    "type": "object", "additionalProperties": False,
                    "properties": {"operation": {"type": "string"}, "target": {"type": "string"},
                                   "parameters": {"type": "array", "maxItems": 4, "items": PARAMETER},
                                   "duration_seconds": {"type": ["integer", "null"]},
                                   "when": {"type": "string", "enum": list(WHEN)},
                                   "within_seconds": {"type": ["integer", "null"]}},
                    "required": ["operation", "target", "parameters", "duration_seconds", "when", "within_seconds"]}},
                "why_more_disruptive": {"type": ["string", "null"],
                                        "description": "Only after a rejection: why this option is no less "
                                                       "disruptive than the least disruptive one rejected. "
                                                       "Otherwise null."},
                "recommendations": {"type": "array", "maxItems": MAX_RECOMMENDATIONS,
                                    "description": "Operations no connector of this system declares that an "
                                                   "operator could consider; never sent. Usually empty.",
                                    "items": {
                    "type": "object", "additionalProperties": False,
                    "properties": {"operation": {"type": "string"}, "target": {"type": "string"},
                                   "why": {"type": "string"},
                                   "d3fend": {"type": ["string", "null"],
                                              "description": "The D3FEND technique it applies, from "
                                                             "techniques.missing, or null."}},
                    "required": ["operation", "target", "why", "d3fend"]}},
            },
            "required": list(FIELDS)}
