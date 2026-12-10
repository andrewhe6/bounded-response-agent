# Documentation

Start with the [README](../README.md). Every word used here is in the
[glossary](reference/glossary.md).

## Start here

| Doc | For |
| --- | --- |
| [User guide](../GUIDE.md) | Reproduce the warehouse demo from scratch: what to install, configure, run and expect, and what to do when it fails |
| [Software design](../DESIGN.md) | For a developer: the architecture, one request traced through the code, the MCP tools, the design choices and the testing |
| [Install](guides/install.md) | Install, upgrade and uninstall Bounded Response |
| [Attach a system](guides/attach.md) | Connect a system, review it, and let Bounded Response act |
| [Everyday use](guides/everyday.md) | Why an instance isn't acting, incident reports, flags marked expected, and trends |
| [Real systems](guides/real-systems.md) | The owner's consent, a drill on a copy, the observation period, and each kind of real target |
| [More than one operator](guides/operators.md) | Operators, their roles, sign-in, and reaching a page through an SSH tunnel |
| [Demos](guides/demo.md) | The sign-in app, the warehouse lab (and how to present it) and the document portal |
| [The range](guides/range.md) | Try every part of the loop on one lab system, with any simulated technique |

## How it works

[Architecture](architecture.md) is the overview. Then one doc for each part:

| Part | What it answers |
| --- | --- |
| [Attach](parts/attach.md) | How does a system connect? |
| [Mapping](parts/mapping.md) | How does it learn which flows matter? |
| [Detection](parts/detection.md) | How is unusual activity noticed? |
| [Investigation](parts/investigation.md) | What happened, and to what? |
| [Response](parts/response.md) | Which option is the least disruptive? |
| [Attack knowledge](parts/attack-knowledge.md) | What could it be, and what counters it? |
| [Policy Gate](parts/policy-gate.md) | May it run, and who decides? |
| [Execution](parts/execution.md) | How is a control applied and proven? |
| [Follow-up](parts/follow-up.md) | Did it work? |
| [Answering requests](parts/answering-requests.md) | How do you approve, reject and undo? |
| [Modes and safety](parts/modes-and-safety.md) | How far may it go? |
| [Decision history](parts/decision-history.md) | What came of it before? |
| [Storage](parts/storage.md) | What does it remember? |

## Reference

| Doc | What is in it |
| --- | --- |
| [Glossary](reference/glossary.md) | Every term, and the words that are retired |
| [Commands](reference/commands.md) | Every `bounded-agent` command |
| [Every action in both places](reference/places.md) | Each command's dashboard or hub control, and its route |
| [Settings](reference/settings.md) | Every setting, file, folder and port |
| [API](reference/api.md) | The dashboard's local API and the MCP tools |
| [Layout](reference/layout.md) | Every module in the repository |
| [Connectors](reference/connectors.md) | How a system is reached, and how to add a connector |
| [Agent contract](contracts/agent-contract-v1/README.md) | What a system serves, and its [schemas](contracts/agent-contract-v1/schemas/) |
| [Adapter template](../templates/adapter/README.md) | Serve the contract for an app |
| [Action catalog](reference/action-catalog.md) | Every action, its tier and its business impact |
| [Policy and model budget](reference/policy.md) | What a reviewed policy may set, how it is pinned and changed, and every cap on model use |
| [Notifications](reference/notifications.md) | What an instance tells a person who isn't watching, by webhook, email or the desktop, and how a receiver checks a webhook's signature |
| [Records out](reference/records-out.md) | The audit journal and closed incidents' reports, sent to a webhook (Splunk, Elastic), a file or syslog, at least once, and how a receiver checks their chain |
| [Threat model](reference/threat-model.md) | What could go wrong, and what stops it |
| [What the model sees](reference/model-inputs.md) | The fields each agent sends to the model's provider, and what never leaves |
| [Making a release](reference/releasing.md) | The release key, the gate, a release's signed files, the bill of materials and the audit |

## Systems

[Warehouse lab](systems/warehouse.md) · [Document portal](systems/portal.md) ·
[Sign-in app and SSH host](systems/signin.md) · [Range](systems/range.md) ·
[Reviewed manifests](../manifests/README.md) ·
[Technique coverage](systems/coverage.md)

## Evaluation

- [The scorecard](evaluation/scorecard.md): decisions with and without precedents, and prompt injection
