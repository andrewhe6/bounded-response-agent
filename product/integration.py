"""The connector interface (decision D15; P0.4 as built): everything the core needs from one system.

A connector is the code that knows one connected system: how to read it, what its events and
counters mean against the reviewed baseline, which actions exist and what each would change, how
to apply and verify one, and how to draw it. The core (`product/`, `webapp/`) never imports a
connector: `product.registry` builds the configured one, and everything the core does with the
system goes through the members below. The built-in connectors live under `integrations/`;
`tests/support/fake_connector.py` is a small synthetic one that
shows the core needs nothing else.

P0.4 drafted eight methods (describe, capture, is_current, preconditions, execute, lookup, verify,
reversal). They map onto the members as the core uses them: capture and is_current are the
evidence object's (`Evidence`); preconditions run inside `grant_checks` and the executor; execute,
verify and reversal are the executor's (`Executor`), which runs one approved control end to end
with its own probes and its one rollback.

Rules every connector follows:

- **No authority.** No member issues, holds or returns a grant, and none sees the model. Grant
  checks answer yes or no; the core's grant authority decides and holds the grant. The executor
  consumes a grant only through the authority the core hands it, immediately before its one write.
- **No secrets cross the interface.** Credentials stay inside the connector. Results carry
  validated fields and bounded identifiers, never raw response bodies, exception text or headers.
- **Fail closed.** A fact the connector can't establish (an unreadable route, a mismatched shape, a
  changed deployment) is reported as not established, never replaced by a default.
- **Expected conditions are values.** Rejections, stale evidence and an unready system come back
  as results; the documented exceptions are `ValueError`/`OSError` from reads and `read_problem`.
- **Tiers come from the reviewed policy.** `catalog` says what exists; whether an action may run,
  and with whose authorization, comes from the pinned policy and the core's gates.

Proposals and reports name the system in the same fields for every connector: `mode` is the
connector's `id`, `run_id` its deployment's current run, `event_sequence` the newest event a
capture covers, and `evidence_digest` the capture both are bound to. A comparison's options
follow `product/comparison.py`.

Every connector declares the interface version it implements (`interface`, O1b); the registry
refuses one that doesn't declare `INTERFACE`. Beside the connector, a connector may offer its
setup hooks (`ConnectorSetup`): its settings table's validation, its setup checks and its
launcher. They load with the standard library alone, because the setup checker and the launcher
run before Bounded Response's packages are installed.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Mapping, NamedTuple, Protocol, Sequence, runtime_checkable

# The connector interface this build speaks. A change that breaks a connector raises it: 2 added
# the flow graph's evidence (section S, S1) and the reviewed map (S3).
INTERFACE = 2


def served_system(connector: Any) -> str:
    """What one instance's runtime folder and MCP tools are bound to: the connector, and, for a connector
    that serves one named system of many (the contract connector), that system too."""
    system = getattr(connector, "system", None)
    return f"{connector.id}/{system}" if type(system) is str and system != connector.id else connector.id


class Check(NamedTuple):
    """One setup check's answer, as `bounded-agent check` prints it. Never a secret in any field."""
    status: str      # "OK", "WARN" or "FAIL"
    name: str
    detail: str
    fix: str = ""


@runtime_checkable
class Launcher(Protocol):
    """How `dev/demo.py` starts and stops a system on this computer. It never sends an operator
    action (an attack, a scenario, a fault) to the system: those stay in the system's own tools."""

    console_name: str    # what the operator calls the system's own console ("the system console")
    console_hint: str    # how to open that console by hand when its link can't be read

    def start(self, say: Callable[[str], None]) -> bool:
        """Start the system unless it already runs, and wait until it is ready; say why not."""

    def stop(self, *, volumes: bool, say: Callable[[str], None]) -> bool: ...
    def status(self) -> tuple[bool, str]:
        """(whether the system is ready, one line about it)."""

    def console(self) -> str | None:
        """The system console's link for this boot (it may carry a token: opened, never printed)."""


