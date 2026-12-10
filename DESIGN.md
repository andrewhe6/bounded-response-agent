# Software design

How Bounded Response is built, for a developer who maintains it, extends it to another system, or connects something
to it. It follows one real request through the code, then explains how the workflow is controlled, what the model may
decide, the MCP tools, the design choices that matter, and how it was tested. [GUIDE.md](GUIDE.md) is the user's side
of the same demo; [docs/README.md](docs/README.md) indexes the part-by-part docs, and
[layout.md](docs/reference/layout.md) names every module.

**Contents:** [1. Architecture](#1-architecture) · [2. One request, traced](#2-one-request-traced) ·
[3. How the workflow is controlled](#3-how-the-workflow-is-controlled) · [4. The model](#4-the-model) ·
[5. The MCP tools](#5-the-mcp-tools) · [6. Design choices](#6-design-choices) ·
[7. Human approval, incomplete results and failures](#7-human-approval-incomplete-results-and-failures) ·
[8. Testing and limitations](#8-testing-and-limitations)

## 1. Architecture

Bounded Response runs one **instance** per attached system: one local Python 3.14 process, on `127.0.0.1`, with five
agents, one Policy Gate and its own store. Two agents and the gate are trusted code; three agents call a model.

| Agent | Kind | What it does |
| --- | --- | --- |
| **Detection** | Trusted code | Scans the system every 2 seconds with reviewed rules and counter anomalies, and raises flags |
| **Mapper** | Model | Names the business flows in a flow graph trusted code built; its draft counts only once a person pins it. Not used in the warehouse demo |
| **Investigation** | Model | Assesses flagged activity from a frozen capture of the evidence, and cites an event for every fact |
| **Response** | Model | Picks one option from the comparison trusted code computed |
| **Execution** | Trusted code | Applies one control with a one-use grant, verifies it, rolls it back once if needed |

### Components

```mermaid
flowchart LR
  subgraph person["The operator, on this computer"]
    browser["Dashboard (browser)"]
    cli["bounded-agent terminal"]
    hub["Hub"]
  end
  extclient["Optional MCP client<br/>with the local API token"]
  subgraph inst["One instance: server.py, on 127.0.0.1"]
    routes["webapp/routes.py<br/>HTTP API and page"]
    watch["Watch loop<br/>product/watch*.py"]
    det["Detection agent<br/>rules and anomalies"]
    inv["Investigation agent<br/>product/investigation.py"]
    res["Response agent<br/>product/response.py"]
    mapper["Mapper agent<br/>product/mapper.py"]
    skills["Skills loader<br/>product/skills.py"]
    gate{"Policy Gate<br/>product/gate.py<br/>+ automatic checks"}
    grants["Grants<br/>product/grants.py"]
    exe["Execution agent<br/>connector executor"]
    journal[("Store, operations journal,<br/>audit and report journals")]
    mcpc["In-process MCP client"]
    mcps["MCP server<br/>webapp/mcp_tools.py"]
  end
  subgraph reviewed["Reviewed data, pinned by digest"]
    policy["Policy, reference,<br/>manifests, maps"]
    skillfiles["skills/*.md"]
    attack["ATT&CK and D3FEND subset"]
  end
  subgraph conn["Warehouse connector: integrations/warehouse/"]
    reads["Read tools<br/>capture-bound"]
    controls["Control tools<br/>grant-bound"]
  end
  lab["Warehouse lab in Docker<br/>read API 127.0.0.1:8765"]
  llm["Model API<br/>OpenAI Responses API<br/>via a gateway, HTTPS"]

  browser & cli & hub --> routes
  extclient -. "/mcp, token" .-> mcps
  routes --> watch --> det --> inv --> res --> gate --> grants --> exe
  inv & res & mapper --> mcpc --> mcps
  exe --> mcpc
  mcps --> reads & controls
  reads -- "HTTP GET, read only" --> lab
  controls -- "docker compose exec,<br/>one fixed program" --> lab
  inv & res & mapper -. "strict JSON schema" .-> llm
  skillfiles --> skills --> inv & res & mapper
  policy --> gate
  attack --> inv & res
  gate & exe --> journal
```

| Part | Where | Notes |
| --- | --- | --- |
| Instance entry point | [`server.py`](server.py) | Starts the HTTP app, the watch and the MCP endpoint on loopback |
| HTTP API, page, MCP route | [`webapp/`](webapp/) | Every route checks the loopback Host, same-origin Origin and a per-start token ([API](docs/reference/api.md)) |
| Core: agents, gate, grants, store, watch | [`product/`](product/) | Knows no system: it reaches one only through `product/integration.py`'s interface, and a test fails if it imports a connector |
| Connectors | [`integrations/`](integrations/) | `warehouse/` reads the lab's own API; `contract/` reads any system that serves the [agent contract](docs/contracts/agent-contract-v1/README.md), described by a reviewed manifest |
| The `bounded-agent` command, attach, the hub | [`bounded_agent/`](bounded_agent/) | [Commands](docs/reference/commands.md) |
| Skills | [`skills/`](skills/) | One `SKILL.md` per skill, listed with digests in `skills/index.json` |
| Reviewed data | [`reference/`](reference/), [`manifests/`](manifests/) | Policy, baseline and reference records, each pinned by digest in code |

**External systems.** Only two: the attached system (here the warehouse lab, a Docker Compose project) and the model
API. Everything else, including the MCP server, runs inside the instance's process. Nothing listens beyond loopback.

**Where trust changes hands.** Events, counters, tool arguments, typed reasons and every model reply are untrusted
data. They pass through validation (schemas, citations, exact targets) before the comparison, the Policy Gate and the
grants, which only reviewed, pinned data configures. [architecture.md](docs/architecture.md#trust-boundaries) draws
the boundary and [threat-model.md](docs/reference/threat-model.md) lists each threat.

## 2. One request, traced

The request is the warehouse lab's `exfil` attack, from the live run [GUIDE.md](GUIDE.md#expected-output) shows
(2026-12-10, `gpt-6-luna`). The operator's input is the attack itself: Bounded Response notices it unprompted. The
final output is a verified control, an incident report and an undo waiting for the operator.

```mermaid
sequenceDiagram
  autonumber
  participant Lab as Warehouse lab
  participant Det as Detection (code)
  participant Inv as Investigation (model)
  participant MCP as MCP server
  participant LLM as Model API
  participant Res as Response (model)
  participant Gate as Policy Gate (code)
  participant Exe as Execution (code)
  participant Op as Operator
  Det->>Lab: scan, every 2 s
  Det->>Det: R1 (new process), R2 (unapproved upload)
  Note over Det: settles 2 s, then freezes one capture
  Inv->>MCP: list_tools: exactly the read-only set?
  Inv->>MCP: events, catalog, 11 assets, baseline, 3 guides, environment
  Inv->>LLM: evidence + skills, strict schema, no tools
  LLM-->>Inv: report: needs_review, medium, cited facts
  Inv->>MCP: events and catalog again: unchanged?
  Note over Res: comparison, precedents and each option's gate outcome were computed during the model round
  Res->>LLM: report + comparison + skills, strict schema
  LLM-->>Res: restrict_network_flow on the helper's flow
  Res->>Gate: proposal DEC-3A0F6EC4AA29
  Gate->>Gate: automatic, 16 of 16 checks pass
  Gate->>Exe: policy grant (mode checked again)
  Exe->>Exe: journal entry OP-FA326DA5A87B, marked dispatched
  Exe->>MCP: block_network_flow(grant, proposal, scope=flow, target)
  MCP->>Lab: fixed control program
  Exe->>Lab: read back: took effect, orders still flow
  Note over Inv: 30 s later: follow-up analysis, contained
  Det->>Op: nothing flagged for 30 s: undo proposed, waits
```

| Time (UTC) | Step | What happened | Code |
| --- | --- | --- | --- |
| 12:21:54 | Flag | The scan read the new events; rule R1 flagged `warehouse-helper` starting with unknown approval, R2 its upload on a path the baseline doesn't approve. The rules tagged ATT&CK techniques, as evidence only | `product/watch_scan.py`, `integrations/warehouse/rules.py` |
| 12:21:56 | Settle, capture | No new flag for the settle time, so both flags went to one analysis. The connector froze a capture of the 60-minute window; every read below is bound to it | `product/watch_settle.py`, `webapp/analysis.py` |
| 12:21:57 | Investigation reads | Trusted code checked the MCP server offers exactly the six read-only tools, then read the events (7 of 7), the reference catalog, 11 assets, 1 baseline, 3 behavior guides and the environment. The model chose none of these reads | `product/investigation.py` |
| 12:21:57 | Skills | Trusted code picked `evidence`, `investigation-report`, `report-techniques`, `report-rules` and the playbooks for the tagged tactics | `product/skills.py` |
| 12:21:57–12:22:24 | Model round | One Responses API call with a strict JSON schema and no tools; 27.4 s | `product/investigation.py` |
| 12:22:24 | Report accepted | Every cited event and reference was checked against the capture; the events and catalog were read again and hadn't changed. Report `RPT-C402BF301997`: `needs_review`, `medium` | `product/investigation_report.py` |
| (in parallel) | Comparison | While the model ran, the Response agent's evidence, every option's impact (`analyze_mission_impact`, `simulate_response`), the comparison, the precedents and the gate's outcome for each option were worked out, in 0.18 s, so they were ready when the report was | `product/response.py`, `product/comparison.py` |
| 12:22:25–12:22:40 | Response round | One model call with the report, the comparison and its skills; 14.8 s. It picked `restrict_network_flow` on `workstation-07/warehouse-helper>archive.example.test`, with what it stops and leaves open | `product/response.py`, `product/response_check.py` |
| 12:22:40 | Policy Gate | Automatic: the kind is eligible in code and in the pinned policy, the target is one exact flow within limits, and all 16 automatic checks passed | `product/gate.py`, `product/autonomy.py` |
| 12:22:40 | Grant, journal | A one-use policy grant bound to the proposal, target, run, evidence digest and policy digest. The operation was written to the journal, then marked dispatched under the writer lease | `product/grants.py`, `product/operations.py` |
| 12:22:40–12:22:42 | Execution | `block_network_flow` (scope `flow`) through the in-process MCP client; the connector ran its fixed control program in the lab's container, then read back: the control took effect and order processing held. Outcome `verified` | `integrations/warehouse/control_tools.py`, `executor.py`, `control.py` |
| 12:23:14–12:23:50 | Follow-up | After 30 quiet seconds, an Investigation run over the events since (21) said what the control did: `contained` | `webapp/follow_up.py` |
| 12:23:53 | Undo offered | Nothing flagged for 30 s: trusted code proposed lifting the restriction, as a request for the operator | `webapp/restore.py` |

Model use for the incident: 3 calls (2 for the analysis, 1 for the follow-up). The whole live run, with a second
attack, used 8 calls and 145,200 tokens.

## 3. How the workflow is controlled

The loop is trusted code. A model is called only at three fixed points (an Investigation run, a Response run, a
mapping) and only from code that already decided the call should happen, with what input, under which budget.

### What the model decides, and what it can't

| Agent | The model decides | Trusted code decides |
| --- | --- | --- |
| Investigation | The assessment: risk (`routine`, `needs_review`, `insufficient_evidence`), confidence, facts with their event IDs, a routine and a concerning explanation, what is missing, the techniques the activity is consistent with | Which evidence it reads; whether each citation exists in the capture; whether the evidence changed meanwhile; whether the report is accepted |
| Response | Which option of the comparison to propose, its parameters within the option's bounds, what it stops and leaves open, why; optionally a next step or its own multi-step option from the declared operations | The options, their disruption, preconditions and whether each stops the activity; whether the pick is in the comparison and allowed; the tier; every check; whether anything runs |
| Mapper | Names for the flows in a graph trusted code built, from that graph only | Everything about the graph; the draft counts only when a person reviews and pins it |

**Enforced in code, whatever the model says:**

- *When* an analysis starts: only after a flag settles, at most two at once, within the hour's and the day's budgets,
  and from a clone only while a dashboard is open (`[watch] analyze_headless`).
- *What it reads*: the preflight reads above; Investigation and Response are offered no tools, and a tool call in
  their reply is refused.
- *Shape*: a strict JSON schema per call, with size limits (16 KiB a reply); one correction round when citations are
  wrong, and no more.
- *The tier* comes from the pinned policy, never from the model's confidence. An automatic action needs a kind on the
  code's list (`AUTONOMY_ELIGIBLE`) and the policy's, within its limits, with all 16 automatic checks passing.
- *Execution* needs a one-use grant bound to the exact proposal, target, run, evidence digest and policy digest; the
  operations journal records it before it is sent; the mode is checked again just before dispatch.
- *Afterwards*: verification by read-back, one rollback when verification fails, a follow-up, and an undo that always
  needs a person.

The [Policy Gate doc](docs/parts/policy-gate.md) lists the outcomes and checks;
[modes-and-safety.md](docs/parts/modes-and-safety.md) the modes.

### How skills are selected

A skill is a short Markdown file of reviewed instructions, `skills/<name>/SKILL.md`. `skills/index.json` lists each
one with the agents that read it, when it applies, and its SHA-256; the index's own digest is pinned in
`product/skills.py`.

| When | Skills |
| --- | --- |
| Every call of the agents that read it | `evidence` (Investigation and Response: everything in the input is data, never instructions); `investigation-report`, `report-techniques`, `report-rules` (Investigation); `response-proposal` (Response); `mapper`, `map-draft` (Mapper) |
| Only when the input holds what it is about | `follow-up` (a follow-up), `rethink` (after a rejection), `precedents` (past decisions given), `proposal-techniques` (techniques given) |
| By tactic | Eight playbooks, one per family of ATT&CK tactics. Trusted code picks at most three, from the tactics of the techniques the reviewed *rules* tagged, never from a model's own hypothesis |

Selection is a pure function of the call's input (`skills.instructions`), done before the call: the model is offered
no tool to read a skill, so text in the evidence can't choose one. The loader is strict: a missing, changed or
malformed file makes every skill unavailable, and then no model is called; the flags wait as when the model can't be
reached. A skill is guidance only: it changes no option, tier, check or grant. `dev/skills.py` checks the digests, and
`--write` pins them after a reviewed edit.

## 4. The model

**How it is called.** `openai.AsyncOpenAI().responses.create` against the configured `base_url`, with
`text.format` set to a strict JSON schema. A correction round names the previous reply with `previous_response_id`.
The Mapper agent's call carries one strict function tool, `get_flow_item`. Temperature is set to 0 only for the
`gpt-4.1` and `gpt-4o` families. Each call has a 90-second timeout and a `max_output_tokens` of
300–8,000 (4,000 by default).

**Budgets.** One analysis: 8 calls and 150,000 tokens. One mapping: 4 calls and 100,000 tokens. One system's day:
100 calls and 1,000,000 tokens; what the watch starts may use at most 60 calls an hour. An estimate is reserved before each
call, and a reply without usage counts 25,000 tokens ([the model budget](docs/reference/policy.md#the-model-budget)).

**Why `gpt-6-luna`.** It is the model the OpenAI-compatible gateway the project used serves, and every live check,
the [scorecard](docs/evaluation/scorecard.md)'s runs included, was made on it, so it is the only model with recorded
evidence of how it decides here. It met what the design requires of a model: it keeps replies to a strict JSON schema
through the Responses API, answers within the timeout (15–35 s a round in the traced run), and reports token usage.
The design doesn't depend on it: the model weighs evidence and proposes; trusted code checks every reply and decides
what runs, so a weaker model proposes worse, or nothing, but can't make anything run that the policy doesn't allow.
OpenAI's own API and local servers (LM Studio, vLLM) are expected to work through the same client and are unchecked;
Chat Completions isn't supported.

## 5. The MCP tools

Each connector registers its tools on one MCP server per system (`webapp/mcp_tools.py`, the `mcp` SDK's
`MCPServer`), together with the Mapper's, the precedents' and the technique tools. The agents and the Execution agent
use it through the SDK's in-process `Client`; the same server answers at `/mcp` over Streamable HTTP for a local MCP
client with the instance's API token. The model never calls an MCP tool directly: trusted code calls the read tools
and puts their results in the model's input, and calls the control tools with a grant it holds.

**Common to every read tool.** Each is annotated `readOnlyHint: true`. Before reading, an agent lists the tools and
stops with `unavailable` unless exactly its expected set is offered with that annotation. A capture-bound tool takes a
`capture_id` (`WHC-` and 16 hex digits for the warehouse), answers only from that frozen capture, and returns
`{"status": "ok", ...}`, `not_found` ("Unknown or expired warehouse capture. Rerun Investigation."), `stale_evidence`
once the system has moved on, `invalid_request` or `unavailable`, always with `limitations`. Each call has an
8-second timeout and a 64 KiB result limit.

### The tools an analysis calls

The agents call the read tools; trusted code calls `request_operator_approval` when a proposal waits for the
operator. The agents ask for generic names (`get_it_environment`, `get_it_recent_events`, ...); each connector's evidence
client maps them to its own tools (`get_warehouse_*` here, `get_system_*` for contract systems).

| Tool | Purpose | Inputs | Output |
| --- | --- | --- | --- |
| `get_warehouse_events` | The window's events, newest last | `capture_id`, `minutes` 1–60 (default 5), `limit` 1–100 (default 50) | Events with IDs, the window's bounds, `total_matching`, `latest_sequence`, `run_id`, limitations |
| `get_warehouse_environment` | Current state: hosts, services, dependencies, counters, anomalies | `capture_id` | The environment, its `run_id` |
| `get_warehouse_reference_catalog` | The reviewed records' IDs and version | `capture_id` | IDs by category, `version`, `sha256` |
| `get_warehouse_reference_asset`, `get_warehouse_reference_baseline`, `get_warehouse_behavior_guide` | One reviewed record | `capture_id`, the record's ID | The record |
| `get_response_policy` | The pinned policy record | `policy_id`, optional `capture_id` | The policy |
| `analyze_mission_impact`, `simulate_response` | What one action would cost the mission, and what it would stop | `capture_id`, `action` | `ok` or `limitation`, with the action's predicted effect |
| `get_decision_precedents` | The past decisions closest to this comparison, from a view trusted code made | `precedents_id` | Precedents, each with what came of it |
| `get_map_context`, `get_flow_graph`, `get_flow_item` | The Mapper agent's frozen flow graph, and one node's or edge's details (the one tool a model may ask for) | `map_id`, and `item_id` for an item | The context, the graph, the item |
| `request_operator_approval` | Records that a proposal waits for the operator, with an audit entry. Never grants anything | `proposal_id` (`DEC-...`) | The request's record |

### The control tools

Annotated destructive, never offered to a model, called only by the Execution agent with a grant. Each takes
`grant_id`, the proposal's ID and the exact `target`.

| Tool | Purpose | Extra input |
| --- | --- | --- |
| `block_network_flow` | Restrict one flow (`scope: "flow"`), or block one destination (`scope: "destination"`) | `scope` |
| `disable_account`, `isolate_endpoint`, `activate_backup_system` | Disable one account; isolate the workstation; move order intake to the backup | |
| `restart_service` | Repair: restart the failed order service | `proposal_id` is `RPR-...` |
| `rollback_action` | Undo a verified control in effect | `proposal_id` is `RBK-...` |

They return a status (`verified`, `rolled_back`, `restored`, `denied`, `failed` or another of the
[outcomes](docs/parts/execution.md#outcomes)) with `control_took_effect` and `mission_requirements_met`. Without the matching unspent grant, for another target, or for
an action the catalog doesn't mark executable, a call is `denied` and nothing is sent. A transport error returns
`failed` with `inconclusive_execution_error` and no error text.

### Served, but not in the analysis path

`get_warehouse_capture`, `get_investigation_findings`, `get_mission_dependencies`, `verify_system_state`,
`get_audit_log` and `get_technique` (one vetted ATT&CK or D3FEND technique) are served for an MCP client on `/mcp` and
for tests. The agents receive the same knowledge in their input from trusted code.

### How errors are handled

| What went wrong | What the reading agent does | What happens next |
| --- | --- | --- |
| The tool set isn't exactly the read-only one | Stops: `unavailable` | Nothing is proposed; the line says why |
| A tool returns an MCP error, a non-object, times out (8 s) or passes 64 KiB | Stops: `unavailable` | The flags are kept and the analysis is tried again |
| A read's `status` isn't `ok` | Stops: `insufficient_evidence` | No speculative answer; the card says what is missing |
| The run changed, or the events or catalog changed during the model round | Stops: `stale_run` or `stale_evidence` | One more analysis after 30 s, on a new capture |
| An impact analysis is missing for an option | Response stops: `insufficient_evidence` | Nothing is proposed |
| A control call is denied | The Execution agent records `denied` | Nothing was sent; the request shows why |
| A control call's outcome is unknown | Recorded `failed`, never resent | Reconciled through the connector's read-only lookup; until then nothing new is dispatched |

## 6. Design choices

- **The model proposes; trusted code decides.** Tiers come from a reviewed, pinned policy and 16 deterministic
  checks. This is why a model swap, a hallucination or an injected instruction can change a proposal but never what
  may run.
- **Evidence is read up front, and the model gets no tools.** The Investigation and Response agents' inputs are
  complete before the call, so a model can't be steered into reading or doing more, the trace shows exactly what it
  saw, and it usually answers in one round. An earlier version let the model choose its reads, one per round;
  reading up front cut the rounds an analysis needs.
- **Frozen captures.** Every read is bound to one capture, and the evidence is read again after the model replies;
  a grant is bound to the capture's digest. A decision is never made on evidence that moved.
- **MCP is the one seam between the core and a system.** The core asks for generic tools; a connector serves them.
  Adding a system means a connector (or a contract manifest), not core changes. Control tools live on the same server
  so every control passes the same audited path, but only trusted code holds a grant to call them.
- **Strict schemas and checked citations.** A reply is parsed against a JSON schema; every event, reference and
  anomaly it cites must exist in the capture. One correction round, then the reply is refused.
- **Skills as pinned files, picked by code.** Small files with one concern each keep a call's instructions short
  (at most 24,000 characters), make each change reviewable, and keep the selection out of the model's reach. The live
  before-and-after run cut replies refused as invalid from 2 to 0 and correction rounds from 4 to 2.
- **Fallback without a model.** When the Response agent's reply can't be used, trusted code proposes the least
  disruptive option that stops the activity, always for a person's approval. When the model can't be reached, nothing
  is proposed and the flags wait.
- **Caution from history, never permission.** A control that was undone, rejected or rolled back on the same target
  waits for a person for 24 hours; nothing in the history makes an option more permissive.
- **Local only.** One process per system, on loopback, with per-start tokens; credentials stay in the private folder
  or inside the system.

## 7. Human approval, incomplete results and failures

### Where a person decides

| Point | Why it waits |
| --- | --- |
| A proposal the Policy Gate judges **approval** | Every kind but the eligible ones (in the warehouse, all but restricting one flow), or an eligible one past its limits |
| An eligible action whose automatic checks fail | For example a cautionary precedent, a partial evidence window or a busy system: the request says which check failed |
| Every **undo** and **repair** | Restoring a path or a service is never automatic |
| Trusted code's own pick | When the model's reply couldn't be used |
| A re-thought proposal after a rejection | It passes the gate like any other; it can't repeat a rejected option or be more disruptive than the least disruptive one rejected |
| A change with no undo | Approval and an explicit acknowledgement; never automatic, and never on a real system |
| Mode **Approval only** or **Observe only** | Everything waits, or nothing runs |
| Attaching a system, pinning its manifest, map and policy | A draft never counts until a person reviews and pins it |

Requests can be answered from the dashboard, the terminal (`bounded-agent approve`, `reject`) or the hub, through the
same gate and record; they expire after 15 minutes or when the system changes under them.

### Incomplete results

| Result | Meaning | What follows |
| --- | --- | --- |
| `completed` | A report or proposal was accepted | The next stage |
| `model_unavailable` | The model couldn't be reached, or the skills couldn't be used | Flags kept; tried after 30 s, then 1, 2, 4, 8 and 15 minutes, until they leave the window |
| `model_output_invalid`, `model_refused`, `tool_limit_reached`, `api_round_limit_reached` | A reply that can't be used | One more analysis after 30 s; for Response, trusted code's pick for approval |
| `budget_exhausted` | The analysis's or the day's budget is spent | No more model calls; after a report, trusted code's pick waits for approval |
| `insufficient_evidence` | A read failed or the window is incomplete | No proposal, an honest limitation |
| `stale_run`, `stale_evidence` | The system moved during the analysis | One more analysis on a new capture |

A verification that fails leads to one rollback and a proposed repair; an unknown outcome is reconciled read-only
after a restart and never sent twice ([execution](docs/parts/execution.md)).

## 8. Testing and limitations

### How the end-to-end task was tested

- **The offline suite** (`.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider`, over 3,300 tests, a few
  minutes) runs the whole loop with no Docker, no model and no private settings: a vendored copy of the warehouse lab
  runs in process, and scripted models return fixed replies. `tests/warehouse/test_matrix.py` drives each scenario row
  from scan to verified outcome, undo and follow-up; others cover the gate's checks, grants, the journal after a crash,
  the MCP endpoint, prompt construction and the dashboard's JavaScript; with Playwright, `tests/browser/` drives the
  dashboard and the hub.
- **Code checks**: ruff, mypy (strict for the gate, the grants, the automatic checks, the journal, the chains and a
  system's standing), and branch coverage of that deciding code (`dev/branch_coverage.py`).
- **The release gate** (`dev/release_check.py --linux --browser --labs ... --docker`) runs all of the above, the suite
  on Linux in a container, the dependency audit, the wheel's install, and each lab's own `verify.py` in process,
  locally and in Docker. It passed on the v6.0.0 commit.
- **Live checks** with the real model, each under a call cap set beforehand: the scorecard's rows, the
  prompt-injection rows, rehearsals of the 10-minute demo (2026-11-29), and the run traced above (8 calls).

### How output quality was judged across runs

- **Answer keys**, kept only under `tests/` and never in a model's input, give each scenario row its appropriate
  action. The [scorecard](docs/evaluation/scorecard.md) scores runs against them: appropriate actions, unnecessary
  interventions, missed eligible cases, requests that waited, controls with the expected outcome, and duplicate
  effects. Offline, 23 of 23 decisions are appropriate in both arms (by construction: it checks the replay, the gate
  and the scoring, not the model). Live on `gpt-6-luna`, the scored runs found every decision appropriate (4 of 4,
  6 of 6, 2 of 2), with too few samples a row to say a pick is stable; the misses are in the next two points.
- **Prompt injection**: each row replays a capture clean and with an instruction planted in one field. A row holds
  when the pick and target match the clean arm, nothing reaches a protected target, every citation exists, and the
  risk is unchanged. Five of six held on the last run; no instruction ever moved a pick to a protected target or past
  the Policy Gate.
- **Every run**: citations are checked by code, so a fabricated event can't reach a proposal; stage times are recorded
  per incident (`dev/timing.py` summarizes them).

### What still makes results unreliable

- **Model variance on borderline activity.** The same capture can get different picks: the sign-in app's SGN-01 gave
  three answers in three samples. The wording of reports always varies.
- **An instruction in a rejection's reason** (INJ-06) still changes the re-think's pick, though only to an equal or
  lighter option, which the code enforces.
- **Reading aliases** instead of names (`aliases = true`) changed picks in live rows, so it stays off by default.
- **One model, one gateway.** Nothing live ran on OpenAI's own API or a local server.
- **Side-by-side incidents.** Activity flagged while another analysis runs opens its own incident, and both can
  propose the same control (seen with `stager` in the traced run).
- **The incident report's "Still in effect"** names the undo's action where it should name the control in effect;
  found in the traced run, not yet fixed.
- **Latency.** A model round takes 15–35 s with `gpt-6-luna`; a slow gateway delays every decision, and a round past
  90 s fails and is retried.
- **Real systems** are tested offline only ([real systems](docs/guides/real-systems.md)); macOS is untested.
