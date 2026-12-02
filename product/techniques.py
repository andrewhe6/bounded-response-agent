"""Attack knowledge (section T, decision D29): Bounded Response's vetted subset of MITRE ATT&CK and D3FEND.

ATT&CK describes what attackers do; D3FEND describes the defensive techniques that counter them. The
subset is reviewed data in `reference/attack/`, read here and nowhere else:

- `attack.json`: the ATT&CK (Enterprise) techniques Bounded Response's systems can see, trimmed from the
  release that `SOURCE.json` names: each technique's name, parent, tactics, a short description and link.
- `d3fend.json`: the D3FEND techniques that counter them, or that an action applies, and D3FEND's own
  mapping of which defensive technique relates to which ATT&CK technique, through which artifact.
- `selection.json`: the reviewed selection, which D3FEND techniques each action kind applies, and the
  reviewed additions where D3FEND's mapping leaves out what an action plainly counters, each with why.
- `SOURCE.json`: the releases, their URLs and SHA-256, and every file's SHA-256 here. Its own digest is
  pinned below, so an edit to any file means a new digest, reviewed, in the same commit.
- `NOTICE.md`: the attribution MITRE's terms ask for.

`dev/attack_knowledge.py` refreshes the copy from the releases and checks it. The loader is strict: a
file whose bytes or shape are wrong makes the whole subset unavailable, and every reader then says so.

A technique tag means "consistent with": evidence to weigh, never proof of intent and never authority.
What this module says changes no tier, no check of the Policy Gate and no grant.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Mapping

from product.paths import shipped

FOLDER = shipped("reference/attack")
# The SHA-256 of reference/attack/SOURCE.json, which holds every other file's: a reviewed change pins again.
SOURCE_SHA256 = "1e1905d5301500b4e5d201237275165b94b480b9e6eac7c555c500bd603a029f"
FILES = ("NOTICE.md", "attack.json", "d3fend.json", "selection.json")
ATTACK_ID = re.compile(r"^T[0-9]{4}(?:\.[0-9]{3})?$")
D3FEND_ID = re.compile(r"^D3-[A-Z]{1,10}$")
KIND = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
TACTICS = ("Harden", "Detect", "Isolate", "Deceive", "Evict", "Restore")
MAX_TEXT, MAX_NAME, MAX_TAGS = 700, 120, 6
SOURCES = ("d3fend", "reviewed")


class KnowledgeError(ValueError):
    """The vetted subset can't be used: a file's bytes, shape or pin is wrong."""


def _text(value: Any, limit: int = MAX_TEXT) -> bool:
    return type(value) is str and 0 < len(value) <= limit and value.isprintable()


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@dataclass(frozen=True)
class Knowledge:
    """The loaded subset. Read-only; every answer is plain JSON-ready data."""

    attack_release: str
    d3fend_release: str
    attack: Mapping[str, Mapping[str, Any]]
    d3fend: Mapping[str, Mapping[str, Any]]
    # ATT&CK ID -> D3FEND ID -> {"source": "d3fend" or "reviewed", "via": why}: what counters what,
    # with a parent technique counting what counters any of its listed sub-techniques.
    counters: Mapping[str, Mapping[str, Mapping[str, str]]]
    kinds: Mapping[str, Mapping[str, Any]]
    digest: str = field(default="")

    # ----- lookups

    def is_attack(self, value: Any) -> bool:
        return type(value) is str and value in self.attack

    def is_d3fend(self, value: Any) -> bool:
        return type(value) is str and value in self.d3fend

    def name(self, value: str) -> str:
        entry = self.attack.get(value) or self.d3fend.get(value)
        return entry["name"] if entry else value

    def label(self, value: str) -> str:
        """`T1110.001 Password Guessing`, as the dashboard and the terminal write a technique."""
        return f"{value} {self.name(value)}" if self.is_attack(value) or self.is_d3fend(value) else value

    def technique(self, technique_id: str) -> dict[str, Any] | None:
        """One ATT&CK technique with the D3FEND techniques that counter it, or None if it isn't vetted."""
        entry = self.attack.get(technique_id)
        if entry is None:
            return None
        return {"id": technique_id, **{key: (list(value) if type(value) is tuple else value)
                                       for key, value in entry.items()},
                "countermeasures": self.countermeasures(technique_id),
                "release": f"ATT&CK {self.attack_release}, D3FEND {self.d3fend_release}"}

    def countermeasures(self, technique_id: str) -> list[dict[str, Any]]:
        """The D3FEND techniques that counter one ATT&CK technique, by tactic and then ID."""
        found = self.counters.get(technique_id) or {}
        return [{"id": d3, "name": self.d3fend[d3]["name"], "tactic": self.d3fend[d3]["tactic"],
                 "source": found[d3]["source"], "via": found[d3]["via"]}
                for d3 in sorted(found, key=lambda item: (TACTICS.index(self.d3fend[item]["tactic"]), item))]

    def defense(self, d3fend_id: str) -> dict[str, Any] | None:
        entry = self.d3fend.get(d3fend_id)
        return None if entry is None else {"id": d3fend_id, **entry}

    def kind(self, kind: Any) -> dict[str, Any] | None:
        """What an action kind applies: {"d3fend": [...], "partial": why or None}; None for a kind not listed."""
        entry = self.kinds.get(kind) if type(kind) is str else None
        return None if entry is None else {"d3fend": list(entry["d3fend"]), "partial": entry["partial"]}

    def coverage(self, applies: Iterable[str], techniques: Iterable[str], partial: str | None = None
                 ) -> dict[str, list[str]]:
        """Which observed techniques an option's D3FEND techniques counter, counter in part (the kind says
        it only limits), or leave open. Knowledge, never a check: it ranks nothing and allows nothing."""
        applied = set(applies)
        counters: list[str] = []
        in_part: list[str] = []
        open_: list[str] = []
        for technique in dict.fromkeys(techniques):
            if not self.is_attack(technique):
                continue
            if applied & set(self.counters.get(technique) or {}):
                (in_part if partial else counters).append(technique)
            else:
                open_.append(technique)
        return {"counters": counters, "in_part": in_part, "leaves_open": open_}


