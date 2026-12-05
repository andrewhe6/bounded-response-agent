"""`bounded-agent review <system>`: a person reviews an attached system's manifest and pins it (Q4, D27).

The review shows the draft's five parts at once (wording, detection, comparison, reference,
policy): what each part says, what it lets Bounded Response do, and the reviewer's TODO list the draft came
with, then the map and the drafted options, and asks one question: "Let Bounded Response act?" (Q19a;
`--parts` walks the parts one by one, as before), one line a part unless `--details` (EASE-4, D67). It opens
the files in an editor first with `--edit`, and records this computer's user name unless `--reviewer` names another.
Before that question it offers what a drafted policy lacks (Q19b): the targets Bounded Response never acts
on, and a five-minute limit on one client Bounded Response may apply on its own. Nothing is written or
pinned until the person says yes; then the edited files are pinned, and a system watched without
tokens (Q18a) gets them, its project restarts with them once the person says yes, and its instance
restarts once to read the pin (Q19c).
Then it checks the files again (the manifest, its reference and, if there is one, its map), and
records their digests, the reviewer and the time in the local lock, signed
(integrations/contract/local_lock.py). An edited manifest, reference or map no longer matches
its digests and observes only until it is reviewed again. A system that uses a manifest this
build ships is pinned by the committed lock instead, reviewed in a pull request.
"""

from __future__ import annotations

import getpass
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

from bounded_agent import private, systems
from bounded_agent.ask import Asker
from bounded_agent.systems import Attached
from integrations.contract import local_lock
from integrations.contract.manifest import MAP_FILE, load
from product.decision_history import caution_seconds
from product import paths
from product.detection.rules import standard

DOING = {
    "wording": "It lets Bounded Response describe the system and its controls in these words, to you and to the model.",
    "detection": "It lets Bounded Response flag matching activity and unusual counters for one analysis. A flag is evidence "
                 "to weigh, never proof of intent and never authority.",
    "comparison": "It lets Bounded Response rank each control by what it stops and what it costs the mission, and verify "
                  "a control by its probe.",
    "reference": "It lets Bounded Response tell approved activity from unusual activity.",
    "policy": "It lets Bounded Response apply a control only after your exact approval, or, where both the manifest and the "
              "policy list it, on its own within the policy's automatic limits; it never acts on a protected target.",
}


def _shown(rule: Any) -> Any:
    """A rule as the review shows it: a standard rule's entry as the rule it names (Q10b, found live in Q16)."""
    try:
        return standard(rule)
    except ValueError:
        return rule


def describe(manifest: dict[str, Any], reference: dict[str, Any]) -> dict[str, list[str]]:
    """What each part of the draft says, in a few lines."""
    actions = manifest["actions"]
    policy: dict[str, Any] = next((item for item in reference["response_policies"]
                                   if item["id"] == manifest["reference"]["policy_id"]), {})
    baseline: dict[str, Any] = next((item for item in reference["baselines"]
                                     if item["id"] == manifest["reference"]["baseline_id"]), {})
    approval = set(policy.get("approval_required_for", []))
    autonomy_record = policy.get("autonomy")
    autonomy = set(autonomy_record.get("eligible_actions", [])) if type(autonomy_record) is dict else set()
    counters = manifest.get("counters", {})
    learned = sorted(counters.get("scope", {})) if type(counters) is dict else []
    units = (manifest.get("comparison") or {}).get("units", {})
    unit_names = [str(field) for field in units.get("fields") or []] if type(units) is dict else []
    parts = {
        "wording": [f"Title: {manifest['title']}", f"Mission: {manifest['mission']}",
                    f"Business: {manifest['business']['label']} ({manifest['business']['unit']})",
                    *(f"{item['name']} ({item['kind']}, on {item['target']}): {item['label']}; could stop: "
                      f"{item['could_stop']}; costs: {item['mission_disruption']}"
                      # FIX-6: where a targeted action's target comes from, which the review confirms
                      + (f"; its target from {item['target_from']}" if item.get("target_from") else "")
                      for item in actions)],
        "detection": [*(f"Rule {rule.get('id', '?')}: {rule.get('title', '')}" + (" (standard)" if "standard" in raw else "")
                        # T2, T7 (D50): what a match is consistent with, or that the rule isn't reviewed for it yet.
                        + (f"; consistent with {', '.join(rule['techniques']) or 'no technique'}"
                           if type(rule.get("techniques")) is list else "; techniques not reviewed")
                        for raw in manifest.get("rules", []) for rule in [_shown(raw)]),
                      *([] if manifest.get("rules") else ["Rules: none: nothing is flagged by a rule"]),
                      f"Reviewed baseline rules: {len(baseline.get('detection_rules', []))}",
                      f"Checks: {', '.join(sorted(manifest.get('checks', {}))) or 'none'}",
                      f"Counters the anomaly detector learns: {', '.join(learned) or 'none'}"],
        "comparison": ([f"Units by: {', '.join(unit_names) or 'none'}",
                        *(f"{item['name']} stops {', '.join(map(str, item.get('stops', []))) or 'nothing listed'}"
                          for item in actions)]
                       if "comparison" in manifest else
                       ["No comparison: Bounded Response can only propose continued monitoring."]),
        "reference": [f"Assets: {', '.join(item['id'] for item in reference.get('assets', [])) or 'none'}",
                      f"Baseline {baseline.get('id', '?')}: what is approved",
                      f"Behavior guides: {', '.join(item['id'] for item in reference.get('behavior_guides', []))}"],
        "policy": [f"Policy {policy.get('id', '?')}: allowed {', '.join(policy.get('allowed_actions', []))}",
                   *(f"Never acted on ({target_type}): {', '.join(targets)}" for target_type, targets in
                     sorted(((policy.get("limits") or {}).get("protected") or {}).items())),
                   *(f"{item['name']}: " + ("may run automatically" if item["name"] in autonomy and
                                            item.get("autonomy") else "needs your approval" if item["name"] in approval
                                            else "allowed without approval: check this")
                     for item in actions),
                   "Never automatic after a rejection, a failure or an undo as wrong, for the same unit: "
                   f"{caution_seconds(policy) // 3600} hours"],
    }
    return parts


