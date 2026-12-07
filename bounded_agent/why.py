"""USE-2: why an attached system's instance isn't watching, analyzing or acting, for `check <system>`, `status` and
the hub.

A running instance says it itself (its overview's `readiness`, product/readiness.py), the same list its dashboard's
Controls show; the terminal adds what only matters with no dashboard open (analyses that wait for one). An instance
that doesn't run is read from the files it reads at its start: whether it is disabled, its manifest's pin, its
control token, the model, its records' chains, and, for `check`, whether its Compose project runs with the override
that mounts its tokens (the fixed, read-only `docker compose ls`). Nothing here changes anything or prints a secret.
"""

from __future__ import annotations

from typing import Any, Callable

from bounded_agent import agents, compose, systems
from bounded_agent.systems import Attached
from product import readiness
from product.readiness import Blocker

DEMO_START = "bounded-agent demo"


def overrides(record: Attached) -> list[Any]:
    """The overrides attach wrote for the system, in the order attach starts the project with them."""
    from bounded_agent import adapter, container, identities
    return [path for path in (record.folder / name for name in (identities.OVERRIDE, adapter.OVERRIDE,
                                                                 container.OVERRIDE)) if path.is_file()]


def start_command(record: Attached) -> str | None:
    """The command that starts the system with Bounded Response's override, as attach printed it; None for a system
    attached by its URL alone, which Bounded Response doesn't start."""
    if record.kind == "url":
        from bounded_agent import demo
        return DEMO_START if record.system == demo.SYSTEM and record.read_url == demo.URL else None
    if not record.project or not record.files:
        return None
    found = overrides(record)
    try:
        if found:
            from bounded_agent import identities
            return compose.shown(identities.up_command(record, *found))
        return compose.shown(["docker", "compose", *record.compose_args(), "up", "-d"])
    except ValueError:
        return None


def offline_facts(record: Attached) -> dict[str, Any]:
    """What keeps a system whose instance doesn't run from acting, from the files its instance would read."""
    from bounded_agent.check_setup import check_records
    from bounded_agent.pausing import paused
    from integrations.contract import manifest as manifests, settings as contract_settings
    from product import investigation

    facts: dict[str, Any] = {"running": False, "disabled": paused(record), "model": investigation.model_configured()}
    try:
        manifest = manifests.load(record.system, local=record.manifest == "local")
        facts["pin_problem"] = None if manifest.pinned else manifest.problem
        facts["shipped"] = record.manifest != "local"
        facts["no_actions"] = not manifest.actions
    except ValueError as error:
        facts["pin_problem"] = str(error)
        facts["shipped"] = record.manifest != "local"
    try:
        settings = contract_settings.load_contract_settings(record.folder / "integrations.toml")
        facts["control_token"] = settings.control_via == "exec" or settings.control_token_file is not None
    except (ValueError, OSError):
        pass
    if records_broken(agents.runtime(record.system), check_records):
        facts["chain_broken"] = ["its records"]
    from bounded_agent import consent_command
    facts["standing"] = consent_command.standing_of(record).view(system=record.system)  # REAL-1 (D78)
    return facts


_RECORDS: dict[str, tuple[tuple[Any, ...], bool]] = {}  # a runtime folder's files as last checked, and the verdict


def records_broken(runtime: Any, check: Callable[[Any], Any]) -> bool:
    """Whether a stopped instance's records fail their chain check. The check reads every journal, and the hub asks
    every two seconds, so it runs again only once a file in the runtime folder changed (its name, size or time)."""
    try:
        seen = tuple(sorted((item.name, item.stat().st_size, item.stat().st_mtime_ns)
                            for item in runtime.iterdir() if item.is_file()))
    except OSError:
        seen = ()
    kept = _RECORDS.get(str(runtime))
    if kept is not None and seen and kept[0] == seen:
        return kept[1]
    broken = check(runtime).status == "FAIL"
    _RECORDS[str(runtime)] = (seen, broken)
    return broken


