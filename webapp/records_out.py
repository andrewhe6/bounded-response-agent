"""Records out from one instance (FINAL-06): its audit journal and its closed incidents' reports, sent where the
system's `[forward]` table says (product/records_out.py).

Before a scan the watch starts a round, at most every `every_seconds`, with or without a dashboard open, and only in
the instance that holds the writer lease (one store, one cursor). Each batch is built on the server's loop from the
journal, the store and USE-3's report, sent on a thread, so a slow destination never holds a scan, and settled back on
the loop. A real system's records leave redacted (D78). `status`, the hub and `/api/health` show each destination.
"""

from __future__ import annotations

import asyncio
from typing import Any

from product import records_out
from webapp import deps
from webapp.state import Stage

INCIDENTS_READ = 200  # the newest incidents a round reads, as an incident's own lookup does (product/incidents.py)


class Forward(Stage):
    def init_forward(self) -> None:
        try:
            settings = deps.load_forward_settings()
        except ValueError:  # the connector's settings refused the same file first; this keeps the instance up
            settings = records_out.ForwardSettings()
        self.forwarder = records_out.Forwarder(settings, self.system_name(), self.store)
        self.forward_task: asyncio.Task[None] | None = None

    def forward_due(self) -> None:
        """Before a scan: start a round when one is due, none runs and this instance writes."""
        try:
            if (not self.forwarder.due() or (self.forward_task is not None and not self.forward_task.done())
                    or not self.lease.hold()):
                return
            self.forwarder.last_round = self.forwarder.clock()
            self.forward_task = asyncio.get_running_loop().create_task(self.forward_round())
        except Exception:  # records out never stops a scan
            pass

    async def forward_round(self) -> None:
        """One round for every destination: build on the loop, send on a thread, settle on the loop."""
        journal = deps.RuntimeJournal().directory / "audit.jsonl"
        redacted = not self.standing().synthetic  # D78: a real system's records leave redacted
        for name, _destination in self.forwarder.settings.destinations():
            for _ in range(records_out.MAX_BATCHES):
                incidents = self.store.incidents(INCIDENTS_READ) if self.store.available else []
                batch = self.forwarder.next_batch(name, journal, incidents, self.incident_report, redacted)
                if batch is None:
                    break
                error = await asyncio.to_thread(self.forwarder.deliver, batch)
                if not self.forwarder.settle(batch, error):
                    break

    def forward_view(self) -> dict[str, Any]:
        return self.forwarder.view()

    def end_forward(self) -> None:
        """The instance stops: a round still sending is left; its batch goes again, marked as a repeat."""
        task = getattr(self, "forward_task", None)
        if task is not None and not task.done():
            task.cancel()
