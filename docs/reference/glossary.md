# Glossary

One word for each thing. The docs, the README, the `bounded-agent` command, the dashboard, the
hub, the model's instructions and the code's comments use these words.

- **Use** the word in the first column, written the way it's shown.
- **Retired words** are listed [at the end](#retired-words). A test
  (`tests/repository/test_terms.py`) fails when one comes back.
- **History keeps its words.** The release records (`docs/releases/`), the decisions
  (`docs/decisions/`) and the retired checklists' decisions use the words of their time.
- **Names stay.** A name that code, a file, a route or another repository uses doesn't change when
  a word does. [Names that stay](#names-that-stay) lists them.

## The program

| Term | Meaning |
| --- | --- |
| **Bounded Response** | The whole program in this repository. After the first mention: "it" or "the program". |
| **instance** | One running copy of Bounded Response, for one system. Each attached system has its own instance, with its own settings, store, port and dashboard. |
| **agent** | One of the five parts that do the work, never the whole program. |
| **Mapper agent** | Names the parts and flows of a system, and drafts its map. Uses a model. |
| **Detection agent** | Judges what each scan reads, with rules and anomaly checks, and raises flags. Trusted code: no model. |
| **Investigation agent** | Reads a capture and reports what happened and to what. Uses a model. |
| **Response agent** | Compares the options and proposes one. Uses a model. |
| **Execution agent** | Applies one control, verifies it, and rolls it back once if verification fails. Trusted code: no model. |
| **Policy Gate** | The check that every action request passes. It is trusted code, not an agent. |
| **trusted code** | Deterministic code in this repository, with no model, that checks and decides. |
| **model** | The language model that three agents call, through an API you choose. |
| **operator** | The person who runs Bounded Response and answers its requests. Guides, commands and the dashboard say "you". With several, each is listed by name with a **role**: a viewer reads, an approver also answers, an admin also changes the mode and the settings (D77). |
| **session** | An operator's sign-in on one dashboard or the hub: a cookie for its port, which ends when idle, after 12 hours, at sign-out or at a restart. |
| **lab operator** | The person who runs a lab system and starts its attacks. Never Bounded Response. |

In a sentence, an agent's name comes with the word *agent*: "the Detection agent raises a flag".
Headings, tables, diagrams and labels use the bare name: "Detection".

## The loop

An instance runs one loop. Each part of it is a **stage**.

| Stage | Who | What happens | Read more |
| --- | --- | --- | --- |
| **Attach** | The `attach` command | You connect a system; its instance starts to watch it. | [attach](../parts/attach.md) |
| **Map** | Mapper agent | The system's flows become a draft map. | [mapping](../parts/mapping.md) |
| **Detect** | Detection agent | Unusual activity becomes a flag. | [detection](../parts/detection.md) |
| **Investigate** | Investigation agent | Flags become a report. | [investigation](../parts/investigation.md) |
| **Respond** | Response agent | A report becomes a proposal. | [response](../parts/response.md) |
| **Judge** | Policy Gate | A proposal runs automatically, waits for you, or is refused. | [policy gate](../parts/policy-gate.md) |
| **Act** | Execution agent | A control is applied and verified, and rolled back if it fails. | [execution](../parts/execution.md) |
| **Follow up** | Investigation agent | The action's effect becomes a finding, and the loop goes on. | [follow-up](../parts/follow-up.md) |

## Systems

| Term | Meaning |
| --- | --- |
| **system** | Anything attached, or that could be. |
| **lab system** | One of ours, in the `bounded-response-docker` repository: the **warehouse lab**, the **document portal**, the **sign-in app**, the **SSH host** and the **range**. |
| **Compose project** | A system as Docker Compose names it. Used only when talking to Docker. |
| **app** | A program that doesn't serve the agent contract. |
| **agent contract** | The HTTP interface a system serves so that Bounded Response can read and control it. |
| **adapter** | A container that serves the agent contract for an app, from its output, health checks and admin calls. |
| **connector** | The code that knows one kind of system: the contract connector (any system that serves the agent contract) and the warehouse connector. |
| **override** | The Compose file Bounded Response adds to a project. The project's own files never change. |
| **run** | One life of a system, named by its run ID. A reset starts a new run. |
| **lab console** | A lab system's own page, for the lab operator (the warehouse lab's, the portal's, the range's). Bounded Response never reads it. |
| **range** | The lab system built to exercise the whole loop: a synthetic company whose console launches simulated techniques. |
| **catalogue** | The range's simulated techniques, lookalikes and entries aimed at a protected target: the lab operator's ground truth, never evidence. |
| **target** | What an action acts on: one flow, one client, one account, one host. |
| **unit** | One piece of activity a control can stop. For the warehouse lab: a flow of host, process, account and destination. |
| **synthetic**, **real** | Whether a system's data is made up (a lab, a test copy) or someone's own. Attach asks, and records the answer; with no record, only a manifest that says `"data": "synthetic"` is (D78). |
| **consent record** | `consent.json` in the private folder: each system's kind and, for a real one, its owner, what may be read and each step their consent took. Signed with the local lock's key. |

## Detection

| Term | Meaning |
| --- | --- |
| **watch** | The loop that keeps reading the system while its instance runs. |
| **scan** | One pass of the watch, every 2 seconds. |
| **event** | One thing the system says happened, in the common event format. |
| **counter** | A number the system counts up, such as requests or bytes. |
| **rule** | Reviewed data that says which events to flag. |
| **anomaly** | A counter outside its learned rate or its reviewed limit. |
| **flag** | What the Detection agent raises. It asks for an analysis; it is never proof. |
| **unusual activity** | What the Detection agent looks for, in guides. |
| **suspicious flow** | The comparison's exact term for a flow the baseline doesn't approve. Never "malicious". |
| **quiet period** | The 30 seconds without a flag before an undo is proposed. |
| **settled** | Said of flagged activity that has stopped changing, so an analysis can start. |
| **echo** | Activity that a control has already stopped. It needs no analysis. |
| **marked expected** | Said of a flag a person called normal (USE-5). It changes nothing by itself; it only leads to a suggested **exception**. |
| **incident** | One case, from its first flag to its close. Its **status** goes from Flagged to Undone. |

## Analysis

| Term | Meaning |
| --- | --- |
| **analysis** | One pass of the Investigation and Response agents over one capture. |
| **model budget** | The model calls and tokens that may be spent: an analysis's own (8 calls, 150,000 tokens), a mapping's, the watch's hourly cap, and a system's **daily model budget**, every agent's in a UTC day, whoever asked (`model_calls_per_day`, `model_tokens_per_day`). Once the day's is spent, no model is called until 00:00 UTC. |
| **capture** | The frozen set of reads an analysis uses, named by a digest. |
| **evidence** | What a capture holds and an agent cites: events, counters and records. |
| **window** | The part of a run an analysis looks at: the last 60 minutes, or fewer (`window_minutes`). A **long run** is older than its window, or longer than its system's log. |
| **report** | What the Investigation agent writes. |
| **comparison** | Trusted code's account of every option: what it would stop, and what it would cost. |
| **option** | One choice in the comparison. |
| **kind** (of an option) | What an option is, from the registry or the core, never the model: **observe** (continued monitoring, gather evidence, watch closer, wait with a deadline), **control**, **repair** or **escalate**. An observe option or escalation changes nothing in the system (D82). |
| **escalation** | The core's option that marks an incident for a person, with the reason: Bounded Response stops proposing for it, and its flags wait, until a person clears it (D82). |
| **watch closer** | The core's observe option that, for a reviewed time, lowers the flagged units' rule thresholds and shortens the scan interval; it ends by itself (D82). |
| **scope** | How much one control covers, where a system offers the same control at more than one (one flow, a whole destination). The comparison lists the narrowest first. |
| **proposal** | The option the Response agent picks. |
| **recommendation** | An option no connector can send. It is saved for you, and never sent. |
| **plan**, **step** | Two or more options applied in order; each one is a step. |
| **saved option** | An option the Response agent made, kept as a draft until you review and pin it. |
| **re-think** | A new proposal after you reject one. At most two in an incident; then Bounded Response **stops proposing** and keeps watching. |
| **flow graph** | The system's services and flows, built by trusted code. |
| **map** | The flow graph with names: which flows serve which business function. A draft, or pinned. |
| **decision** | One proposal and what came of it. Continued monitoring is one too. |
| **decision history** | The records of every decision of one system. Evidence, never authority. |
| **precedent** | A past decision close to this one, shown to you and given to the Response agent as data. |
| **cautioned** | Said of an option that was rejected, failed or was undone as wrong for the same unit: it never runs automatically until its window ends. |
| **mission** | What the system must keep doing. |
| **business function** | One named part of the mission, in a map or a manifest. |
| **business impact** | What an option would interrupt. |

## Attack knowledge

| Term | Meaning |
| --- | --- |
| **technique** | One entry of MITRE ATT&CK (what attackers do), such as `T1110` Brute Force. |
| **countermeasure** | One entry of MITRE D3FEND (what counters it), such as `D3-OTF` Outbound Traffic Filtering. |
| **vetted subset** | The ATT&CK and D3FEND entries Bounded Response reads, pinned in `reference/attack/`. |
| **tag** | A technique a reviewed rule, series or limit says a flag is consistent with. Evidence, never proof or authority. |
| **hypothesis** | A technique the Investigation agent names that no rule tagged. Evidence, shown as such. |
| **coverage** | What a system's rules can see of the vetted subset, and what its actions counter. |
| **worked-out plan** | A plan trusted code works out from the techniques seen and the operations a system declares. A suggestion: proposed, it is an own option. |

## Authority

| Term | Meaning |
| --- | --- |
| **action** | Something a system declares it can do. |
| **action request** | One exact action, target and values, as the Policy Gate judges it. |
| **request** | An action request, an undo or a repair that waits for you. |
| **inbox** | Where requests wait. |
| **approve**, **reject** | Your answer to a request. |
| **automatic** | Run without your approval, within the policy's limits. |
| **grant** | One-use permission for one exact action. Trusted code issues and uses it; a model or a browser never sees it. A **human grant** follows your approval; a **policy grant** follows the automatic checks. |
| **tier** | Who must authorize an action. It comes from the policy, never from a model. |
| **mode** | How far Bounded Response may go: **Bounded autonomy**, **Approval only** or **Observe only**. Capitalized, and bold in the docs. |
| **mode check** | The last look at the mode, just before a control is sent. |
| **standing** | Where a system stands from its consent record: the highest mode it allows. A real system's caps your mode until it has earned more (D78). |
| **drill** | Each action a real system's owner agrees to, applied and undone first on a copy of the system with synthetic data; its review names the copy (D79). |
| **observation period** | A real system's first seven days, in **Observe only**, before its review names the actions its owner agreed may change it. |
| **redaction** | Secrets, tokens and email addresses replaced by marks before a real system's evidence reaches a hosted model, a report or an export. |
| **disabled**, **enabled** | An instance that does nothing until you enable it, and one that works. |
| **protected target** | A target no action may ever touch. |

## Acting

| Term | Meaning |
| --- | --- |
| **control** | An action in effect on a target. |
| **operation** | One attempt to send an action, named by its operation ID. |
| **operations journal** | Where every operation is written before it's sent. |
| **verification** | The check, from fresh reads, that a control took effect and that the mission still holds. |
| **rollback** | The Execution agent's own reversal, when verification fails. |
| **undo** | A reversal you approve later. |
| **reversal** | The opposite action that an action declares. |
| **repair** | Restarting a failed service, after your approval. |
| **change with no undo** | A purge or a rotation (D74): it has no reversal and says why, runs only once its reversible step holds on the same target, and takes your approval and one more acknowledgement. The dashboard marks it *Permanent*. |
| **finding** | The follow-up's result, and only that: contained, continuing, or a side effect. |
| **writer lease** | What lets one instance, and no other, send operations to a system. |

## Reviewed data

| Term | Meaning |
| --- | --- |
| **manifest** | What Bounded Response knows about a system: its actions, rules, counters and wording. |
| **reference** | The reviewed records beside it: the baseline, the policy and the assets. |
| **baseline** | What is normal for the system. |
| **exception** | An exact match in a rule's reviewed `except` list: an event it names isn't flagged by that rule. Added only through the review. |
| **policy** | Which actions are allowed, which need approval, and the automatic limits. |
| **draft** | Not reviewed yet. It never counts. |
| **review** | You read a draft. |
| **pin** | Your yes records the digest of what you reviewed in a **lock**. A pinned file counts. An edited one no longer matches, and doesn't. |
| **committed lock**, **local lock** | The lock in this repository, and the one on your computer. |

## Where you see and answer it

| Term | Meaning |
| --- | --- |
| **dashboard** | One system's page. |
| **hub** | The page for every attached system: `bounded-agent dashboard`. |
| **terminal** | The `bounded-agent` command. |
| **notification** | A message by webhook, email or the desktop that something happened, with the dashboard's link (FINAL-03, D60). It only tells: it answers nothing, and carries no evidence or secret. |
| **records out** | The audit journal and each closed incident's report, sent where an organization keeps its records: a webhook, a file or syslog (FINAL-06). |
| **sign in**, **log in** | You sign in to an app; you log in to your computer. |
| **private folder** | `~/.bounded-response-conf`: settings, keys and tokens. |
| **runtime folder** | `~/.bounded-response-runtime/<system>`: the store, the journals and the log. |
| **store** | An instance's SQLite database, in its runtime folder. |
| **token** | A read token or a control token, for one system. |
| **setup check** | `bounded-agent check`: this computer. |
| **system check** | `bounded-agent verify-system`: a system against the agent contract. |

## Names that stay

These are exact names. Text uses them only as names, in `code` type or as a title.

| Name | Why it stays |
| --- | --- |
| `bounded-agent`, `bounded-response-agent` | The command, the package and the repository. |
| *agent contract*, `agent-contract-v1` | The interface's title; the lab systems hold copies of it. |
| `integrations/`, `integrations.toml`, `integration.py` | The package of connectors, and the settings file. |
| `/api/agent`, `agent.log`, `agent.token` | Routes and files. |
| `executor`, `/api/executor` | The Execution agent in code, routes and stored records. |
| `candidates`, `alternatives` | JSON keys of the comparison and of a proposal. |
| `paused`, `/api/agent/pause` | The stored state of a disabled instance, and its route. |
| `restore`, `rollback` | JSON keys and routes of undo and repair. |
| `alert` | A rule's kind in a manifest or a reference: it asks for an analysis. `info` doesn't. |
| `operator`, `autonomous` | Contract fields, and a tier's value. |
| `monitoring`, `topology` | Values and module names. |

## Retired words

Each row names a word that doesn't come back in text, and what to use. Code type and the names
above are exempt.

| Retired | Use instead |
| --- | --- |
| the agent (the whole program) | Bounded Response, or the instance |
| the Executor | the Execution agent |
| model role | agent that uses a model |
| integration | connector |
| candidate, alternative | option |
| alert | flag |
| approval queue | inbox |
| kill switch | mode check |
| containment | action, or control |
| snapshot | capture |
| tick | scan |
| stands down, stood down | stops proposing |
| thinks again | re-thinks |
| paused, resumes (an instance) | disabled, enabled |
| approval-only, observe-only, bounded-autonomy | Approval only, Observe only, Bounded autonomy |
| autonomous, autonomously | automatic, automatically |
| checked comparison | comparison |
| agent store | store |
| the application (trusted code) | trusted code |
| reporting demo, warehouse mode | nothing: both are gone |
