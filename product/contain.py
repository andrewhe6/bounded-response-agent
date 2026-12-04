"""Contain first (decision D73, task SPEED-5): what trusted code holds in place of the Investigation agent's report
when a reviewed rule's flag contains first, before any model.

The record says plainly that no model has assessed the activity: its risk is the rule's flag, never a finding. It
binds what an Investigation report binds (the run, the window, the reviewed reference's digest, the evidence's
digest and newest event), so the Response agent's checks, the Policy Gate, the automatic checks and the grant read
it as they read any report, and cite only the flagged events it holds. Nothing here decides or sends anything.
"""

from __future__ import annotations

import secrets
from datetime import datetime, timezone
from typing import Any

MAX_CITED = 12
UNASSESSED = "No model has assessed it yet: the analysis that follows does."


async def _read(client: Any, name: str, args: dict[str, Any]) -> dict[str, Any]:
    reply = await client.call_tool(name, args)
    content = getattr(reply, "structured_content", None)
    if getattr(reply, "is_error", False) or type(content) is not dict:
        raise ValueError("A contain-first read returned an error.")
    return content


async def trusted_report(client: Any, *, run_id: str, minutes: int, rule: str, flagged: list[str]) -> dict[str, Any] | None:
    """The record trusted code holds for a reviewed rule's flag, from the capture `client` reads; None when the
    capture can't bind it (another run, no event, no reviewed reference)."""
    events = await _read(client, "get_it_recent_events", {"minutes": minutes, "limit": 100})
    catalog = await _read(client, "get_reference_catalog", {})
    if events.get("status") != "ok" or catalog.get("status") != "ok" or events.get("run_id") != run_id:
        return None
    listed = [item["event_id"] for item in events.get("events") or []]
    cited = [item for item in listed if item in set(flagged)][-MAX_CITED:] or listed[-1:]
    if not cited:
        return None
    return {"report_id": "RPT-" + secrets.token_hex(6).upper(), "created_at": datetime.now(timezone.utc).isoformat(),
            "run_id": run_id, "window_minutes": events["window_minutes"], "window_start": events["window_start"],
            "window_end": events["window_end"], "reference_version": catalog["version"],
            "reference_sha256": catalog["sha256"], "model": None,
            "risk_level": "needs_review", "confidence": "low",
            "assessment": f"Contain first: the reviewed rule {rule} flagged this activity. {UNASSESSED}",
            "response_review": True, "event_ids": cited, "facts": [], "explanations": [], "techniques": [],
            "techniques_seen": [], "missing_evidence": [UNASSESSED],
            "limitations": list(dict.fromkeys([*(events.get("limitations") or []), UNASSESSED])),
            "mode": getattr(client, "mode", None), "event_sequence": str(events["latest_sequence"]),
            "evidence_digest": client.digest(), "contain_first": rule}
