"""USE-4 (decision D76): reviewed attach recipes for well-known apps, shipped in the wheel (`recipes/`).

A recipe names one app: the images it matches, how the adapter reads its output (web access lines, the app's own
request lines, its sign-in lines), its health URL, the standard rules its events feed and its own reviewed rules, and
the targets to protect (the health checker's loopback address, an admin account). Each file's digest is pinned here,
and a test recomputes it: a recipe whose bytes changed is not used, and attach says so.

A recipe only suggests what attach would otherwise ask (D76, amending D38 and D67): a Compose label wins, then the
person's answers, then a recipe, then attach's guess from the service's own lines. Attach uses one only for a service
whose image it matches, after counting how many of the service's last lines its format reads; one that reads none of
them isn't used (threat-model T43). A recipe adds no action, no automatic action and no pin: its rules and protected
targets go into the draft the review pins (D27), and it offers no admin call, so an app attached from one is observed
only until its adapter.json names one (FIX-4).
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Any

from product import paths

FOLDER = paths.shipped("recipes")
RECIPE_VERSION = 1
# The reviewed recipes and the SHA-256 of each file's bytes; tests/program/test_recipes.py recomputes them.
PINNED = {
    "gitea": "f8d35adb184fe5faf9ccfbf23a1fafa7fae73f1c3f8addb586277f042075ac48",
    "httpd": "5175b493fd214d3a8686a29950a5e8503f9833816b331afac7cf627452fe12b7",
    "keycloak": "2fad77537a8a6cb0b0934afec36925689331e9ef32edf8312e6e48fdcf4539d2",
    "nginx": "d916eff904579cc01531b7b3f48783a3c8244f946e67d479077d7bb5fac51b96",
    "wordpress": "39d35fa5a5961867dfdc5b3c594f9b29ba25dfaf4ff516a0cb74264414e7e874",
}
KEYS = {"recipe_version", "name", "title", "images", "log", "health", "standard", "rules", "protected", "notes"}
IMAGE = re.compile(r"^[a-z0-9][a-z0-9._/-]{0,127}$")
NAME = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
PATH = re.compile(r"^/[A-Za-z0-9/_.~-]{0,200}$")
MIN_LINES = 5  # T43: with at least this many lines and none read, the recipe isn't used


@dataclass(frozen=True)
class Recipe:
    """One reviewed recipe, as its file says."""
    name: str
    title: str
    images: tuple[str, ...]
    log: dict[str, Any]
    health: dict[str, Any]
    standard: tuple[str, ...]
    rules: tuple[dict[str, Any], ...]
    protected: dict[str, list[str]] = field(default_factory=dict)
    digest: str = ""

    def health_url(self, service: str) -> str:
        return f"http://{service}:{self.health['port']}{self.health['path']}"


def repository(image: str) -> str:
    """An image's repository, as recipes name it: no registry, tag or digest, and no `library/` for an official image
    (`docker.io/library/nginx:1.27-alpine` is `nginx`, `quay.io/keycloak/keycloak:26.0` is `keycloak/keycloak`)."""
    name = image.strip().lower().split("@", 1)[0]
    parts = name.split("/")
    if len(parts) > 1 and ("." in parts[0] or ":" in parts[0] or parts[0] == "localhost"):
        parts = parts[1:]  # a registry
    parts[-1] = parts[-1].split(":", 1)[0]  # a tag
    if parts[0] == "library" and len(parts) == 2:
        parts = parts[1:]
    return "/".join(parts)


def validate(data: Any) -> Recipe:
    """A recipe file's content, checked strictly: ValueError on anything it doesn't expect."""
    from product.detection.rules import STANDARD_RULES, RulePack

    if type(data) is not dict or set(data) != KEYS or data["recipe_version"] != RECIPE_VERSION:
        raise ValueError("A recipe has exactly its keys and recipe_version 1.")
    if type(data["name"]) is not str or not NAME.fullmatch(data["name"]) or type(data["title"]) is not str \
            or not 0 < len(data["title"]) <= 60 or type(data["notes"]) is not str or len(data["notes"]) > 600:
        raise ValueError("A recipe needs a short name, a title and its notes.")
    images = data["images"]
    if type(images) is not list or not 1 <= len(images) <= 8 or not all(type(item) is str and IMAGE.fullmatch(item)
                                                                        and repository(item) == item for item in images):
        raise ValueError("A recipe matches 1 to 8 image repositories, without a registry or a tag.")
    log = data["log"]
    if type(log) is not dict or not log or set(log) - {"requests", "logins"}:
        raise ValueError("A recipe's log reads requests, logins or both.")
    requests = log.get("requests")
    if requests is not None and requests != "access" and not (
            type(requests) is list and 1 <= len(requests) <= 4
            and all(type(form) is str and len(form) <= 400 and "(?P<path>SKIP/" in form and "STATUS" in form
                    for form in requests)):
        raise ValueError("A recipe's requests are \"access\", or 1 to 4 line forms with SKIP before the path and STATUS.")
    logins = log.get("logins")
    if logins is not None and not (type(logins) is list and 1 <= len(logins) <= 6 and all(
            type(item) is dict and set(item) == {"outcome", "regex"} and item["outcome"] in {"allowed", "denied"}
            and type(item["regex"]) is str and len(item["regex"]) <= 500 and "(?P<user>" in item["regex"]
            for item in logins)):
        raise ValueError("A recipe's logins are 1 to 6 {outcome, regex}, each naming the user.")
    for form in (requests if type(requests) is list else []):
        re.compile(form.replace("SKIP", "").replace("STATUS", "200"))
    for item in logins or []:
        re.compile(item["regex"])
    health = data["health"]
    if type(health) is not dict or set(health) != {"port", "path"} or type(health["port"]) is not int \
            or not 0 < health["port"] < 65536 or type(health["path"]) is not str or not PATH.fullmatch(health["path"]):
        raise ValueError("A recipe's health is a port and a path.")
    standard = data["standard"]
    if type(standard) is not list or not all(name in STANDARD_RULES for name in standard):
        raise ValueError("A recipe's standard rules are named as product/detection/rules.py names them.")
    rules = data["rules"]
    if type(rules) is not list or len(rules) > 6 or not all(type(rule) is dict and "id" not in rule and "check" not in rule
                                                            for rule in rules):
        raise ValueError("A recipe has at most 6 rules, without an ID (the draft gives one) or a check.")
    if rules:  # each as the draft will hold it, with an ID
        RulePack([{**rule, "id": f"R{number}"} for number, rule in enumerate(rules, 1)], {}, lambda event: {}, ())
    protected = data["protected"]
    if type(protected) is not dict or not all(
            NAME.fullmatch(kind) and type(values) is list and 1 <= len(values) <= 8
            and all(type(value) is str and 0 < len(value) <= 80 for value in values) for kind, values in protected.items()):
        raise ValueError("A recipe's protected targets are lists of names or addresses, by target type.")
    return Recipe(data["name"], data["title"], tuple(images), dict(log), dict(health), tuple(standard),
                  tuple(dict(rule) for rule in rules), {kind: list(values) for kind, values in protected.items()})


def load(name: str) -> Recipe:
    """One reviewed recipe; ValueError when it is unknown, changed since its pin, or malformed."""
    if name not in PINNED:
        raise ValueError(f"No reviewed recipe is named {name}.")
    raw = (FOLDER / f"{name}.json").read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != PINNED[name]:
        raise ValueError(f"The {name} recipe changed since it was reviewed, so it isn't used.")
    found = validate(json.loads(raw))
    if found.name != name:
        raise ValueError(f"The {name} recipe names itself {found.name}.")
    return Recipe(**{**found.__dict__, "digest": digest})


def available() -> tuple[dict[str, Recipe], list[str]]:
    """Every reviewed recipe that loads, and why each other one doesn't."""
    found, problems = {}, []
    for name in sorted(PINNED):
        try:
            found[name] = load(name)
        except (OSError, ValueError) as error:
            problems.append(str(error)[:200])
    return found, problems