def _few(names: list[str], most: int = 8) -> str:
    return ", ".join(names[:most]) + (f" and {len(names) - most} more" if len(names) > most else "") if names else "none"


def summarize(manifest: dict[str, Any], reference: dict[str, Any]) -> dict[str, str]:
    """EASE-4 (D67): each part of the draft in one line, as the review shows it unless `--details` (or
    `--parts`) asks for every line. What may run on its own, what is never acted on, and an action allowed
    without approval are always in it."""
    actions = manifest["actions"]
    policy: dict[str, Any] = next((item for item in reference["response_policies"]
                                   if item["id"] == manifest["reference"]["policy_id"]), {})
    baseline: dict[str, Any] = next((item for item in reference["baselines"]
                                     if item["id"] == manifest["reference"]["baseline_id"]), {})
    approval = set(policy.get("approval_required_for", []))
    autonomy_record = policy.get("autonomy")
    eligible = set(autonomy_record.get("eligible_actions", [])) if type(autonomy_record) is dict else set()
    automatic = [item["name"] for item in actions if item["name"] in eligible and item.get("autonomy")]
    waits = [item["name"] for item in actions if item["name"] in approval and item["name"] not in automatic]
    unchecked = [item["name"] for item in actions if item["name"] not in approval and item["name"] not in automatic]
    counters = manifest.get("counters", {})
    learned = sorted(counters.get("scope", {})) if type(counters) is dict else []
    rules = [_shown(raw) for raw in manifest.get("rules", [])]
    units = (manifest.get("comparison") or {}).get("units", {})
    unit_names = [str(field) for field in units.get("fields") or []] if type(units) is dict else []
    protected = "; ".join(f"{target_type} {', '.join(targets)}" for target_type, targets in
                          sorted(((policy.get("limits") or {}).get("protected") or {}).items()) if targets)
    return {
        "wording": f"{manifest['title']}: {manifest['mission']} {len(actions)} control(s): "
                   f"{_few([item['name'] for item in actions])}.",
        "detection": f"{len(rules)} rule(s) ({_few([str(rule.get('id', '?')) for rule in rules])}), "
                     f"{len(manifest.get('checks', {}))} check(s), counters learned: {_few(learned)}.",
        "comparison": (f"units by {_few(unit_names)}; what each control stops and costs."
                       if "comparison" in manifest else
                       "none yet: Bounded Response proposes only continued monitoring and the controls whose target "
                       "the evidence names."),
        "reference": f"{len(reference.get('assets', []))} asset(s), baseline {baseline.get('id', '?')} (what is approved), "
                     f"{len(reference.get('behavior_guides', []))} behavior guide(s).",
        "policy": "; ".join(part for part in (
            f"{_few(automatic)} may run on its own within the automatic limits" if automatic else "",
            f"{len(waits)} control(s) need your approval" if waits else "",
            f"{_few(unchecked)} allowed without approval: check this" if unchecked else "",
            f"never acted on: {protected or 'nothing listed'}",
            f"nothing automatic for {caution_seconds(policy) // 3600} hours after a rejection, failure or undo as wrong")
            if part) + ".",
    }


def short_todo(text: str, folder: Path) -> list[str]:
    """EASE-4: the draft's TODO list as short lines, each item's heading and the target fields it lists, with
    where the whole list is; a list in another shape is shown as it is."""
    lines = []
    for line in text.splitlines():
        heading = re.match(r"^(\d+)\. \*\*(.+?)\*\*", line)
        if heading and not heading.group(2).startswith("Pin it"):
            lines.append(f"  {heading.group(1)}. {heading.group(2).rstrip('.')}")
        elif re.match(r"^\s+- `[^`]+`: its target from", line):
            lines.append("     " + line.strip().replace("`", "").rstrip(").") + ".")
    if not lines:
        return [text.strip()]
    return ["Before you say yes, check:", *lines, f"  (each item in full: {folder / 'TODO.md'})"]


