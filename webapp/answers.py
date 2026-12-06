"""Answers taken at once (task DASH-11): an approval or a rejection a person gives while an analysis, a control or an
undo runs is recorded at once and carried out by Bounded Response as soon as that step ends, through the same checks,
review and grant as any answer. Nobody sends it again, and nothing says "busy".

- A queued answer runs before the watch's next scan once nothing it waits for runs, or at a running analysis's next
  boundary between stages (SPEED-4). Until it runs, the watch starts no new analysis or follow-up (`approval_held`),
  for at most HOLD_MAX_SECONDS; past that the answer still waits, and new activity is analyzed meanwhile.
- An approval: the Execution agent applies exactly that request, once, after the gate and the review run again. A
  rejection: nothing changes, and the Response agent re-thinks as any rejection allows (D41).
- An approval that finds the system changed under its request (the activity went on) is not an error: the request is
  read again at once (`renew`) and comes back as the same request, under the same ID, on newer evidence, for the
  person to approve again. No approval covers evidence the person didn't see.
- Observe only, a change of the reviewed reference and disabling the instance drop what is queued, as they withdraw
  every pending authority.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from time import monotonic
from typing import Any

from starlette.responses import JSONResponse

from product import operators
from webapp.state import Stage

QUEUE_MAX = 10           # answers queued at once; the oldest goes past that
HOLD_MAX_SECONDS = 315   # the watch waits at most this long for a queued answer before analyzing new activity
RENEW_SECONDS = 600      # how long a request read again waits for its newer proposal
KINDS = ("inbox", "card", "undo")


def renew_key(proposal: dict[str, Any]) -> str:
    """The request a renewed proposal stands for: the same action, target and values."""
    return json.dumps([proposal.get("action"), proposal.get("target"), proposal.get("parameters") or {}],
                      sort_keys=True)


class Answers(Stage):
    """The queue of a person's answers that wait for the running step, and renewed requests."""

    def queue_answer(self, kind: str, key: str, choice: str, body: dict[str, Any], source: str, what: str) -> Any:
        """Take the answer now; it runs as soon as the step that runs ends. 202, with what happens next."""
        self.queued_answers = [item for item in self.queued_answers if item["key"] != key]
        self.queued_answers.append({"kind": kind, "key": key, "choice": choice, "body": body, "source": source,
                                    "what": what, "since": monotonic(), "at": datetime.now(timezone.utc),
                                    "operator": operators.CURRENT.get()})  # TRUST-1: it runs as who gave it
        del self.queued_answers[:-QUEUE_MAX]
        where = "" if source == "dashboard" else f" from the {source}"
        self.watch.note("agent", f"the operator {'approved' if choice == 'approve' else 'rejected'} {what}{where}; it "
                                 "goes as soon as the current step ends")
        return JSONResponse({"queued": True, "id": key, "choice": choice, "message": self.answer_words(choice, what)},
                            status_code=202, headers={"Cache-Control": "no-store"})

    @staticmethod
    def answer_words(choice: str, what: str) -> str:
        if choice == "approve":
            return f"Approved: {what} runs as soon as the current step ends."
        return f"Rejected: {what}. Bounded Response takes it as soon as the current step ends."

    def approval_held(self) -> bool:
        """An answer waits for the running step, and goes before the watch's next analysis or follow-up."""
        return bool(self.queued_answers) and monotonic() < self.queued_answers[0]["since"] + HOLD_MAX_SECONDS

    def answer_busy(self, kind: str, choice: str = "approve") -> bool:
        """Whether an answer of this kind must wait for a step that runs now. An approval from the inbox goes at a
        running analysis's boundary (SPEED-4); a rejection, which the Response agent re-thinks, waits for the
        analysis to end (FIX-14: found on the range, it closed with no re-think while another analysis ran)."""
        running = self.executor_state["status"] == "running" or self.rollback_state["status"] == "running"
        control = running or self.executor_state["status"] == "ready"
        if kind == "card":
            return running
        if kind == "undo":
            return control or self.rollback_busy()
        if choice == "reject":
            return control or self.analysis_running()
        return control or (self.analysis_running() and not self.at_boundary)

    def answering_view(self) -> list[dict[str, Any]]:
        """What the person answered that runs as soon as the current step ends."""
        return [{"id": item["key"], "choice": item["choice"]} for item in self.queued_answers]

    def drop_answers(self) -> int:
        """Authority withdrawn (Observe only, a reference change, disabled): nothing queued runs."""
        count = len(self.queued_answers)
        self.queued_answers.clear()
        return count

    async def drain_answers(self) -> None:
        """Run each queued answer whose step has ended, oldest first, through its own route's checks."""
        for item in list(self.queued_answers):
            if item not in self.queued_answers or self.answer_busy(item["kind"], item["choice"]):
                continue
            if item["kind"] in {"inbox", "card"} and self.answer_deciding(item):
                continue  # D69: the Response agent decides its incident; it goes once that is done
            self.queued_answers.remove(item)
            waited = (datetime.now(timezone.utc) - item["at"]).total_seconds()
            try:
                reply = await self.run_answer(item)
            except Exception:  # noqa: BLE001 - said in the log; the request keeps its own state
                self.watch.note("warn", f"the queued answer to {item['what']} couldn't run; answer it again")
                continue
            answer = json.loads(reply.body) if reply.body else {}
            if reply.status_code == 202 and answer.get("queued"):
                continue  # a step began meanwhile: queued again
            if reply.status_code >= 300 and type(answer) is dict:  # said where the person looks, never as an error
                self.answer_notes.append({"id": item["key"], "at": datetime.now(timezone.utc).isoformat(),
                                          "text": f"Your {'approval' if item['choice'] == 'approve' else 'rejection'} of "
                                                  f"{item['what']} couldn't run: {str(answer.get('error', ''))[:200]}"})
            now = datetime.now(timezone.utc)
            self.time_stage("waited", datetime.fromtimestamp(now.timestamp() - waited, timezone.utc), now,
                            f"{'approval' if item['choice'] == 'approve' else 'rejection'} of {item['what']}")

    def answer_deciding(self, item: dict[str, Any]) -> bool:
        if item["kind"] == "card":
            return self.deciding_for(self.response_state.get("proposal")) is not None
        entry = next((entry for entry in self.inbox if entry["proposal"].get("action_id") == item["key"]), None)
        return entry is not None and self.deciding_for(entry["proposal"]) is not None

    async def run_answer(self, item: dict[str, Any]) -> Any:
        acting = operators.CURRENT.set(item.get("operator"))  # TRUST-1 (D77): recorded as the person who gave it
        try:
            if item["kind"] == "inbox":
                return await self.answer_inbox(item["body"], item["source"])
            if item["kind"] == "card":
                return await self.answer_card(item["body"], item["source"])
            return await self.answer_rollback(item["body"], item["source"])
        finally:
            operators.CURRENT.reset(acting)

    # ----- a request read again once the system changed under its approval -----

    def renew(self, proposal: dict[str, Any], why: str) -> None:
        """The person approved, and the system had moved on: read it again now; the same request comes back under its
        ID, on newer evidence, for the person to approve again."""
        self.renewing[renew_key(proposal)] = {"action_id": proposal.get("action_id"), "since": monotonic(),
                                              "action": proposal.get("action"), "target": proposal.get("target")}
        self.watch.look_again(f"lapsed-{proposal.get('action_id') or proposal.get('proposal_id')}",
                              f"the approval of {proposal.get('action')} -> {proposal.get('target')} couldn't be "
                              f"confirmed against the system as it is now ({why}); Bounded Response reads it again and "
                              "asks once more")
        self.incident("renewing", f"the operator's approval of {proposal.get('action')} -> {proposal.get('target')} "
                                  "couldn't be confirmed against the system as it is now, so Bounded Response reads it "
                                  "again and asks once more",
                      refs={"proposals": [proposal["proposal_id"]]} if proposal.get("proposal_id") else None)

    def take_renewal(self, proposal: dict[str, Any]) -> bool:
        """A newer proposal of a request read again keeps that request's ID and says why it asks again."""
        now = monotonic()
        for key, item in list(self.renewing.items()):
            if now >= item["since"] + RENEW_SECONDS:
                self.renewing.pop(key)
        found = self.renewing.pop(renew_key(proposal), None)
        if found is None or not found.get("action_id"):
            return False
        proposal["action_id"] = found["action_id"]
        proposal["renewed"] = ("Read again after your approval: the system had changed since it was proposed. This is "
                               "the same control on the latest evidence; approve it again to apply it.")
        return True

    def renewing_view(self) -> list[dict[str, Any]]:
        """Requests being read again after their approval, until their newer proposal comes."""
        now = monotonic()
        return [{"id": item["action_id"], "action": item["action"], "target": item["target"]}
                for item in self.renewing.values() if now < item["since"] + RENEW_SECONDS]
