"""Write the upgrade fixtures (RUN-2): a store, its journals and a private folder as an older version's own code wrote
them, for the tests that upgrade them (tests/program/test_upgrade.py).

    .venv\\Scripts\\python.exe tests\\fixtures\\upgrade\\write.py            both versions
    .venv\\Scripts\\python.exe tests\\fixtures\\upgrade\\write.py v5.0.0     one

Each version's code runs from a detached worktree of its commit (no branch is made, and the worktree is removed
after), with this clone's Python and its own folders, and writes synthetic records only: two incidents, two action
requests, a decision, the watch's cursor and an offered undo, three audit entries, and a local lock that pins a
synthetic system under a key made for the fixture. The store is kept as SQL text (`store.sql`, with its schema
version), the journals under `instance/` and the private files under `private/`, in `<version>/` beside this
script, with `SOURCE.json` naming the commit. No model, network or Docker is used. The keys in a fixture are made
for it and sign nothing else.
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import closing
from pathlib import Path

FIXTURES = Path(__file__).resolve().parent
ROOT = FIXTURES.parents[2]
# v4.0.0 was never tagged: its code, at schema 7, is the plan commit that followed its last section (U, T).
VERSIONS = {"v4.0.0": "8c4de2c", "v5.0.0": "v5.0.0"}

WRITE = r'''
import hashlib, os, secrets
from pathlib import Path
from product.agent_store import AgentStore
from product.runtime_store import RuntimeJournal
from integrations.contract import local_lock

private, runtime = Path(os.environ["BRA_CONFIG_DIR"]), Path(os.environ["BRA_RUNTIME_DIR"])
store = AgentStore(runtime / "agent.sqlite3")
assert store.available, store.problem
assert store.bind_connector("contract/upgrade_demo")
store.set_setting("autonomy_mode", "approval_only")
store.save_incident({"incident_id": "INC-UPGRADE-1", "run_id": "r" * 24, "status": "closed",
                     "opened_at": "2026-11-20T10:00:00+00:00", "closed_at": "2026-11-20T10:05:00+00:00",
                     "title": "Synthetic sign-ins"})
store.add_incident_event("INC-UPGRADE-1", {"at": "2026-11-20T10:00:00+00:00", "kind": "note", "text": "synthetic"})
store.save_incident({"incident_id": "INC-UPGRADE-2", "run_id": "r" * 24, "status": "open",
                     "opened_at": "2026-11-20T11:00:00+00:00", "closed_at": None, "title": "Synthetic burst"})
store.save_request({"action_id": "OP-UPGRADE00001", "operation": "block_client", "target": "198.51.100.7",
                    "connector": "contract"}, "approval")
store.save_request({"action_id": "OP-UPGRADE00002", "operation": "rate_limit_logins", "target": "198.51.100.8",
                    "connector": "contract"}, "rejected")
assert store.save_decision({"decision_id": "DEC-UPGRADE-1", "created_at": "2026-11-20T10:01:00+00:00",
                            "action": "block_client", "state": "proposed"})
store.save_cursor("r" * 24, 42, [])
store.add_offered("r" * 24, "evt-000041")
store.close()
journal = RuntimeJournal(runtime)
for number in (1, 2, 3):
    journal.append("audit", {"audit_id": f"AUD-UPGRADE-{number}", "created_at": "2026-11-20T10:02:00+00:00",
                             "event_type": "note", "subject_id": "INC-UPGRADE-1", "details": "synthetic entry"})
secret = secrets.token_hex(32)
(private / local_lock.KEY).write_text(secret + "\n", encoding="utf-8")
entry = {"manifest": hashlib.sha256(b"synthetic manifest").hexdigest(),
         "reference": hashlib.sha256(b"synthetic reference").hexdigest(),
         "reviewer": "Synthetic Reviewer", "reviewed_at": "2026-11-20T10:00:00+00:00", "parts": list(local_lock.PARTS)}
entry["signature"] = local_lock.sign(bytes.fromhex(secret), "upgrade_demo", entry)
(private / local_lock.LOCK).write_text(local_lock.serialize({"upgrade_demo": entry}), encoding="utf-8")
'''


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True, text=True).stdout.strip()


def write(label: str, commit: str) -> Path:
    resolved = git("rev-parse", f"{commit}^{{commit}}")
    with tempfile.TemporaryDirectory(prefix="bra-upgrade-") as scratch:
        tree, out = Path(scratch) / "tree", Path(scratch) / "out"
        (out / "private").mkdir(parents=True)
        (out / "runtime").mkdir()
        git("worktree", "add", "--detach", str(tree), resolved)
        try:
            env = {**os.environ, "BRA_CONFIG_DIR": str(out / "private"), "BRA_RUNTIME_DIR": str(out / "runtime"),
                   "PYTHONPATH": str(tree)}
            env.pop("BRA_SYSTEM", None)
            subprocess.run([sys.executable, "-c", WRITE], cwd=tree, env=env, check=True)
            version = next(line.split('"')[1] for line in (tree / "product" / "__init__.py").read_text(
                encoding="utf-8").splitlines() if line.startswith("__version__"))
        finally:
            git("worktree", "remove", "--force", str(tree))
        target = FIXTURES / label
        if target.exists():
            shutil.rmtree(target)
        (target / "instance").mkdir(parents=True)
        (target / "private").mkdir()
        with closing(sqlite3.connect(out / "runtime" / "agent.sqlite3")) as db:
            schema = db.execute("PRAGMA user_version").fetchone()[0]
            lines = list(db.iterdump())
        (target / "store.sql").write_text("\n".join(lines) + f"\nPRAGMA user_version = {schema};\n", encoding="utf-8")
        for each in sorted((out / "runtime").iterdir()):
            if each.suffix in {".jsonl", ".head"}:
                shutil.copyfile(each, target / "instance" / each.name)
        for each in sorted((out / "private").iterdir()):
            if each.is_file():
                shutil.copyfile(each, target / "private" / each.name)
        (target / "SOURCE.json").write_text(json.dumps({
            "version": version, "commit": resolved, "schema": schema, "written_by": "tests/fixtures/upgrade/write.py",
            "note": "Synthetic records written by that commit's own code; the keys were made for this fixture."},
            indent=2) + "\n", encoding="utf-8")
    return target


def main(argv: list[str]) -> int:
    chosen = argv or list(VERSIONS)
    unknown = [label for label in chosen if label not in VERSIONS]
    if unknown:
        print(f"Unknown version: {', '.join(unknown)} (known: {', '.join(VERSIONS)})")
        return 2
    for label in chosen:
        print(f"Wrote {write(label, VERSIONS[label]).relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