@runtime_checkable
class ConnectorSetup(Protocol):
    """A connector's setup hooks, importable with the standard library alone."""

    id: str

    def settings(self, table: Mapping[str, Any], base: Path) -> Any:
        """Validate the connector's own table of integrations.toml (`base`: where relative paths
        resolve); raise ValueError saying what is wrong. Without a settings file the connector runs
        with its defaults, and this isn't called."""

    def checks(self, *, live: bool) -> list[Check]:
        """The connector's own setup checks; with `live`, also the running system. Read-only: no
        write to the system, no model call, no secret printed."""

    def launcher(self) -> Launcher | None:
        """How the launcher starts and stops this system; None when the operator does it. Raise
        ValueError with the fix when the settings can't say where the system is."""


@runtime_checkable
class Evidence(Protocol):
    """One consistent capture of the system, bound by a digest (P0.4's capture and is_current)."""

    mode: str                      # the connector's id
    run_id: str                    # the deployment's current run
    data: Mapping[str, Any]        # the captured event history and its completeness fields
    references: Any                # the reviewed reference store the capture was checked against

    def digest(self) -> str: ...
    async def is_current(self) -> bool: ...

    # Optional (U1, U5): `export()` gives what the digest binds as plain data, which the decision history
    # keeps; without it a decision's capture isn't kept. The connector's `replay(saved, digest, response=...)`
    # rebuilds it as evidence that reads nothing, for product/replay.py.


@runtime_checkable
class Executor(Protocol):
    """Applies one approved control, verifies it, and rolls it back once if verification fails.

    Each run first consumes its one-use grant through the core's authority; without it, nothing
    is written. A result reports the control's effect and the mission's health separately.
    """

    async def execute(self, grant_id: str, proposal: dict, report: dict, evidence: Evidence) -> dict: ...
    async def rollback(self, grant_id: str, rollback: dict) -> dict: ...
    async def repair(self, grant_id: str, repair: dict) -> dict: ...
    async def check_rollback(self, rollback: dict) -> str | None: ...
    async def check_repair(self, repair: dict) -> str | None: ...


@runtime_checkable
class GrantChecks(Protocol):
    """The connector's half of a grant: whether a proposal, an undo or a repair still holds.

    The core's `product.grants.GrantAuthority` calls these before it issues and again before a
    grant is consumed; they never create or hold one.
    """

    catalog: Any                   # the connector's action registry, for the autonomy policy check

    async def current(self, proposal: dict, report: dict, evidence: Evidence) -> bool: ...
    def rollback_current(self, rollback: dict, references: Any) -> bool: ...
    def repair_current(self, repair: dict, references: Any) -> bool: ...
    def policy_record(self, evidence: Evidence) -> dict | None: ...


