"""Bounded autonomy (decision D11): the deterministic gate for one control without a
per-action approval.

An action qualifies only when the connector's registry (`catalog.AUTONOMY_ELIGIBLE`, code) and
the reviewed policy's `autonomy.eligible_actions` (data) both name it: today one action, the narrow
flow restriction of the first connector. Every check in `gate` must pass; one failure leaves the proposal to
the operator's normal approval, with the reason shown. A reversal, an undo or a repair is never
eligible.

The gate is pure. The server passes in what it already read and checked, and the connector's
action catalog; only trusted server code acts on the answer, by asking the grant authority for a
policy grant with a human grant's bindings. The model never sees the gate, its answer or the grant.

The operator picks one of three modes (decision D17): `bounded_autonomy` (the default, D11),
`approval_only` (every control waits for an exact approval) and `observe_only` (Bounded Response watches,
analyzes and proposes, and the grant authority refuses every grant, human or policy). A switch to a
mode that lets Bounded Response do less takes effect at once; one that lets it do more must be recorded
first.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from product.comparison import INCOMPLETE, PART_WINDOW, WHOLE_RUN, WHOLE_WINDOW, less_disruptive_eligible

# Decision D23: the kinds of action this build lets run under bounded autonomy, whatever the system:
# restricting one exact flow (reversible, the narrowest scope, verified by readback), and since D33 a
# rate limit on one target, which the system lifts itself when its time is up (and only within the
# policy's automatic limits: product/gate.py). A connector's registry names an action eligible only
# if its kind is here; the reviewed policy must name it too.
AUTONOMY_KINDS = frozenset({"restrict_flow", "rate_limit"})

ON, OFF, OBSERVE = "bounded_autonomy", "approval_only", "observe_only"
MODES = (ON, OFF, OBSERVE)
# How far each mode lets Bounded Response act: a switch up this scale must be recorded before it applies.
REACH = {OBSERVE: 0, OFF: 1, ON: 2}
DEFAULT_MODE = ON          # a fresh store starts with bounded autonomy on (D11); the switch persists
SETTING = "autonomy_mode"  # the store's setting that keeps the operator's switch
PART_EVIDENCE = "the system no longer holds the whole window of evidence"  # D45: what a request then says
CHECKS = ("mode", "policy_pinned", "review_due", "action_eligible", "within_limits", "eligible_now", "stops_activity",
          "least_disruptive", "flows_reviewed", "history_clear", "investigation_needs_review", "evidence_current",
          "mission_healthy", "nothing_executing", "budget", "cooldown")


def stored_mode(store: Any) -> str:
    """The operator's switch as saved: on for a fresh store, off whenever the store can't keep it."""
    if store is None or not getattr(store, "available", False):
        return OFF
    value = store.get_setting(SETTING, DEFAULT_MODE)
    return value if value in MODES else OFF


def limits(policy: Any) -> dict[str, Any] | None:
    """The reviewed policy's autonomy limits, or None."""
    value = policy.get("autonomy") if type(policy) is dict else None
    return value if type(value) is dict else None


def contain_rules(policy: Any) -> list[str]:
    """D73 (SPEED-5): the reviewed rules whose flag the policy lets contain first; none when it names none."""
    rules = (limits(policy) or {}).get("contain_first_rules")
    return [rule for rule in rules if type(rule) is str] if type(rules) is list else []


def eligible_actions(policy: Any, catalog: Any) -> list[str]:
    """The actions both this build's registry and the reviewed policy let run under a policy grant."""
    return [name for name in (limits(policy) or {}).get("eligible_actions") or []
            if name in catalog.AUTONOMY_ELIGIBLE and catalog.forward(name) is not None]


def review_due(policy: Any) -> date | None:
    try:
        return date.fromisoformat((limits(policy) or {})["review_due"])
    except (KeyError, TypeError, ValueError):
        return None


def policy_refusal(action: Any, policy: Any, today: date, catalog: Any) -> str | None:
    """Why the registry and the reviewed policy don't let `action` run under a policy grant today,
    or None when they do."""
    if limits(policy) is None:
        return "the reviewed policy sets no automatic limits"
    if action not in eligible_actions(policy, catalog):
        allowed = ", ".join(eligible_actions(policy, catalog)) or "no action"
        return f"{action} always needs your approval; only {allowed} may run automatically"
    due = review_due(policy)
    if due is None:
        return "the policy's automatic-action review date is unreadable"
    if today > due:
        return f"the policy's automatic-action review was due on {due.isoformat()}"
    return None


def authorized_at(ledger: list[dict[str, Any]]) -> list[datetime]:
    """When bounded autonomy authorized an action, oldest first (the store's autonomy ledger)."""
    times = []
    for entry in ledger:
        if entry.get("outcome") == "authorized":
            try:
                times.append(datetime.fromisoformat(entry["at"]))
            except (KeyError, TypeError, ValueError):
                continue
    return sorted(times)


