# Release records

What is built, section by section, and where each record is. A record says what ran, what happened and what
was found, live and offline, and keeps the words of its time. [CHECKLIST.md](../../CHECKLIST.md) lists only
open work.

## Sections

Each section was built on its own branch and merged in the agent pull requests named here. Its full task list,
with its ticks and evidence links, is in the checklist it merged with.

| Section | What it built | Agent pull request | Lab pull request and releases | Record |
| --- | --- | --- | --- | --- |
| RC. Course deliverable | Revisions 1–4, tasks P0–P2 and C1–C7: the course description's six alternatives compared in the warehouse lab, each executable one run only after an exact approval, verified and rolled back when verification fails; an approved rollback; every MCP tool the description lists ([the coverage tables][rev7-coverage]) | #12 | #1–#7: `warehouse-v1.0.0` to `warehouse-v2.2.0` | [RC.md](RC.md) |
| M. MVP | Revision 5: a living lab (lab contract 3.0.0), bounded autonomy for one control, SQLite state and incidents, and an operator console ([the demo matrix][rev7-m]) | #13, #14; tagged `v1.0.0` | #8, #9: `warehouse-v3.0.0` | [M-mvp.md](M-mvp.md) |
| N. Product | Revision 6: the connector core with the warehouse as its first connector, reviewed rules and learned anomalies (`/metrics`, lab contract 3.1.0), three modes, the operations journal and writer lease, the headless watch and the `bra` command ([the demo rows][rev7-n]) | #15 (`06acdc9`) | #10: `warehouse-v3.1.0` | [N-product.md](N-product.md) |
| O. Connectable systems | Revision 7: agent contract 1.0.0 and its kit; the contract connector, configured by reviewed manifests; declarative detection, comparison and verification; two control transports; read-only container counters; conformance checks; onboarding; bounded autonomy by kind; the document portal; the warehouse through its adapter ([the tasks][rev7-o]) | #16 (`053760a`) | #11 (`7ec52a7`): `portal-v1.0.0`, `warehouse-v3.2.0` | None of its own: most of its live rows ran with section Q ([Q-attach.md](Q-attach.md)); LIVE-9 is the rest |
| S. The Mapper | Revision 8: the flow graph, the Mapper agent, draft and pinned maps, caution before review, and drift | #18 (`caea488`) | None | [S-mapper.md](S-mapper.md) |
| Q. Attach to any system | Revisions 8–12: install like a program; attach with one command, natively or through an adapter; review and a local lock; agent contract 1.1.0 and 1.2.0; one event format, the Detection, Investigation and Response agents, the Policy Gate and the inbox; own options and plans; the sign-in app and the SSH host; answers from the terminal and the hub; disable and enable; the Mapper at attach, re-thinks and follow-ups ([the tasks][q-full]) | #19 (`caee620`) | #12 (`6c8db2e`): `signin-v1.0.0`, `authlog-v1.0.0` | [Q-attach.md](Q-attach.md) |
| X. The cleanup | D42, D45: one glossary, used everywhere; one index and one doc for each part of the loop; dead code removed; LF endings and ruff; tests by area; what a review of every doc found, fixed, long runs included ([the tasks][x-full]) | #20 (`a1bfabd`) | None | [X-cleanup.md](X-cleanup.md) |
| Z. Reliability | D46–D48: every flag ends in an analysis, a proposal or a line that says why; trusted code answers a reply that can't be used, for approval; one Policy Gate for every request; a model that can't be reached is tried again; everything a dashboard does works from the terminal; `/mcp` needs a token; each control in effect can be undone; the rest of a long run ([the tasks][z-full]) | #21 (`7bb63ee`) | None | [Z-reliability.md](Z-reliability.md) |
| U. Decision history | D30, D49: a record of every decision and what came of it; precedents shown and given to the Response agent as data; an option that went wrong waits for a person on that unit for a day; policy suggestions a person reviews; replay and a scorecard ([the tasks][u-full]) | #22 (`1e07f57`) | None | [U-history.md](U-history.md), [the scorecard](../evaluation/scorecard.md) |
| T. Attack knowledge | D29, D50–D52: a vetted, pinned subset of ATT&CK 20.1 and D3FEND 1.6.0; every rule, series and limit tagged; a coverage page per system; standard rules S2–S4; the Investigation agent's hypotheses; what each option counters; plans trusted code works out; D3FEND recommendations; agent contract 1.3.0's four kinds ([the tasks][t-full]) | #23 (`e05d720`) | #13 (`f6e02a4`): `signin-v1.1.0`, `portal-v1.1.0`, `warehouse-v3.3.0` | [T-techniques.md](T-techniques.md) |
| L. The attack range | D54, D55: a fifth lab system whose console launches any of 58 simulated techniques, a random one or several at once, with lookalikes, protected targets and faults; its reviewed manifest; its matrix ([the tasks][l-full]) | #24 (`9ff44e5`) | #14 (`ae9df40`), #15 (`b30ea3a`): `range-v1.0.0` | [L-range.md](L-range.md) |
| H. Hardening | D53: prompt injection measured, what reaches the model said plainly (and aliases as a choice), a hashed dependency lock installed and audited, and chained journals and decision history ([the tasks][h-full]) | #25 (merged into `range`), #26 (to `main`) | None | [H-hardening.md](H-hardening.md) |

## Releases

| Version | Where | State |
| --- | --- | --- |
| `v1.0.0` | Section M | Tagged and released |
| `v2.0.0` | Would have been section N's merge, `06acdc9` | Never tagged (D57) |
| `v3.0.0` | Would have been section O's, after its live checks | Never tagged (D57) |
| `v4.0.0` | Would have been section X's merge, `a1bfabd` | Never tagged (D57). The version in the code is still `4.0.0` |
| `v5.0.0` | `main`, with sections N to H | Tagged and released by task SHIP-4: [SHIP-v5.md](SHIP-v5.md) |

