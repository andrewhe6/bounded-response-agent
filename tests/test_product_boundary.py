"""The core reaches a system only through its connector (N3, decision D15).

Nothing in `product/` or `webapp/` imports a connector, and the kiosk (tests/fake_connector.py), which
shares no code with the warehouse, runs through the generic watch and a whole dashboard app.
"""

import ast
import asyncio
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from starlette.testclient import TestClient

from fake_connector import PAUSE, KioskConnector, KioskSystem
from product import watch as watch_loop
from product.investigation import EVENT_ID_PATTERN, _validate_report, report_schema
from webapp import create_app

REPO = Path(__file__).resolve().parents[1]
T0 = datetime(2026, 11, 18, 12, 0, tzinfo=timezone.utc)


def imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names = {alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
    return names | {node.module or "" for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}


def test_generic_code_imports_no_connector():
    files = sorted((REPO / "product").rglob("*.py")) + sorted((REPO / "webapp").rglob("*.py"))
    assert len(files) > 20
    for path in files:
        # Nor the `bounded-agent` program's front end (Q1), which may import connectors.
        bad = sorted(name for name in imported_modules(path) if name.split(".")[0] in {"integrations", "bounded_agent"})
        assert bad == [], f"{path.relative_to(REPO)} imports {bad}"


# The warehouse lab's vocabulary (O3): its name, its event IDs, its hosts, accounts, destinations,
# functions, actions and rules. The core and the page name none of it; only the registry's
# built-in table names the warehouse connector.
WAREHOUSE_WORDS = re.compile(
    r"warehouse|(?<![-_a-z])labs?(?![-_a-z])|\borders\b|evt-|workstation|archive\.example|drop\.example"
    r"|order[- ]intake|order service|helper's|svc-|backup-station|restrict_network_flow|block_one_destination"
    r"|isolate_workstation|disable_account|activate_backup|restart_order_service|\bC12\b",
    re.IGNORECASE)
VOCABULARY_EXEMPT = {"product/registry.py"}


def test_the_core_and_the_page_name_no_system():
    files = [path for path in (*(REPO / "product").rglob("*.py"), *(REPO / "webapp").rglob("*.py"),
                               *(REPO / "webapp" / "static").rglob("*"), REPO / "server.py")
             if path.is_file() and path.suffix in {".py", ".js", ".html", ".css"}]
    assert len(files) > 40
    found = []
    for path in files:
        name = path.relative_to(REPO).as_posix()
        if name in VOCABULARY_EXEMPT:
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            # `--no-lab` names the checker's option, not a system.
            for match in WAREHOUSE_WORDS.finditer(line.replace("--no-lab", "").replace("no_lab", "")):
                found.append(f"{name}:{number}: {match.group(0)}")
    assert found == []


def test_the_kiosk_cites_its_own_event_ids():
    # O3a: an Investigation report's event IDs follow the pattern the capture's profile names; the kiosk's
    # are ksk- IDs, and a report citing them is accepted.
    system = KioskSystem()
    event = system.emit("login", "till-1", user="stranger")
    connector = KioskConnector(system)
    capture = asyncio.run(connector.capture(5))
    pattern = connector.evidence_client(None, capture).profile.event_id_pattern
    assert report_schema(pattern)["properties"]["event_ids"]["items"]["pattern"] == pattern
    assert event["event_id"] == "ksk-00001" and re.fullmatch(pattern, event["event_id"])
    assert not re.fullmatch(r"^evt-[0-9]{6,}$", event["event_id"]) and re.fullmatch(EVENT_ID_PATTERN, event["event_id"])
    report = {"assessment": "An unlisted login.", "risk_level": "needs_review", "confidence": "medium",
              "observations": ["stranger logged in"], "hypotheses": [], "missing_evidence": [],
              "event_ids": [event["event_id"]], "reference_ids": ["BASE-KIOSK"], "anomaly_ids": [],
              "response_review": True}
    assert _validate_report(json.dumps(report), {event["event_id"]}, {"BASE-KIOSK"})["event_ids"] == ["ksk-00001"]


class Stages:
    """The stage snapshot and starters a server supplies, with nothing running."""

    def __init__(self):
        self.started = 0

    def __call__(self):
        idle = {"status": "idle", "message": "", "api_rounds": 0}
        return {"analysis_running": False, "generation": 0, "investigation": {**idle, "risk_level": None},
                "response": {**idle, "action": None, "target": None, "proposal_id": None},
                "executor": {**idle, "id": None}, "rollback": {**idle, "id": None, "candidates": []},
                "agent_controls": {}, "mission_failed": False}

    async def start(self):
        self.started += 1
        return True


def test_the_generic_watch_flags_a_kiosk_and_starts_one_analysis():
    system, stages, clock = KioskSystem(), Stages(), [T0]
    watch = watch_loop.Watch(connector=KioskConnector(system), stages=stages, start_analysis=stages.start,
                             clock=lambda: clock[0])

    def tick():
        clock[0] += timedelta(seconds=5)
        watch.seen()
        asyncio.run(watch.tick())

    system.emit("login", "till-1", user="clerk")
    tick()
    assert watch.status == "watching" and watch.pending == [] and "kiosk healthy" in watch.log[-1]["text"]
    system.emit("login", "till-1", user="stranger")
    system.emit("upload", "till-1", destination="paste.example.test")
    tick()
    assert [item["rule"] for item in watch.pending] == ["K1", "K2"] and watch.status == "settling"
    tick()  # the activity settled: one automatic analysis starts
    assert stages.started == 1 and watch.status == "analyzing" and watch.pending == []
    texts = [entry["text"] for entry in watch.log]
    assert any(text.startswith("flagged: a login by stranger") for text in texts)
    assert any("automatic analysis started for 2 flagged event(s)" in text for text in texts)


def test_a_kiosk_read_failure_is_named_by_the_connector():
    class Down(KioskSystem):
        def read(self, path):
            raise OSError("refused")

    stages, clock = Stages(), [T0]
    watch = watch_loop.Watch(connector=KioskConnector(Down()), stages=stages, start_analysis=stages.start,
                             clock=lambda: clock[0])
    for _ in range(2):
        clock[0] += timedelta(seconds=5)
        watch.seen()
        asyncio.run(watch.tick())
    assert watch.status == "unreachable" and watch.problem == "unreachable"
    assert "kiosk read failed (unreachable)" in [entry["text"] for entry in watch.log]


def test_a_whole_dashboard_runs_over_the_kiosk():
    system = KioskSystem()
    app = create_app(watch_loop=False, connector=KioskConnector(system))
    browser = TestClient(app, base_url="http://127.0.0.1:8000")
    browser.headers.update({"X-Dashboard-Token": app.state.dashboard_token})
    overview = browser.get("/api/overview").json()
    assert overview["connector"]["id"] == "kiosk" and overview["connector"]["status"] == "waiting for the first scan"
    system.emit("login", "till-1", user="stranger")
    app.state.watch.seen()
    asyncio.run(app.state.watch.tick())
    overview = browser.get("/api/overview").json()
    assert overview["connector"]["deployment"] == system.run_id
    assert [row["rule"] for row in overview["system"]["flagged"]] == ["K1"]
    evidence = browser.get("/api/evidence").json()
    assert [row["rule"] for row in evidence["events"]] == ["K1"]
    # The autonomy view reads the kiosk's catalog and reviewed policy.
    assert overview["autonomy"]["eligible_actions"] == [PAUSE]
