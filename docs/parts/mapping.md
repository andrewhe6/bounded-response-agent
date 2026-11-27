# Mapping

Mapping turns what a system does into a map: which services talk to which, and which flows each business
function depends on. Trusted code builds the **flow graph**. The Mapper agent names it. You review the
result. Until you pin a map, it can only make Bounded Response more careful.

> **In the example.** The sign-in app's events show flows from client addresses to the app. The Mapper
> agent names them as one business function, *sign-in*, and drafts the map. The review shows it beside the
> other parts.

```mermaid
flowchart LR
    S["The watch's scans<br/>(events, counters,<br/>container networks)"] --> G["Flow graph<br/>(trusted code)"]
    G --> M["Mapper agent<br/>(4 model calls,<br/>read-only tools)"]
    M --> D["Draft map and TODO list"]
    D -- "you review and pin" --> P[("Pinned map")]
    G --> C["Caution: unreviewed flows"]
    P --> C
    P --> R["Comparison: functions and ranks"]
```

## What it does

- **The flow graph** shows the system's services and the flows between them, built with no model.
- **A draft map** gives those flows names: business functions, routine flows, and what isn't clear.
- **A pinned map** tells the [comparison](response.md) what each option would interrupt.
- **Drift** shows what the system does now that the pinned map doesn't cover.

## How it works, step by step

1. **Collect.** On each scan, the connector reports the flows its events and counters show, and an opted-in
   project's container networks. Each flow has a source, a target and keys in the system's own words (for
   the warehouse lab: host, process, account, destination).
2. **Build the graph.** Trusted code makes a node for each key value, an edge for each flow with its count,
   times and event IDs, and marks whether the baseline approves it and whether it is suspicious. Node and
   edge IDs are digests of what they name, so they stay the same from run to run.
3. **Map.** Mapping runs when you ask for it, and attaching counts as asking once. It never runs on a scan.
   The instance freezes the graph with the system's description into a map capture.
4. **Name.** The Mapper agent reads the capture through three read-only tools. It answers in a strict
   schema: functions with a criticality, the nodes and flows each one depends on, routine flows, and what it
   isn't sure of.
5. **Check.** Trusted code checks every ID against the graph. A wrong ID gets up to two corrections. A
   scenario word or a claim of authority refuses the answer.
6. **Draft.** Trusted code writes `map.json` and `MAP-TODO.md`, with the differences from the pinned map and
   the reference. Suspicious flows are left out, with a note.
7. **Pin.** `bounded-agent review` shows the draft and pins it with the manifest, or alone if it comes later.

## What it reads and what it produces

| It reads | It produces |
| --- | --- |
| The flow graph of the run, and the system's title, mission, functions and assets | A draft map (`drafts/<system>/map.json`) and its TODO list |
| Nothing else: no policy, no dependency records, no live system | Once pinned: `map.json` beside the manifest, with its digest in a lock |

## Settings and limits

| What | Limit |
| --- | --- |
| Model calls in one mapping | 4, and 100,000 tokens, separate from analyses |
| Graph size | 160 nodes, 320 edges, 480 tracked flows; suspicious and approved flows are kept first |
| Functions in a draft | 12 |
| Event IDs kept per flow | 12 |
| Wait for a mapping during a review | 60 seconds |
| Graphs kept | The newest 4 runs |

## How a map changes the rest

| Map | Effect |
| --- | --- |
| No map, or a draft | Only caution: an option that may cut a flow, seen at any time in the run, which no baseline and no pinned map covers never runs automatically. The card says "May interrupt an unreviewed flow" |
| Pinned | Its business functions replace the manifest's of the same name, and each option's rank moves by what the map changes in its business impact. An option still needs to be least disruptive by the manifest's own ranking before it can run automatically |

## What it never does

- It never reads the live system, changes anything, or holds a grant.
- Its draft never counts until you pin it. A pinned map whose bytes changed doesn't count either.
- It never makes an option more permissive.
- The warehouse connector keeps its own coded comparison, and no map.

## Where to see it

- The dashboard's System tab: the flow graph, the pinned map, the drift, and a button to map again.
- `bounded-agent review <system>`: the draft, and what the Mapper agent wasn't sure of.
- The Mode strip's **Stage** says *Mapper mapping* while it runs.

## Code and tests

| Part | Code |
| --- | --- |
| Flow graph | `product/flowgraph.py`; each connector's `flows.py` |
| Mapper agent; its skills (`mapper`, `map-draft`) | `product/mapper.py`; `product/skills.py` |
| Drafts, validation, caution, drift | `product/flowmap.py` |
| On request and at attach | `webapp/mapping.py`, `bounded_agent/attach.py` |
| Tests | `tests/core/test_flowgraph.py`, `test_mapper.py`, `test_flowmap.py`, `test_caution.py`, `test_pinned_map.py`; `tests/webapp/test_mapping_dashboard.py` |

## Related docs

[Response](response.md) · [Policy Gate](policy-gate.md) · [Attach](attach.md) ·
[Glossary](../reference/glossary.md)
