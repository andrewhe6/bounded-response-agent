"""DASH-12: which changes can't be undone, for the page to mark them. It reads the connector's action registry and the
decision history; it decides nothing, and no gate, tier or grant reads it.

- A *permanent* action is a forward action or a repair with no registered reversal (today one shipped system's repair; a
  system whose manifest offers more names them the same way). Monitoring changes nothing, and an undo is a reversal.
- An *undo no longer possible* is a decision whose control was applied and whose undo the system then refused because
  it moved on: the control was changed outside Bounded Response, or is no longer the one it applied.
"""

from __future__ import annotations

from typing import Any, Mapping

# An undo refused for one of these won't succeed later either; other refusals (a grant, the audit, an undo another
# needs first) are passing, and the control's own end (`denied_ended`) left nothing to undo.
LOST = {
    "denied_foreign_control": "the control was changed outside Bounded Response since",
    "denied_not_own_control": "the system no longer shows it as the control Bounded Response applied",
}


def permanent(catalog: Any, action: Any) -> bool:
    """Whether `action` is a change with no undo in `catalog`'s registry."""
    registry = getattr(catalog, "REGISTRY", None) or {}
    entry = registry.get(action) if type(action) is str else None
    if entry is None or action == getattr(catalog, "MONITORING", None):
        return False
    return getattr(entry, "reversal", None) is None and getattr(entry, "reverses", None) is None


def no_undo(catalog: Any, action: Any) -> str | None:
    """OPT-7 (D74): why a forward action of `catalog` can't be undone, from its manifest; None for any other. Approving
    one takes one more acknowledgement on the page, the terminal and the hub, and the server checks it."""
    entry = (getattr(catalog, "REGISTRY", None) or {}).get(action) if type(action) is str else None
    reason = getattr(entry, "permanent", None)
    return reason if type(reason) is str and reason else None


ACKNOWLEDGE = "This change can't be undone: approve it with the acknowledgement that you understand that."


def permanent_actions(catalog: Any) -> list[str]:
    """Every action of `catalog` that `permanent` names, in order."""
    return sorted(name for name in (getattr(catalog, "REGISTRY", None) or {}) if permanent(catalog, name))


def applied(catalog: Any, incident: Mapping[str, Any]) -> bool:
    """Whether an incident applied a change with no undo: a verified control or a repair it recorded as changed."""
    changes = incident.get("changes")
    return any(permanent(catalog, action) for action in changes) if isinstance(changes, list) else False


def undo_lost(decision: Mapping[str, Any]) -> str | None:
    """Why a decision's control can no longer be undone, in words; None when it still can, or never applied."""
    undo = decision.get("undo")
    if not isinstance(undo, Mapping) or undo.get("status") == "restored":
        return None
    return LOST.get(str(undo.get("reason") or undo.get("status") or ""))