def match(image: str, found: dict[str, Recipe] | None = None) -> Recipe | None:
    """The reviewed recipe for an image, by its repository; None when no recipe names it."""
    if not image:
        return None
    wanted = repository(image)
    return next((recipe for recipe in (found if found is not None else available()[0]).values()
                 if wanted in recipe.images), None)


def log_for(recipe: Recipe, service: str, skip: list[str] | tuple[str, ...] = ()) -> dict[str, Any]:
    """How the adapter reads `service`'s output by its recipe: its sign-in lines as standard `login` events, then its
    request lines as `http_request` events, leaving out the paths the adapter calls itself (`skip`)."""
    from bounded_agent import adapter

    patterns: list[dict[str, Any]] = []
    rules: dict[str, Any] = {}
    for index, item in enumerate(recipe.log.get("logins") or []):
        kind = f"login_{item['outcome']}_{index}"
        patterns.append({"regex": item["regex"], "kind": kind})
        rules[kind] = {"event_type": "login", "source_asset": service, "outcome": item["outcome"],
                       "detail": {name: name for name in ("user", "address", "method") if f"(?P<{name}>" in item["regex"]}}
    requests = recipe.log.get("requests")
    if requests is not None:
        reading = adapter.access_log(service, skip, forms=adapter.ACCESS_FORMS if requests == "access" else tuple(requests))
        patterns += reading["patterns"]
        rules.update(reading["map"])
    return {"gelf": service, "type_field": "kind", "patterns": patterns, "map": rules}


