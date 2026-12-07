"""The Mapper agent on demand (section S): `/api/map` and `/api/map/start`, and the System tab's map view.

The watch keeps the run's flow graph from its scans (S1); the overview shows it, the pinned map and
the drift between them (S6), and offers to map again. A mapping runs only when the operator asks,
from the System tab, never on a scan: it captures the run, builds its graph with the watch's latest
counters and container reads, freezes both into a map capture, runs the Mapper agent within its own
budget (S2, 4 calls and 100,000 tokens) and writes its draft beside the system's other drafts in
the private folder (S3). Nothing here changes the system or pins anything; the draft
counts only once a person reviews and pins it.

Attaching counts as the person asking (Q24a, D41): attach asks Bounded Response to map once it starts, or,
with no model set up yet, leaves `map_at_attach = "wanted"` in the store, and the instance runs
that one mapping itself at its next start with a model, if the system still has neither a pinned map
nor a draft. The store remembers that it ran.
"""

from __future__ import annotations

import asyncio
import secrets
from copy import deepcopy
from datetime import datetime, timezone
from typing import Any

from mcp import Client
from starlette.requests import Request
from starlette.responses import JSONResponse

from product import flowgraph, flowmap, mapper, paths
from product import watch as watch_loop
from product.investigation import RunBudget
from webapp import deps
from webapp.state import Stage

IDLE: dict[str, Any] = {"status": "idle", "message": "", "usage": None, "functions": [], "todo": 0, "finished_at": None,
        "draft": None}
MAP_SETTING = "map_at_attach"  # "wanted" by attach with no model yet; "ran" once a mapping started