def _load_json(folder: Path, name: str, expected: str) -> Any:
    data = (folder / name).read_bytes()
    if _sha256(data) != expected:
        raise KnowledgeError(f"reference/attack/{name} doesn't match its SHA-256 in SOURCE.json.")
    return json.loads(data.decode("utf-8"))


def _attack(data: Any, release: str) -> dict[str, dict[str, Any]]:
    if (type(data) is not dict or set(data) != {"schema_version", "release", "domain", "techniques"}
            or data["schema_version"] != 1 or data["release"] != release or data["domain"] != "enterprise-attack"
            or type(data["techniques"]) is not dict or not 1 <= len(data["techniques"]) <= 400):
        raise KnowledgeError("attack.json has the wrong shape or release.")
    out = {}
    for technique_id, entry in data["techniques"].items():
        if (not ATTACK_ID.fullmatch(technique_id) or type(entry) is not dict
                or set(entry) != {"name", "parent", "tactics", "description", "url"}
                or not _text(entry["name"], MAX_NAME) or not _text(entry["description"])
                or type(entry["tactics"]) is not list or not 1 <= len(entry["tactics"]) <= 6
                or not all(_text(item, 40) for item in entry["tactics"])
                or type(entry["url"]) is not str or not entry["url"].startswith("https://attack.mitre.org/techniques/")):
            raise KnowledgeError(f"attack.json's {technique_id} is malformed.")
        parent = entry["parent"]
        if ("." in technique_id) != (parent is not None) or (parent is not None and parent != technique_id[:5]):
            raise KnowledgeError(f"attack.json's {technique_id} names the wrong parent.")
        out[technique_id] = {"name": entry["name"], "parent": parent, "tactics": tuple(entry["tactics"]),
                             "description": entry["description"], "url": entry["url"]}
    for technique_id, entry in out.items():
        if entry["parent"] is not None and entry["parent"] not in out:
            raise KnowledgeError(f"attack.json lists {technique_id} without its parent.")
    return out


