"""A model that misbehaves (RUN-6), on the in-process sign-in app's dashboard with scripted agents.

A rate limit keeps the flags and waits at least as long as the provider asked, a Response reply that is cut off
or isn't JSON gets only what D46 allows (trusted code's pick, for a person's approval), and each says why on the
incident and in the log. Nothing is ever run automatically on a reply the checks couldn't use.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace

import httpx2 as httpx  # the HTTP client the openai package is built on
import pytest
from openai import RateLimitError

from dashboard import log
from fakes import settings
from product import investigation
from product.investigation import InvestigationRunner
from product.response import ResponseRunner
from signin_dashboard import analyze, ATTACKER
from signin_dashboard import s  # noqa: F401 - a fixture
from dashboard import tick
from webapp import deps


def limited(seconds: str) -> RateLimitError:
    answer = httpx.Response(429, headers={"retry-after": seconds},
                            request=httpx.Request("POST", "https://gateway.example.test/v1/responses"))
    return RateLimitError("synthetic rate limit", response=answer, body=None)


class Raising:
    def __init__(self, error: Exception) -> None:
        self.error, self.responses = error, self

    async def create(self, **_):
        raise self.error


class Replying:
    def __init__(self, *replies) -> None:
        self.replies, self.responses = list(replies), self

    async def create(self, **_):
        return self.replies.pop(0)


def flag(s):
    tick(s.browser, s.app)
    s.system.failures(ATTACKER, 6)
    return analyze(s)


def incident_lines(s) -> list[str]:
    found = s.app.state.dashboard.incidents.current or {}
    return [str(item.get("detail") or item.get("text") or "") for item in
            s.app.state.dashboard.store.incident_events(found.get("incident_id", ""))]


def test_a_rate_limit_keeps_the_flags_and_waits_as_long_as_the_provider_asked(s, monkeypatch):
    async def run(client, run_id, minutes, progress):
        return await InvestigationRunner(Raising(limited("900")), client, investigation.capped(
            replace(settings(), max_api_rounds=8)), progress).run(run_id=run_id, minutes=minutes)
    monkeypatch.setattr(deps, "run_live_investigation", run)
    overview = flag(s)
    watch = s.app.state.watch
    assert overview["response"]["proposal"] is None and watch.pending and s.system.limits == {}
    assert watch.retry_at - watch.clock() >= timedelta(seconds=890)  # the provider's 900 s, not the first 30 s
    said = [line for line in log(s.browser, "warn") if "asked to wait 900 seconds" in line]
    assert said and "nothing is proposed" in said[0]
    assert any("asked to wait 900 seconds" in line for line in incident_lines(s))


@pytest.mark.parametrize("reply", [
    SimpleNamespace(id="r-1", status="incomplete", output=[], output_text='{"action": "rate_limit_lo',
                    usage=SimpleNamespace(input_tokens=3000, output_tokens=800)),
    SimpleNamespace(id="r-1", status="completed", output=[], output_text="I would rate limit the client.",
                    usage=SimpleNamespace(input_tokens=3000, output_tokens=40)),
], ids=["cut off", "not JSON"])
def test_a_response_reply_that_cant_be_used_gets_only_trusted_codes_pick_for_approval(s, monkeypatch, reply):
    async def run(client, report, digest, progress):
        return await ResponseRunner(Replying(reply, reply), client, investigation.capped(
            replace(settings(), max_api_rounds=8)), progress).run(report=report, evidence_digest=digest)
    monkeypatch.setattr(deps, "run_live_response", run)
    overview = flag(s)
    proposal = overview["response"]["proposal"]
    assert s.system.limits == {}  # nothing ran automatically on it
    if proposal is not None:  # D46: trusted code's own pick, for a person's approval only
        assert proposal.get("fixed_order") and proposal["approval_required"] is True
    assert overview["response"]["status"] == "completed" and proposal is not None
    assert "reply couldn't be used" in overview["response"]["message"] and "needs your approval" in \
        overview["response"]["message"]
    assert any("reply couldn't be used" in line and "awaiting your approval" in line for line in log(s.browser))
