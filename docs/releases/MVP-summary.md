# Bounded Response Agent MVP

Bounded Response Agent is an educational security response demo. Operators trigger synthetic attacks in a Docker warehouse and use the agent dashboard to review, approve and verify responses inside the lab.

## What the project does

- **Runs a working warehouse simulation.** Seven services model two order intake lanes, a backup station, inventory, label sync, archive reconciliation and reporting. Routine traffic starts at boot. Operators can trigger suspicious uploads, an approved bulk upload, a control change outside the agent or an order service fault.
- **Investigates and compares six responses.** The watch checks the lab while the dashboard is open. Monitor assesses flagged activity and Decision compares continued monitoring, a flow restriction, a destination block, an account disable, a move to backup and workstation isolation. Proposals cite evidence and describe effects on business operations. Isolation requires verified backup intake first.
- **Limits and verifies execution.** A pinned policy and deterministic checks govern the Executor. Only the narrow `warehouse-helper` archive flow restriction can run under bounded autonomy. Operators can switch autonomy off. Other forward controls, operator-requested undos and order service repairs need exact approval. Every execution uses a one-use grant held by the server. Fresh probes check control effect and order health separately, and failed verification triggers rollback.
- **Makes each step inspectable.** The dashboard shows the next action, warehouse map and result, with Activity, Incidents, Evidence, Audit and Model use tabs. SQLite preserves incident timelines, watch progress, settings and usage records. MCP separates read-only evidence from approval and control operations.

## What merged

| Pull request | Changes |
| --- | --- |
| [Agent MVP and final polish #13](https://github.com/andrewhe6/bounded-response-agent/pull/13) | Retired the old reporting demo, split the web server by stage, added SQLite and incident APIs, and pinned warehouse contract 3. Added baseline-based detection, flow and business impact comparison, bounded autonomy, and the two-step backup and isolation flow. Rebuilt the dashboard and added the launcher, setup checks, documentation and evaluation matrix. The final polish added automatic port selection for both browser interfaces, put review actions first, made technical details expandable, kept flagged paths visible during analysis, and simplified log messages. It also retired the hourly model-call cap while retaining per-analysis limits and model usage history. |
| [Warehouse MVP #8](https://github.com/andrewhe6/bounded-response-docker/pull/8) | Shipped warehouse contract 3.0.0 and the seven-service lab. Added automatic startup, routine traffic counters at `/components`, new attack variants and telemetry, and a separate loopback console and CLI controls for operators. Updated contract examples and expanded verification. |
| [Warehouse console polish #9](https://github.com/andrewhe6/bounded-response-docker/pull/9) | Put attack triggers, lab status and the action journal first. Moved advanced controls and the event feed under **More** and added an empty favicon response. The console polish is on `main`, while the agent's quick start pins the earlier `warehouse-v3.0.0` tag. |

Both repositories replaced GitHub Actions with local checks. The merged agent passed 988 offline tests. The warehouse verifier passed 18 groups each in Docker, in local processes and in-process. The separate `orders/` stretch app remains a PostgreSQL and health API skeleton. See the [demo walkthrough](../demo-script.md), [live verification record](MVP.md) and [setup instructions](../../README.md) for details.