def reviewer_name(asker: Asker, given: str | None) -> str:
    """EASE-4: the name the lock records, asked no more: `--reviewer`, else a script's answer, else this
    computer's user name."""
    return _reviewer(given if given is not None else str(asker.answers.get("reviewer") or _user()))


def _digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def checked(record: Attached) -> dict[str, Any]:
    """The files as they are now, each validated, with the digests of exactly those bytes."""
    from integrations.contract.connector import _records
    from product.reference_store import validate_envelope

    manifest = load(record.system, local=True)
    reference_raw = manifest.reference_path.read_bytes()
    reference = json.loads(reference_raw.decode("utf-8"))
    validate_envelope(reference)
    _records(manifest)(reference)
    if _digest(reference_raw) != manifest.reference_digest:
        raise ValueError("The reference changed while it was being checked: run the review again.")
    found = {"manifest": manifest, "reference": reference, "reference_digest": _digest(reference_raw), "map": None}
    map_path = manifest.folder / MAP_FILE
    if map_path.is_file():
        from product.flowmap import validate_map

        raw = map_path.read_bytes()
        data = validate_map(json.loads(raw.decode("utf-8")))
        if data["system"] != record.system:
            raise ValueError("The map names another system than its manifest.")
        found["map"] = _digest(raw)
    return found


def editor(paths_to_open: list[Path]) -> None:
    """Open the files in the person's editor ($VISUAL or $EDITOR), else the system's default app."""
    chosen = os.environ.get("VISUAL") or os.environ.get("EDITOR")
    if chosen and shutil.which(chosen.split()[0]):
        subprocess.run([*chosen.split(), *map(str, paths_to_open)], check=False)
        return
    for path in paths_to_open:
        if sys.platform == "win32":
            os.startfile(str(path))  # noqa: S606 - the person's own file, in their default app
        else:
            subprocess.run(["open" if sys.platform == "darwin" else "xdg-open", str(path)], check=False)


AUTOMATIC_SECONDS, AUTOMATIC_PARAMETER = 300, 10   # the five-minute limit the review offers (Q19b)
HARD_REPEATS = {"count": 3, "window_seconds": 900}  # one client limited at most three times in 15 minutes
ANY_CLIENT = ["0.0.0.0/0", "::/0"]                  # every address but the protected ones, which come first


def _policy(manifest: dict[str, Any], reference: dict[str, Any]) -> dict[str, Any]:
    return next(item for item in reference["response_policies"] if item["id"] == manifest["reference"]["policy_id"])


DRAFT = "policy.draft.json"  # DASH-8: the policy editor's draft, beside the reference; only a review pins it


def with_draft(manifest: dict[str, Any], reference: dict[str, Any], folder: Path,
               say: Callable[[str], None]) -> dict[str, Any]:
    """The reference with the policy editor's draft in place of its policy, saying what it changes; the reference as
    it is when there is no draft. The review's own questions and its one confirmation still decide what is pinned."""
    path = folder / DRAFT
    if not path.is_file():
        return reference
    from product import policy_draft
    try:
        drafted = json.loads(path.read_text(encoding="utf-8"))
        current = _policy(manifest, reference)
        if type(drafted) is not dict or drafted.get("id") != current.get("id"):
            raise ValueError("it is for another policy")
    except (OSError, ValueError) as error:
        say(f"The policy draft in {path} can't be read ({str(error)[:120]}): it is left out of this review.")
        return reference
    changes = policy_draft.difference(current, drafted)
    say("Policy draft (from the policy editor), pinned with this review if you confirm it:")
    for line in changes or ["no change"]:
        say(f"  {line}")
    copied = json.loads(json.dumps(reference))
    copied["response_policies"] = [drafted if item.get("id") == drafted.get("id") else item
                                   for item in copied.get("response_policies") or []]
    return copied


def _targets(value: str, target_format: str) -> list[str]:
    """A comma-separated list of targets, each in its target format."""
    from contract_kit.system import FORMATS

    listed = list(dict.fromkeys(part.strip() for part in value.split(",") if part.strip()))
    wrong = [item for item in listed if not FORMATS[target_format](item)]
    if wrong or len(listed) > 32:
        raise ValueError(f"Give up to 32 targets, each a{'n IP address' if target_format == 'ip_address' else 'n identifier'}"
                         f"{': not ' + wrong[0][:45] if wrong else ''}.")
    return listed