def reads(recipe: Recipe, lines: list[str]) -> tuple[int, int]:
    """How many of a service's non-empty lines the recipe's format reads, of how many (only counts leave here)."""
    text = [line.strip() for line in lines if line.strip()]
    compiled = [re.compile(item["regex"]) for item in log_for(recipe, "service")["patterns"]]
    read = sum(1 for line in text if any(pattern.search(line[:16384]) for pattern in compiled))
    return read, len(text)


def used(recipe: Recipe, read: int, total: int) -> bool:
    """T43: a recipe whose format reads none of a service's lines, when it has a few, is for another app."""
    return read > 0 or total < MIN_LINES


def draft_parts(manifest: dict[str, Any], reference: dict[str, Any], chosen: dict[str, str]) -> list[str]:
    """Add the recipes' standard and own rules and their protected targets to a draft (`chosen`: service to recipe);
    the lines that say what each recipe filled, for the review. A recipe that no longer loads adds nothing."""
    lines = []
    rules = manifest.setdefault("rules", [])
    labels = manifest.setdefault("labels", {}).setdefault("rules", {})
    letter = manifest["system"][0].upper() if manifest["system"][0].upper() != "S" else "R"
    numbers = [int(rule["id"][1:]) for rule in rules if type(rule) is dict and str(rule.get("id", "")).startswith(letter)
               and str(rule["id"][1:]).isdigit()]
    following = max(numbers, default=0) + 1
    standard_present = {rule.get("standard") for rule in rules if type(rule) is dict}
    policy = (reference.get("response_policies") or [{}])[0]
    for service, name in sorted(chosen.items()):
        try:
            recipe = load(name)
        except (OSError, ValueError) as error:
            lines.append(f"{service}: {error}")
            continue
        added = []
        for standard in recipe.standard:
            if standard not in standard_present and len(rules) < 24:
                rules.insert(0, {"standard": standard})
                standard_present.add(standard)
        for rule in recipe.rules:
            if len(rules) >= 24 or following > 99:
                break
            rule_id = f"{letter}{following}"
            following += 1
            rules.append({**rule, "id": rule_id})
            labels[rule_id] = rule["title"].capitalize()[:200]
            added.append(rule_id)
        guarded = policy.setdefault("limits", {}).setdefault("protected", {})
        for kind, values in recipe.protected.items():
            listed = guarded.setdefault(kind, [])
            listed.extend(value for value in values if value not in listed and len(listed) < 32)
        protected = "; ".join(f"{kind} {', '.join(values)}" for kind, values in recipe.protected.items())
        lines.append(f"{service}: recipe {recipe.name} ({recipe.title}): its log format and health URL"
                     + (f", rules {', '.join(added)}" if added else "") + (f", protected {protected}" if protected else ""))
    if not rules:
        manifest.pop("rules")
    return lines
