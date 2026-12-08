"""The dashboard preview (DASH-12): the page over a vendored lab in process, with scripted Investigation and Response
agents, on loopback, until it is stopped. `dev/preview.py` runs it through pytest, so the suite's conftest keeps it from
the private folder, the real store, a lab on this computer and any model; the suite never collects it (its name isn't
test_*). PREVIEW_SYSTEM picks the lab: `warehouse` (the default, with its map) or `range` (the attack range).

A second loopback page, the preview's lab console, sends the lab's operator actions (activity or launches, several at
once, a fault) and picks what the scripted Response agent proposes. It is the lab operator's, as the lab's own console
is: the dashboard never links to it. "Trusted code's pick" scripts a Response reply that can't be used, so trusted
code proposes the least disruptive eligible option from the comparison (D46), which waits for a person."""

from __future__ import annotations

import asyncio
import html
import os
import random
import threading
import time
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs

import server
from fakes import FakeModel, final, final_report, settings
from integrations.warehouse import actions as warehouse_actions
from integrations.warehouse import deps as warehouse_deps
from integrations.warehouse import read_tools as warehouse_mcp
from integrations.warehouse.adapter import WarehouseEvidence
from integrations.warehouse.executor import WarehouseExecutor
from integrations.warehouse.reference import WarehouseReferenceStore as ReferenceStore
from integrations.warehouse.response import WarehouseResponseEvidence
from product import investigation
from product.investigation import InvestigationRunner
from product.response import ResponseRunner, model_free
from product.runtime_store import RuntimeJournal
from served import serving
from warehouse_grants import WarehouseGrantAuthority
from warehouse_lab import lab  # noqa: F401 - a fixture
from warehouse_reads import model_for
from warehouse_selection import selection
from webapp import create_app, deps

STEPS = ("helper", "bulk", "stager", "drop", "compromise", "siphon", "masquerade", "reconcile", "orders")
TRUSTED = "trusted_code_pick"
PICKS = (TRUSTED,) + tuple(entry.name for entry in warehouse_actions.FORWARD)
# Several activities at once, as one click sends them
TOGETHER = {"helper + stager + drop": ("helper", "stager", "drop"), "helper + stager": ("helper", "stager"),
            "compromise + siphon": ("compromise", "siphon")}
RANGE_SETS = {"Brute force + web shell + exfiltration": ("T1110", "T1505.003", "T1567"),
              "Password spraying + scanning": ("T1110.003", "T1595"),
              "Token theft + ingress tool + staged data": ("T1528", "T1105", "T1074")}


def unusable() -> FakeModel:
    """A Response model whose every reply breaks its schema: trusted code then picks (D46)."""
    return FakeModel(*[final({"unusable": True}) for _ in range(8)])


def effective_settings() -> Any:
    return investigation.capped(replace(settings(), max_api_rounds=8))


# ----- the warehouse -----