def offers(manifest: dict[str, Any], reference: dict[str, Any], asker: Asker, say: Callable[[str], None]
           ) -> tuple[dict[str, Any], dict[str, Any]]:
    """Q19b: what a drafted system's policy lacks, asked before the confirmation, as edited copies:
    the targets it protects, per target type (filled in from the draft, editable), and for each
    temporary rate limit on an address, a five-minute limit on one client Bounded Response may apply on
    its own. Nothing is written here."""
    manifest, reference = json.loads(json.dumps(manifest)), json.loads(json.dumps(reference))
    policy = _policy(manifest, reference)
    targeted = [item for item in manifest["actions"] if "target_type" in item]
    if not targeted:
        return manifest, reference
    limits = policy.setdefault("limits", {})
    protected = limits.setdefault("protected", {})
    formats = {item["target_type"]: item["target_format"] for item in targeted}
    for target_type, target_format in sorted(formats.items()):
        current = ", ".join(protected.get(target_type, []))
        def listed(value: str, form: str = target_format) -> str:
            return ",".join(_targets(value, form))
        chosen = asker.text(f"protected.{target_type}", f"The {target_type}s Bounded Response never acts on (comma-separated)",
                            default=current, check=listed)
        protected[target_type] = [item for item in chosen.split(",") if item]
    protected = {key: value for key, value in protected.items() if value}
    limits["protected"] = protected
    for action in targeted:
        longest = action.get("max_duration_seconds")
        if action["kind"] != "rate_limit" or longest is None or action["target_format"] != "ip_address":
            continue
        seconds = min(AUTOMATIC_SECONDS, longest)
        if not asker.yes(f"autonomy.{action['name']}", f"May Bounded Response limit one {action['target_type']} on its own "
                                                        f"({action['name']}), for at most {seconds // 60 or 1} "
                                                        f"minute(s)?", default=True):
            continue
        action["autonomy"] = True
        block = policy.setdefault("autonomy", {"eligible_actions": [], "max_in_flight": 1, "max_per_window": 5,
                                               "window_seconds": 900, "cooldown_seconds": 0,
                                               "review_due": (date.today() + timedelta(days=182)).isoformat()})
        if action["name"] not in block["eligible_actions"]:
            block["eligible_actions"].append(action["name"])
        limits.setdefault("actions", {})[action["name"]] = {
            "automatic": {"targets": list(ANY_CLIENT), "max_duration_seconds": seconds,
                          "parameters": {name: {"minimum": bounds["minimum"],
                                                "maximum": min(bounds["maximum"], AUTOMATIC_PARAMETER)}
                                         for name, bounds in action["parameters"].items()}},
            "hard": {"max_duration_seconds": longest, "max_per_target": dict(HARD_REPEATS)}}
        say(f"  {action['name']} may run on its own for one {action['target_type']} outside the protected ones, for "
            f"at most {seconds} seconds; anything more waits for your approval.")
    if not limits["protected"]:
        del limits["protected"]
    if not limits:
        del policy["limits"]
    return manifest, reference


def drafted_comparison(manifest: dict[str, Any], reference: dict[str, Any], folder: Path, asker: Asker,
                       say: Callable[[str], None]) -> tuple[dict[str, Any], dict[str, Any], bool]:
    """FIX-3: the comparison the draft proposed, for a manifest that has none, shown as a part of its own with what
    it would have proposed on the recent events, and added to edited copies only when the person confirms it
    (`comparison`, default no). Returns the copies and whether it was added."""
    from bounded_agent import draft_comparison

    if "comparison" in manifest:
        return manifest, reference, False
    try:
        found = draft_comparison.read(folder)
        lines = draft_comparison.describe(found) if found is not None else []
    except (OSError, ValueError, KeyError, TypeError, IndexError) as error:
        say(f"The drafted comparison in {folder / draft_comparison.FILE} can't be read ({str(error)[:120]}): it is left "
            "out of this review.")
        return manifest, reference, False
    if found is None:
        return manifest, reference, False
    say("\nComparison, as drafted (nothing counts until you confirm it):")
    for line in lines:
        say(f"  {line}")
    if not asker.yes("comparison", "Use the drafted comparison? Its approved units join the baseline", default=False):
        say("  Left out: Bounded Response proposes only monitoring and the controls whose target the evidence names.")
        return manifest, reference, False
    manifest, reference = draft_comparison.apply(manifest, reference, found)
    return manifest, reference, True


def _json_bytes(value: dict[str, Any]) -> bytes:
    return (json.dumps(value, indent=2) + "\n").encode("utf-8")


# ----- the Mapper agent's draft, reviewed with the manifest (Q24b, D41) -----

MAP_WAIT = 60  # seconds the review waits for a mapping in progress


def pinnable(draft: dict[str, Any], system: str) -> dict[str, Any]:
    """A draft map as it is pinned: its draft-only parts left out, dated today; ValueError if it doesn't fit."""
    from product.flowmap import DRAFT_KEYS, validate_map

    data = validate_map({**{key: value for key, value in draft.items() if key not in DRAFT_KEYS},
                         "reviewed_on": date.today().isoformat()})
    if data["system"] != system:
        raise ValueError("The draft map names another system.")
    return data