class Mapping(Stage):
    """`/api/map`, `/api/map/start`, and the map view the overview carries."""

    def init_mapping(self) -> None:
        self.mapper_state: dict[str, Any] = deepcopy(IDLE)
        self.mapper_task: asyncio.Task | None = None
        self.last_draft: dict[str, Any] | None = None
        self._graph_view: tuple[Any, dict[str, Any] | None] = (None, None)

    def system_name(self) -> str:
        """The system's short name: its drafts folder (`drafts/<system>/`), as `bounded-agent draft` names it."""
        value = getattr(self.connector, "system", None)  # a contract system's name; another connector's own id
        return value if type(value) is str and value else str(self.connector.id)

    def run_graph(self) -> dict[str, Any] | None:
        """The watch's graph of the current run, as a snapshot, rebuilt only when it changed."""
        graph = self.watch.graph
        if graph is None:
            return None
        key = (graph.run_id, graph.updated_at)
        if self._graph_view[0] != key:
            self._graph_view = (key, graph.snapshot())
        return self._graph_view[1]

    def flowmap_view(self) -> dict[str, Any]:
        """The System tab's map: the run's graph, the pinned map, the drift between them, the Mapper agent."""
        graph = self.run_graph()
        try:
            found = self.connector.pinned_map()
        except (ValueError, OSError, KeyError, TypeError, AttributeError):
            found = {"status": "invalid", "map": None, "detail": "The reviewed map couldn't be read."}
        reviewed = found.get("map") if found.get("status") == "pinned" else None
        return {"graph": flowgraph.summary(graph), "problem": self.watch.graph_problem,
                "pinned": {"status": found.get("status"), "detail": found.get("detail"),
                           "reviewed_on": (reviewed or {}).get("reviewed_on"),
                           "functions": [item["label"] for item in (reviewed or {}).get("functions", [])]},
                "drift": flowmap.drift(graph, reviewed),
                "mapper": {**deepcopy(self.mapper_state), "running": self.mapping_running()}}

    def mapping_running(self) -> bool:
        return self.mapper_task is not None and not self.mapper_task.done()

    async def map_status(self, request: Request) -> Any:
        if not self.authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        return JSONResponse(self.flowmap_view(), headers={"Cache-Control": "no-store"})

    async def map_start(self, request: Request) -> Any:
        """The operator's `{"map": true}`: one mapping, now. It changes nothing in the system."""
        if not self.authorized(request):
            return JSONResponse({"error": "Local dashboard token required."}, status_code=403)
        try:
            data = await self.read_body(request, 64)
            if type(data) is not dict or set(data) != {"map"} or data["map"] is not True:
                raise ValueError
        except (ValueError, TypeError, UnicodeError):
            return JSONResponse({"error": "Supply exactly {\"map\": true}."}, status_code=400)
        if self.mapping_running():
            return JSONResponse({"error": "The Mapper agent is already mapping this system."}, status_code=409)
        if getattr(self, "paused", False):
            return JSONResponse({"error": "This instance is disabled: enable it to map."}, status_code=409)
        if self.watch.day_budget.spent():  # FINAL-02 (D85): no model call until the day's budget frees
            why = self.watch.day_budget.words()
            return JSONResponse({"error": f"{why[0].upper()}{why[1:]}."}, status_code=409)
        self.start_mapping()
        self.watch.note("agent", f"you asked the Mapper agent to map the system{self.where(request)}")
        return JSONResponse({"status": "running"}, status_code=202)

    def start_mapping(self) -> None:
        self.mapper_state = {**deepcopy(IDLE), "status": "running", "message": "Capturing the run's flows."}
        self.mapper_task = asyncio.create_task(self.run_mapping())
        self.app.state.mapper_task = self.mapper_task
        self.store.set_setting(MAP_SETTING, "ran")

    def has_map(self) -> bool:
        """A pinned map beside the manifest, or a draft waiting for a person."""
        try:
            pinned = self.connector.pinned_map().get("status") == "pinned"
        except (ValueError, OSError, KeyError, TypeError, AttributeError):
            pinned = False
        return pinned or (paths.config_dir() / "drafts" / self.system_name() / "map.json").is_file()

    def map_at_start(self) -> bool:
        """Q24a: the one mapping attach asked for with no model set up, run at the first start with one,
        if the system still has no map. Never on a scan; True when it started."""
        if (self.store.get_setting(MAP_SETTING) != "wanted" or getattr(self, "paused", False)
                or self.mapping_running() or not deps.model_configured() or self.has_map()):
            return False
        if self.watch.day_budget.spent():  # FINAL-02: it stays wanted, for the next start
            self.watch.note("warn", f"the Mapper agent maps the system at the instance's next start, not now: "
                                    f"{self.watch.day_budget.words()}")
            return False
        self.start_mapping()
        self.watch.note("agent", "the Mapper agent maps the system, as attaching it asked, now that a model is set up")
        return True

    async def run_mapping(self) -> None:
        """Capture, build the graph, run the Mapper agent within its budget, and write the draft."""
        state = self.mapper_state
        budget = RunBudget(mapper.MAPPER_CALLS, mapper.MAPPER_TOKENS, on_spend=self.count_model_use,
                           day=self.watch.day_budget)  # FINAL-02: and the system's budget for the day
        try:
            evidence = await self.connector.capture(watch_loop.AUTO_MINUTES)
            graph = flowgraph.from_capture(self.connector, evidence, self.watch.last_metrics, self.watch.last_runtime)
            map_id = mapper.maps.register(graph, mapper.map_context(self.connector))

            def progress(entry: dict[str, Any]) -> None:
                if entry.get("stage") == "model_request":
                    state["message"] = f"The Mapper agent's model round {entry['round']} is naming the graph."
            state["message"] = "The Mapper agent is reading the graph."
            async with Client(self.mcp) as session:
                result = await deps.run_live_mapper(mapper.MapperMcpClient(session, map_id), progress, budget)
        except ValueError as error:
            state.update({"status": "unavailable", "message": str(error)[:240]})
            result = None
        except Exception:
            state.update({"status": "unavailable", "message": "The Mapper agent couldn't capture the run or start."})
            result = None
        now = datetime.now(timezone.utc)
        if budget.calls:
            self.watch.ledger.record(now, budget.calls)  # the model ledger keeps the Mapper agent's calls too
        state.update({"usage": budget.view(), "finished_at": now.isoformat()})
        if result is None:
            return
        if result["status"] != "completed":
            state.update({"status": result["status"], "message": result["message"]})
            self.audit_mapping("map_not_drafted", f"status={result['status']} calls={budget.calls}")
            return
        try:
            described = self.connector.describe()
            draft = flowmap.draft(graph, result["naming"], system=self.system_name(), title=self.connector.title,
                                  known_functions=list(((described.get("labels") or {}).get("functions") or {})),
                                  pinned=self.reviewed_map(), dependencies=self.reference_dependencies())
            flowmap.write_draft(paths.config_dir() / "drafts" / self.system_name(), draft)
        except (OSError, ValueError, KeyError, TypeError) as error:
            state.update({"status": "unavailable",
                          "message": f"The Mapper agent named the graph, but its draft couldn't be written "
                                     f"({type(error).__name__})."})
            return
        self.last_draft = draft
        state.update({"status": "completed", "message": "A draft map waits for your review; it changes nothing "
                                                        "until it is pinned.",
                      "functions": [{"function": item["function"], "label": item["label"],
                                     "criticality": item["criticality"], "flows": len(item["flows"])}
                                    for item in draft["functions"]],
                      "todo": len(draft["todo"]), "draft": f"drafts/{self.system_name()}/map.json, with MAP-TODO.md, "
                                                           f"in {paths.config_hint()}",
                      "differences": deepcopy(draft["differences"])})
        self.watch.note("agent", f"the Mapper agent drafted a map of {self.connector.title} ({len(draft['functions'])} "
                                 f"functions, {budget.calls} model call(s)); it waits for your review")
        self.audit_mapping("map_drafted", f"functions={len(draft['functions'])} calls={budget.calls} "
                                          f"graph={str(graph.get('digest'))[:12]}")

    def reference_dependencies(self) -> list[dict[str, Any]]:
        """The reviewed reference's mission dependencies, to compare a draft with (never shown to the Mapper agent)."""
        try:
            references = self.connector.references()
            found = [references.lookup("mission_dependencies", identifier)
                     for identifier in (references.catalog().get("ids") or {}).get("mission_dependencies", [])]
            return [item["record"] for item in found if item.get("status") == "ok"]
        except (AttributeError, KeyError, TypeError, ValueError, OSError):
            return []

    def audit_mapping(self, event_type: str, details: str) -> None:
        try:
            deps.RuntimeJournal().append("audit", {
                "audit_id": "AUD-" + secrets.token_hex(6).upper(),
                "created_at": datetime.now(timezone.utc).isoformat(),
                "event_type": event_type, "subject_id": self.system_name(), "details": details[:240]})
        except (OSError, ValueError):
            pass
