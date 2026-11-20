# Architecture

How the agent fits together: the components, the path from unusual activity to a verified
control, what survives a restart, and where trust changes hands. [design.md](design.md) has every
part's detailed behavior, [connectors.md](connectors.md) the interface a system plugs into, and
[threat-model.md](threat-model.md) the threats each boundary answers.

## Components

The agent is one loopback server. Its core knows no system; the warehouse lab is reached through
its connector. The lab is a separate repository and seven containers.

```mermaid
flowchart LR
  subgraph browser["Operator's browser"]
    console["Agent dashboard<br/>webapp/static"]
    labconsole["Lab console<br/>(operator only)"]
  end
  subgraph agent["bounded-response-agent: one server on 127.0.0.1"]
    subgraph core["Generic core: product/ and webapp/"]
      routes["webapp: routes, overview, analysis,<br/>review, execution, restore"]
      watch["product/watch.py<br/>scan every 5 s, no model"]
      detect["detection: reviewed rules<br/>and anomalies in counters"]
      investigation["Investigation<br/>(bounded model calls)"]
      response["Response<br/>(bounded model calls)"]
      gate["autonomy.py<br/>modes and 13-check gate"]
      grants["grants.py<br/>one-use grants"]
      ops["operations.py<br/>journal and writer lease"]
      mcp["MCP server /mcp<br/>read and control tools"]
      store[("runtime/agent.sqlite3")]
    end
    subgraph connector["integrations/warehouse: the lab's connector"]
      adapter["adapter, scanner,<br/>rules, metrics"]
      checks["grant checks,<br/>pinned policy digest"]
      executor["Executor and<br/>read-only lookup"]
      topo["profile and map"]
    end
    reference[("reference/<br/>baseline, rules, limits, policy")]
  end
  subgraph lab["bounded-response-docker/warehouse (Docker)"]
    orders["orders: coordinator<br/>read 8765, control 8766, console 8767"]
    services["workstations, inventory,<br/>reporting, gateway, external"]
  end
  console -- "token, loopback" --> routes
  labconsole -- "per-boot token" --> orders
  routes --> watch & investigation & response & ops & store
  watch --> detect
  investigation & response -- "read-only tools" --> mcp
  response --> gate --> grants --> ops --> executor
  grants -. "asks" .-> checks
  watch & mcp -- "GET only" --> adapter --> orders
  executor -- "docker compose exec<br/>(control credential stays inside)" --> orders
  investigation & response -. "HTTPS" .-> llm["OpenAI-compatible gateway"]
  orders --- services
  class llm outside
  classDef outside stroke-dasharray: 4 4
```

- **The lab** runs by itself: business traffic every 3 seconds, counted on `GET /components` and
  on labeled counters at `GET /metrics` (contract 3.1.0), never logged as events. Steps, attacks,
  controls and probes are itemized events on `GET /events`. The lab console triggers attacks; the
  agent never reads, links to or proxies it.
- **The core** never imports a connector: the registry builds the configured one, and everything
  the core does with the lab goes through it. The watch reads only fixed GET routes; Investigation and
  Response see only read-only MCP tools; only trusted code calls a control, with a grant.
- **State** that must survive a restart lives in SQLite under the ignored `runtime/`: incidents,
  the watch's cursor, the agent's verified controls, the model and autonomy ledgers, the mode, the
  learned counter rates, the operations journal and the writer lease. Grants never leave memory.

### Any system that serves the agent contract (revision 7)

The same server, with the **contract connector** configured instead of the warehouse's, reaches
any system that serves the [agent contract](contracts/agent-contract-v1/README.md) (decision D19).
What the warehouse connector codes, a reviewed manifest states as data.

