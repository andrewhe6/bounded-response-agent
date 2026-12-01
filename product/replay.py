"""Replaying a kept capture through the analysis (U5): what would Investigation and Response say of it now?

A connector rebuilds the evidence from what `export()` kept (`connector.replay`), refusing one whose digest, manifest
or reviewed reference isn't the same. The analysis then reads only that evidence, through the same read-only
tools. Nothing here opens a store, issues a grant or reaches a system, so a replay can't change anything; its
proposal is judged by the Policy Gate for the record only.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Awaitable, Callable, Mapping

from product import decision_history, flowgraph, flowmap, gate, response
from product.integration import served_system
from product.precedents import TOOL, views


def flags_of(connector: Any, evidence: Any) -> list[dict[str, Any]]:
    """The rules Detection raises over a capture, with their counts."""
    view = connector.baseline_view(connector.reviewed_baseline())
    counts: dict[str, int] = {}
    for event in evidence.data.get("events") or []:
        match = connector.classify(event, view)
        if match is not None and match[1] == "alert":
            counts[match[0]] = counts.get(match[0], 0) + 1
    return [{"rule": rule, "count": count} for rule, count in sorted(counts.items())]


async def investigate(connector: Any, session: Any, saved: Mapping[str, Any], digest: str | None,
                      run: Callable[..., Awaitable[dict[str, Any]]]) -> dict[str, Any]:
    """The Investigation agent over a kept capture: its result, with its report when it completed."""
    evidence = connector.replay(saved, digest)
    return await run(connector.evidence_client(session, evidence), evidence.run_id, evidence.minutes)


def precedents_reader(connector: Any, session: Any, evidence: Any, records: list[dict[str, Any]],
                      now: datetime | None = None) -> Any:
    """The Response agent's read of these past records, as an instance reads its own (webapp/history.py)."""
    async def read(comparison: dict[str, Any]) -> dict[str, Any]:
        shown = decision_history.view(
            records, {"observed_comparison": comparison}, flags=flags_of(connector, evidence),
            anomalies=getattr(evidence, "anomalies", None) or [], policy=connector.pinned_policy(evidence.references),
            now=now or datetime.now(timezone.utc))
        bounded = decision_history.for_model(shown)
        if bounded is None:
            return {"shown": shown, "read": None}
        reply = await session.call_tool(TOOL, {"precedents_id": views.add(bounded)})
        return {"shown": shown, "read": reply.structured_content}
    return read


async def respond(connector: Any, session: Any, saved: Mapping[str, Any], digest: str | None, report: dict[str, Any],
                  run: Callable[..., Awaitable[dict[str, Any]]], records: list[dict[str, Any]] | None = None
                  ) -> dict[str, Any]:
    """The Response agent over a kept capture and a report on it, with these past records or with none."""
    evidence = connector.replay(saved, digest, response=True)
    pinned = connector.pinned_map()
    reviewed = pinned.get("map") if pinned.get("status") == "pinned" else None
    graph = flowgraph.from_capture(connector, evidence, None, None)
    review = response.FLOW_REVIEW.set(lambda comparison: flowmap.review(comparison, graph, reviewed, None))
    past = response.PRECEDENTS.set(None if records is None else
                                   precedents_reader(connector, session, evidence, records))
    try:
        result = await run(connector.evidence_client(session, evidence), report, evidence.digest())
    finally:
        response.PRECEDENTS.reset(past)
        response.FLOW_REVIEW.reset(review)
    if result.get("fixed"):  # a reply that can't be used is answered by trusted code, as on an instance
        result = {**result, "status": "completed", "proposal": result["fixed"]}
    return result


def gate_outcome(connector: Any, proposal: Mapping[str, Any], references: Any) -> dict[str, Any]:
    """What the Policy Gate says of a replayed proposal: for the record, since nothing is sent."""
    return gate.judge(gate.request(proposal, served_system(connector)), catalog=connector.catalog,
                      policy=connector.pinned_policy(references), now=datetime.now(timezone.utc),
                      **gate.plan_context(proposal))
