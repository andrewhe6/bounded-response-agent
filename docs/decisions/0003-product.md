# 0003: From demo to product

**Status: accepted, 2026-11-18 (plan revision 6, section N; decisions D14–D17).** Person A
decided; D14 makes that enough for this section.

## Context

The MVP (agent `v1.0.0`, lab `warehouse-v3.0.0`) worked end to end, but it was a demo of one lab:
generic code imported the warehouse modules directly, detection was a handful of Python rules,
bounded autonomy was on or off, nothing recorded a control before it was sent, and the watch ran
only while a dashboard tab was open. The goal for revision 6 is a functional product: an agent
that connects to a system, detects unusual activity there, and handles it with restricted
autonomy, durably. The warehouse lab stays the first system.

## Decisions

**D15. A connector core.** Everything that knows one system lives in its connector
(`integrations/<system>/`), which implements `product/integration.py`; `product/registry.py`
builds the configured one. The core (`product/`, `webapp/`) never imports a connector, and a test
enforces it. A synthetic kiosk connector in the tests runs through the same core. *Why:* the
P0.4 interface existed only on paper; without the boundary every new system would be another fork
of the warehouse code.

**D16. Detection of unusual activity.** Detection rules become reviewed data: a rule pack in the
reviewed baseline, evaluated by `product/detection/rules.py`, with identical flags and summaries
for every recorded run. The lab adds labeled counters (`GET /metrics`, contract 3.1.0) and a
`siphon` attack that only they reveal: the approved reconciler, on its approved flow, uploads far
more than it does. The agent learns each series' rate during a warm-up, then flags a series it
never saw (A1), a spike (A2), a stopped series (A3, a note only) and a reviewed hard limit (A4,
which applies during the warm-up too). An alert opens an incident and asks for one analysis; the
capture freezes the run's anomalies into the evidence digest, Monitor and Decision may cite their
`ANOM-` IDs, and a flow an alert names counts as suspicious. *Why:* rules over events can't see an
approved process doing too much of an approved thing; volume can. Learned rates without reviewed
limits can be poisoned during the warm-up, so both exist.

**D17. Restricted autonomy, durably.**

- `restrict_network_flow` stays the only action bounded autonomy may take, and bounded autonomy
  stays on for a fresh install (D11).
- A third mode, observe-only, refuses every grant, human or policy. A switch to a mode that lets the
  agent do less applies at once; one that lets it do more applies only once it is recorded.
- Pending authority is revoked when the reviewed reference changes under it or the operator switches
  to observe-only: the held grant is cleared, the approval request expires, and the dashboard, the
  log and the audit say why.
- Every control, undo and repair is written to the operations journal before it is sent, and each
  write is marked dispatched, under the writer lease, immediately before it goes. A restart
  reconciles an unsettled operation through the connector's read-only `lookup` and never resends
  it; until it is settled nothing new is sent. One instance holds the lease and writes; another, or
  one without a store, observes only.
- The watch scans whenever the server runs; a model analysis starts with no dashboard open only
  when `[watch] analyze_headless` is on.
- The configuration folder follows `BRA_CONFIG_DIR`, and `pyproject.toml` adds the `bra` command.

*Why:* autonomy without durability can double-apply a control after a crash, and two agents on one
lab can fight. A mode that only observes gives operators a safe way to run the agent on a system
they don't want it to touch yet.

**D14. Change control.** As D8 did for the MVP: one `product` branch per repository, one commit per
task, one pull request per repository, and Person A approves alone, including policy, tier,
contract and interface changes.

## Consequences

- Adding a system means writing a connector, a reviewed reference and offline tests; the core and
  the dashboard need no change. [connectors.md](../reference/connectors.md) says how.
- The reviewed reference is `0.7.0-reviewed`: the rule pack, the `metric_limits` (L1 on the
  reconciler's archive uploads), and policy constraint 17 on anomaly-flagged flows; its digest is
  pinned in `integrations/warehouse/grant.py`.
- A fresh install needs two minutes of ordinary traffic before learned-rate anomalies flag; until
  then the reviewed limits and the rules do. Activity that happened before the agent's first scan is
  part of its starting point, not a rate.
- Without a working store the agent can't record a write before sending it, so it observes only.
  After a crash, the lease lapses in 30 seconds; until then a restarted agent observes.
- With `analyze_headless`, bounded autonomy can act with no one watching; approval-only prevents
  that.
- The MVP's matrix still holds, and its answer key gains MX-10, the `siphon` row.