def _d3fend(data: Any, release: str, attack: Mapping[str, Any]) -> tuple[dict[str, Any], dict[str, dict[str, str]]]:
    if (type(data) is not dict or set(data) != {"schema_version", "release", "techniques", "counters"}
            or data["schema_version"] != 1 or data["release"] != release
            or type(data["techniques"]) is not dict or not 1 <= len(data["techniques"]) <= 400
            or type(data["counters"]) is not dict):
        raise KnowledgeError("d3fend.json has the wrong shape or release.")
    techniques = {}
    for d3, entry in data["techniques"].items():
        if (not D3FEND_ID.fullmatch(d3) or type(entry) is not dict
                or set(entry) != {"name", "tactic", "definition", "url"} or not _text(entry["name"], MAX_NAME)
                or entry["tactic"] not in TACTICS or not _text(entry["definition"])
                or type(entry["url"]) is not str or not entry["url"].startswith("https://d3fend.mitre.org/technique/")):
            raise KnowledgeError(f"d3fend.json's {d3} is malformed.")
        techniques[d3] = dict(entry)
    counters: dict[str, dict[str, str]] = {}
    for technique_id, edges in data["counters"].items():
        if technique_id not in attack or type(edges) is not dict or not edges:
            raise KnowledgeError(f"d3fend.json maps {technique_id}, which attack.json doesn't list.")
        for d3, via in edges.items():
            if d3 not in techniques or not _text(via, 200):
                raise KnowledgeError(f"d3fend.json's mapping of {technique_id} names {d3} badly.")
        counters[technique_id] = dict(edges)
    return techniques, counters


def _selection(data: Any, attack: Mapping[str, Any], d3fend: Mapping[str, Any]) -> tuple[dict, list]:
    if (type(data) is not dict or set(data) != {"schema_version", "about", "attack", "d3fend", "kinds", "additions"}
            or data["schema_version"] != 1 or type(data["kinds"]) is not dict or type(data["additions"]) is not list
            or type(data["attack"]) is not dict or sorted(data["attack"].get("techniques") or []) != sorted(attack)):
        raise KnowledgeError("selection.json has the wrong shape, or attack.json doesn't hold its techniques.")
    kinds = {}
    for kind, entry in data["kinds"].items():
        if (not KIND.fullmatch(kind) or type(entry) is not dict or set(entry) != {"d3fend", "partial"}
                or type(entry["d3fend"]) is not list or len(entry["d3fend"]) > MAX_TAGS
                or not all(item in d3fend for item in entry["d3fend"])
                or not (entry["partial"] is None or _text(entry["partial"], 200))):
            raise KnowledgeError(f"selection.json's kind {kind} is malformed.")
        kinds[kind] = {"d3fend": tuple(entry["d3fend"]), "partial": entry["partial"]}
    additions = []
    for item in data["additions"]:
        if (type(item) is not dict or set(item) != {"attack", "d3fend", "why"} or item["attack"] not in attack
                or item["d3fend"] not in d3fend or not _text(item["why"], 200)):
            raise KnowledgeError("selection.json has a malformed addition.")
        additions.append(item)
    return kinds, additions