def usage(policy: Any, ledger: list[dict[str, Any]], now: datetime) -> dict[str, Any]:
    """Bounded autonomy's budget and cooldown now, from the ledger and the policy's limits."""
    rules = limits(policy) or {}
    window = timedelta(seconds=rules.get("window_seconds") or 0)
    cooldown = timedelta(seconds=rules.get("cooldown_seconds") or 0)
    times = authorized_at(ledger)
    recent = [at for at in times if now - at < window]
    last = times[-1] if times else None
    return {"used": len(recent), "limit": rules.get("max_per_window"), "window_seconds": int(window.total_seconds()),
            "cooldown_seconds": int(cooldown.total_seconds()), "max_in_flight": rules.get("max_in_flight"),
            "last_authorized_at": last.isoformat() if last else None,
            "cooldown_until": (last + cooldown).isoformat() if last and now < last + cooldown else None,
            "budget_frees_at": (recent[0] + window).isoformat()
                               if recent and len(recent) >= (rules.get("max_per_window") or 0) else None}


def compared_minutes(proposal: dict[str, Any]) -> float:
    """How many minutes of the run the proposal's analysis compared; 0 when it doesn't say."""
    try:
        return (datetime.fromisoformat(proposal["window_end"])
                - datetime.fromisoformat(proposal["window_start"])).total_seconds() / 60
    except (KeyError, TypeError, ValueError):
        return 0


