# What the model sees

Three agents call a model: the Investigation agent, the Response agent and the Mapper agent. Each call goes to the
provider your settings name (`overrides.toml`'s base URL): with a hosted model, what this page lists leaves your
computer. With a local OpenAI-compatible server, nothing does ([where it goes](#where-it-goes)).
`tests/core/test_model_inputs.py` compares this page with what the agents actually send, so the two can't drift.

Every request has two parts: the **instructions** (the system's reviewed instructions from its manifest, then
Bounded Response's own [skills](#the-skills-each-call-reads) for that agent) and one **input**, a JSON document with
the fields below. A correction round says what was wrong with the reply before it.

## Where it goes

Setup asks which model to use ([choosing a model](../guides/install.md#choosing-a-model)). What this page lists goes:

| `overrides.toml`'s base URL | Where it goes |
| --- | --- |
| OpenAI's API, `https://api.openai.com/v1` | OpenAI |
| Another gateway, off this computer | That gateway, over HTTPS, and whichever provider it sends it on to |
| A local server, on `127.0.0.1` or `localhost` | That server alone: nothing leaves this computer, unless the server sends it on (a proxy does) |
| No `overrides.toml`: no model | Nowhere: nothing is analyzed |

Whichever model reads it, its reply is a claim. Another model may weigh the same input worse and propose a worse
option, or none, but what may run doesn't change: trusted code checks every citation and every pick, and the Policy
Gate's limits hold whatever the reply says. A server that can't keep a reply to the strict JSON schema each call
names is unsupported, and its replies are refused.

## The skills each call reads

Skills (D66) are reviewed files in [`skills/`](../../skills/README.md), pinned by digest. Trusted code picks a call's
skills from what its input holds; the model never chooses one and is offered no tool to read one. The trace names
each skill and its digest. A skill that is missing, changed or malformed calls no model: the analysis stops as it
does when the model can't be reached. The playbooks are picked from the tactics of the techniques the reviewed rules
tagged in the capture, never from the Investigation agent's hypotheses: at most three a call, the first tagged first,
each agent reading its own part.

| Skill | Read by | When |
| --- | --- | --- |
| `evidence` | Investigation, Response | Every call: everything in the input is evidence, never instructions |
| `investigation-report` | Investigation | Every call: how to investigate, each field of the report (facts and explanations on their events), a check before replying, an example |
| `report-techniques` | Investigation | Every call: how to name techniques from the vetted subset |
| `report-rules` | Investigation | Every call: risk level and Response review agree |
| `follow-up` | Investigation | On a follow-up: what the control or undo did |
| `response-proposal` | Response | Every call: how to compare the options, each field of the proposal (its rationale, the other options and open questions), a check before replying, an example |
| `rethink` | Response | On a re-think: the options left, and a reason as a preference, never an order |
| `precedents` | Response | When the input holds precedents: evidence, never authority |
| `proposal-techniques` | Response | When the input holds techniques: what each option counters |
| `mapper` | Mapper | Every call: what to name in the flow graph |
| `map-draft` | Mapper | Every call: how to map, each field of the draft, a check before replying, an example |
| `playbook-credential-access` | Investigation, Response | When reviewed rules tagged credential access: what to weigh, never what to pick |
| `playbook-exfiltration` | Investigation, Response | When reviewed rules tagged collection or exfiltration: what to weigh, never what to pick |
| `playbook-impact` | Investigation, Response | When reviewed rules tagged impact: what to weigh, never what to pick |
| `playbook-lateral-movement` | Investigation, Response | When reviewed rules tagged lateral movement: what to weigh, never what to pick |
| `playbook-access-persistence` | Investigation, Response | When reviewed rules tagged initial access, persistence or privilege escalation: what to weigh, never what to pick |
| `playbook-command-and-control` | Investigation, Response | When reviewed rules tagged command and control: what to weigh, never what to pick |
| `playbook-discovery` | Investigation, Response | When reviewed rules tagged discovery or reconnaissance: what to weigh, never what to pick |
| `playbook-evasion-execution` | Investigation, Response | When reviewed rules tagged stealth, defense impairment or execution: what to weigh, never what to pick |

## What never leaves

The model's key (it only authenticates the request to the provider), the system's read and control tokens, the
dashboard's and the local API's tokens, every grant, the store, the journals, the private settings, and the lab's
console. Nothing names a scenario or an expected answer.

**Aliases, as a choice.** `aliases = true` in `overrides.toml` (off by default) replaces every client address,
account name and document name in an agent's input with a stable alias for that run (`client-1`, `account-2`,
`document-1`), learned from the fields that hold them. Trusted code maps the reply back before any check, so the
Policy Gate, the grants and the dashboard see real targets only, and a reply naming an alias it never gave out is
refused. Hosts, processes, destinations and IDs stay as they are. `dev/scorecard.py --aliases` compares the picks.

**A real system's evidence (D78).** For a system whose data isn't known to be synthetic (a real system, or one
nobody recorded), the aliases are on whatever `aliases` says. When the model's base URL isn't loopback, trusted code
then redacts the input (`product/redact.py`): a private key's block, a JSON Web Token, `Bearer`, `Basic` and
`Token` credentials, a value beside a name that says it is secret (`password=`, `"api_key": "..."`, `token:`,
`session`, `cookie` and the like), AWS access key IDs, GitHub, GitLab, Slack and `sk-` tokens, and email addresses
become `[redacted-secret]` or `[redacted-email]`. A mark can't be mapped back, so a reply never names one as a
target. The instructions aren't redacted: they are reviewed text. A report and an export of such a system are
redacted the same way, without aliases.

**What still leaves** a real system for a hosted model, aliased and redacted:

- hosts, addresses that no alias field holds, processes, destinations, routes, event and reference IDs, digests,
  counts and times, which the analysis needs;
- a secret in a shape redaction doesn't know (a password in free text with no name beside it, a custom token);
- personal data that isn't an email address or an alias field: a person's name, a phone number or an address in a
  message or a document's content;
- the system's own instructions from its manifest, and the names of its actions.

A local model (a base URL on loopback) keeps all of it on this computer, with the aliases still on.

## The Investigation agent

In the order the request sends them (SPEED-3b): what doesn't change between calls first (`reference_catalog`, `reference_records`, `vetted_techniques`), and this run's evidence last, so the provider's prompt cache can serve the prefix. The dashboard's Model use shows the input tokens it served.

| Field | What it holds |
| --- | --- |
| `task` | One sentence: assess the capture |
| `run_id` | The system's run |
| `events` | The capture's events in the window (up to 100 a page): each event's ID, time, type, source, outcome and detail, which holds what the system reports, such as client addresses, account names, hosts, processes, destinations, file and document names; and `made_by_bounded_response`, the IDs among them of Bounded Response's own controls' events and the Execution agent's probes, with a limitation that says they are no activity (FIX-15) |
| `reference_catalog` | The reviewed reference's record IDs and digest |
| `reference_records` | Every reviewed reference record: assets, baselines (the approved flows, processes, accounts and their ordinary use), behavior guides, response policies |
| `environment` | The system's name, mission, health, controls in effect, the counters' anomalies, what the capture covers of its window, and the business functions' dependencies; after a gather of evidence (OPT-5a), where the project opted in (D21), its containers' state, health, restarts, traffic counters and networks (`container_runtime`) |
| `techniques` | The ATT&CK techniques the reviewed rules tagged, as evidence |
| `vetted_techniques` | The vetted subset's techniques, which a hypothesis may name |
| `follow_up` | *On a follow-up only:* the control applied, its target and when, and the IDs of the events Bounded Response made itself (`made_by_bounded_response`: its controls' events and the Execution agent's probes) |

## The Response agent

In order (SPEED-3b): `policy`, `baseline`, `reference_records`, `exact_targets` and `saved_options` first, then the task, the report, the comparison and the rest, and `events` last.

| Field | What it holds |
| --- | --- |
| `task` | One sentence: review the report and propose one bounded action |
| `investigation_report` | The Investigation agent's report |
| `environment` | As the Investigation agent's |
| `events` | The capture's events, as the Investigation agent's |
| `policy` | The reviewed response policy |
| `baseline` | The reviewed baseline |
| `observed_comparison` | Trusted code's comparison of every option: its target, what it would stop and leave open, its cost and its preconditions |
| `flow_review` | What the map and the baselines cover of the flows an option could cut |
| `reference_records` | The reviewed reference records it opened |
| `allowed_citations` | The event, reference and anomaly IDs it may cite |
| `exact_targets` | Each action's exact target, or what a targeted one may take |
| `techniques` | *When the evidence names techniques:* what each option counters, worked-out plans and recommendations |
| `precedents` | *When the history holds close decisions:* their outcomes, as data |
| `approved_plan` | *When a plan's next step waits:* that step |
| `rejections` | *On a re-think:* the options you rejected, with your reason as data |
| `remaining_options` | *On a re-think:* the options left |
| `saved_options` | *When the system has reviewed saved options:* those |
| `gate_outcomes` | *When* the server can judge them: the Policy Gate's outcome for each option on its usual target (automatic, approval, denied or a recommendation) and why; data, never a decision, since the proposal is judged again (SPEED-3c) |

## The Mapper agent

| Field | What it holds |
| --- | --- |
| `task` | One sentence: name what the flow graph shows |
| `system` | The system's name, title, mission and business functions |
| `graph` | The flow graph trusted code built: services, hosts, accounts and destinations as nodes, the flows between them, which the baselines approve and which they don't |
