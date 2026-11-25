"""Write each shipped system's technique coverage to docs/systems/coverage.md (section T, T2 and T4).

Run it from a clone after a reviewed change to a rule, a counted series, a limit or an action:

    python dev/coverage.py           # rewrites docs/systems/coverage.md
    python dev/coverage.py --check   # says whether the page is current (the offline suite checks it too)

The page lists, for the warehouse lab, the document portal, the sign-in app and the range, the ATT&CK techniques of
the vetted subset that their reviewed rules, counted series and limits can see, what sees each, the
actions that counter each (from the D3FEND techniques they apply), and the techniques none can see. It reads
only reviewed data in this repository: no system, no model.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from integrations.contract.detection import Detection  # noqa: E402
from integrations.contract.manifest import load  # noqa: E402
from integrations.warehouse import metrics, rules  # noqa: E402
from integrations.warehouse.impact import BaselineView  # noqa: E402
from product import techniques  # noqa: E402
from product.techniques import limit_tags  # noqa: E402

PAGE = ROOT / "docs" / "systems" / "coverage.md"
TITLES = {"warehouse": "The warehouse lab", "portal": "The document portal", "signin": "The sign-in app",
          "range": "The range"}


def warehouse() -> tuple[dict, dict]:
    reference = json.loads((ROOT / "reference" / "warehouse_reference.json").read_text(encoding="utf-8"))
    baseline = next(item for item in reference["baselines"] if item["id"] == "BASE-WH-ORDERS")
    found = {"rules": rules.pack_for(BaselineView(baseline)).techniques,
             "series": {name: rule.techniques for name, rule in metrics.SCOPE.items()},
             "limits": limit_tags(baseline.get("metric_limits"))}
    from integrations.warehouse import actions
    applies = {entry.name: actions_d3fend(entry.name, actions.KINDS.get(entry.name), list(actions.D3FEND[entry.name]))
               for entry in actions.FORWARD if entry.name != actions.MONITORING}
    return found, applies


def actions_d3fend(name: str, kind: str | None, listed: list[str] | None = None) -> dict:
    vetted = techniques.knowledge()
    entry = (vetted.kind(kind) if vetted and kind else None) or {"d3fend": [], "partial": None}
    return {"d3fend": list(listed) if listed is not None else entry["d3fend"], "partial": entry["partial"]}


def contract(system: str) -> tuple[dict, dict]:
    manifest = load(system)
    reference = json.loads(manifest.reference_path.read_text(encoding="utf-8"))
    baseline_id = manifest.data["reference"]["baseline_id"]
    baseline = next(item for item in reference["baselines"] if item["id"] == baseline_id)
    found = Detection(manifest.data, str).techniques(baseline)
    applies = {action["name"]: actions_d3fend(action["name"], action["kind"], action.get("d3fend"))
               for action in manifest.actions if action["kind"] != "repair"}
    return found, applies


def section(system: str, found: dict, applies: dict) -> list[str]:
    vetted = techniques.knowledge()
    seen = techniques.coverage(found)
    lines = [f"## {TITLES[system]}", ""]
    if seen["unreviewed"]:
        lines += [f"Not reviewed for techniques yet: {', '.join(seen['unreviewed'])}.", ""]
    lines += ["| Technique | Seen by | Countered by |", "| --- | --- | --- |"]
    for technique, sources in seen["seen"].items():
        counters = []
        for name, entry in applies.items():
            result = vetted.coverage(entry["d3fend"], [technique], entry["partial"])
            if result["counters"]:
                counters.append(f"`{name}`")
            elif result["in_part"]:
                counters.append(f"`{name}` (in part)")
        lines.append(f"| {vetted.label(technique)} | {', '.join(sources)} | {', '.join(counters) or 'nothing it declares'} |")
    lines += ["", f"**Seen by nothing** ({len(seen['unseen'])} of the {len(vetted.attack)} vetted techniques): "
              + ", ".join(seen["unseen"]) + ".", ""]
    return lines


def report() -> str:
    vetted = techniques.knowledge()
    if vetted is None:
        raise SystemExit(f"The vetted subset can't be read: {techniques.problem()}")
    lines = ["# Technique coverage", "",
             "What each shipped system's reviewed rules, counted series and limits can see of the vetted subset of",
             f"MITRE ATT&CK {vetted.attack_release} and D3FEND {vetted.d3fend_release}, and which of its actions counter",
             "each technique by the D3FEND techniques they apply. A tag means activity is consistent with a technique:",
             "evidence to weigh, never proof of intent and never authority. D3FEND relates techniques through the",
             "artifacts they share, so some of its relations are broad; `reference/attack/selection.json` adds the",
             "reviewed ones it leaves out. Written by `dev/coverage.py`; the offline suite checks that it is current.", ""]
    found, applies = warehouse()
    lines += section("warehouse", found, applies)
    for system in ("portal", "signin", "range"):
        found, applies = contract(system)
        lines += section(system, found, applies)
    return "\n".join(lines).rstrip() + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--check", action="store_true", help="say whether the page is current")
    args = parser.parse_args(argv)
    page = report()
    if args.check:
        current = PAGE.exists() and PAGE.read_text(encoding="utf-8") == page
        print("docs/systems/coverage.md is current." if current else "docs/systems/coverage.md is out of date: run "
              "python dev/coverage.py")
        return 0 if current else 1
    PAGE.write_text(page, encoding="utf-8", newline="\n")
    print("Wrote docs/systems/coverage.md.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
