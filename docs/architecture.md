# Architecture

How the MVP fits together: the components, the path from a flagged event to a verified control,
and where trust changes hands. [design.md](design.md) has every part's detailed behavior;
[threat-model.md](threat-model.md) the threats each boundary answers.

## Components

Two repositories, two processes on the operator's computer, and the lab's seven containers.

```mermaid
flowchart LR
  subgraph browser["Operator's browser"]
    console["Agent dashboard<br/>webapp/static"]
    labconsole["Lab console<br/>(operator only)"]
  end
  subgraph agent["bounded-response-agent: server.py on 127.0.0.1:8000"]
    routes["webapp: routes, overview,<br/>analysis, review, execution, restore"]
    watch["warehouse_watch<br/>5-second scan, no model"]
    monitor["Monitor<br/>(one model call)"]
    decision["Decision<br/>(one model call)"]
    gate["autonomy.py<br/>13-check gate"]
    grants["warehouse_grant<br/>one-use grants"]
    executor["warehouse_executor"]
    mcp["MCP server /mcp<br/>read and control tools"]
    store[("runtime/agent.sqlite3<br/>incidents, cursor, ledgers")]
    reference[("reference/<br/>baseline and policy, pinned")]
  end
  subgraph lab["bounded-response-docker/warehouse (Docker)"]
    orders["orders: coordinator<br/>read 8765, control 8766, console 8767"]
    ws07["workstation-07 (lane A)<br/>and backup-station-01"]
    ws08["workstation-08 (lane B)"]
    inventory["inventory"]
    reporting["reporting"]
    gateway["gateway"]
    external["external: archive and drop sites"]
  end
  console -- "token, loopback" --> routes
  labconsole -- "per-boot token" --> orders
  routes --> watch & monitor & decision & executor & store
  monitor & decision -- "read-only tools" --> mcp
  decision --> gate --> grants --> executor
  executor -- "docker compose exec<br/>(control credential stays inside)" --> orders
  watch & mcp -- "GET only" --> orders
  monitor & decision -. "HTTPS" .-> llm["OpenAI-compatible gateway"]
  orders --- ws07 & ws08 & inventory & reporting & gateway
  gateway --- external
  class llm outside
  classDef outside stroke-dasharray: 4 4
```

- **The lab** runs by itself: business traffic every 3 seconds, counted on `GET /components`,
  never logged as events. Steps, attacks, controls and probes are itemized events on `GET /events`.
  The lab console triggers attacks; the agent never reads, links to or proxies it.
- **The agent** is one loopback server. The watch reads the lab's fixed GET routes; Monitor and
  Decision see only read-only MCP tools; only trusted server code calls a control, with a grant.
- **State** that must survive a restart lives in SQLite under the ignored `runtime/`: incidents,
  the watch's cursor, the agent's verified controls, the model and autonomy ledgers, and the
  autonomy switch. Grants never leave memory.

## From flagged event to verified control

```mermaid
sequenceDiagram
  participant Lab
  participant Watch
  participant Monitor
  participant Decision
  participant Gate as Autonomy gate
  participant Operator
  participant Executor
  Watch->>Lab: GET /ready, /health, /controls, /events (every 5 s)
  Watch->>Watch: rules R1-R6 against the reviewed baseline
  Note over Watch: activity settles; hourly model budget allows
  Watch->>Monitor: analyze the run
  Monitor->>Decision: report (cites events and references)
  Decision->>Decision: checked comparison: flows each action stops, business cost
  Decision->>Gate: proposal
  alt restrict_network_flow and all 13 checks pass
    Gate->>Executor: policy grant (kill switch rechecked before dispatch)
  else anything else
    Gate->>Operator: approval card, with why autonomy declined
    Operator->>Executor: approval of the exact proposal (human grant)
  end
  Executor->>Lab: POST /control, then probes
  Executor->>Executor: verify effect and mission separately; roll back once on failure
  Note over Watch,Operator: after 30 quiet seconds the watch proposes the undo; a failed order service gets a repair proposal at once
```

One incident follows this path, with a timeline and its stages: Detected, Assessed, Proposed,
Approved or Authorized by policy, Executing, Verified or Rolled back, Undo proposed, Restored. When
only isolation would stop every suspicious flow, Decision proposes the backup first with
`plan_next: isolate_workstation`; after the backup is verified, the watch starts one more analysis,
which proposes the isolation from fresh evidence.

## Trust boundaries

```mermaid
flowchart TB
  subgraph untrusted["Untrusted data"]
    events["Lab events, field values, log text"]
    model["Model output"]
    mcpargs["MCP arguments"]
  end
  subgraph trusted["Trusted code (deterministic)"]
    validate["Validation: citations, schema, policy, exact targets"]
    checks["Comparison, preconditions, autonomy gate"]
    grant["Grant authority: binds proposal, run, evidence and policy digest"]
    exec["Executor: rechecks, applies one control, verifies"]
  end
  subgraph reviewed["Reviewed and pinned"]
    policy["POL-WH-RESPONSE 0.6.0 (digest pinned in code)"]
    registry["Action registry and AUTONOMY_ELIGIBLE"]
  end
  events --> validate
  model --> validate
  mcpargs --> validate
  validate --> checks --> grant --> exec
  policy --> checks
  registry --> checks
```

- **Tiers come from the reviewed policy**, never from model confidence. An action runs without
  a per-action approval only if both the code registry and the pinned policy list it as
  eligible; today that is `restrict_network_flow` alone.
- **Grants** are one-use, short-lived, held by the server and bound to the exact proposal, target,
  run, evidence digest and policy digest. The browser and the model never see one.
- **The lab's control credential** is generated inside the lab and never leaves its `orders`
  container: the Executor reaches the control API through `docker compose exec` from `lab_dir`.
- **The dashboard** accepts only loopback Host and same-origin requests, and every API call needs
  the per-start token from its page. Its CSP allows only its own scripts and styles.
- **The lab console** checks Host and Origin, needs its own per-boot token and loads nothing
  external. It belongs to the operator, outside the agent.