def load(folder: Path = FOLDER, pinned: str | None = None) -> Knowledge:
    """The vetted subset, checked byte for byte against SOURCE.json and SOURCE.json against its pin."""
    pinned = SOURCE_SHA256 if pinned is None else pinned
    try:
        source_bytes = (folder / "SOURCE.json").read_bytes()
        if _sha256(source_bytes) != pinned:
            raise KnowledgeError("reference/attack/SOURCE.json isn't the one this build pins.")
        source = json.loads(source_bytes.decode("utf-8"))
        files = source.get("files") if type(source) is dict else None
        if type(files) is not dict or sorted(files) != sorted(FILES):
            raise KnowledgeError("SOURCE.json doesn't list every file of the subset.")
        attack_release, d3fend_release = source["attack"]["release"], source["d3fend"]["release"]
        if (folder / "NOTICE.md").exists():
            notice = (folder / "NOTICE.md").read_bytes()
            if _sha256(notice) != files["NOTICE.md"]:
                raise KnowledgeError("reference/attack/NOTICE.md doesn't match its SHA-256 in SOURCE.json.")
        else:
            raise KnowledgeError("reference/attack/NOTICE.md is missing.")
        attack = _attack(_load_json(folder, "attack.json", files["attack.json"]), attack_release)
        d3fend, mapped = _d3fend(_load_json(folder, "d3fend.json", files["d3fend.json"]), d3fend_release, attack)
        selection = _load_json(folder, "selection.json", files["selection.json"])
        if (selection.get("attack", {}).get("release") != attack_release
                or selection.get("d3fend", {}).get("release") != d3fend_release):
            raise KnowledgeError("selection.json names other releases than SOURCE.json.")
        kinds, additions = _selection(selection, attack, d3fend)
    except KnowledgeError:
        raise
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        raise KnowledgeError(f"reference/attack can't be read ({type(error).__name__}).") from None
    counters: dict[str, dict[str, dict[str, str]]] = {}
    for technique_id, edges in mapped.items():
        for d3, via in edges.items():
            counters.setdefault(technique_id, {})[d3] = {"source": "d3fend", "via": f"D3FEND relates them: {via}"}
    for item in additions:  # a reviewed addition says why, where D3FEND relates them too
        counters.setdefault(item["attack"], {})[item["d3fend"]] = {"source": "reviewed", "via": item["why"]}
    # A parent technique counts what counters any of its listed sub-techniques.
    for technique_id, entry in attack.items():
        parent = entry["parent"]
        for d3, found in list((counters.get(technique_id) or {}).items()):
            if parent is not None:
                counters.setdefault(parent, {}).setdefault(
                    d3, {"source": found["source"], "via": f"It counters the sub-technique {technique_id}."})
    return Knowledge(attack_release=attack_release, d3fend_release=d3fend_release, attack=attack, d3fend=d3fend,
                     counters=counters, kinds=kinds, digest=pinned)


_CACHE: dict[str, Any] = {}


def knowledge() -> Knowledge | None:
    """The shipped subset, loaded once; None when it can't be used (`problem()` says why)."""
    if "value" not in _CACHE:
        try:
            _CACHE["value"], _CACHE["problem"] = load(), None
        except KnowledgeError as error:
            _CACHE["value"], _CACHE["problem"] = None, str(error)
    return _CACHE["value"]


def problem() -> str | None:
    knowledge()
    return _CACHE.get("problem")


def tags(value: Any, *, where: str) -> tuple[str, ...]:
    """A reviewed technique list (`techniques` of a rule, a series or a limit): at most six ATT&CK IDs, or
    `[]` for an explicit none. Each must be in the vetted subset when it loads."""
    if type(value) is not list or len(value) > MAX_TAGS or len(set(value)) != len(value) or not all(
            type(item) is str and ATTACK_ID.fullmatch(item) for item in value):
        raise ValueError(f"{where}'s techniques are at most {MAX_TAGS} ATT&CK IDs like T1110.001, or [] for none.")
    vetted = knowledge()
    if vetted is not None and not all(vetted.is_attack(item) for item in value):
        unknown = ", ".join(item for item in value if not vetted.is_attack(item))
        raise ValueError(f"{where} names techniques outside the vetted subset: {unknown}.")
    return tuple(value)


EMPTY_TAGS: dict[str, dict[str, Any]] = {"rules": {}, "series": {}, "limits": {}}