def new_map(record: Attached) -> tuple[dict[str, Any], dict[str, Any]] | None:
    """The Mapper agent's draft for the system, and its pinnable form, when it differs from the map beside
    the manifest (or there is none); None otherwise."""
    try:
        draft = json.loads((paths.config_dir() / "drafts" / record.system / MAP_FILE).read_text(encoding="utf-8"))
        ready = pinnable(draft, record.system)
    except (OSError, ValueError, TypeError, KeyError):
        return None
    try:
        current = json.loads((record.folder / MAP_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return draft, ready
    same = {key: value for key, value in current.items() if key != "reviewed_on"} == \
        {key: value for key, value in ready.items() if key != "reviewed_on"}
    return None if same else (draft, ready)


def wait_for_map(record: Attached, say: Callable[[str], None], *, mapper: Any = None,
                 sleep: Callable[[float], None] = time.sleep,
                 clock: Callable[[], float] = time.monotonic) -> tuple[dict[str, Any], dict[str, Any]] | None:
    """The new draft map; when the Mapper agent is still mapping, it waits up to 60 seconds for it."""
    found = new_map(record)
    if found is not None:
        return found
    from bounded_agent import terminal

    agent = mapper if mapper is not None else terminal.connect(record)

    def running() -> bool:
        if agent is None:
            return False
        try:
            return bool(agent.get("/api/map")["mapper"]["running"])
        except (terminal.Unreachable, KeyError, TypeError):
            return False
    if agent is None or not running():
        return None
    say(f"The Mapper agent is mapping {record.system}: waiting up to {MAP_WAIT} seconds for its draft ...")
    start = clock()
    while clock() - start < MAP_WAIT and running():
        sleep(2)
    found = new_map(record)
    if found is None:
        say(f"The Mapper agent's map isn't ready yet: the rest is pinned now. Run bounded-agent review {record.system} "
            "again once it is, to review and pin the map.")
    return found


def show_map(draft: dict[str, Any], say: Callable[[str], None]) -> None:
    """The draft map as the review shows it: its business functions, what each depends on, and what
    the Mapper agent wasn't sure of. Until it is pinned it only adds caution."""
    say("\nMap (drafted by the Mapper agent; until you pin it, it only adds caution):")
    depends = {item.get("function"): item.get("depends_on") or [] for item in draft.get("dependencies") or []}
    for item in draft.get("functions") or []:
        needs = ", ".join(depends.get(item["function"]) or []) or "nothing it could name"
        say(f"  {item['label']} ({item['criticality']}): depends on {needs}; {len(item.get('flows') or [])} flow(s)")
    for item in draft.get("unsure") or []:
        say(f"  The Mapper agent wasn't sure: {item.get('note', '')}")
    if not draft.get("functions"):
        say("  It named no business function.")


def pin_map_only(record: Attached, ready: dict[str, Any], asker: Asker, say: Callable[[str], None],
                 now: Callable[[], datetime] | None, agent: Any, given: str | None = None) -> int:
    """Q24b: the manifest is pinned already; the map the Mapper agent drafted since is reviewed alone, and
    the entry is signed again with it."""
    if not asker.yes("act", f"\nPin this map with {record.system}'s reviewed manifest?", default=False):
        say("Nothing pinned and nothing changed.")
        return 1
    entry = local_lock.entries(paths.config_dir())[0].get(record.system) or {}
    reviewer = reviewer_name(asker, given)
    private.write(record.folder / MAP_FILE, _json_bytes(ready).decode(), replace=True)
    again = checked(record)
    stamp = (now or (lambda: datetime.now(timezone.utc)))().isoformat(timespec="seconds")
    pin(record.system, manifest=again["manifest"].digest, reference=again["reference_digest"], map_digest=again["map"],
        reviewer=reviewer, reviewed_at=stamp, options_digest=entry.get("options"),
        scripted=not asker.interactive or asker.has("act"))
    say(f"Pinned {record.system}'s map in the local lock with its manifest, reviewed by {reviewer}.")
    restart_agent(record, say, agent=agent)
    return 0


# ----- EASE-7 (D67): controls added to an adapter's adapter.json -----

def merged(manifest: dict[str, Any], reference: dict[str, Any], fresh: dict[str, Any]
           ) -> tuple[dict[str, Any], dict[str, Any], list[str], list[str]]:
    """The reviewed manifest and reference with the actions a rebuilt adapter now declares: each action
    kept as reviewed, a new one as drafted (it needs approval), one no longer declared removed with what
    names it in the policy. Returns them with the names added and removed."""
    manifest, reference = json.loads(json.dumps(manifest)), json.loads(json.dumps(reference))
    before = {item["name"]: item for item in manifest["actions"]}
    # What the system declares comes from the rebuilt adapter; what a person reviewed (wording, rank,
    # autonomy, the comparison's fields) is kept.
    declared = ("kind", "target", "reversal", "target_type", "target_format")
    after = [{**before[item["name"]], **{key: item[key] for key in declared if key in item}}
             if item["name"] in before else item for item in fresh["actions"]]
    added = [item["name"] for item in fresh["actions"] if item["name"] not in before]
    removed = [name for name in before if name not in {item["name"] for item in fresh["actions"]}]
    manifest["actions"], manifest["probes"] = after, fresh["probes"]
    gone = {name for name in removed} | {before[name].get("reversal") for name in removed if before[name].get("reversal")}
    new = [name for item in after if item["name"] in added for name in (item["name"], item.get("reversal")) if name]
    policy = _policy(manifest, reference)
    for key in ("allowed_actions", "approval_required_for"):
        policy[key] = [name for name in policy.get(key, []) if name not in gone] + \
            [name for name in new if name not in policy.get(key, [])]
    autonomy = policy.get("autonomy")
    if type(autonomy) is dict:
        autonomy["eligible_actions"] = [name for name in autonomy.get("eligible_actions", []) if name not in gone]
    for name in gone:
        ((policy.get("limits") or {}).get("actions") or {}).pop(name, None)
    return manifest, reference, added, removed


def adapter_changes(record: Attached, asker: Asker, say: Callable[[str], None], *, runner=None,
                    visible=None) -> int | None:
    """An adapter whose adapter.json changed since it was built (EASE-7): checked, its admin token asked when
    a call needs one (never shown), its override written again, the project rebuilt with exactly the printed
    command once the person says yes (D26), and the actions it then declares drafted into the manifest for
    the review that follows. None to go on with the review; 1 when it stops."""
    from bounded_agent import adapter, attach, draft
    from integrations.contract.client import ContractClient, ContractProblem
    from integrations.contract.manifest import validate

    if not record.adapter or not adapter.changed(record):
        return None
    path = adapter.config_path(record)
    say(f"{record.system}'s adapter.json changed since its adapter was built: it is applied before the review.")
    try:
        config = json.loads(path.read_text(encoding="utf-8"))
        named = adapter.admin_ready(config)
        adapter.check_config(config)
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as error:
        say(f"adapter.json doesn't pass its check: {str(error)[:300]}. Fix it, then run bounded-agent review "
            f"{record.system} again. Nothing changed.")
        return 1
    if named:
        path.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8", newline="\n")
        say("Named the app's admin token in adapter.json's secrets, as its admin calls need.")
    adapter.admin_token(record, config, asker)
    commands = adapter.commands(record, say)
    if not attach.start_project(record, commands, asker, say, **({"runner": runner} if runner else {}),
                                **({"visible": visible} if visible else {})):
        say(f"Once {record.project} runs with its rebuilt adapter: bounded-agent review {record.system}")
        return 1
    adapter.mark_built(record)
    try:
        current = load(record.system, local=True)
        reference = json.loads(current.reference_path.read_text(encoding="utf-8"))
        fresh, _ = draft.draft(ContractClient(attach.contract_settings_for(record)), ask_target=lambda item: asker.text(
            f"target_from.{item['name']}", draft.question(item), check=draft.answer_check(item)))
        manifest, reference, added, removed = merged(current.data, reference, fresh)
        validate(manifest)
    except (OSError, ValueError, KeyError, StopIteration, ContractProblem) as error:
        say(f"The rebuilt adapter's actions couldn't be drafted: {str(error)[:300]}. Nothing pinned.")
        return 1
    private.write(record.folder / "manifest.json", _json_bytes(manifest).decode(), replace=True)
    private.write(current.reference_path, _json_bytes(reference).decode(), replace=True)
    say(f"The manifest now has {len(manifest['actions'])} action(s)"
        + (f"; drafted: {', '.join(added)}, each needing your approval" if added else "")
        + (f"; removed: {', '.join(removed)}" if removed else "") + ".")
    return None


def review(system: str, asker: Asker, say: Callable[[str], None] = print, *, parts: bool = False,
           details: bool = False, edit: bool = False, reviewer: str | None = None,
           open_files: Callable[[list[Path]], None] = editor, now: Callable[[], datetime] | None = None,
           runner=None, visible=None, agent: Any = None, mapper: Any = None,
           sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.monotonic) -> int:
    """One screen and one confirmation (Q19a; `parts` walks them one by one), the drafted policy's
    offers before it (Q19b), and once confirmed the pin, the tokens and one restart (Q19c). The screen
    has one line a part (EASE-4; `details` shows every line), the reviewer is this computer's user name
    unless `reviewer` names another, and the files open in an editor first only with `edit`."""
    record = systems.load(system)
    if record is None:
        say(f"{system} isn't attached (bounded-agent list).")
        return 1
    if record.manifest != "local":
        say(f"{system} uses a manifest this build ships, pinned in manifests/lock.json: it is reviewed in a pull "
            "request, not here.")
        return 1
    folder = record.folder
    if not (folder / "manifest.json").exists():
        say(f"{system} has no manifest yet: bounded-agent draft {system}.")
        return 1
    try:
        reviewer = reviewer_name(asker, reviewer)
    except ValueError as error:
        say(f"--reviewer: {error}")
        return 1
    stopped = adapter_changes(record, asker, say, runner=runner, visible=visible)
    if stopped is not None:
        return stopped
    todo = folder / "TODO.md"
    if todo.is_file():
        text = todo.read_text(encoding="utf-8")
        for line in (text.strip().splitlines() if details else short_todo(text, folder)):
            say(line)
    files = [folder / "manifest.json", folder / "reference.json",
             *([folder / MAP_FILE] if (folder / MAP_FILE).is_file() else []),
             *([folder / "comparison.draft.json"] if (folder / "comparison.draft.json").is_file() else [])]
    if edit and asker.interactive:
        open_files(files)
        asker.text("edited", "Press Enter when you have saved your changes", default="")
    try:
        found = checked(record)
    except (OSError, ValueError) as error:
        say(f"The draft doesn't pass its checks: {str(error)[:300]}. Fix it, then run the review again.")
        return 1
    if found["manifest"].pinned:  # Q24b: reviewed already; a map drafted since is reviewed alone
        drafted = wait_for_map(record, say, mapper=mapper, sleep=sleep, clock=clock)
        if drafted is not None:
            show_map(drafted[0], say)
            return pin_map_only(record, drafted[1], asker, say, now, agent, reviewer)
    try:
        policy_drafted = with_draft(found["manifest"].data, found["reference"], folder, say)  # DASH-8
        manifest, reference = offers(found["manifest"].data, policy_drafted, asker, say)
        manifest, reference, compared = drafted_comparison(manifest, reference, folder, asker, say)  # FIX-3
        from integrations.contract.manifest import validate
        from product.reference_store import validate_envelope

        validate(manifest)
        validate_envelope(reference)
    except ValueError as error:
        say(f"Nothing pinned: {str(error)[:300]}")
        return 1
    shown = describe(manifest, reference)
    nothing = (f"Nothing pinned and nothing changed. Edit the files in {folder}, then run bounded-agent review "
               f"{system} again. Bounded Response watches only.")
    if not (parts or details):  # EASE-4: one line a part
        say("")
        for part, line in summarize(manifest, reference).items():
            say(f"{part.capitalize()}: {line}")
    for service, name in sorted(record.recipes.items()):  # USE-4 (D76): what a recipe filled, which this review pins
        say(f"Recipe: {service} is read as the reviewed {name} recipe says; its rules and protected targets are in "
            "the draft, and it offers no admin call.")
    if not (parts or details):
        say(f"(bounded-agent review {system} --details shows every line of each part.)")
    for part in local_lock.PARTS if parts or details else ():
        say(f"\n{part.capitalize()}:")
        for line in shown[part]:
            say(f"  {line}")
        say(f"  {DOING[part]}")
        if parts and not asker.yes(f"confirm_{part}", f"Confirm the {part}?"):
            say(f"The {part} isn't confirmed. " + nothing)
            return 1
    drafted = wait_for_map(record, say, mapper=mapper, sleep=sleep, clock=clock)
    if drafted is not None:
        show_map(drafted[0], say)
    elif found["map"]:
        say("\nMap: the reviewed map beside the manifest is pinned with it; until then a map only adds caution.")
    drafts = paths.runtime_root() / system / "options.draft.json"
    if not parts and not asker.yes("act", f"\nLet Bounded Response act on {system}?", default=False):
        say(nothing)
        return 1
    try:
        again = checked(record)  # the files are pinned as confirmed, not as someone changed them meanwhile
    except (OSError, ValueError) as error:
        say(f"The files changed during the review and no longer pass: {str(error)[:300]}. Nothing pinned.")
        return 1
    if again["manifest"].digest != found["manifest"].digest or again["reference_digest"] != found["reference_digest"] \
            or again["map"] != found["map"]:
        say("The files changed during the review: run it again, so you confirm what is pinned. Nothing pinned.")
        return 1
    stamp = (now or (lambda: datetime.now(timezone.utc)))().isoformat(timespec="seconds")
    if manifest != found["manifest"].data or reference != found["reference"]:
        private.write(folder / "manifest.json", _json_bytes(manifest).decode(), replace=True)
        private.write(found["manifest"].reference_path, _json_bytes(reference).decode(), replace=True)
        again = checked(record)
    if drafted is not None:  # Q24b: the Mapper agent's map, copied beside the manifest and pinned with it
        private.write(folder / MAP_FILE, _json_bytes(drafted[1]).decode(), replace=True)
        again = checked(record)
    options = pin_options(system, folder, drafts, asker, say)
    pin(system, manifest=again["manifest"].digest, reference=again["reference_digest"], map_digest=again["map"],
        reviewer=reviewer, reviewed_at=stamp, options_digest=options,
        scripted=not asker.interactive or asker.has("act") or any(asker.has(f"confirm_{part}") for part in local_lock.PARTS))
    say(f"Pinned {system} in the local lock, reviewed by {reviewer}: Bounded Response may now propose its controls, each "
        "applied only after your approval, or on its own where its policy allows it.")
    if (folder / DRAFT).is_file():  # DASH-8: the draft is pinned now, as part of the reference
        (folder / DRAFT).unlink()
    if compared:  # FIX-3: the drafted comparison is pinned now, in the manifest and the reference
        (folder / "comparison.draft.json").unlink(missing_ok=True)
    if not identities_for(record, asker, say, runner=runner, visible=visible):
        return 1
    restart_agent(record, say, agent=agent)
    return 0


def identities_for(record: Attached, asker: Asker, say: Callable[[str], None], *, runner=None, visible=None) -> bool:
    """Q19c: a system watched without tokens (Q18a) gets them now: made, mounted by the override,
    the project restarted with exactly the printed command once the person says yes, and named in
    its settings. False when the restart failed."""
    from bounded_agent import compose, identities

    if record.control_via != "http" or record.adapter or (identities.secrets_folder(record) / "control.token").exists():
        return True
    made = identities.make(record)
    say(f"Made Bounded Response's {' and '.join(made)} for {record.system} (kept in its private folder, never shown).")
    if record.kind == "compose" and record.service is not None:
        command = identities.up_command(record, identities.write_override(record))
        say(f"To mount them into {record.service}, {record.project} restarts with Bounded Response's override:\n"
            f"  {compose.shown(command)}")
        if asker.yes("restart", f"Restart {record.project} with its tokens now?", default=True):
            try:
                compose.up(command, Path(record.directory or "."), **({"runner": runner} if runner else {}),
                           **({"visible": visible} if visible else {}), recreate=identities.recreated(record))
            except (ValueError, compose.DockerUnavailable) as problem:
                say(f"{problem} The pin holds; once the project runs with the override: bounded-agent stop "
                    f"{record.system}, then start.")
                return False
        else:
            say("Run it when you are ready; until then Bounded Response can't send a control.")
    else:
        say(f"Give the system the tokens in {identities.secrets_folder(record)} its own way: read.token for reads, "
            "control.token for controls.")
    if systems.add_token_files(record):
        say(f"Named the tokens in {record.folder / 'integrations.toml'}.")
    return True


def restart_agent(record: Attached, say: Callable[[str], None], *, agent: Any = None) -> None:
    """Q19c: the system's instance, stopped and started once, reads the pin and its tokens; its store
    keeps the watch's cursor."""
    from bounded_agent import agents

    agent = agent or agents
    if record.mode == "container" or not agent.status(record).running:
        say(f"Start its instance to let it act: bounded-agent start {record.system}")
        return
    agent.stop(record)
    state = agent.start(record, port=record.port)
    say(f"Restarted the instance for {record.system}: {state.url}" if state.running else
        f"The instance for {record.system} didn't start again: {state.detail}")


def _user() -> str:
    try:
        return getpass.getuser()[:80] or "reviewer"
    except (OSError, KeyError):
        return "reviewer"


def _reviewer(value: str) -> str:
    value = value.strip()
    if not 0 < len(value) <= 80 or any(character in value for character in "\r\n"):
        raise ValueError("A name of up to 80 characters.")
    return value


def key(folder: Path) -> bytes:
    """The local lock's key: made once, private, never printed."""
    path = folder / local_lock.KEY
    private.write(path, secrets.token_hex(32) + "\n")
    secret = local_lock.key(folder)
    if secret is None:
        raise ValueError(f"The local lock's key {path} is malformed: remove it to make a new one (every local pin "
                         "is then reviewed again).")
    return secret


def pin_options(system: str, folder: Path, drafts: Path, asker: Asker, say: Callable[[str], None]) -> str | None:
    """Q13d: the options the Response agent made, saved as drafts in the system's runtime folder, become
    listed options once a person confirms them here: written beside the manifest as options.json,
    with their digest in the same signed entry. None when there are none or the person declines."""
    try:
        drafts_data = json.loads(drafts.read_text(encoding="utf-8")) if drafts.is_file() else {}
    except (OSError, ValueError):
        return None
    options = [item for item in drafts_data.get("options") or [] if type(item) is dict and item.get("steps")]
    if not options:
        return None
    say("The Response agent made these options itself (each ran only with your approval):")
    for item in options:
        steps = " then ".join(f"{step['operation']}" + ("" if step["when"] == "now" else
                              " (after)" if step["when"] == "after" else f" (if it goes on {step['within_seconds']} s)")
                              for step in item["steps"])
        say(f"  {item['name']}: {steps}, proposed {item.get('times', 1)} time(s)")
    if not asker.yes("pin_options", "Pin them as listed options Bounded Response may propose again?", default=False):
        return None
    data = {"system": system, "reviewed_on": date.today().isoformat(),
            "options": [{"name": item["name"], "reason": str(item.get("reason") or "")[:300], "steps": item["steps"]}
                        for item in options[:10]]}
    raw = (json.dumps(data, indent=2) + "\n").encode()
    private.write(folder / "options.json", raw.decode(), replace=True)
    return _digest(raw)


def pin(system: str, *, manifest: str, reference: str, map_digest: str | None, reviewer: str,
        reviewed_at: str, options_digest: str | None = None, scripted: bool = False) -> dict[str, Any]:
    """The system's entry in the local lock, signed; a confirmation from an answers file is
    recorded as scripted (Q19a)."""
    folder = paths.config_dir()
    secret = key(folder)
    entry: dict[str, Any] = {"manifest": manifest, "reference": reference, "reviewer": reviewer,
                             "reviewed_at": reviewed_at, "parts": list(local_lock.PARTS)}
    if scripted:
        entry["scripted"] = True
    if map_digest:
        entry["map"] = map_digest
    if options_digest:
        entry["options"] = options_digest  # Q13d: the saved options the person confirmed
    entry["signature"] = local_lock.sign(secret, system, entry)
    entries = {name: value for name, value in local_lock.raw(folder).items() if name != system}
    entries[system] = entry
    private.write(folder / local_lock.LOCK, local_lock.serialize(entries), replace=True)
    return entry


def unpin(system: str) -> bool:
    """Remove the system's entry (detach does); False when it had none."""
    folder = paths.config_dir()
    entries = local_lock.raw(folder)
    if system not in entries:
        return False
    del entries[system]
    private.write(folder / local_lock.LOCK, local_lock.serialize(entries), replace=True)
    return True
