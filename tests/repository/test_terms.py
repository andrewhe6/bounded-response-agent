"""One word for each thing: the glossary's retired words stay out of the docs, the command, the dashboard and
the hub.

The history keeps its words (the release records, the decisions, and the checklist's decisions and done
sections), and so do code type, names, vendored files and the contracts of systems that aren't ours to reword.
Only words that are wrong in any use are checked; the glossary lists the rest."""

import argparse
import ast
import re
import subprocess
from pathlib import Path

import pytest

from bounded_agent import cli

REPO = Path(__file__).resolve().parents[2]

# The glossary's retired words, each row's first cell with the pattern that finds it in text.
RETIRED = {
    "the agent (the whole program)": r"\b[Tt]he\s+agent(?:'s)?\b(?![\s-]+contract)|\b(?:its|your)\s+agents?\b(?![\s-]+contract)"
                                     r"|\b(?:running|attached system's)\s+agents?\b",
    "the Executor": r"(?<![\w.])Executor\b(?!,)",
    "model role": r"\bmodel roles?\b",
    "integration": r"\b[Ii]ntegrations?\b",
    "candidate, alternative": r"\b(?:candidates?|[Aa]lternatives)\b",
    "alert": r"\balerts?\b",
    "approval queue": r"\bapproval queue\b",
    "kill switch": r"\bkill switch\b",
    "containment": r"\bcontainments?\b",
    "snapshot": r"\bsnapshots?\b",
    "tick": r"\b(?:every|each|one)\s+tick\b",
    "stands down, stood down": r"\bst(?:and|ands|ood)\s+down\b",
    "thinks again": r"\bthink(?:s|ing)?\s+again\b",
    "paused, resumes (an instance)": r"\b[Pp]aused? (?:agent|instance|this)|\bis paused\b|\b[Rr]esume this\b",
    "approval-only, observe-only, bounded-autonomy": r"\b(?:approval|observe)-only\b|\bbounded-autonomy\b",
    "autonomous, autonomously": r"\bautonomous(?:ly)?\b",
    "checked comparison": r"\bchecked comparison\b",
    "agent store": r"\bagent store\b",
    "the application (trusted code)": r"\b[Tt]he application(?:'s)?\b",
    "reporting demo, warehouse mode": r"\b(?:reporting demo|warehouse mode)\b",
}
# Ordinary words outside the docs, or words the model's replies and the API keep.
DOCS_ONLY = {"integration", "candidate, alternative", "alert", "snapshot", "containment", "tick",
             "autonomous, autonomously"}
# A system's own word, where a page is about that system: the orders platform's outbound integrations.
ALLOWED = {"CHECKLIST.md": {"integration"}}
HISTORY = ("docs/releases/", "docs/decisions/", "docs/contracts/warehouse-v1/", "docs/contracts/orders-v1/",
           "tests/", "warehouse/", "integrations/warehouse/contract/")


def tracked(*patterns):
    names = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard", *patterns], cwd=REPO,
                           capture_output=True, text=True, check=True).stdout.splitlines()
    return [name for name in names if (REPO / name).is_file()]


def text(name):
    return (REPO / name).read_text(encoding="utf-8")


def prose(name):
    """A page's words: no code blocks, code type, link targets or HTML."""
    page = text(name)
    if name == "docs/reference/glossary.md":
        page = page.split("## Names that stay")[0]
    if name == "CHECKLIST.md":
        page = page.split("## Decisions\n")[0]
    page = re.sub(r"```.*?```", " ", page, flags=re.S)
    page = re.sub(r"`[^`\n]*`", " ", page)
    page = re.sub(r"\]\([^)]*\)", "]", page)
    return re.sub(r"<[^>]+>", " ", page)


def found(words, kinds):
    hits = []
    for row in kinds:
        for match in re.finditer(RETIRED[row], words):
            hits.append((row, words[max(0, match.start() - 50):match.end() + 40].replace("\n", " ")))
    return hits


def test_the_glossary_lists_exactly_these_retired_words():
    table = text("docs/reference/glossary.md").split("## Retired words")[1]
    rows = [line.split("|")[1].strip() for line in table.splitlines() if line.startswith("| ")][1:]
    rows = [row for row in rows if not row.startswith("---")]
    assert rows == list(RETIRED)


@pytest.mark.parametrize("name", [name for name in tracked("*.md") if not name.startswith(HISTORY)])
def test_the_docs_use_the_glossarys_words(name):
    assert found(prose(name), [row for row in RETIRED if row not in ALLOWED.get(name, ())]) == []


def strings(name):
    """A module's strings with a space in them: what a person or a model may read, not its docstrings."""
    tree = ast.parse(text(name))
    docs = {id(node.body[0].value) for node in ast.walk(tree)
            if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body
            and isinstance(node.body[0], ast.Expr) and isinstance(node.body[0].value, ast.Constant)}
    for node in ast.walk(tree):
        if (isinstance(node, ast.Constant) and isinstance(node.value, str) and " " in node.value
                and id(node) not in docs):
            yield re.sub(r"`[^`\n]*`", " ", node.value)


PROGRAM = [name for name in tracked("bounded_agent/*.py", "webapp/*.py", "product/*.py", "product/detection/*.py",
                                    "integrations/contract/*.py", "integrations/warehouse/*.py", "dev/*.py",
                                    "server.py")]


@pytest.mark.parametrize("name", PROGRAM)
def test_the_programs_messages_use_the_glossarys_words(name):
    words = " \x00 ".join(strings(name))
    assert found(words, [row for row in RETIRED if row not in DOCS_ONLY]) == []


def test_the_commands_help_uses_the_glossarys_words():
    top = cli.parser()
    action = next(item for item in top._actions if isinstance(item, argparse._SubParsersAction))
    for command in (top, *action.choices.values()):
        assert found(command.format_help(), [row for row in RETIRED if row not in DOCS_ONLY]) == []


@pytest.mark.parametrize("name", tracked("webapp/static/*.js", "webapp/static/tabs/*.js", "webapp/static/*.html",
                                         "bounded_agent/hub_static/*.js", "bounded_agent/hub_static/*.html"))
def test_the_pages_use_the_glossarys_words(name):
    page = text(name)
    if name.endswith(".js"):
        page = "\n".join(re.findall(r"'(?:[^'\\\n]|\\.)*'|\"(?:[^\"\\\n]|\\.)*\"|`(?:[^`\\]|\\.)*`", page))
    else:
        page = re.sub(r"<[^>]+>", " ", page)
    assert found(page, [row for row in RETIRED if row not in DOCS_ONLY]) == []


@pytest.mark.parametrize("name", tracked("install/*", "deploy/*", "config/*", "templates/adapter/compose.adapter.yaml"))
def test_the_installers_and_templates_use_the_glossarys_words(name):
    words = re.sub(r"`[^`\n]*`", " ", text(name))
    assert found(words, [row for row in RETIRED if row not in DOCS_ONLY]) == []
