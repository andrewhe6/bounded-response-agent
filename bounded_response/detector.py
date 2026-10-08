"""Deterministic, advisory-only assessment of synthetic SSH commands."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Mapping


@dataclass(frozen=True)
class DetectionRule:
    rule_id: str
    pattern: re.Pattern[str]
    review_level: str
    reason: str


_LEVEL_RANK = {"informational": 0, "review": 1, "high_review": 2}

_RULES = (
    DetectionRule(
        "download_execute_chain",
        re.compile(r"\b(?:curl|wget)\b[^\n|;]*(?:\||;)\s*(?:sudo\s+)?(?:sh|bash)\b", re.I),
        "high_review",
        "The command combines a network download with shell execution.",
    ),
    DetectionRule(
        "destructive_file_operation",
        re.compile(r"(?:^|[;&|]\s*)rm\s+(?:-[^\s]*[rf][^\s]*\s+|--recursive\b|--force\b)", re.I),
        "high_review",
        "The command appears to request a recursive or forced file removal.",
    ),
    DetectionRule(
        "credential_or_key_access",
        re.compile(r"(?:/etc/(?:shadow|gshadow)|/\.ssh/(?:id_[^/\s]+|authorized_keys)\b)", re.I),
        "high_review",
        "The command references a credential or private-key-related path.",
    ),
    DetectionRule(
        "encoded_execution",
        re.compile(r"(?:\bbase64\s+(?:--decode|-d)\b[^\n|;]*(?:\||;)\s*(?:sh|bash)\b|\beval\b)", re.I),
        "high_review",
        "The command contains an encoded-execution or dynamic-evaluation pattern.",
    ),
    DetectionRule(
        "account_change",
        re.compile(r"\b(?:useradd|userdel|usermod|groupadd|groupdel|passwd)\b", re.I),
        "review",
        "The command references account or group administration.",
    ),
    DetectionRule(
        "privilege_request",
        re.compile(r"(?:^|[;&|]\s*)(?:sudo|su)(?:\s|$)", re.I),
        "review",
        "The command requests execution with another user's privileges.",
    ),
    DetectionRule(
        "system_discovery",
        re.compile(r"^\s*(?:whoami|id|uname(?:\s|$)|hostname(?:\s|$))", re.I),
        "informational",
        "The command performs basic system or identity discovery.",
    ),
)


def assess_command_behavior(event: Mapping[str, Any]) -> dict[str, Any]:
    """Assess command text using transparent rules without executing it."""

    if not isinstance(event, Mapping):
        return _invalid_assessment("event must be an object")

    event_id = event.get("event_id")
    command = event.get("command")
    if not isinstance(event_id, str) or not event_id.strip():
        return _invalid_assessment("event_id must be a non-empty string")
    if not isinstance(command, str) or not command.strip():
        return _invalid_assessment("command must be a non-empty string", event_id=event_id)
    if len(command) > 4096:
        return _invalid_assessment("command exceeds 4096 characters", event_id=event_id)

    matches = [
        {
            "rule_id": rule.rule_id,
            "review_level": rule.review_level,
            "reason": rule.reason,
        }
        for rule in _RULES
        if rule.pattern.search(command)
    ]

    if matches:
        review_level = max(
            (match["review_level"] for match in matches), key=_LEVEL_RANK.__getitem__
        )
    else:
        review_level = "none"

    needs_review = review_level in {"review", "high_review"}
    return {
        "status": "ok",
        "event_id": event_id,
        "classification": "needs_review" if needs_review else "no_review_signal",
        "review_level": review_level,
        "matched_rules": matches,
        "limitations": [
            "This deterministic pattern assessment is not proof of malicious intent.",
            "Command text was inspected but never executed.",
        ],
    }


def recommend_bounded_response(event: Mapping[str, Any]) -> dict[str, Any]:
    """Map an assessment to a fixed, non-disruptive human response."""

    assessment = assess_command_behavior(event)
    if assessment["status"] != "ok":
        return {
            "status": "insufficient_evidence",
            "event_id": assessment.get("event_id"),
            "recommendation": "review_event",
            "human_approval_required": True,
            "automatic_action_taken": False,
            "assessment": assessment,
            "limitations": ["A valid command assessment could not be produced."],
        }

    recommendation_by_level = {
        "none": "no_action",
        "informational": "review_event",
        "review": "review_related_activity",
        "high_review": "escalate_to_human_operator",
    }
    recommendation = recommendation_by_level[assessment["review_level"]]

    return {
        "status": "ok",
        "event_id": assessment["event_id"],
        "recommendation": recommendation,
        "human_approval_required": recommendation != "no_action",
        "automatic_action_taken": False,
        "assessment": assessment,
        "limitations": [
            "The recommendation is advisory and does not modify users, sessions, or systems."
        ],
    }


def _invalid_assessment(message: str, *, event_id: str | None = None) -> dict[str, Any]:
    return {
        "status": "invalid_argument",
        "event_id": event_id,
        "classification": "unknown",
        "review_level": "unknown",
        "matched_rules": [],
        "limitations": [message],
    }
