# Release records

What is built, section by section, and where each record is. A record says what ran, what happened and what
was found, live and offline, and keeps the words of its time. The plan these sections were built from was retired
when the repositories went public ([0017](../decisions/0017-going-public.md)); its last version is at
[its permanent address](https://github.com/andrewhe6/bounded-response-agent/blob/b35d2a705d98d3aac5260431ddcf1127fb929958/CHECKLIST.md).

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

Revision 15 (D56–D67) named its tasks by area. Each area below is built as far as its tasks are listed; [revision
15's last checklist][rev15] has them with their ticks and evidence links, and the open ones moved as revision 16 says
[below](#where-the-old-task-ids-went). Revision 16's done tasks (D68–D76) are in [its checklist before they were
taken off][rev16], with their ticks and evidence links, and the ones it finished after them (TRUST, REAL-1 and OPT;
D77–D82) are in [its last checklist][rev16-last], which revision 17 replaced (D83).

| Area | What it built | Agent pull request | Lab pull request and releases | Record |
| --- | --- | --- | --- | --- |
| SHIP. One public release | SHIP-1 to SHIP-4: section H on `main`, `range-v1.0.0`, a local release gate (D62) and `v5.0.0` | #26 (`794d17b`), #28 (`a27f7b3`) | #15 (`b30ea3a`): `range-v1.0.0` | [SHIP-v5.md](SHIP-v5.md) |
| LIVE. The live milestone | LIVE-1 to LIVE-9 and LIVE-11: every live check the built sections had left, on `v5.0.0`, and the range's presenter's script | #29 (`0bfe241`) | None | [LIVE-milestone.md](LIVE-milestone.md) |
| FIX. Gaps the live runs found | FIX-1, FIX-2 and FIX-5 to FIX-12 (D63–D65): counters on a sparse system, only its own writes left out of the scan after them, a re-think never heavier, attach's target fields, one analysis for one activity, attach again, requests that close with their incident, refusals that say why, controls through a program, an undo checked on its own | #30 (`42ebeff`) | None | [FIX-checks.md](FIX-checks.md) |
| SKILL. Skills | SKILL-1 to SKILL-6 (D66): reviewed skill files pinned by digest, a structured report and proposal, the Mapper agent's skill, playbooks by tactic, measured live | #31 (`fc9ae12`) | None | [SKILL-skills.md](SKILL-skills.md) |
| EASE. A first run in one sitting | EASE-1 to EASE-4, EASE-6 to EASE-8 and USE-1 (D67): setup and the review ask less, one yes to attach, attach ends in the review, an adapter in one confirmation, controls from `adapter.json`, and `bounded-agent demo` | #32 (`e9c801b`) | #16 (`43985b3`): the warehouse adapter's label, released in `warehouse-v3.4.0` (3.3.1 never tagged) | None yet: its live check is FINAL-12 |
| DEMO. The 10-minute demo | No checklist task: `demo.py up --fresh`, the fixes four live rehearsals found, and an approval that waits for a running analysis goes before the next one | #33 (`6111074`), #34 (`ff1bacd`) | None | [DEMO-rehearsal.md](DEMO-rehearsal.md) |
| CODE. Checks that find mistakes first | CODE-1 to CODE-5: types, branch coverage of the deciding code, the suite on Linux, and the largest modules split | #35 (`b74ae3d`) | None | [CODE-health.md](CODE-health.md) |
| SPEED. Faster detection, analysis and response | SPEED-1 to SPEED-6 (D72, D73): stage times, agent contract 1.4.0's waiting read, evidence in the first request, requests that cache, the Response agent's input ready early, a correction for a broken field, an approval at the next boundary and analyses side by side, contain first, measured live | #37 (`c0072ee`) | #17 (`62ff785`): `portal-v1.2.0`, `signin-v1.2.0`, `range-v1.1.0`, `warehouse-v3.4.0` | [SPEED-timing.md](SPEED-timing.md) |
| DASH. A dashboard that shows its work | DASH-1 to DASH-12 (D69–D71): browser checks, the agents' steps, decide once the Response agent is done, Your turn on a cleaner page, states and keys and accessibility, every action in both places, attach and review from the hub, a policy editor that only drafts; DASH-9, measured live; DASH-10, a sidebar for the dashboard and the hub; DASH-11, answers taken at once; DASH-12, a console that shows every incident, and History | #37 (`c0072ee`), #38 (`c0ccd3b`) | None | [DASH-dashboard.md](DASH-dashboard.md) |
| RUN. Weeks unattended, and an answer to every fault | RUN-1, RUN-2 and RUN-4 to RUN-6: bounded storage, upgrades that keep everything, and a tested answer to a system, a computer and a model that misbehave | #39 (`c8833fe`) | None | [FINAL-checks.md](FINAL-checks.md#a-night-recorded-final-09-2026-12-08): RUN-3's night, as FINAL-09 |
| FIX. The gaps that were left | FIX-3, FIX-4 and FIX-13 to FIX-18 (D75): a drafted comparison, targeted controls through an adapter, flags that join a waiting request, a rejection while another stage runs, its own control events left out, activity beside a waiting undo, one owner for an undo's proposal, and the map's labels | #40 (`6d73dc7`) | None | [FIX-gaps.md](FIX-gaps.md) |
| USE. Everyday use | USE-2 to USE-6 (D76): why an instance isn't acting, incident reports, recipes for well-known apps, flags marked expected, and trends | #41 (`7a9a719`) | None | [USE-everyday.md](USE-everyday.md) |
| TRUST. Operators, and releases you can check | TRUST-1 to TRUST-3 (D77): operators with roles, signed in on every dashboard and the hub and named in every record; a bill of materials from the lock, an audit that holds a release for a fixable vulnerability, and releases signed with Person A's key, checked by the installers before they install (key `ed25519:916bdb6a5e6fdc2a`) | #42 (`de35575`) | None | [TRUST-checks.md](TRUST-checks.md) |
| REAL. The safeguards for real systems | **Untested on a real system** (offline suite only). REAL-1 (D78): attach asks whether a system's data is synthetic or real and records a real system's owner's consent, signed; a real system observes for seven days, then needs approval for the actions its owner agreed to, and runs a kind automatically only after its own opt-in, under stricter limits; its evidence reaches a hosted model aliased and redacted; the safety boundaries rewritten | #43 (`32c6a21`) | None | [REAL-safeguards.md](REAL-safeguards.md) |
| REAL. Real systems, target by target | **Untested on a real system** (offline suite only). REAL-2 to REAL-6 (D79): a drill on a synthetic copy before a real system's review, a control a system dropped named and never resent, a host helper (one nftables set), the instance on a remote host behind a tunnel, and a Kubernetes helper (a NetworkPolicy and a scale to zero); built and tested offline; one drill is FINAL-10, and the rest are retired, the targets offered as experimental (D84) | #44 (`12dd352`) | None | [REAL-targets.md](REAL-targets.md) |
| OPT. More options | OPT-1 to OPT-7 (D74, D80–D82): option kinds and the core's choices that change nothing (gather evidence, watch closer, wait, escalate); the narrowest scope first; container-level controls; more lab controls, flow rate limits that may run automatically, and changes with no undo (agent contract 1.5.0) | #45 (`b99f291`) | #18 (`7032ba1`), #19 (`d23e786`): `warehouse-v3.5.0`, `portal-v1.3.0`, `signin-v1.3.0`, `signin-v1.3.1`, `range-v1.2.0`, `range-v1.2.1` | [OPT-options.md](OPT-options.md) |
| FINAL. A finished product | Revision 17 (D83–D86), as far as built: a day's model budget (FINAL-02), setup's choice of model and the model checked through the team's gateway (FINAL-01, still open), notifications (FINAL-03), the watcher watched (FINAL-04), the model's pick kept (FINAL-05), records out (FINAL-06), real systems said to be experimental (FINAL-07), a security review (FINAL-08), a night recorded (FINAL-09) and the docs made current (FINAL-11) | #46 (`50bdf4f`), #47 | #20: the lab's docs, and its retired orders platform removed | [FINAL-checks.md](FINAL-checks.md) |

## Releases

| Version | Where | State |
| --- | --- | --- |
| `v1.0.0` | Section M | Tagged and released |
| `v2.0.0` | Would have been section N's merge, `06acdc9` | Never tagged (D57) |
| `v3.0.0` | Would have been section O's, after its live checks | Never tagged (D57) |
| `v4.0.0` | Would have been section X's merge, `a1bfabd` | Never tagged (D57). The version in the code is still `4.0.0` |
| `v5.0.0` | `main`, with sections N to H | Tagged and released by task SHIP-4: [SHIP-v5.md](SHIP-v5.md) |
| `v6.0.0` | `main`, with every area since `v5.0.0` (D90) | Prepared; its tag and release are the maintainer's steps: [FINAL-v6.md](FINAL-v6.md) |

Nothing is published to a registry (D24). The lab's releases are listed in its repository, one changelog per app.

## Where the old task IDs went

Revision 17 (D83) kept only what a publishable product needs and nothing that runs for more than a day, and named
the open work FINAL-01 to FINAL-15, in priority order. When the repositories went public (D87), the FINAL tasks not
done were dropped: FINAL-01's runs on OpenAI's own API and on a local server, FINAL-10, FINAL-12, FINAL-13 and
FINAL-15 ([what `v6.0.0` didn't check](FINAL-v6.md#not-checked)). [Revision 16's last checklist][rev16-last] has the old tasks as
they were written.

| Old ID | New ID |
| --- | --- |
| MODEL-1, MODEL-3 (three clients, and which models are good enough) | FINAL-01: the checked model by default, and a local server through the gateway choice; no new client (D85) |
| MODEL-2 | FINAL-02, the daily budget; the choice of model is FINAL-01's |
| OUT-1, OUT-2, OUT-3 | FINAL-03 (a webhook, email and the desktop), FINAL-04, FINAL-06 |
| RUN-3 (24 hours, then a week) | FINAL-09, a night of at most 12 hours |
| REAL-2 (live on an owner's app) | FINAL-10, one drill on a copy |
| REAL-3 to REAL-6 (their drills and live checks) | Retired: real systems are offered as experimental (FINAL-07, D84) |
| LIVE-10 | Closed on the offline tests |
| LIVE-12 | FINAL-12, with an upgrade over `v5.0.0` and Linux |
| LIVE-13 | Retired |
| SHIP-5 (the repositories public) | Off the list: Person A's step after `v6.0.0` (D86) |
| SHIP-6 | FINAL-15 |
| SHIP-7 (`warehouse-v3.3.1`'s tag) | Closed: `warehouse-v3.4.0` and later carry the label |
| SHIP-8 | FINAL-14, `v6.0.0` |
| CAMP-1 to CAMP-5, GRADE-1 to GRADE-6 | Retired (D83) |
| New in revision 17 | FINAL-05, FINAL-07, FINAL-08, FINAL-11, FINAL-13 |

Revision 16 (D68) took the done tasks off the checklist (the areas above list them) and merged areas: a task that
moved to another area took that area's next number. [Revision 15's last checklist][rev15] has the old tasks as they
were written.

| Old ID | New ID |
| --- | --- |
| EASE-5 (the adapter's label; its tag left) | SHIP-7 |
| EASE-9 (the first run, live) | LIVE-12 |
| SKILL-7 (steady picks) | LIVE-13; a wording change it calls for becomes a FIX task |
| FAULT-1, FAULT-2, FAULT-3 | RUN-4, RUN-5, RUN-6 |
| USE-7, USE-8 | DASH-7, DASH-8 |
| NOTIFY-1, NOTIFY-2, EXPORT-1 | OUT-1, OUT-2, OUT-3 |
| TEAM-1, SIGN-1, SIGN-2 | TRUST-1, TRUST-2, TRUST-3 |
| TRAFFIC-1, TRAFFIC-2, TRAFFIC-3 | GRADE-4, GRADE-5, GRADE-6 |
| The range demo's rejection with no re-think (2026-12-01) | FIX-14 |
| [The demo record's "Found, and left"](DEMO-rehearsal.md#found-and-left) | FIX-15 to FIX-18; its refused replies, SPEED-3d |
| New in revision 16 | SHIP-8, SPEED-1 to SPEED-6, DASH-1 to DASH-6 and DASH-9 |

Every other open task kept its ID. On 2026-12-05 the tasks revision 16 finished were taken off the checklist (the
areas above list them); none moved. Revision 15 (D57) gave every open task a new ID: its area and a number, which it
keeps when it moves between tiers. [Revision 14's checklist][rev14] has the old tasks as they were written.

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
(`LIVE-milestone.md`, `CODE-health.md`), and `SHIP-v5.md` for the release. RC keeps its name. DEMO, which had no
checklist area, follows the same rule.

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
[rev15]: https://github.com/andrewhe6/bounded-response-agent/blob/b74ae3de4034555f140cf1765f1b2cd47aa19d94/CHECKLIST.md
[rev16]: https://github.com/andrewhe6/bounded-response-agent/blob/7a9a719a4a3e5eff78bdd7993074d8aabff85f24/CHECKLIST.md
[rev16-last]: https://github.com/andrewhe6/bounded-response-agent/blob/b99f2918de4ad8b8e35e23c0373a881121458cfc/CHECKLIST.md
[warehouse-v1]: https://github.com/andrewhe6/bounded-response-agent/tree/d6e07a28157fa9be9e29ba18003ec03387ea7878/docs/contracts/warehouse-v1
[orders-v1]: https://github.com/andrewhe6/bounded-response-agent/tree/d6e07a28157fa9be9e29ba18003ec03387ea7878/docs/contracts/orders-v1
