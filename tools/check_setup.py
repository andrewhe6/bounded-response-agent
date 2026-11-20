"""The setup checker, from a clone: `bounded-agent check` without installing the command.

    .venv\\Scripts\\python.exe tools\\check_setup.py            # everything, once the system is up
    .venv\\Scripts\\python.exe tools\\check_setup.py --no-lab   # before the system is started

The checks themselves are in bounded_agent/check_setup.py.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from bounded_agent.check_setup import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