```mermaid
flowchart LR
  subgraph agent["bounded-response-agent: one agent per system"]
    core2["Generic core<br/>(as above)"]
    subgraph contract["integrations/contract: one connector for every such system"]
      client["client: every answer checked<br/>against the contract's schemas"]
      model["detection and comparison<br/>from the manifest"]
      exec2["Executor: one control, verified by<br/>readback, its event, a probe, the mission"]
    end
    manifest[("manifests/&lt;system&gt;/<br/>manifest and reference,<br/>pinned in lock.json")]
  end
  subgraph system["A Docker system"]
    served["contract_kit (native)<br/>or an adapter container"]
    app["the system's services"]
  end
  core2 --> contract
  model -.-> manifest
  client -- "GET /ready, /events, /health,<br/>/controls, /metrics" --> served
  exec2 -- "POST /controls, /probes<br/>(HTTP with the control token,<br/>or docker compose exec of one program)" --> served
  served --- app
```

- **A system** serves the contract natively, with the agent's vendored `contract_kit` (the lab
  repository's document portal), or through an adapter container (the warehouse lab's, from lab
  3.2.0). The agent only pulls; nothing on the agent listens for a system.
- **A manifest** describes the system's actions (exact targets, kinds, reversals, the probe that
  verifies each), its detection rules from a predicate library, its counters, the comparison model
  (what each control stops and costs) and its wording. It and its reference are pinned in
  `manifests/lock.json`; an unpinned or edited one observes only (D20).
- **One agent per system** (D22): its own configuration folder, runtime folder and port; the writer
  lease is named for the system, and a system lock keeps a second agent for it out. Bounded autonomy
  applies only to an action of the `restrict_flow` kind that both the pinned manifest and the
  pinned policy list (D23).

### The Mapper (revision 8, section S)

A third model role beside Investigation and Response (decision D28) maps a system's services, flows and
business functions. Code builds the graph; the model only names it; a person decides what counts.

```mermaid
flowchart LR
  scans["The watch's scans<br/>(events, counters,<br/>container networks)"] --> graph["Flow graph<br/>product/flowgraph.py<br/>(per run, bounded, stored)"]
  graph --> mapper["The Mapper<br/>product/mapper.py<br/>(read-only MCP tools,<br/>4 calls, 100,000 tokens)"]
  mapper --> draft["Draft map<br/>drafts/&lt;system&gt;/map.json<br/>and MAP-TODO.md"]
  draft -- "a person reviews and pins it" --> pinned[("manifests/&lt;system&gt;/map.json<br/>pinned in lock.json")]
  pinned --> comparison["Comparison (O7):<br/>functions and ranks"]
  graph --> caution["Caution: an option that may cut<br/>an unreviewed flow waits for a person"]
  pinned --> caution
```

- **The flow graph** (S1) is built without a model from what a connector reports
  (`flow_evidence`): nodes for the system's entity keys, edges for observed flows with their counts
  and times, and an opted-in project's container networks. The watch keeps the run's graph from
  its scans; Response and the Mapper read one built from a capture.
- **The Mapper** (S2) names the graph through read-only MCP tools bound to one map capture: which
  nodes and flows form each business function, what each depends on, which flows look routine, and
  what it isn't sure of. Its reply is untrusted and strictly checked; it holds no grant.
- **A draft** (S3) lands beside the system's other drafts with a TODO list and its differences from
  the pinned map and the reviewed reference. It counts only once a person reviews it and pins it as
  `manifests/<system>/map.json`.
- **Before review, only caution** (S4): a flow neither the baseline approves nor a pinned map
  covers is named under every option that may cut it, and bounded autonomy refuses those options.
  **A pinned map** (S5) then drives the business functions each option interrupts and the options'
  ranks; bounded autonomy's least-disruptive check must hold by the manifest's ranking too.
- **When it runs** (S6): only when the operator asks, from the System tab, which also shows the
  drift between the run's graph and the pinned map. Never on a scan.

## From unusual activity to a verified control

