"""The docs stay whole: every link resolves, every page is in the index, and the reference pages name
every module, command, setting and route the code has."""

import argparse
import inspect
import re
import subprocess
from pathlib import Path

import pytest

from bounded_agent import cli, hub
from integrations.contract import settings as contract_settings
from integrations.warehouse import settings as warehouse_settings
from product import integration_settings

REPO = Path(__file__).resolve().parents[2]
DOCS = REPO / "docs"
LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
FENCE = re.compile(r"```.*?```", re.S)
# Pages that keep the lab's own bytes.
VENDORED = ("tests/fixtures/", "integrations/warehouse/contract/")


def tracked(*patterns):
    names = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard", *patterns], cwd=REPO,
                           capture_output=True, text=True, check=True).stdout.splitlines()
    return [name for name in names if (REPO / name).is_file()]


MARKDOWN = [name for name in tracked("*.md") if not name.startswith(VENDORED)]


def text(name):
    return (REPO / name).read_text(encoding="utf-8")


def anchors(name):
    """GitHub's anchors for one page's headings."""
    found, seen = set(), {}
    for line in FENCE.sub("", text(name)).splitlines():
        if re.match(r"#{1,6} ", line):
            title = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", line.lstrip("#").strip())
            slug = re.sub(r"[^\w\- ]", "", title.lower()).replace(" ", "-")
            count = seen.get(slug, 0)
            seen[slug] = count + 1
            found.add(slug if not count else f"{slug}-{count}")
    return found


@pytest.mark.parametrize("name", MARKDOWN)
def test_every_relative_link_resolves(name):
    broken = []
    for target in LINK.findall(FENCE.sub("", text(name))):
        if re.match(r"[a-z]+:", target):
            continue
        path, _, anchor = target.partition("#")
        page = (REPO / name).parent / path if path else REPO / name
        if not page.exists():
            broken.append(target)
        elif anchor and page.suffix == ".md":
            relative = page.resolve().relative_to(REPO).as_posix()
            if not relative.startswith(VENDORED) and anchor not in anchors(relative):
                broken.append(target)
    assert not broken, f"{name}: {broken}"


def test_every_doc_is_in_the_index():
    linked = set()
    for target in LINK.findall(text("docs/README.md")):
        if not re.match(r"[a-z]+:", target):
            linked.add(((DOCS / target.partition("#")[0]).resolve()).as_posix())
    missing = [name for name in tracked("docs/*.md", "docs/**/*.md")
               if name != "docs/README.md" and (REPO / name).resolve().as_posix() not in linked
               and name != "docs/contracts/agent-contract-v1/mapping.md"]
    assert not missing


PARTS = ["attach", "mapping", "detection", "investigation", "response", "policy-gate", "execution", "follow-up",
         "attack-knowledge",
         "answering-requests", "modes-and-safety", "decision-history", "storage"]


@pytest.mark.parametrize("part", PARTS)
def test_every_part_has_the_same_shape(part):
    page = text(f"docs/parts/{part}.md")
    headings = re.findall(r"^## (.+)$", page, re.M)
    for heading in ("What it does", "What it reads and what it produces", "Settings and limits", "What it never does",
                    "Where to see it", "Code and tests", "Related docs"):
        assert heading in headings, f"{part}: {heading}"
    assert any(heading.startswith("How it works, step by step") for heading in headings)
    assert "```mermaid" in page and "> **In the example.**" in page
    assert len(page.splitlines()) <= 150
    for path in re.findall(r"`((?:product|webapp|bounded_agent|integrations|tests)/[\w/.-]+\.py)`", page):
        assert (REPO / path).is_file(), f"{part}: {path}"


def test_the_layout_names_every_module():
    page = text("docs/reference/layout.md")
    missing = []
    for name in tracked("product/*.py", "webapp/*.py", "bounded_agent/*.py", "integrations/**/*.py", "dev/*.py",
                        "contract_kit/*.py", "server.py"):
        path = Path(name)
        if path.name == "__init__.py" or name.startswith(VENDORED):
            continue
        short = f"detection/{path.name}" if "detection" in path.parts[:-1] else path.name
        if f"`{short}`" not in page and f"`{name}`" not in page:
            missing.append(name)
    assert not missing
    for folder in {name.split("/")[0] for name in tracked() if "/" in name} - {".github"}:
        assert f"`{folder}/" in page, folder


