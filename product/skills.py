"""Skills (decision D66): the reviewed instructions the Mapper, Investigation and Response agents read beyond a
system's own.

Each skill is a file, `skills/<name>/SKILL.md`: a short header (`name`, `description`) and the text a model
reads. `skills/index.json` lists every skill in the order a call reads them, with the agents that read it, when,
and the file's SHA-256; the index's own digest is pinned below, so an edit to any skill means a new digest,
reviewed, in the same commit (as for the vetted subset, D50). `dev/skills.py` writes the index's digests and
prints the pin.

Trusted code picks a call's skills from what its input holds (`instructions`): never the model, which is offered
no tool to read one. The loader is strict: a missing, changed or malformed file makes every skill unavailable,
and then no model is called (`SkillError`); the analysis stops as it does when the model can't be reached (D46).

A skill is guidance a model reads, never authority: what it says changes no option, rank, tier, check or grant,
and every check after a reply stays.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from product.paths import shipped

FOLDER = shipped("skills")
# The SHA-256 of skills/index.json, which holds every skill's: a reviewed change pins again (dev/skills.py).
INDEX_SHA256 = "efbce90f4032a3ebee5ae4e48d866dd01f050eb8b05e1033106fe347f52175fe"
NAME = re.compile(r"^[a-z][a-z0-9-]{0,39}$")
AGENTS = ("investigation", "response", "mapper")
# When a skill applies: on every call of its agents, or only when the input holds what it is about.
WHEN = ("always", "follow_up", "rethink", "precedents", "techniques")
MAX_SKILLS = 40
MAX_FILE_BYTES = 8 * 1024
MAX_DESCRIPTION = 300
# The most skill text one call may read; a test composes the largest set each agent can get.
MAX_CALL_CHARS = 24_000
HEADER = re.compile(r"\A---\nname: (?P<name>[^\n]*)\ndescription: (?P<description>[^\n]*)\n---\n(?P<body>.*)\Z", re.S)
# A line that starts a block of its own, which a line before it never runs into.
BLOCK = re.compile(r"(?:#{1,6} |[-*] |\d{1,2}\. |\|)")


class SkillError(ValueError):
    """The skills can't be used: a file's bytes, shape or pin is wrong. No model is called."""


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def unwrap(body: str) -> str:
    """The text a model reads from a skill's body: a paragraph's lines joined by one space, as Markdown reads
    them, so a file stays wrapped for people. A heading, a list item and a table row start a line of their own,
    a list item's indented lines join it, and a blank line ends a paragraph. A fenced block is kept as it is."""
    out: list[str] = []
    joining = fenced = False
    for raw in body.split("\n"):
        line = raw.rstrip()
        if line.startswith("```"):
            fenced = not fenced
            out.append(line)
            joining = False
            continue
        if fenced:
            out.append(line)
            continue
        if not line:
            if out and out[-1]:
                out.append("")
            joining = False
            continue
        stripped = line.lstrip()
        block = BLOCK.match(stripped)
        if joining and not block:
            out[-1] += " " + stripped
            continue
        out.append(line if block else stripped)
        joining = not stripped.startswith(("#", "|"))
    while out and not out[-1]:
        out.pop()
    return "\n".join(out)


@dataclass(frozen=True)
class Skill:
    name: str
    description: str
    agents: tuple[str, ...]
    when: str
    text: str
    sha256: str


@dataclass(frozen=True)
class Skills:
    """The loaded skills, in the order a call reads them."""
    skills: tuple[Skill, ...]
    digest: str

    def get(self, name: str) -> Skill:
        for skill in self.skills:
            if skill.name == name:
                return skill
        raise SkillError(f"No skill is named {name}.")

    def picked(self, agent: str, when: Iterable[str] = ()) -> list[Skill]:
        """The skills one call of `agent` reads: those for every call, and those whose situation it is in."""
        if agent not in AGENTS:
            raise SkillError(f"{agent} isn't an agent that reads skills.")
        situations = {"always", *when}
        unknown = situations - set(WHEN)
        if unknown:
            raise SkillError(f"Unknown situation: {', '.join(sorted(unknown))}.")
        return [skill for skill in self.skills if agent in skill.agents and skill.when in situations]

    def compose(self, agent: str, base: str, when: Iterable[str] = ()) -> tuple[str, list[dict[str, str]]]:
        """A call's instructions: the system's own (`base`, which may be empty) and then each skill it reads, each a
        block of its own, with the names and digests of those skills for the trace."""
        picked = self.picked(agent, when)
        text = "\n\n".join([base, *(skill.text for skill in picked)] if base else [skill.text for skill in picked])
        if sum(len(skill.text) for skill in picked) > MAX_CALL_CHARS:
            raise SkillError(f"The {agent} agent's skills pass their size limit.")
        return text, [{"name": skill.name, "sha256": skill.sha256} for skill in picked]


