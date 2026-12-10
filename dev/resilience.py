"""Q5's resilience runs, from a clone: an attached system's instance with one fault at its first control.

    .venv\\Scripts\\python.exe dev\\resilience.py --fault before <system> [--port N]
    .venv\\Scripts\\python.exe dev\\resilience.py --fault after  <system> [--port N]
    .venv\\Scripts\\python.exe dev\\resilience.py --fault lost   <system> [--port N]

It runs the same instance as `bounded-agent serve <system>`, with one change made here and nowhere in
the shipped code: the first control Bounded Response sends to the system meets the fault.

- `before`: the process ends at once, after the operations journal marked the control dispatched
  and before anything is sent (a crash just before a dispatch);
- `after`: the control is sent and the system applies it, then the process ends before the answer
  is recorded (a crash just after a dispatch);
- `lost`: the control is sent and applied, and its answer is lost on the way back.

Then start Bounded Response normally (`bounded-agent start <system>`) and read what it did: an unsettled
operation is reconciled through the system's read-only `/operations/{id}`, never sent again. The
process exits with 70 (before) or 71 (after). Nothing here calls a model on its own; the runs'
analyses are Bounded Response's usual ones, recorded in the pull request's description.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

FAULTS = {"before": 70, "after": 71, "lost": None}


def install(fault: str) -> None:
    from integrations.contract import client

    original = client.ContractClient.send
    state = {"done": False}

    def send(self, kind, name, body):
        if kind != "controls" or state["done"]:
            return original(self, kind, name, body)
        state["done"] = True
        operation = body.get("operation_id")
        if fault == "before":
            print(f"RESILIENCE: ending before dispatching {name} ({operation})", flush=True)
            os._exit(FAULTS["before"])
        answer = original(self, kind, name, body)
        if fault == "after":
            print(f"RESILIENCE: {name} ({operation}) sent and answered {answer.get('status')}; ending before "
                  "the answer is recorded", flush=True)
            os._exit(FAULTS["after"])
        print(f"RESILIENCE: {name} ({operation}) sent and answered {answer.get('status')}; the answer is lost",
              flush=True)
        raise client.ContractProblem("unreachable", "The control's answer was lost (a resilience run).")

    client.ContractClient.send = send


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--fault", choices=sorted(FAULTS), required=True)
    parser.add_argument("system")
    parser.add_argument("--port", type=int)
    args = parser.parse_args(argv)
    from product import paths

    # Before any module reads the settings: the system's own folder (as `serve <system>` sets it).
    os.environ[paths.SYSTEM_ENV] = args.system
    install(args.fault)
    from bounded_agent import cli

    return cli.main(["serve", args.system, *(["--port", str(args.port)] if args.port else [])])


if __name__ == "__main__":
    sys.exit(main())
