"""No CI (decision D12): nothing in this repository can start a GitHub Actions run.

Every Actions run failed on the account's billing, so the repository dropped CI on
2026-11-15 and is verified locally before each commit (AGENTS.md, "Tests and
verification"). A workflow file would start a run on the next push, so none may exist.
"""

from __future__ import annotations

from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
GITHUB = REPO / ".github"


def test_no_workflow_or_action_files() -> None:
    # Workflows start runs; a local action is only ever used by one.
    found = sorted(path.relative_to(REPO).as_posix()
                   for folder in (GITHUB / "workflows", GITHUB / "actions") if folder.exists()
                   for path in folder.rglob("*") if path.is_file())
    assert found == [], "This repository has no CI (decision D12). Remove: " + ", ".join(found)
