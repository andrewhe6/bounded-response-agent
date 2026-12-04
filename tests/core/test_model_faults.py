"""A model that misbehaves (RUN-6), offline: scripted replies and errors, the vendored warehouse reads, no key.

A reply that is cut off, isn't JSON, is far over the size cap, or comes after the timeout once tokens were spent; a
rate limit with `retry-after`; a server error. Each charges the analysis's budget (decision 0002: what the provider
reports, or 25,000 tokens as an accounting gap when it reports nothing), proposes nothing beyond what D46 allows,
and says why.
"""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import httpx2 as httpx  # the HTTP client the openai package is built on
import pytest
from openai import APIStatusError, InternalServerError, RateLimitError

from fakes import settings
from integrations.warehouse.adapter import WarehouseEvidence
from product import model_calls
from product.investigation import RUN_BUDGET, InvestigationRunner, RunBudget
from warehouse_reads import DockerReads

GATEWAY = "https://gateway.example.test/v1/responses"


def reply(text: str, *, status: str = "completed", given: int = 1200, taken: int = 300) -> SimpleNamespace:
    return SimpleNamespace(id="response-x", status=status, output=[], output_text=text,
                           usage=SimpleNamespace(input_tokens=given, output_tokens=taken))


def failure(kind, status: int, headers: dict[str, str] | None = None) -> APIStatusError:
    answer = httpx.Response(status, headers=headers or {}, request=httpx.Request("POST", GATEWAY))
    return kind("synthetic failure", response=answer, body=None)


class Scripted:
    """A Responses API stand-in: each step is a reply to return, an error to raise, or seconds to hang."""

    def __init__(self, *steps) -> None:
        self.steps, self.requests = list(steps), []
        self.responses = self

    async def create(self, **request):
        self.requests.append(request)
        step = self.steps.pop(0)
        if isinstance(step, BaseException):
            raise step
        if isinstance(step, (int, float)):
            await asyncio.sleep(step)
            return reply(json.dumps({"late": True}))
        return step


def investigate(model) -> tuple[dict, RunBudget]:
    async def run():
        evidence = await WarehouseEvidence(DockerReads("suspicious")).capture(5)
        budget = RunBudget()
        token = RUN_BUDGET.set(budget)
        try:
            return await InvestigationRunner(model, evidence, settings()).run(run_id=evidence.run_id), budget
        finally:
            RUN_BUDGET.reset(token)
    return asyncio.run(run())


def stages(result: dict) -> list[str]:
    return [entry["stage"] for entry in result["trace"]]


def test_a_reply_cut_off_at_its_output_cap_is_charged_and_gives_no_report():
    model = Scripted(reply('{"assessment": "The obser', status="incomplete", given=4000, taken=800))
    result, budget = investigate(model)
    assert result["status"] == "model_output_invalid" and result["report"] is None
    assert "incomplete" in result["message"] and result["retryable"] is True
    assert budget.calls == 1 and budget.tokens == 4800 and budget.gaps == 0


def test_a_reply_that_isnt_json_stops_the_analysis_and_is_charged():
    model = Scripted(reply("Sure! Here is my assessment of the events."))
    result, budget = investigate(model)
    assert result["status"] == "model_output_invalid" and result["report"] is None
    assert "invalid JSON" in result["message"] and result["retryable"] is True
    assert len(model.requests) == 1 and budget.calls == 1 and budget.tokens == 1500
    assert stages(result)[-1] == "report_rejected"


def test_a_reply_far_over_the_size_cap_is_refused_unread():
    huge = json.dumps({"assessment": "x" * (model_calls.MAX_MODEL_JSON_BYTES * 8)})
    model = Scripted(reply(huge, taken=30000))
    result, budget = investigate(model)
    assert result["status"] == "model_output_invalid" and result["report"] is None
    assert "exceeds its limit" in result["message"]
    assert budget.calls == 1 and budget.tokens == 31200


def test_a_reply_after_the_timeout_is_charged_as_an_accounting_gap(monkeypatch):
    monkeypatch.setattr("product.investigation.MODEL_TIMEOUT_SECONDS", 0.05)
    result, budget = investigate(Scripted(0.5))
    assert result["status"] == "model_unavailable" and result["retryable"] is True and result["report"] is None
    assert "timed out" in result["message"]
    # the provider may have spent tokens on it: it counts as 25,000, flagged as a gap in the accounting
    assert budget.calls == 1 and budget.tokens == model_calls.UNKNOWN_USAGE and budget.gaps == 1


@pytest.mark.parametrize("headers,seconds", [
    ({"retry-after": "30"}, 30),
    ({"retry-after-ms": "2500"}, 3),
    ({"retry-after": "Fri, 04 Dec 2099 12:00:00 GMT"}, model_calls.MAX_RETRY_AFTER),
    ({"retry-after": "soon"}, None),
    ({}, None),
])
def test_a_rate_limit_says_how_long_the_provider_asked_to_wait(headers, seconds):
    result, budget = investigate(Scripted(failure(RateLimitError, 429, headers)))
    assert result["status"] == "model_unavailable" and result["retryable"] is True and result["report"] is None
    assert result.get("retry_after") == seconds
    assert budget.calls == 1 and budget.gaps == 1


def test_a_server_error_is_unavailable_and_tried_again_later():
    result, budget = investigate(Scripted(failure(InternalServerError, 500)))
    assert result["status"] == "model_unavailable" and result["retryable"] is True
    assert result.get("retry_after") is None and budget.calls == 1


def test_retry_after_is_read_strictly_and_bounded():
    read = model_calls.model_retry_after
    assert read(ValueError("no response")) is None
    assert read(failure(RateLimitError, 429, {"retry-after": "-5"})) is None
    assert read(failure(RateLimitError, 429, {"retry-after": "999999"})) == model_calls.MAX_RETRY_AFTER
    assert read(failure(RateLimitError, 429, {"retry-after": "0"})) == 1
