# Section S: the Mapper, live verification record

Plan task S7 ([CHECKLIST.md](../../CHECKLIST.md#s-the-mapper), decision D28). This page records
the live checks of 2026-11-19 with their real outcomes, including what went wrong. It holds
identifiers and outcomes only: no model text beyond the drafts' function names, no traces,
credentials, tokens, gateway address or personal paths. Person A set the cap at 30 model calls;
these checks used 9.

## What ran

| Item | Value |
| --- | --- |
| Agent | Branch `mapper` at `34704ff` (S1–S6), with the change these checks led to (see [Problems found](#problems-found)), committed as S7 |
| Labs | `bounded-response-docker` branch `connect` at `9727b81` (lab pull request #11, not yet merged): the warehouse 3.2.0 with its agent-contract adapter (`--profile agent-contract`, console on `LAB_CONSOLE_PORT=8768`) and the document portal 1.0.0 |
| Connector | The contract connector for both, controls through `docker compose exec` of each system's `contract-control`; the portal's Compose project read for its container networks (`docker_project`), the warehouse's isn't opted in |
| References | Warehouse `0.8.0-reviewed`, portal `1.1.0`, both with S4's wording, pinned in `manifests/lock.json` |
| Model | `gpt-6-luna` through the team's OpenAI-compatible gateway, for the Mapper, Monitor and Decision |
| Platform | Windows 11, Docker Desktop (Linux containers), Compose 5.3.1, Python 3.14.7 |
| Settings | Two agents side by side (`bra serve --port 8001` for the portal, `--port 8002` for the warehouse), each with its own temporary configuration and runtime folder outside every repository; `[watch] analyze_headless` off, and no dashboard open, so no analysis started by itself |

A driver script, not committed, played the operator through the dashboard's own routes: `POST
/api/map/start` for a mapping and `POST /api/analysis/start` (Analyze now) for an analysis. Ambient
work and the systems' own routine steps (`demo.py routine`, `demo.py step reconcile` and `step
orders`) ran first, so the run's graph had the systems' ordinary flows.

## The Mapper's drafts beside the reviewed references

Each draft was compared with its system's reviewed mission dependencies, which the Mapper never
sees (the draft's `differences.reference`).

| System | Graph | Calls, tokens | Found | Missed | Added | Criticality |
| --- | --- | --- | --- | --- | --- | --- |
| Portal | 17 nodes, 4 flows (all approved), 5 container-network links | 1, 3,814 | `document-reading`, `staff-uploads`, `partner-sync`, `scheduled-reports` | none | none | All four as reviewed (one mission, three business) |
| Warehouse, through its adapter | 6 nodes, 2 flows (both approved) | 1, 2,887 | `archive-reconciliation`, `reporting` | `order-intake`, `label-sync` | none | Both as reviewed (business) |

What the Mapper wasn't sure of, in its own words reduced to the point: on the portal, whether
key-reporting's reads of the reports folder are the scheduled reports or ordinary reading (the
reviewed reference settles it: they are the scheduled reports); on the warehouse, whether the
reporting upload happened at all (that flow was metered only, with no event), and that the graph
shows nothing of order intake or the label sync.

**Why the warehouse misses two functions.** The graph of a contract system comes from its
manifest's units, and the warehouse manifest's units are gateway uploads only. Order intake (each
workstation's connection to order-service, metered as `orders_total`) and the label sync aren't
gateway uploads, so no flow of theirs reaches the graph, and the Mapper said so instead of
guessing. The warehouse's own connector, which reads its events and `orders_total` directly, does
show order intake (`tests/test_flowgraph.py`); a later manifest change could add those flows to
the contract graph.

## The reviewed maps

A person's review of each draft (the edits are in the drafts' TODO lists), then pinned as
`manifests/<system>/map.json` with its digest under the system's `map` in `manifests/lock.json`:

- **Portal** (4 functions, 4 flows, reviewed 2026-11-19): the services each function needs set to
  the names `/health` uses (`portal-api`, `sync-worker`; the draft had listed the partner's
  container too), the descriptions rewritten, the Mapper's doubt about scheduled reports resolved
  from the reference.
- **Warehouse** (2 functions, 2 flows, reviewed 2026-11-19): the reporting flow's account, unknown
  to its counter, filled in from the baseline (`svc-reporting`, which changes that flow's ID).
  Order intake and the label sync are left out: a map function with no flow would replace the
  manifest's reviewed model of them with one nothing interrupts, so the manifest's model stays for
  both.

## Analyses with the pinned maps

Both agents were restarted to load the pinned maps. Neither showed drift (0 flows, 0 nodes the map
lacks). Each row started an analysis with Analyze now after the lab's own attack.

| Row | Trigger | Proposal | Flow review (S4) | Ranks with the map (S5) | Authorization | Outcome | Calls, tokens |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Portal | `demo.py attack rogue-upload` | `restrict_helper_flow` | 0 unreviewed flows for any option | Equal to the manifest's; each option's business functions came from the map (`DEP-MAP-*`): reports for the key, the partner sync for the block, staff uploads for read-only | **Policy**, all 14 checks | Verified, the mission holds | 3 (Monitor 1, Decision 2), 20,308 |
| Warehouse (first) | `demo.py attack exfil` | `restrict_network_flow` | 0 unreviewed | **Changed**: `block_one_destination` 2 → 4, `activate_backup` 4 → 2, though the map agreed with the reference | **Policy** (it held by both rankings) | Verified | 2, 18,630 |
| Warehouse (after the fix) | `demo.py reset`, then `attack exfil` | `restrict_network_flow` | 0 unreviewed | Equal to the manifest's | **Policy**, all 14 checks | Verified | 2, 16,262 |

The Mapper's two calls and the analyses' seven were recorded in each agent's model ledger. In all,
9 model calls and 61,901 tokens, within Person A's cap of 30 calls.

## Problems found

- **A map that agreed with the reference reordered the warehouse's options.** The first ranking
  rule sorted the options by the functions each interrupts, most critical first, then by count.
  That rule disagreed with the warehouse policy's reviewed order even where the map changed nothing:
  blocking the archive interrupts two business functions, so it fell behind the backup, which only
  moves order intake. Autonomy wasn't affected (the restriction stayed least disruptive by both
  rankings), but a pinned map shouldn't move an option for reasons it doesn't add. Fixed in S7:
  each option's rank now moves by what the map changes in its business cost, compared with the
  manifest alone, so a map that agrees with the reference changes no rank (re-run above, and
  `tests/test_pinned_map.py` for every warehouse activity through the adapter).
- **A metered flow with an unknown key and a reviewed flow with it filled in.** The reporting flow's
  counter names no account; the reviewed map fills it in, which changes the flow's ID, so the map no
  longer covered the observed flow by ID. Fixed in S7: a reviewed flow also covers an observed flow
  that agrees with every key the observed one knows (`flowmap.covers`).
- **Not fixed here:** `bra check` fails with an `AttributeError` for a `[contract]` table, because
  the setup checker reads the connector class's `title`, which the contract connector sets per
  instance. It predates section S (section O's code); the agents started and ran without it.

## Not checked live

- S4's caution in a live system: neither system had a flow that no reviewed baseline or pinned map
  covers, so no option carried "May interrupt an unreviewed flow". The offline tests drive it
  through the portal's dashboard (`tests/test_caution.py`).
- Mapping on attach (S6): section Q's attach command hasn't merged.
- The warehouse through its own connector: the Mapper ran on it only offline.