def mounted(record: Attached, *, runner: Callable[..., Any] | None = None) -> Blocker | None:
    """`check`'s live look: a Compose system whose tokens attach made, while its project runs without the override that
    mounts them, or doesn't run at all. None when it is fine, or Docker can't say."""
    if record.kind != "compose" or not record.project:
        return None
    try:
        found = {item.name: item for item in (compose.projects(runner) if runner else compose.projects())}
    except compose.DockerUnavailable:
        return None
    project, start = found.get(record.project), start_command(record) or f"bounded-agent attach {record.system}"
    if project is None or not project.status.lower().startswith("running"):
        return Blocker("unreachable", readiness.WATCHING, f"its Compose project {record.project} isn't running", start)
    tokens = (record.folder / "secrets" / "control.token").is_file() or (record.folder / "secrets" / "read.token").is_file()
    if tokens and record.system not in project.overridden_by:
        return Blocker("tokens", readiness.WATCHING, f"its tokens aren't mounted: {record.project} runs without the "
                                                     "override that mounts them", start)
    return None


def from_overview(record: Attached, overview: dict[str, Any]) -> list[Blocker]:
    """A running instance's own list, with what only matters while no dashboard is open."""
    found = [Blocker(**{key: str(item.get(key, "")) for key in ("key", "stops", "words", "fix")})
             for item in (overview.get("readiness") or {}).get("blockers") or [] if type(item) is dict]
    if (overview.get("watch") or {}).get("analyze_headless") is False:
        found += readiness.blockers({"headless": False}, record.system)
    return found


def blockers(record: Attached, agent: Any = None, *, overview: dict[str, Any] | None = None,
             live: bool = False, runner: Callable[..., Any] | None = None) -> list[Blocker]:
    """What keeps the system's instance from watching, analyzing or acting: its own word when it runs (`overview`, or
    read from `agent`), else the files'; with `live`, also whether its project runs with its tokens mounted."""
    found: list[Blocker] = []
    if overview is None and agent is not None:
        from bounded_agent import terminal
        try:
            overview = agent.get("/api/overview?log_after=0")
        except terminal.Unreachable:
            overview = None
    if overview is not None:
        found = from_overview(record, overview)
    else:
        found = readiness.blockers(offline_facts(record), record.system, start=start_command(record))
    if live:
        extra = mounted(record, runner=runner)
        if extra is not None and not any(item.key in {"unreachable", "tokens"} for item in found):
            found.insert(0, extra)
    return found


def lines(found: list[Blocker]) -> list[str]:
    """The terminal's lines: one per reason, with its fix."""
    return [f"not {item.stops}: {item.words}. Fix: {item.fix}" for item in found]


def check_results(record: Attached, agent: Any = None, *, live: bool = True) -> list[Any]:
    """`check <system>`'s section: one result per reason, WARN (or FAIL where it stops the watch), each with its fix;
    one OK line when nothing keeps it from acting; and, while it runs, today's model use (FINAL-02)."""
    from product.integration import Check
    from product.model_calls import day_line

    overview = None
    if agent is not None:
        from bounded_agent import terminal
        try:
            overview = agent.get("/api/overview?log_after=0")
        except terminal.Unreachable:
            overview = None  # its files say why, as for an instance that doesn't run
    found = blockers(record, overview=overview, live=live)
    # FINAL-02: today's model use against the system's daily budget, while it runs; a spent one is a reason below
    budgets = (overview or {}).get("budgets")
    day = budgets.get("day") if isinstance(budgets, dict) else None
    today = ([Check("OK", "Model use", day_line(day) or "")]
             if isinstance(day, dict) and not day.get("spent") else [])
    if not found:
        return [Check("OK", "Why not acting", "nothing keeps it from watching, analyzing or acting"), *today]
    return [*today, *(Check("FAIL" if item.stops == readiness.WATCHING and item.key != "not_running" else "WARN",
                            f"Not {item.stops}", item.words, item.fix) for item in found)]


def system_record() -> Attached | None:
    """The attached system this run names (`check <system>`), if any."""
    from product import paths
    name = paths.system()
    try:
        return systems.load(name) if name else None
    except ValueError:
        return None