def _skill(folder: Path, entry: Any, seen: set[str]) -> Skill:
    if (type(entry) is not dict or set(entry) != {"name", "file", "sha256", "agents", "when"}
            or type(entry["name"]) is not str or not NAME.fullmatch(entry["name"]) or entry["name"] in seen
            or entry["file"] != f"{entry['name']}/SKILL.md" or type(entry["sha256"]) is not str
            or not re.fullmatch(r"[0-9a-f]{64}", entry["sha256"]) or entry["when"] not in WHEN
            or type(entry["agents"]) is not list or not entry["agents"] or len(set(entry["agents"])) != len(entry["agents"])
            or not all(agent in AGENTS for agent in entry["agents"])):
        raise SkillError(f"skills/index.json lists a malformed skill ({str(entry)[:60]}).")
    name = entry["name"]
    data = (folder / entry["file"]).read_bytes()
    if len(data) > MAX_FILE_BYTES:
        raise SkillError(f"skills/{entry['file']} passes its size limit.")
    if _sha256(data) != entry["sha256"]:
        raise SkillError(f"skills/{entry['file']} doesn't match its SHA-256 in skills/index.json.")
    found = HEADER.match(data.decode("utf-8"))
    if found is None or found["name"] != name:
        raise SkillError(f"skills/{entry['file']} needs its header: its name and a description.")
    description, text = found["description"].strip(), unwrap(found["body"])
    if not 0 < len(description) <= MAX_DESCRIPTION or not description.isprintable():
        raise SkillError(f"skills/{entry['file']} needs a short description.")
    if not text or any(not (character.isprintable() or character == "\n") for character in text):
        raise SkillError(f"skills/{entry['file']} has no text, or a character a model shouldn't read.")
    seen.add(name)
    return Skill(name=name, description=description, agents=tuple(entry["agents"]), when=entry["when"], text=text,
                 sha256=entry["sha256"])


def load(folder: Path = FOLDER, pinned: str | None = None) -> Skills:
    """Every skill, checked byte for byte against the index and the index against its pin."""
    pinned = INDEX_SHA256 if pinned is None else pinned
    try:
        index_bytes = (folder / "index.json").read_bytes()
        if _sha256(index_bytes) != pinned:
            raise SkillError("skills/index.json isn't the one this build pins.")
        index = json.loads(index_bytes.decode("utf-8"))
        if (type(index) is not dict or set(index) != {"schema_version", "about", "skills"}
                or index["schema_version"] != 1 or type(index["skills"]) is not list
                or not 1 <= len(index["skills"]) <= MAX_SKILLS):
            raise SkillError("skills/index.json has the wrong shape.")
        seen: set[str] = set()
        loaded = tuple(_skill(folder, entry, seen) for entry in index["skills"])
    except SkillError:
        raise
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        raise SkillError(f"skills can't be read ({type(error).__name__}).") from None
    return Skills(skills=loaded, digest=pinned)


_CACHE: dict[str, Any] = {}


def skills() -> Skills | None:
    """The shipped skills, loaded once; None when they can't be used (`problem()` says why)."""
    if "value" not in _CACHE:
        try:
            _CACHE["value"], _CACHE["problem"] = load(), None
        except SkillError as error:
            _CACHE["value"], _CACHE["problem"] = None, str(error)
    return _CACHE["value"]


def problem() -> str | None:
    skills()
    return _CACHE.get("problem")


def instructions(agent: str, base: str, when: Iterable[str] = ()) -> tuple[str, list[dict[str, str]]]:
    """One model call's instructions and the skills in them. SkillError when the skills can't be used: the
    caller calls no model."""
    loaded = skills()
    if loaded is None:
        raise SkillError(problem() or "The skills can't be used.")
    return loaded.compose(agent, base, when)


# What a run says when its skills can't be used; the watch finds it there and says so (product/watch.py).
UNAVAILABLE = "skills can't be used"


def unavailable(agent: str, error: SkillError) -> str:
    """What a run says when its skills can't be used."""
    return (f"The {agent} agent's {UNAVAILABLE} ({str(error).rstrip('.')}), so no model is called until a "
            "reviewed copy is restored.")


def text(name: str) -> str:
    """One skill's text, as a model reads it (for tests and docs)."""
    loaded = skills()
    if loaded is None:
        raise SkillError(problem() or "The skills can't be used.")
    return loaded.get(name).text