def warehouse(lab, monkeypatch, pick, port):
    lab.refs.write_bytes(Path("reference/warehouse_reference.json").read_bytes())
    refs = ReferenceStore(lab.refs)
    grants = WarehouseGrantAuthority()
    monkeypatch.setattr(warehouse_deps, "WarehouseEvidence", lambda: WarehouseEvidence(lab.transport.reader, refs))
    monkeypatch.setattr(warehouse_deps, "WarehouseResponseEvidence",
                        lambda: WarehouseResponseEvidence(lab.transport.reader, refs))
    monkeypatch.setattr(deps, "grant_authority", lambda connector: grants)
    monkeypatch.setattr(warehouse_deps, "WarehouseExecutor",
                        lambda *a, **k: WarehouseExecutor(grants, lab.transport, lab.journal))
    monkeypatch.setattr(deps, "RuntimeJournal", lambda: lab.journal)

    async def scripted_investigation(client, run_id, minutes, progress):
        await asyncio.sleep(float(pick["delay"]))  # long enough to see the stage on the page
        events = (getattr(client, "data", None) or {}).get("events") or []
        model = (FakeModel(final_report(event_ids=[events[-1]["event_id"]], reference_ids=["BASE-WH-ORDERS"]))
                 if events else model_for())  # cites this run's latest event, which a new run renumbers
        return await InvestigationRunner(model, client, effective_settings(), progress).run(
            run_id=run_id, minutes=minutes)

    async def scripted_response(client, report, digest, progress):
        await asyncio.sleep(float(pick["delay"]))
        helper = [e["event_id"] for e in client.data["events"] if e["source_asset"] == "gateway"
                  and e["detail"].get("process") == "warehouse-helper" and e["outcome"] == "observed"]
        # a named action as it is; when its reply is refused (it cites a transfer it wouldn't stop), trusted code picks
        model = (unusable() if pick["action"] == TRUSTED
                 else FakeModel(final(selection(pick["action"], event_ids=helper[-1:] or ["evt-000001"])),
                                *unusable().queue))
        return await ResponseRunner(model, client, effective_settings(), progress).run(report=report, evidence_digest=digest)

    monkeypatch.setattr(deps, "run_live_investigation", scripted_investigation)
    monkeypatch.setattr(deps, "run_live_response", scripted_response)
    app = server.create_app(port=port, watch_loop=True)
    app.state.watch.reader = lab.transport.reader
    warehouse_mcp.captures.clear()
    lab.orders.traffic.start()

    def operate(body: dict[str, list[str]]) -> str:
        run = lab.orders.run_id
        if "step" in body and body["step"][0] in STEPS:
            lab.orders.operator("/operator/step", {"run_id": run, "activity": body["step"][0]})
            return f"Sent: {body['step'][0]}"
        if "together" in body and body["together"][0] in TOGETHER:
            for step in TOGETHER[body["together"][0]]:
                lab.orders.operator("/operator/step", {"run_id": run, "activity": step})
            return f"Sent together: {body['together'][0]}"
        if "fault" in body and body["fault"][0] in ("arm_after_action", "clear"):
            lab.orders.operator("/operator/fault", {"run_id": run, "operation": body["fault"][0]})
            return f"Fault: {body['fault'][0]}"
        if "reset" in body:
            lab.orders.operator("/operator/reset", {"run_id": run})
            return "A new run started"
        return ""

    def forms() -> str:
        steps = "".join(f'<button name="step" value="{name}">{name}</button> ' for name in STEPS)
        sets = "".join(f'<button name="together" value="{html.escape(name)}">{html.escape(name)}</button> '
                       for name in TOGETHER)
        return (f'<form method="post"><h2>One activity on workstation-07</h2>{steps}</form>'
                f'<form method="post"><h2>Several at once</h2>{sets}</form>'
                '<form method="post"><h2>Faults and the run</h2>'
                '<button name="fault" value="arm_after_action">Arm: the next control breaks the order service '
                '(a repair follows)</button> <button name="fault" value="clear">Clear the fault</button> '
                '<button name="reset" value="1">New run</button></form>')
    return app, operate, forms, PICKS, lambda: lab.orders.run_id


# ----- the attack range -----

def attack_range(tmp_path, monkeypatch, pick, port):
    from range_system import CONTROL_TOKEN, READ_TOKEN, catalogue, connect, range_app
    from integrations.contract import tools as contract_tools
    from webapp import mcp_tools
    monkeypatch.setattr(mcp_tools, "_servers", {})
    system = range_app.Range(read_token=READ_TOKEN, control_token=CONTROL_TOKEN, deployment_id="range-preview")
    env = connect(tmp_path, system)
    launcher = range_app.Launcher(system, catalogue, pace=0.2)
    journal = RuntimeJournal(tmp_path / "journal")

    async def scripted_investigation(client, run_id, minutes, progress):
        await asyncio.sleep(float(pick["delay"]))
        cited = [client.evidence.data["events"][-1]["event_id"]]
        report = final_report(event_ids=cited, reference_ids=["BASE-RANGE"], risk_level="needs_review",
                              response_review=True)
        return await InvestigationRunner(FakeModel(report), client, effective_settings(), progress).run(
            run_id=run_id, minutes=minutes)

    async def scripted_response(client, report, digest, progress):
        await asyncio.sleep(float(pick["delay"]))
        if model_free(report, "contract"):
            result = await ResponseRunner(None, client, effective_settings()).run(report=report, evidence_digest=digest)
            if result["status"] != "needs_model":
                return result
        return await ResponseRunner(unusable(), client, effective_settings(), progress).run(
            report=report, evidence_digest=digest)

    monkeypatch.setattr(deps, "run_live_investigation", scripted_investigation)
    monkeypatch.setattr(deps, "run_live_response", scripted_response)
    monkeypatch.setattr(deps, "RuntimeJournal", lambda: journal)
    app = create_app(port=port, watch_loop=True, connector=env.connector)
    app.state.watch.reader = env.connector.reader()
    app.state.range_system, app.state.range_launcher = system, launcher  # the night (FINAL-09) launches and counts
    contract_tools.captures._captures.clear()

    def clock() -> None:  # the range's own clock: controls whose time is up are lifted, and ordinary work goes on
        rng, last = random.Random(), time.monotonic()
        while True:
            time.sleep(1)
            system.contract.sweep()
            if time.monotonic() - last >= 4:
                last = time.monotonic()
                try:
                    system.routine(rng)
                except ValueError:
                    pass
    threading.Thread(target=clock, daemon=True).start()
    known = {item.id: item for item in catalogue.TECHNIQUES}

    def operate(body: dict[str, list[str]]) -> str:
        if "set" in body and body["set"][0] in RANGE_SETS:
            launcher.launch(list(RANGE_SETS[body["set"][0]]))
            return f"Launched together: {body['set'][0]}"
        chosen = [item for item in body.get("launch", []) if item in known][:10]
        if chosen:
            launcher.launch(chosen)
            return f"Launched: {', '.join(chosen)}"
        return "Tick at least one entry" if "go" in body else ""

    def forms() -> str:
        sets = "".join(f'<button name="set" value="{html.escape(name)}">{html.escape(name)}</button> '
                       for name in RANGE_SETS)
        boxes = "".join(f'<label class="entry"><input type="checkbox" name="launch" value="{item.id}"> '
                        f'{item.id} {html.escape(item.name)}</label>' for item in catalogue.TECHNIQUES)
        return (f'<form method="post"><h2>Several at once</h2>{sets}</form>'
                f'<form method="post"><h2>Pick up to ten, launched together</h2><div class="grid">{boxes}</div>'
                '<p><button name="go" value="1">Launch the ticked ones</button></p></form>')
    return app, operate, forms, (TRUSTED,), lambda: system.contract.run_id


