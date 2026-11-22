# Architecture

How Bounded Response fits together: its parts, the path from unusual activity to a verified control, and
where trust changes hands. Each part has its own doc under [parts/](README.md#how-it-works).

## The parts

Each attached system has its own **instance**: one local server, with five agents and one gate. Two agents
and the gate are trusted code; three agents use a model.

```mermaid
flowchart LR
  subgraph you["You"]
    dash["Dashboard"]
    term["Terminal"]
    hub["Hub: every system"]
  end
  subgraph inst["One instance, on 127.0.0.1"]
    det["Detection"]
    inv["Investigation (model)"]
    res["Response (model)"]
    map["Mapper (model)"]
    gate{"Policy Gate"}
    exe["Execution"]
    db[("Store and journals")]
  end
  subgraph con["Connector"]
    rd["Scans and captures"]
    wr["Executor, grant checks"]
  end
  sys["The attached system"]
  llm["Model API"]
  dash & term & hub --> inst
  rd -- "read only" --> sys
  det --> inv --> res --> gate --> exe --> wr -- "one control, with a grant" --> sys
  rd --> det
  map -.-> res
  inv & res & map -. "HTTPS" .-> llm
```

| Part | Package | Doc |
| --- | --- | --- |
| The core: agents, gate, grants, store | `product/` | [parts/](README.md#how-it-works) |
| The dashboard, its API and the MCP server | `webapp/`, `server.py` | [API](reference/api.md) |
| Connectors | `integrations/` | [Connectors](reference/connectors.md) |
| The `bounded-agent` command, attach, the hub | `bounded_agent/` | [Commands](reference/commands.md) |
| The agent contract and its kit | `docs/contracts/`, `contract_kit/` | [Agent contract](contracts/agent-contract-v1/README.md) |
| Reviewed data | `manifests/`, `reference/` | [manifests](../manifests/README.md) |

Every module is listed in [layout.md](reference/layout.md).

**The core knows no system.** It reaches one only through a connector, and never imports one. The contract
connector reads any system that serves the agent contract, described by a manifest. The warehouse connector
reads the warehouse lab through its own API.

**Each system has its own instance.** Its own settings, runtime folder, port, budget and writer lease. A
second instance for the same system on this computer only observes.

## The loop

```mermaid
flowchart TD
    A["Attach"] --> M["Map"] --> D["Detect"]
    D --> I["Investigate"] --> R["Respond"] --> J{"Judge:<br/>Policy Gate"}
    J -- "automatic" --> X["Act"]
    J -- "approval" --> Y["You approve or reject"]
    J -- "denied or a<br/>recommendation" --> D
    Y -- "approve" --> X
    Y -- "reject" --> R
    X --> F["Follow up"] --> D
```

The [glossary](reference/glossary.md#the-loop) lists the stages, who does each, and its doc.

## From unusual activity to a verified control

```mermaid
sequenceDiagram
  participant System
  participant Detection
  participant Investigation
  participant Response
  participant Gate as Policy Gate
  participant You
  participant Execution
  Detection->>System: scan, every 2 seconds (no model)
  Detection->>Detection: rules and anomalies raise a flag
  Note over Detection: the flagged activity settles
  Detection->>Investigation: one analysis, over a frozen capture
  Investigation->>Response: report, with citations
  Response->>Response: comparison by trusted code, then one pick
  Response->>Gate: proposal
  alt automatic, and every automatic check passes
    Gate->>Execution: policy grant (the mode check runs once more)
  else it needs you
    Gate->>You: request, with the reasons
    You->>Execution: approval of the exact request (human grant)
  else denied or a recommendation
    Gate->>You: shown, never sent
  end
  Execution->>System: one control, after the journal records it
  Execution->>Execution: verify the effect and the mission, roll back once if needed
  Execution->>Investigation: follow-up
```

One incident follows this path. Its status goes through Flagged, Analyzed, Proposed, Approved, Applying,
Verified or Rolled back, Undo offered and Undone.

## Trust boundaries

```mermaid
flowchart TB
  subgraph untrusted["Untrusted data"]
    events["Events, counters, field values"]
    model["Model output"]
    args["Tool arguments, reasons you type"]
  end
  subgraph trusted["Trusted code"]
    validate["Validation: schema, citations, exact targets"]
    checks["Comparison, Policy Gate, automatic checks"]
    grant["Grants: one use, bound to run, evidence and policy"]
    journal["Operations journal and writer lease"]
    exec["Execution: one control, verified"]
  end
  subgraph reviewed["Reviewed and pinned by you"]
    policy["Policy"]
    manifest["Manifest and reference"]
    pinned["Map"]
  end
  events & model & args --> validate --> checks --> grant --> journal --> exec
  policy & manifest & pinned --> checks
```

- **Tiers come from the policy**, never from model confidence.
- **Grants** are one-use, short-lived, and held by the server. No model and no browser sees one.
- **A flag asks; it never authorizes.** A rule match or an anomaly is never proof of intent.
- **Model output is untrusted.** Strict schemas, checked citations, exact targets.
- **A draft never counts.** A manifest, map or option counts only once you review and pin it.
- **Credentials** stay in the private folder or inside the system. No model, page or log sees one.
- **Everything is local.** The dashboard, the hub and the API accept only loopback Host and same-origin
  requests, with a token for each start, and load nothing from outside.

[threat-model.md](reference/threat-model.md) lists the threats and what stops each one.

## After a restart

The instance reconciles first: an operation that wasn't settled is looked up, read-only, and never sent
again. Until nothing is unsettled, nothing new is sent. The watch goes on from its saved event and analyzes
nothing twice. [storage.md](parts/storage.md) and [execution.md](parts/execution.md#after-a-crash) have the
details.