def tag_map(connector: Any, baseline: Any) -> dict[str, dict[str, Any]]:
    """What a connector's reviewed rules, counted series and limits list (`technique_tags`), or nothing
    for a connector that doesn't say. Never raises: tags are evidence, and their absence only says less."""
    getter = getattr(connector, "technique_tags", None)
    if getter is None:
        return EMPTY_TAGS
    try:
        found = getter(baseline)
    except (ValueError, TypeError, KeyError, AttributeError):
        return EMPTY_TAGS
    if type(found) is not dict or not all(type(found.get(key)) is dict for key in EMPTY_TAGS):
        return EMPTY_TAGS
    return found


def rule_tags(found: Mapping[str, Any], rule: Any) -> list[str]:
    """The techniques one rule lists, from a tag map."""
    return clean((found.get("rules") or {}).get(rule))


def tactics(values: Iterable[str]) -> list[str]:
    """The ATT&CK tactics of these vetted techniques, each once, in the order the techniques come; none when the
    subset can't be used. SKILL-5 (D66): what picks a playbook, from the techniques reviewed rules tagged."""
    vetted = knowledge()
    if vetted is None:
        return []
    found: dict[str, None] = {}
    for value in values:
        for tactic in (vetted.attack.get(value) or {}).get("tactics") or ():
            found.setdefault(tactic)
    return list(found)


def label_list(values: Iterable[str]) -> str:
    """`T1110 Brute Force, T1078 Valid Accounts`, for a log line."""
    vetted = knowledge()
    return ", ".join(vetted.label(item) if vetted else item for item in values)