```mermaid
sequenceDiagram
  participant Lab
  participant Watch
  participant Investigation
  participant Response
  participant Gate as Mode and gate
  participant Operator
  participant Journal as Operations journal
  participant Executor
  Watch->>Lab: GET /ready, /health, /controls, /events, /components, /metrics (every 5 s)
  Watch->>Watch: reviewed rules (R1-R6, I1) and anomalies (A1-A4)
  Note over Watch: activity settles; a dashboard is open, or analyze_headless is on
  Watch->>Investigation: analyze the run (its anomalies frozen into the capture)
  Investigation->>Response: report (cites events, references and anomalies)
  Response->>Response: checked comparison: flows each action stops, business cost
  Response->>Gate: proposal
  alt bounded autonomy, restrict_network_flow and all 14 checks pass (one: it cuts no unreviewed flow)
    Gate->>Executor: policy grant (kill switch rechecked before dispatch)
  else observe-only
    Gate->>Operator: the proposal, for the record: nothing runs
  else anything else
    Gate->>Operator: approval card, with why autonomy declined
    Operator->>Executor: approval of the exact proposal (human grant)
  end
  Executor->>Journal: record the write as dispatched, under the writer lease
  Executor->>Lab: POST /control, then probes
  Executor->>Executor: verify effect and mission separately; roll back once on failure
  Executor->>Journal: settle the operation
  Note over Watch,Operator: after 30 quiet seconds the watch proposes the undo; a failed order service gets a repair proposal at once
```

One incident follows this path, with a timeline and its stages: Detected, Assessed, Proposed,
Approved or Authorized by policy, Executing, Verified or Rolled back, Undo proposed, Restored. When
only isolation would stop every suspicious flow, Response proposes the backup first with
`plan_next: isolate_workstation`; after the backup is verified, the watch starts one more analysis,
which proposes the isolation from fresh evidence.

## After a restart

The server reconciles before anything else. An operation the stopped server left unsettled is
looked up through the connector, read-only: the lab's own control event after the recorded
dispatch, and the control state now, say whether it was applied, reversed, not applied or can't be
told. It is recorded as such and never sent again; an applied but unverified control then counts as
one outside the agent, which the operator may lift. Until nothing is unsettled, no new write goes
out. The watch resumes from its saved cursor and analyzes nothing again. A second agent instance on
the same store finds the writer lease held and observes only.

## Trust boundaries

```mermaid
flowchart TB
  subgraph untrusted["Untrusted data"]
    events["Lab events, counters, field values"]
    model["Model output (Investigation, Response, the Mapper)"]
    mcpargs["MCP arguments"]
  end
  subgraph trusted["Trusted code (deterministic)"]
    validate["Validation: citations, schema, policy, exact targets"]
    checks["Comparison, preconditions, mode and autonomy gate"]
    grant["Grant authority: binds proposal, run, evidence and policy digest"]
    journal["Operations journal and writer lease"]
    exec["Executor: rechecks, applies one control, verifies"]
  end
  subgraph reviewed["Reviewed and pinned"]
    policy["POL-WH-RESPONSE, reference 0.8.0 (digest pinned in code)"]
    reviewedmap["A pinned map (manifests/&lt;system&gt;/map.json)"]
    registry["Action registry and AUTONOMY_ELIGIBLE"]
    rules["Detection rules and metric limits"]
  end
  events --> validate
  model --> validate
  mcpargs --> validate
  validate --> checks --> grant --> journal --> exec
  policy --> checks
  registry --> checks
  reviewedmap --> checks
  rules --> validate
```

- **Tiers come from the reviewed policy**, never from model confidence. An action runs without a
  per-action approval only if both the code registry and the pinned policy list it as eligible and
  the mode is bounded autonomy; today that is `restrict_network_flow` alone.
- **Grants** are one-use, short-lived, held by the server and bound to the exact proposal, target,
  run, evidence digest and policy digest. The browser and the model never see one. Observe-only
  refuses every grant, and a change of the reviewed reference revokes the pending ones.
- **Detection asks; it never authorizes.** A rule match or an anomaly opens an incident and asks
  for an analysis. Neither is proof of intent.
- **The Mapper's output is untrusted.** A draft map never counts; a flow no reviewed baseline or
  pinned map covers only adds caution. A map changes the comparison only once a person pins it.
- **The lab's control credential** is generated inside the lab and never leaves its `orders`
  container: the Executor reaches the control API through `docker compose exec` from `lab_dir`.
- **The dashboard** accepts only loopback Host and same-origin requests, and every API call needs
  the per-start token from its page. Its CSP allows only its own scripts and styles.
- **The lab console** checks Host and Origin, needs its own per-boot token and loads nothing
  external. It belongs to the operator, outside the agent.
