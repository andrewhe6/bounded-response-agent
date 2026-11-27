"""A Response reply for the warehouse, and a capture to run it on."""

from product.investigation import InvestigationRunner
from fakes import proposal, settings
from warehouse_reads import model_for, RUN
from integrations.warehouse.adapter import WarehouseEvidence
from integrations.warehouse.response import WarehouseResponseEvidence


def selection(action="continue_monitoring", **changes):
    """A fake model proposal for warehouse mode: one of the six, with the other five compared."""
    from integrations.warehouse import actions as warehouse_actions
    from integrations.warehouse import response as warehouse_response
    entry = warehouse_actions.REGISTRY.get(action)
    data = proposal(action=action, target=entry.target if entry else "",
        event_ids=["evt-000003"] if action in warehouse_response.NEEDS_SUSPICIOUS_TRANSFER else ["evt-000001"],
        reference_ids=["BASE-WH-ORDERS", "POL-WH-RESPONSE"])
    data["other_options"] = [{"action": other, "would_stop": "Synthetic", "why_not": f"Synthetic impact of {other}"}
                            for other in warehouse_response.ACTIONS if other != action]
    data.update(changes)
    return data


async def capture(reads, references=None):
    investigation = await WarehouseEvidence(reads, references).capture(5)
    result = await InvestigationRunner(model_for(), investigation, settings()).run(run_id=RUN)
    assert result["status"] == "completed"
    report = result["report"]
    response = await WarehouseResponseEvidence(reads, references).capture(5, end=report["window_end"])
    assert response is not investigation and response.digest() == report["evidence_digest"]
    return report, response
