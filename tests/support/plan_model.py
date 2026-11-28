"""A Response agent's model, scripted for section T (T8): it proposes trusted code's first worked-out plan as its
own option, with a recommendation for what the system doesn't offer."""

from __future__ import annotations

import json
from types import SimpleNamespace


class PlanModel:
    """The Response agent's model, scripted: it proposes trusted code's first plan as its own option, with a
    recommendation for what the system doesn't offer."""

    def __init__(self):
        self.requests = []
        self.responses = self

    async def create(self, **request):
        self.requests.append(request)
        sent = json.loads(request["input"])
        plan = sent["techniques"]["plans"][0]
        first = plan["steps"][0]
        missing = sent["techniques"]["missing"][0]["countermeasures"][0]
        body = {"action": first["operation"], "target": first["target"],
                "rationale": {"stops": "The flagged sign-ins.", "stops_event_ids": [], "leaves_open": "",
                              "why_this_option": plan["why"]},
                "other_options": [{"action": name, "would_stop": "synthetic", "why_not": "synthetic"}
                                  for name in sent["exact_targets"] if name != first["operation"]],
                "mission_impact": "One client and one account only.",
                "open_questions": [{"question": "Intent is not established.", "settled_by": "What happens next."}],
                "preconditions": ["Recheck the evidence."], "event_ids": sent["allowed_citations"]["event_ids"][-4:],
                "reference_ids": ["BASE-SIGNIN", "POL-SIGNIN-RESPONSE"], "anomaly_ids": [], "plan_next": None,
                "parameters": first["parameters"], "duration_seconds": first["duration_seconds"], "option": "own",
                "steps": plan["steps"], "why_more_disruptive": None,
                "recommendations": [{"operation": "multi_factor_authentication", "target": "", "why": "a second factor",
                                     "d3fend": missing["id"]}]}
        return SimpleNamespace(id="response-plan", status="completed", output=[], output_text=json.dumps(body))
