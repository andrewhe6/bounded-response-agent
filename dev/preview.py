"""The dashboard preview, for working on the page (DASH-12): the dashboard over the vendored warehouse lab, or the
attack range, in process, with scripted Investigation and Response agents, on loopback. No Docker, no model call, no
private folder.

    python dev/preview.py           # serve until stopped: the dashboard on 8790, the preview's lab console on 8791
    python dev/preview.py range     # the same over the attack range in process, for several launches at once
    python dev/preview.py stop      # stop a preview this clone started

Static files are read on each request, so a change to `webapp/static/` shows on a reload; a change to Python code
needs a restart. PREVIEW_PORT, PREVIEW_CONSOLE_PORT and PREVIEW_DELAY (each scripted agent's seconds) change the
defaults. The lab console sends the lab's operator steps and picks the scripted Response agent's next proposal; the
dashboard never links to it.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STOP = ROOT / "build" / "preview" / "stop"


def main(argv: list[str]) -> int:
    if argv[:1] == ["stop"]:
        STOP.parent.mkdir(parents=True, exist_ok=True)
        STOP.write_text("stop\n", encoding="utf-8")
        print("Asked the preview to stop.")
        return 0
    env = {**os.environ, "PREVIEW_STOP": str(STOP),
           "PREVIEW_SYSTEM": "range" if argv[:1] == ["range"] else "warehouse"}
    return subprocess.call([sys.executable, "-m", "pytest", "-q", "-s", "-p", "no:cacheprovider",
                            "tests/support/preview_session.py"], cwd=ROOT, env=env)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