def observed(matches: Iterable[tuple[str, str]], anomalies: Iterable[Mapping[str, Any]],
             found: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The techniques what Detection flagged is consistent with, in the order first seen: each with the
    rules and anomalies that tag it and the events and anomalies behind it (at most 12 each). `matches`
    are (event ID, rule ID) of alert matches. Evidence to weigh, never proof of intent."""
    vetted = knowledge()
    out: dict[str, dict[str, Any]] = {}

    def entry(technique: str) -> dict[str, Any]:
        return out.setdefault(technique, {"id": technique, "name": vetted.name(technique) if vetted else technique,
                                          "from": [], "event_ids": [], "anomaly_ids": []})

    for event_id, rule in matches:
        for technique in rule_tags(found, rule):
            item = entry(technique)
            if rule not in item["from"]:
                item["from"].append(rule)
            if event_id not in item["event_ids"] and len(item["event_ids"]) < 12:
                item["event_ids"].append(event_id)
    for anomaly in anomalies:
        if type(anomaly) is not dict:
            continue
        for technique in clean(anomaly.get("techniques")):
            item = entry(technique)
            source = str((anomaly.get("limit") or {}).get("id") or anomaly.get("rule"))[:20]
            if source not in item["from"]:
                item["from"].append(source)
            if anomaly.get("anomaly_id") not in item["anomaly_ids"] and len(item["anomaly_ids"]) < 12:
                item["anomaly_ids"].append(str(anomaly.get("anomaly_id"))[:20])
    return list(out.values())[:24]


def limit_tags(limits: Any) -> dict[str, tuple[str, ...] | None]:
    """Each reviewed limit's techniques, from a baseline's `metric_limits`; a malformed list counts as not reviewed."""
    found: dict[str, tuple[str, ...] | None] = {}
    for limit in limits if type(limits) is list else ():
        if type(limit) is dict and type(limit.get("id")) is str:
            try:
                found[limit["id"]] = tags(limit["techniques"], where=f"Limit {limit['id']}") if "techniques" in limit else None
            except ValueError:
                found[limit["id"]] = None
    return found


def clean(value: Any) -> list[str]:
    """Tags carried in data (an anomaly, a flag, a record), kept only if well formed: at most six ATT&CK IDs."""
    if type(value) not in (list, tuple):
        return []
    return list(dict.fromkeys(item for item in value if type(item) is str and ATTACK_ID.fullmatch(item)))[:MAX_TAGS]


def countermeasure_tags(value: Any, *, where: str) -> tuple[str, ...]:
    """A reviewed list of the D3FEND techniques an action applies (`d3fend`), at most six, or `[]`."""
    if type(value) is not list or len(value) > MAX_TAGS or len(set(value)) != len(value) or not all(
            type(item) is str and D3FEND_ID.fullmatch(item) for item in value):
        raise ValueError(f"{where}'s d3fend list is at most {MAX_TAGS} D3FEND IDs like D3-OTF, or [] for none.")
    vetted = knowledge()
    if vetted is not None and not all(vetted.is_d3fend(item) for item in value):
        unknown = ", ".join(item for item in value if not vetted.is_d3fend(item))
        raise ValueError(f"{where} names D3FEND techniques outside the vetted subset: {unknown}.")
    return tuple(value)


def coverage(found: Mapping[str, Any]) -> dict[str, Any]:
    """A system's coverage (T2): the vetted techniques its reviewed rules, counted series and limits can see,
    with what sees each; what isn't reviewed for techniques yet; and the vetted techniques nothing sees."""
    seen: dict[str, list[str]] = {}
    unreviewed: list[str] = []
    for kind, prefix in (("rules", ""), ("series", "series "), ("limits", "limit ")):
        for name, listed in sorted((found.get(kind) or {}).items()):
            if listed is None:
                unreviewed.append(prefix + name)
            for technique in clean(listed):
                if prefix + name not in seen.setdefault(technique, []):
                    seen[technique].append(prefix + name)
    vetted = knowledge()
    unseen = sorted(technique for technique in (vetted.attack if vetted else {}) if technique not in seen
                    and not any(child.startswith(technique + ".") for child in seen))
    return {"seen": dict(sorted(seen.items())), "unreviewed": unreviewed, "unseen": unseen}


# ----- T3: what the Investigation and Response agents read, and the read-only MCP tool

NOTE = ("A technique tag says the flagged activity is consistent with an ATT&CK technique: evidence to weigh, never "
        "proof of intent and never authority. It changes no tier, check or grant.")
MAX_SEEN, MAX_COUNTERMEASURES = 8, 12


def view(seen: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """The techniques what was flagged is consistent with, as a model reads them: each one's vetted name,
    tactics and short description, what tagged it and the events behind it, and the D3FEND techniques that
    counter it (by tactic, at most twelve). Bounded, and only from the vetted subset."""
    vetted = knowledge()
    if vetted is None:
        return []
    out = []
    for item in list(seen)[:MAX_SEEN]:
        entry = vetted.technique(item["id"]) if type(item) is dict and type(item.get("id")) is str else None
        if entry is None:
            continue
        out.append({"id": entry["id"], "name": entry["name"], "tactics": entry["tactics"],
                    "description": entry["description"], "from": list(item.get("from") or [])[:6],
                    "event_ids": list(item.get("event_ids") or [])[:12],
                    "anomaly_ids": list(item.get("anomaly_ids") or [])[:12],
                    "countermeasures": [{"id": found["id"], "name": found["name"], "tactic": found["tactic"]}
                                        for found in entry["countermeasures"][:MAX_COUNTERMEASURES]]})
    return out


def catalog() -> list[dict[str, str]]:
    """Every vetted ATT&CK technique by ID and name: the list a hypothesis may name."""
    vetted = knowledge()
    return [] if vetted is None else [{"id": key, "name": value["name"]} for key, value in sorted(vetted.attack.items())]


def lookup(identifier: Any) -> dict[str, Any]:
    """One vetted ATT&CK technique with its countermeasures, or one D3FEND technique: the MCP tool's answer."""
    vetted = knowledge()
    if vetted is None:
        return {"status": "unavailable", "limitations": [f"The vetted subset can't be read: {problem()}"]}
    found = vetted.technique(identifier) if vetted.is_attack(identifier) else vetted.defense(identifier)
    if found is None:
        return {"status": "not_found", "limitations": ["Not in the vetted subset of ATT&CK and D3FEND."]}
    return {"status": "ok", "technique": found, "limitations": [NOTE]}

