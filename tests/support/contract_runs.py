"""Proposals and journals for the contract connector's executions."""

from __future__ import annotations
import asyncio
from fakes import FakeModel, final, final_report, proposal, settings
from product.response import ResponseRunner
from product.investigation import InvestigationRunner


def proposed(env, action, target, event_ids):
    """A real proposal: the notes capture, an Investigation report, and Response choosing `action`."""
    async def run():
        investigation = await env.connector.capture(5)
        report = (await InvestigationRunner(FakeModel(final_report(event_ids=event_ids, reference_ids=["BASE-NOTES"])),
                                      investigation, settings()).run(run_id=investigation.run_id))["report"]
        client = await env.connector.response_capture(5, end=report["window_end"])
        chosen = proposal(action=action, target=target, event_ids=event_ids,
                          reference_ids=["BASE-NOTES", "POL-NOTES-RESPONSE"])
        chosen["other_options"] = [{"action": other, "would_stop": "Synthetic", "why_not": f"Synthetic impact of {other}"}
                                  for other in env.connector.profile.actions if other != action]
        result = await ResponseRunner(FakeModel(final(chosen)), client, settings()).run(
            report=report, evidence_digest=client.digest())
        assert result["status"] == "completed", result
        return result["proposal"], report, client
    return asyncio.run(run())


def journaled(operation_id="OP-00000000AB01"):
    """The operations journal's dispatch hook: records each write it is asked to allow."""
    sent = []

    def before_write(action, sequence):
        sent.append((action, sequence))
        return True
    before_write.operation_id = operation_id
    return before_write, sent


def keyops_upload(env):
    env.notes.export(4096, process="sync-script", account="key-ops", destination="elsewhere.example.test")
    return ["nts-000001"]