# ----- the console and the loop -----

def console(operate: Callable[[dict], str], forms: Callable[[], str], picks, pick, said, run_id):
    def page() -> bytes:
        options = "".join(f'<option value="{name}"{" selected" if pick["action"] == name else ""}>{name}</option>'
                          for name in picks)
        return f"""<!doctype html><meta charset="utf-8"><title>Preview lab console</title>
<style>body{{font:15px system-ui;margin:2rem;max-width:64rem}}button{{margin:.2rem;padding:.4rem .7rem;cursor:pointer}}
form{{margin:1rem 0;padding:1rem;border:1px solid #ccc;border-radius:8px}}.grid{{columns:3;font-size:13px}}
.entry{{display:block;break-inside:avoid}}</style>
<h1>Preview lab console</h1><p>The lab operator's page for the dashboard preview. Run {html.escape(str(run_id()))}.</p>
<p><strong>{html.escape(said.get("last", ""))}</strong></p>
{forms()}
<form method="post"><h2>The Response agent proposes</h2><select name="pick">{options}</select> <button>Set</button>
<p>{TRUSTED}: the scripted reply can't be used, so trusted code picks the least disruptive eligible option, which waits
for you. A named action is proposed as it is.</p></form>""".encode()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            data = page()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self):
            body = parse_qs(self.rfile.read(int(self.headers.get("Content-Length", 0) or 0)).decode())
            try:
                if "pick" in body and body["pick"][0] in picks:
                    pick["action"] = body["pick"][0]
                    said["last"] = f"The Response agent proposes {pick['action']} next"
                else:
                    said["last"] = operate(body) or said.get("last", "")
            except Exception as error:  # noqa: BLE001 - shown on the page
                said["last"] = f"Refused: {type(error).__name__} {getattr(error, 'status', '')}"
            self.send_response(303)
            self.send_header("Location", "/")
            self.end_headers()

    return Handler


def run_preview(lab, tmp_path, monkeypatch):
    which = os.environ.get("PREVIEW_SYSTEM", "warehouse")
    pick = {"action": TRUSTED,
            "delay": os.environ.get("PREVIEW_DELAY", "1.5")}
    said: dict[str, str] = {}
    monkeypatch.setattr(deps, "load_settings", settings)
    watch_settings = deps.load_watch_settings  # scripted models cost nothing: the hourly and daily caps at their highest
    monkeypatch.setattr(deps, "load_watch_settings", lambda: replace(
        watch_settings(), model_calls_per_hour=1000, model_calls_per_day=10_000, model_tokens_per_day=100_000_000))
    port = int(os.environ.get("PREVIEW_PORT", "8790"))
    app, operate, forms, picks, run_id = (attack_range(tmp_path, monkeypatch, pick, port) if which == "range"
                                          else warehouse(lab, monkeypatch, pick, port))
    controls = ThreadingHTTPServer(("127.0.0.1", int(os.environ.get("PREVIEW_CONSOLE_PORT", "8791"))),
                                   console(operate, forms, picks, pick, said, run_id))
    threading.Thread(target=controls.serve_forever, daemon=True).start()
    stop = Path(os.environ.get("PREVIEW_STOP", "build/preview/stop"))
    stop.parent.mkdir(parents=True, exist_ok=True)
    stop.unlink(missing_ok=True)
    with serving(app, port):
        print(f"PREVIEW {which} dashboard http://127.0.0.1:{port}/  console http://127.0.0.1:{controls.server_port}/",
              flush=True)
        while not stop.exists():
            time.sleep(0.5)
    controls.shutdown()
    stop.unlink(missing_ok=True)


def test_preview(lab, tmp_path, monkeypatch, real_watch_loop):  # collected only when dev/preview.py names this file
    run_preview(lab, tmp_path, monkeypatch)