@runtime_checkable
class Connector(Protocol):
    """One connected system, as the core sees it."""

    # ----- identity and the reviewed records
    id: str                    # a short name; a proposal's and a report's `mode`, and the audit prefix
    interface: int             # the interface version it implements; the registry needs INTERFACE
    title: str                 # what the dashboard calls the system
    policy_id: str             # the reviewed response policy this connector's actions answer to
    baseline_id: str           # the reviewed baseline its detection rules read
    catalog: Any               # the action registry: MONITORING, REPAIR, REGISTRY, forward(), label(), ...
    # Optional (REAL-1, D78): `synthetic_data`, true when the system's data is synthetic, and
    # `standing()`, a product.consent.Standing; with neither, the private folder's consent record alone decides.

    def describe(self, scan: Mapping[str, Any] | None = None, problem: str | None = None) -> dict[str, Any]:
        """The connector's status for the dashboard, from the watch's latest scan and problem: id,
        title, contract, deployment, compatible, status; and what the page calls the system's
        things (O3b): `business` ({label, unit} of the business count's rate), `mission` (one
        sentence) and `labels` ({actions, preconditions, rules, functions}: name -> plain words).
        Never raises for an incompatible system; it says so."""

    def system_key(self) -> str:
        """Which system this connector is configured for, the same for every instance configured for
        it (an address, never a secret). The writer lease and the system lock are named for it
        (O2b), so a second instance for the same system observes only."""

    # ----- reading the system: the watch's model-free scan
    def scanner(self) -> Any:
        """A fresh incremental reader whose `scan(reader)` returns one tick's view of the system."""

    def reader(self) -> Callable[[str], dict]:
        """The read-only transport the scanner uses (a GET route reader)."""

    def reviewed_baseline(self) -> dict[str, Any] | None: ...
    def baseline_view(self, baseline: Any) -> Any: ...

    def classify(self, event: Mapping[str, Any], view: Any) -> tuple[str, str, str] | None:
        """The detection rule an event matches, as (rule ID, alert or info, summary), or None."""

    def applied_controls(self, controls: Mapping[str, Any]) -> list[str]:
        """The registered forward controls the system shows applied now, least disruptive first."""

    def own_controls(self, agent: Mapping[str, Any], scan: Mapping[str, Any],
                     names: Sequence[str] | None = None) -> dict[str, int]:
        """Bounded Response's verified controls still in effect (limited to `names`, or to those that can
        stop an attempt), each with its own control event's sequence. A targeted control's record also has
        `targets`, each target's own event, and counts only when it holds no other target."""

    def contained(self, flagged: list[dict[str, Any]], own: Mapping[str, int], view: Any) -> list[str] | None:
        """Bounded Response's own controls that stopped every flagged attempt (an echo, which
        needs no analysis), or None when any flag needs one."""

    def read_problem(self, error: Exception) -> Exception:
        """Classify a failed scan: an exception with a `kind` the watch shows, and its fix."""

    def business_count(self, scan: Mapping[str, Any]) -> int | None:
        """A cumulative count of the system's business work, for the dashboard's rate per minute
        (named by `describe()`'s `business`); None when the scan doesn't have it."""

    # The anomaly detector's view of the system's counters (product/detection/anomaly.py). A
    # connector without counters returns an empty scope and no limits.
    def metric_scope(self) -> Mapping[str, Any]:
        """Series name -> SeriesRule: which series to learn, and what about each is worth a flag."""

    def metric_ignore(self) -> Mapping[str, Sequence[str]]:
        """Label values that mark a control's effect, never an anomaly (e.g. denied outcomes)."""

    def describe_series(self, name: str, labels: Mapping[str, str]) -> tuple[str, str]:
        """A series in words, and its unit (bytes, rows, ...)."""

    def metric_limits(self, baseline: Any) -> list[dict[str, Any]]:
        """The reviewed baseline's hard limits over a minute (A4)."""

    # The flow graph (S1, product/flowgraph.py): the core builds a graph of the system's services
    # and flows from this, knowing none of its words.
    def flow_evidence(self, events: Sequence[Mapping[str, Any]], metrics: Mapping[str, Any] | None = None,
                      runtime: Mapping[str, Any] | None = None) -> dict[str, Any]:
        """What these events, counters (a /metrics answer, or None) and container reads (a scan's
        `runtime`, or None) show of the system's flows, in its own entity keys: each flow with its
        count, times, event IDs, whether the reviewed baseline approves it and whether the
        connector counts it as suspicious activity; the services and their links; the targets
        outside the system; and which flows each forward action would cut. Bounded Response's own probes
        are left out. Read-only and model-free; ValueError if the evidence can't be read."""

    def pinned_map(self) -> dict[str, Any]:
        """The system's reviewed map (S3, product/flowmap.py): {"status": "pinned", "map", "digest",
        "detail"} when a lock pins exactly its bytes; otherwise "none" (there is none), "unpinned"
        (it isn't pinned, or changed since) or "invalid", with "map" None. Only a pinned map counts;
        without one, an unreviewed flow only adds caution. Read-only."""

    problem_kinds: frozenset[str]       # every `kind` read_problem may give
    transient_problems: frozenset[str]  # kinds worth one quiet retry
    repair_rules: frozenset[str]        # rules answered by a repair proposal, never by an analysis
    # SPEED-2: reviewed rules whose flag starts an analysis without settling; a connector without it settles them all
    analyze_at_once: frozenset[str]
    wording: Any                        # the watch's sentences about the system (see product/watch.py)

    # ----- evidence and analysis
    async def capture(self, minutes: int, *, end: Any = None, anomalies: Any = None) -> Evidence:
        """One consistent capture. `anomalies`, the watch's alert anomalies when the analysis starts,
        are frozen into it and bound by its digest (N5c)."""

    async def response_capture(self, minutes: int, *, end: Any, anomalies: Any = None) -> Evidence: ...
    def references(self) -> Any: ...
    def evidence_client(self, session: Any, evidence: Evidence) -> Any:
        """Investigation's or Response's capture-bound view of `evidence`, read through MCP tools."""

    async def proposal_current(self, proposal: dict, report: dict, evidence: Evidence) -> bool:
        """Whether a waiting proposal still describes the system: its bindings and a fresh read."""

    def pinned_policy(self, references: Any) -> dict | None:
        """The reviewed response policy if it is the one this build pins, else None."""

    def proposal_effect(self, proposal: dict, evidence: Evidence) -> dict | None:
        """What approving `proposal` would change, from the same pure simulation Response compared."""

    # ----- authority and execution
    def grant_checks(self) -> GrantChecks: ...
    def executor(self, grants: Any, journal: Any, before_write: Callable[[str, int], bool] | None = None) -> Executor:
        """The executor for one run. `before_write(action, sequence)` is called immediately before
        each control write, with the system's newest event sequence; unless it returns True the
        executor sends nothing (N7: the write is recorded as dispatched, under the writer lease)."""

    async def lookup(self, operation: Mapping[str, Any]) -> dict[str, Any]:
        """What became of an operation a stopped server left unsettled (N7), from read-only reads:
        {"verdict": applied | reversed | not_applied | unknown, "detail", "control_event_id",
        "in_effect"}. It never writes; raising ValueError or OSError means "can't tell now, ask again"."""

    def control_tool_call(self, action: str, grant_id: str, proposal_id: str,
                          target: str) -> tuple[str, dict[str, Any]]: ...
    def register_tools(self, mcp: Any) -> None:
        """Add the connector's capture-bound read tools and grant-bound control tools to `mcp`."""

    # Optional (D48): `capture` and `response_capture` may take `carried`, what the server carried over from
    # earlier in the run ({"answered": [...], "run": ...}), and freeze it; `carry(notes, scan)` then returns
    # what the watch keeps of the run from one scan's new events (Z5c), or None for nothing.

    def live_executions(self, scan: Mapping[str, Any], executions: list[dict[str, Any]]) -> list[dict]:
        """Bounded Response's verified execution records that the latest scan still shows in effect."""

    def restore_candidates(self, scan: Mapping[str, Any], executions: list[dict[str, Any]]) -> list[dict]:
        """What would bring the system back to normal, most urgent first: the repair of a failed
        service, then the undo of each lasting control in effect (Z4), Bounded Response's own newest first
        and then those applied outside it, then of each temporary one. Each has a stable `key` (the event
        it answers), `kind`, `origin`, `action`, `target`, `reverses`, `run_id` and `proposal_id`; and it may
        have `auto` (false: only when a person asks), `ends_at`, and `needed_by` (the controls in effect, or
        `mission`, that stand in the way now)."""

    # ----- presentation
    def flagged_rows(self, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """The flagged events as the dashboard's map highlights them: rule, host, destination."""

    def topology(self) -> dict[str, Any]:
        """The map's fixed parts, which the dashboard draws as given (N9): title, view_box,
        node_size, nodes ({id: label, x, y, external}), edges ([{id, from, to, label, sides}]) and
        legend ([{key, label}])."""

    def map_view(self, *, scan: Mapping[str, Any] | None, components: Any, flagged: list[dict[str, Any]],
                 proposal: Mapping[str, Any] | None, effect: Mapping[str, Any] | None,
                 business_per_minute: Any) -> dict[str, Any]:
        """The map's state: {"now": {nodes: {id: {counts, classes, badges}}, edges: {id: {classes,
        label}}, summary}, "after": the same after approving the waiting proposal (`effect`, the
        simulation's prediction) with what changes marked `preview`, or None, "caption"}."""