Nothing is published to a registry (D24). The lab's releases are listed in its repository, one changelog per app.

## Where the old task IDs went

Revision 15 (D57) gave every open task a new ID: its area and a number, which it keeps when it moves between
tiers. [Revision 14's checklist][rev14] has the old tasks as they were written.

| Old ID | New ID |
| --- | --- |
| O19 (section O's live checks) | LIVE-9 (the warehouse through its adapter). Its other rows ran live with section Q: the portal's rows, two instances side by side and a restart reconciled ([Q-attach.md](Q-attach.md)) |
| O's tags (`v2.0.0`, `v3.0.0`); Q1b and Q6 (`v4.0.0`) | Never tagged (D57) |
| Q's done-when: someone outside the team installs and attaches | SHIP-6 |
| Q's done-when: the sign-in demo live | LIVE-10 |
| Z, U and T's release (`v5.0.0`) | SHIP-4 |
| L5 (`range-v1.0.0`) | SHIP-2 |
| H1–H5 | Built; SHIP-1 brings them to `main`, and LIVE-8 is their live re-check |
| K1, K2, K3, K4, K5 | CODE-1, CODE-2, CODE-3, CODE-4, CODE-5 |
| V1, V2, V3, V4, V5, V6 | OPT-1, OPT-2, OPT-3, OPT-4, OPT-5, OPT-6 |
| V7 | FIX-4 |
| W1–W7 (the orders platform) | Retired (D57): the range exercises the whole loop |
| Y1, Y2, Y3, Y4 | USE-1, USE-4, USE-2, USE-3 |
| Y5 | MODEL-2 |
| Y6 | RUN-1 (bounded storage), RUN-2 (upgrades) |
| Y7 | The docs part of each task |
| Y8, Y9, Y13 | FIX-3, FIX-2, FIX-1 |
| Y10 | Done in section T |
| Y11, Y12 | USE-5, USE-6 |
| E1–E5 | CAMP-1 to CAMP-5 |
| F1–F3 | TRAFFIC-1 to TRAFFIC-3 |
| J1–J3 | GRADE-1 to GRADE-3 |
| Left for a person | LIVE-1 to LIVE-8, SHIP-2, SHIP-6 |
| Person B's confirmation of D25–D37, D42 and D43 | Retired (D56) |

## Naming

A section's record is `<section>-<topic>.md`, and so is a new one: `<area>-<topic>.md` for a checklist area
(`LIVE-milestone.md`, `CODE-health.md`), and `SHIP-v5.md` for the release. RC keeps its name.

Removed from the docs, and kept in git: the warehouse lab's superseded contract v1 ([at the last commit that had
it][warehouse-v1]) and the orders platform's revision 3 draft ([at the same commit][orders-v1]).

[rev7-coverage]: https://github.com/andrewhe6/bounded-response-agent/blob/053760a535d6e67d204eb9e0458b2e7701b3d830/CHECKLIST.md#course-description-coverage
[rev7-m]: https://github.com/andrewhe6/bounded-response-agent/blob/053760a535d6e67d204eb9e0458b2e7701b3d830/CHECKLIST.md#m-mvp
[rev7-n]: https://github.com/andrewhe6/bounded-response-agent/blob/053760a535d6e67d204eb9e0458b2e7701b3d830/CHECKLIST.md#n-product
[rev7-o]: https://github.com/andrewhe6/bounded-response-agent/blob/053760a535d6e67d204eb9e0458b2e7701b3d830/CHECKLIST.md#o-connectable-systems
[q-full]: https://github.com/andrewhe6/bounded-response-agent/blob/caee6209f005a18dd9ab6df415cb431c512e758d/CHECKLIST.md#q-attach-to-any-system
[x-full]: https://github.com/andrewhe6/bounded-response-agent/blob/a1bfabdb8bf8a72bb5793864ae1ab9d4dcfd2057/CHECKLIST.md#x-clean-up-the-repository
[z-full]: https://github.com/andrewhe6/bounded-response-agent/blob/75f6757f236ea69f19c34cef3989dd37a38e1d82/CHECKLIST.md#z-reliability-and-safety-gaps
[u-full]: https://github.com/andrewhe6/bounded-response-agent/blob/1e07f575f2eb057d5e96fc7b9cd54d312391189d/CHECKLIST.md#u-decision-history
[t-full]: https://github.com/andrewhe6/bounded-response-agent/blob/dbfa3b1dfbe9a0303af82fe0ad33c7e2c8987134/CHECKLIST.md#t-attack-knowledge
[l-full]: https://github.com/andrewhe6/bounded-response-agent/blob/9ff44e586106cb6382af865c45a63b16ce513825/CHECKLIST.md#l-the-attack-range
[h-full]: https://github.com/andrewhe6/bounded-response-agent/blob/d6e07a28157fa9be9e29ba18003ec03387ea7878/CHECKLIST.md#h-hardening
[rev14]: https://github.com/andrewhe6/bounded-response-agent/blob/d6e07a28157fa9be9e29ba18003ec03387ea7878/CHECKLIST.md
[warehouse-v1]: https://github.com/andrewhe6/bounded-response-agent/tree/d6e07a28157fa9be9e29ba18003ec03387ea7878/docs/contracts/warehouse-v1
[orders-v1]: https://github.com/andrewhe6/bounded-response-agent/tree/d6e07a28157fa9be9e29ba18003ec03387ea7878/docs/contracts/orders-v1
