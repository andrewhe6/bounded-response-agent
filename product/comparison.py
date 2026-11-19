"""The checked comparison: the shape every connector's comparison of responses follows.

Decision's comparison is trusted code's account of every candidate response, computed from one
capture before any model reads it. Each connector builds its own (what an action would change is
the system's business), but the core reads every candidate through the same fields:

- `action`, `target`: the registered action and its exact target.
- `disruption_rank`: lower is less disruptive; monitoring is the lowest.
- `preconditions_hold`, `failed_preconditions`: whether its own checks pass now, and which failed.
- `executable`: whether this build can run it.
- `would_stop_observed_activity`, `leaves_open`: whether it would stop every suspicious flow it
  could, and what it leaves open.
- `supporting_event_ids`: the transfers a containment proposal must cite.
- `enables`: the next step it makes possible (a two-step plan), or None.
- `affected_functions`, `mission_disruption`, `could_stop`: the business cost, in words.

The comparison as a whole has `candidates`, `mission` (with `mission_supported`),
`full_run_in_window`, `change_records` and `uncertainties`.
"""

from __future__ import annotations

from typing import Any, Mapping


def less_disruptive_eligible(checked: Mapping[str, Any], chosen: str) -> list[str]:
    """Eligible, executable candidates that would stop the activity and rank below the chosen action."""
    rank = next(item["disruption_rank"] for item in checked["candidates"] if item["action"] == chosen)
    return [item["action"] for item in checked["candidates"]
            if item["preconditions_hold"] and item["executable"] and item["would_stop_observed_activity"]
            and item["disruption_rank"] < rank]
