"""A control the system dropped (REAL-2, D79), over the sign-in test system.

A control Bounded Response applied and verified that no longer holds, though no `control_changed` event lifted it (as
after the app's own restart), is named in the watch's log and on the open incident, and counted as not in effect;
nothing sends it again by itself. One the system lifted by its own record (its time was up) is no surprise.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta

import pytest

from dashboard import log
from signin_dashboard import ATTACKER
from signin_dashboard import s  # noqa: F401 - a fixture


def headless(s):
    watch = s.app.state.watch
    watch.last_seen = None
    s.browser.portal.call(watch.tick)
    for name in ("analysis_task", "executor_task"):
        task = getattr(s.app.state, name, None)
        if task is not None and not task.done():
            s.browser.portal.call(lambda: task)


def applied(s):
    watch = s.app.state.watch
    watch.settings = replace(watch.settings, analyze_headless=True)
    headless(s)
    s.system.failures(ATTACKER, 6)
    headless(s)
    headless(s)
    assert s.system.limits == {ATTACKER: 3}
    headless(s)  # the control holds at this scan
    assert "rate_limit_logins" in watch.held_own


def test_a_control_the_app_dropped_is_named_and_never_sent_again(s):
    applied(s)
    s.system.limits.clear()  # the app restarted and kept no limit; nothing recorded that
    headless(s)
    warned = [line for line in log(s.browser, "warn") if "no longer holds" in line]
    assert warned and "doesn't apply it again by itself" in warned[0]
    assert s.system.limits == {} and "rate_limit_logins" not in s.app.state.watch.held_own
    headless(s)
    assert len([line for line in log(s.browser, "warn") if "no longer holds" in line]) == 1  # named once


def test_a_control_lifted_by_the_systems_own_record_is_no_surprise(s):
    applied(s)
    s.system.now += timedelta(minutes=6)  # its five minutes are up: the system lifts it, with its own event
    headless(s)
    assert s.system.limits == {}
    assert not [line for line in log(s.browser, "warn") if "no longer holds" in line]



@pytest.mark.parametrize("restart", ["kept", "lifted"])
def test_a_new_run_that_no_longer_shows_a_control_is_named(s, restart):
    applied(s)
    if restart == "kept":
        s.system.contract.new_run()  # the app kept its limit, but its new run shows only what it holds this run
    else:
        s.system.reset()  # the app lifted its controls without an event
    headless(s)
    warned = [line for line in log(s.browser, "warn") if "started a new run and no longer shows" in line]
    assert warned and "doesn't apply it again by itself" in warned[0]