def gate(*, mode: str, store_available: bool, policy: Any, policy_pinned: bool, proposal: dict[str, Any],
         report: dict[str, Any], current: bool, executing: bool, ledger: list[dict[str, Any]],
         now: datetime, catalog: Any, window_minutes: int = 0, history: dict[str, Any] | None = None,
         contain_rule: str | None = None) -> dict[str, Any]:
    """Every check bounded autonomy needs, in order, and whether all passed. `window_minutes` is the window
    the operator set ([watch] window_minutes): an analysis that compared less never acts by itself.
    `history` is what the decision history says of this option (webapp/history.py `history_check`); without
    it the gate fails closed.

    Returns {"authorized", "checks": [{"check", "passed", "detail"}], "reason"}, where `reason` is
    the first failed check's detail: what the approval card shows as "Autonomy declined".
    """
    checks: list[dict[str, Any]] = []

    def check(name: str, passed: Any, ok: str, failed: str) -> None:
        checks.append({"check": name, "passed": bool(passed), "detail": ok if passed else failed})

    action = proposal.get("action")
    comparison = proposal.get("observed_comparison") or {}
    candidate: dict[str, Any] = next((item for item in comparison.get("candidates") or [] if item.get("action") == action), {})
    rules = limits(policy) or {}
    check("mode", store_available and mode == ON, "Bounded autonomy is on",
          "Bounded Response observes only, so no control runs" if mode == OBSERVE else
          "Bounded autonomy is switched off" if store_available else
          "the store is unavailable, so Bounded autonomy is off")
    check("policy_pinned", policy_pinned, "the reviewed policy's digest and version are the pinned ones",
          "the policy is not the pinned reviewed one")
    due = review_due(policy)
    check("review_due", due is not None and now.date() <= due,
          f"the policy's automatic-action review is due on {due.isoformat() if due else '?'}",
          f"the policy's automatic-action review was due on {due.isoformat()}" if due else
          "the policy's automatic-action review date is unreadable")
    refusal = policy_refusal(action, policy, now.date(), catalog)
    check("action_eligible", action in eligible_actions(policy, catalog),
          f"{action} may run automatically by this build and the reviewed policy",
          refusal or f"{action} may not run automatically")
    # Q11 (D33, D34): the policy gate judged the exact request automatic: its target, parameters and
    # duration within the policy's automatic limits. A targeted action never runs without that.
    judged = (proposal.get("gate") or {}).get("outcome")
    targeted = getattr(catalog.forward(action), "targeted", False) if type(action) is str else False
    check("within_limits", judged == "automatic" or (judged is None and not targeted),
          "the policy gate judged the request within its automatic limits" if judged else
          "an action with an exact target: the policy names it eligible",
          (proposal.get("gate") or {}).get("reason") or "the policy gate hasn't judged the request")
    check("eligible_now", candidate.get("preconditions_hold") is True and candidate.get("executable") is True,
          "its preconditions hold now and it is executable",
          "its preconditions don't hold now: " + ", ".join(candidate.get("failed_preconditions") or ["unknown"]))
    check("stops_activity", candidate.get("would_stop_observed_activity") is True,
          "it stops every observed suspicious flow",
          "it would not stop every observed suspicious flow: " + (", ".join(candidate.get("leaves_open") or [])
                                                                   or "no open flow it closes"))
    try:
        lesser = less_disruptive_eligible(comparison, action)
        # S5: where a pinned map reranked the options, the manifest's own ranking must agree too, so
        # a map never makes autonomy pick an option the manifest ranks above a lighter eligible one.
        if any("manifest_rank" in item for item in comparison.get("candidates") or []):
            lesser = list(dict.fromkeys([*lesser, *less_disruptive_eligible(comparison, action, "manifest_rank")]))
    except (KeyError, StopIteration, TypeError):
        lesser = ["unknown"]
    check("least_disruptive", not lesser, "no less disruptive eligible option would stop the activity",
          "a less disruptive eligible option exists: " + ", ".join(lesser))
    # S4 (decision D28): an option that may cut a flow no reviewed baseline or pinned map covers waits
    # for a person. Without the flow graph's review, whether it does is unknown: the gate fails closed.
    reviewed_flows = proposal.get("flow_review")
    flow_review: dict[str, Any] = reviewed_flows if type(reviewed_flows) is dict else {}
    reviewed = flow_review.get("status") == "ok"
    unreviewed = ((flow_review.get("options") or {}).get(action) or {}).get("flows")
    check("flows_reviewed", reviewed and unreviewed == [],
          "it would cut no flow that the reviewed baseline or a pinned map doesn't cover",
          "may interrupt an unreviewed flow: " + "; ".join(unreviewed) if reviewed and unreviewed
          else "the flow graph is unavailable, so whether it would cut an unreviewed flow is unknown")
    # U3 (D30, D49): an option rejected, failed or undone as wrong for the same unit within the policy's
    # window waits for a person; so does one whose decision isn't on record. Nothing in the history
    # makes any other check pass.
    past = history if type(history) is dict else {}
    caution = past.get("caution")
    check("history_clear", past.get("recorded") is True and caution is None,
          "the decision history has nothing against it on this unit within the policy's window",
          f"{caution['text']}; it waits for your approval until {caution['until'][:16].replace('T', ' ')} UTC" if caution else
          past.get("problem") or "the decision history is unavailable")
    if contain_rule is None:
        check("investigation_needs_review", report.get("risk_level") == "needs_review",
              "the Investigation agent assessed the activity as needing review",
              f"the Investigation agent assessed the activity as {report.get('risk_level') or 'unknown'}, not needs_review")
    else:  # D73: contain first, before any model: the reviewed rule's flag stands in for the assessment, and no more
        check("contain_first", contain_rule in contain_rules(policy) and proposal.get("selected_by") == "application",
              f"the reviewed rule {contain_rule} flagged it, and the reviewed policy lets its flag contain first with "
              "trusted code's pick; no model has assessed it yet",
              f"the reviewed policy doesn't let rule {contain_rule}'s flag contain first")
    # D45: an automatic action needs the whole window of evidence, and no approved change that could
    # have been recorded before it. A connector that doesn't say needs the whole run in the window.
    held = comparison.get("history") or (WHOLE_RUN if comparison.get("full_run_in_window") is True else INCOMPLETE)
    visible = comparison.get("changes_visible", True) is True
    whole = compared_minutes(proposal) >= window_minutes
    check("evidence_current", current and held in (WHOLE_RUN, WHOLE_WINDOW) and visible and whole,
          "the evidence is complete and current",
          f"the analysis compared less than the {window_minutes} minutes set as the window" if current and not whole else
          PART_EVIDENCE if current and held == PART_WINDOW else
          "an approved change may have been recorded before the window of evidence"
          if current and held == WHOLE_WINDOW else "the evidence is incomplete or changed since the proposal")
    check("mission_healthy", (comparison.get("mission") or {}).get("mission_supported") is True,
          "the mission is healthy", "the mission is not healthy")
    in_flight = 1 if executing else 0
    check("nothing_executing", in_flight < (rules.get("max_in_flight") or 0),
          "nothing else is executing", "another execution or rollback is running")
    seen = usage(policy, ledger, now)
    check("budget", seen["limit"] is not None and seen["used"] < seen["limit"],
          f"{seen['used']} of {seen['limit']} automatic actions used in {seen['window_seconds']} seconds",
          f"the budget of {seen['limit']} automatic actions per {seen['window_seconds']} seconds is used up")
    check("cooldown", seen["cooldown_until"] is None,
          f"the {seen['cooldown_seconds']}-second cooldown has passed",
          f"the cooldown runs until {seen['cooldown_until']}")
    failed = next((item for item in checks if not item["passed"]), None)
    return {"authorized": failed is None, "checks": checks, "reason": failed["detail"] if failed else None}