def test_the_commands_page_names_every_command_and_option():
    page = text("docs/reference/commands.md")
    action = next(item for item in cli.parser()._actions if isinstance(item, argparse._SubParsersAction))
    missing = []
    for name, command in action.choices.items():
        if f"`{name}" not in page:
            missing.append(name)
        for option in command._actions:
            for flag in option.option_strings:
                if flag.startswith("--") and flag not in {"--help", "--config-dir"} and flag not in page:
                    missing.append(f"{name} {flag}")
    assert not missing
    for flag in re.findall(r"`(--[a-z-]+)", page):
        assert any(flag in option.option_strings for command in action.choices.values()
                   for option in command._actions), f"{flag} isn't an option"


def test_the_settings_page_names_every_key_and_its_default():
    page = text("docs/reference/settings.md")
    for limits in (integration_settings.WATCH_LIMITS, integration_settings.DETECTION_LIMITS,
                   integration_settings.STORAGE_LIMITS):
        for key, (default, _, _) in limits.items():
            row = next(line for line in page.splitlines() if line.startswith(f"| `{key}`"))
            assert f"| {default} |" in row, key
    for key in [*integration_settings.WATCH_FLAGS, *contract_settings.KEYS, "model", "base_url", "api_key_file",
                "mcp_server_url", "trace_directory", "max_tool_calls", "max_api_rounds", "max_output_tokens"]:
        assert f"`{key}`" in page, key
    for key in re.findall(r"^    ([a-z_]+): ", inspect.getsource(warehouse_settings.WarehouseSettings), re.M):
        assert f"`{key}`" in page, key
    used = set(re.findall(r"BRA_[A-Z_]+", "\n".join(text(name) for name in tracked(
        "product/*.py", "webapp/*.py", "bounded_agent/*.py", "integrations/**/*.py", "install/*", "deploy/*"))))
    assert not [name for name in used if f"`{name}`" not in page]


def test_the_api_page_names_every_route():
    page = text("docs/reference/api.md")
    routes = re.findall(r'Route\("([^"]+)"', text("webapp/routes.py"))
    routes += re.findall(r'Route\("([^"]+)"', Path(hub.__file__).read_text(encoding="utf-8"))
    assert len(routes) > 30 and not [route for route in routes if f"`{route}`" not in page and f" {route}`" not in page]
    tools = set(re.findall(r"async def (get_[a-z_]+|analyze_[a-z_]+|simulate_[a-z_]+|verify_[a-z_]+|apply_control|"
                           r"rollback_action|restart_service|block_network_flow|disable_account|isolate_endpoint|"
                           r"activate_backup_system)\(", text("integrations/contract/tools.py")
                           + text("integrations/warehouse/control_tools.py") + text("product/mapper.py")))
    assert tools and not [tool for tool in tools if f"`{tool}`" not in page]


def test_agents_and_claude_point_at_the_index_and_the_words():
    for name in ("AGENTS.md", "CLAUDE.md"):
        assert "docs/README.md" in text(name) and "docs/reference/glossary.md" in text(name)


def test_every_command_has_its_place_on_the_page_or_the_hub():
    """D71 (DASH-6): the reference table names every `bounded-agent` command, and each row has a dashboard or hub
    control, or says why it stays in the terminal; a row pending another task is allowed only while that task is open."""
    page = text("docs/reference/places.md")
    rows = [[cell.strip() for cell in line.strip("|").split("|")] for line in page.splitlines()
            if line.startswith("| `")]
    named = {match for row in rows for match in re.findall(r"`([a-z-]+)", row[0])}
    commands = next(action for action in cli.parser()._actions if action.__class__.__name__ == "_SubParsersAction").choices
    assert set(commands) <= named, set(commands) - named
    checklist = text("CHECKLIST.md")
    for command, _what, dashboard, on_hub, _route in rows:
        places = f"{dashboard} {on_hub}"
        pending = re.search(r"Pending: (DASH-\d+)", places)
        if pending:
            assert f"- [ ] **{pending[1]} " in checklist, f"{command}: {pending[1]} is done, so name its place"
            continue
        assert dashboard or on_hub, command
        if "Terminal only" in places:
            assert command in {"`setup`", "`serve`", "`history --reseal`", "`demo attack`", "`operator`", "`consent`"}, \
                command
