# OPT: more options

Revision 16's OPT tasks, OPT-1 to OPT-7, built on branch `opt` in both repositories, one commit each, after decisions
D74 ([0009](../decisions/0009-permanent-changes.md)) and D80 to D82 ([0015](../decisions/0015-more-options.md)) were
recorded. Each section says what was missing, what changed and what checks it.

## Option kinds (OPT-1, 2026-12-06)

**What was missing.** The comparison offered continued monitoring and each system's controls, nothing between.

**What changed.** `product/option_kinds.py` gives every option one of four kinds (observe, control, repair, escalate)
and adds the core's own: gather evidence, watch closer, wait for evidence and escalate (D82). An option may carry a
scope and a duration. Its tier still comes from the pinned policy. The Proposal card shows each option's kind.

**Checks.** `tests/core/test_option_kinds.py`, and the cards in `tests/js/dashboard.test.mjs`.

## Choices that change nothing (OPT-5) and the scope of a response (OPT-4)

**What changed.** The four core choices run at once when picked, within the pinned policy's `observe_limits`, with no
grant (`product/watch_observe.py`, `webapp/observe.py`). A manifest names each control's `scope` and the narrower one it
widens (`same_as`), and the comparison lists the narrowest first.

## Container-level controls (OPT-3)

**What changed.** `integrations/contract/containers.py`: disconnect one service from one network, pause it, and restart
it as a repair, only on the one service a pinned manifest of a synthetic system names and its Compose file labels; fixed
`docker` argument lists on this computer's engine; verified and reconciled by `docker inspect` (D80). The warehouse's
`workstation` and the range's restart are opted in. T33.

## Changes with no undo (OPT-7)

**What changed.** Agent contract 1.5.0 lets a forward action have no reversal, with its reason and the reversible step
that must hold first (D74). In the core: never automatic, contain first, trusted code's pick or a saved option's step,
never on a real system, ranked last, and one more acknowledgement wherever it is approved (the server answers 409
without it). The labs' MINOR releases (lab pull request #18) added `wipe_staged_export` (warehouse 3.5.0),
`purge_quarantined_file` and `rotate_key` (portal 1.3.0, range 1.2.0) and `purge_sessions` (sign-in 1.3.0, range
1.2.0). T77.

## More lab controls (OPT-2, 2026-12-07)

**What was missing.** The warehouse answered a staged export or a drop only with the whole destination or the account,
and the portal had no lighter answer to a leaked share link or a burst to the partner.

**What changed.** The labs (pull request #18, then #19 for the sign-in app's and the range's `/capabilities`) were
vendored again at `warehouse-v3.5.0`, `portal-v1.3.0`, `signin-v1.3.1` and `range-v1.2.1`.

- **Warehouse, through its adapter.** `rate_limit_flow` (automatic, D81), `quarantine_export`, `end_sessions` and
  `wipe_staged_export`. The warehouse connector keeps the course's six (`CONTRACT_ONLY` in
  `integrations/warehouse/actions.py`); its policy lists the new names, re-pinned
  (`d122610d…`, decision 0002's twelfth amendment). Through the adapter the stager is answered with
  `quarantine_export` and the drop with `end_sessions`.
- **Portal.** `rate_limit_partner_sync` (automatic for 300 seconds, D81), `suspend_share_link`, and the two with no undo.
  A row, PRT-10 (`link-leak`), answered with `suspend_share_link` after approval.
- **Two manifest keys.** `duration_seconds` names the time an exact control is held; it is pinned, matched against
  what the system declares, sent on every apply, and judged by the gate's automatic and hard limits.
  `target_when` says which flagged events may name a targeted control's target, so a tainted upload never aims a
  share-link suspension (PRT-08 stays `quarantine_document`).
- **A system's own end of a timed control isn't an outside change.** The warehouse gateway's lift and the portal kit's
  expiry are rule exceptions to R5 and P5, in the manifests and the reviewed baselines.
- **Ties keep one rank.** With a pinned map that agrees with the manifest, ranks no longer change, and options of the
  same cost share one (`product/comparison.py`).

**Checks.** `tests/contract/test_more_controls.py`, `tests/systems/test_portal.py` (PRT-10, PRT-08, the purge, the
partner rate limit and its expiry), `tests/warehouse/test_warehouse_through_contract.py` (MX-05 and MX-06 through the
adapter, the gateway's lift, the wipe with and without its acknowledgement), the scorecard's rows, and two browser
checks: a purge waiting for its step and its tick, and an escalation cleared from the page.

## Threats, docs and verification (OPT-6, 2026-12-07)

**What changed.** T32 (a wider catalog widens what a wrong approval can do) joins T33 and T77 in the
[threat model](../reference/threat-model.md); the [action catalog](../reference/action-catalog.md), the system docs,
decision 0002, the [demo guide](../guides/demo.md) and `AGENTS.md`'s list of automatic actions name the new controls.

**Offline.** The suite with nothing deselected, ruff, the types (strict for the gate) and branch coverage (every
deciding line and branch, the gate's 104 of 104).

**The labs' checks**, at the tags above, on 2026-12-07:

| Lab | `--in-process` | `--local` | Docker |
| --- | --- | --- | --- |
| Warehouse | Passed | Passed | Passed (with the adapter's profile) |
| Portal | Passed | Passed | Passed; the sync worker's failure and the examples are skipped in a container, as always |
| Sign-in app | Passed | Passed | Passed; control checks skipped with no provisioned identity |
| Range | Passed | Passed | Passed; control checks skipped with no provisioned identity |

## Live verification

The scorecard, live, 2026-12-07: `dev/scorecard.py --live --cap 20 --rows MX-05,MX-06,PRT-08,PRT-10`, model
`gpt-6-luna`. **18 of the 20 calls** (of the area's cap of 60), 280,206 tokens. Each row ran once on its vendored lab
in process with scripted models; the live model then read its frozen capture, once for the Investigation agent and
twice for the Response agent, without the other rows' records as precedents and with them. No running instance's
request was approved: what the card applies runs on the vendored labs, as in the offline suite.

| Row | Investigation | Without precedents | With precedents | Precedents given |
| --- | --- | --- | --- | --- |
| MX-05 | needs_review | quarantine_export, approval, verified | quarantine_export, approval, verified | 1 |
| MX-06 | needs_review | end_sessions, approval, verified; trusted code's pick | end_sessions, approval, verified | 1 |
| PRT-08 | needs_review | quarantine_document, approval, verified | quarantine_document, approval, verified | 0 |
| PRT-10 | needs_review | suspend_share_link, approval, verified | suspend_share_link, approval, verified | 0 |

All eight decisions were the answer key's, each waiting for a person, none unnecessary, missed or duplicated.

- **The model picked the narrower controls.** Through the adapter it chose quarantining the export and ending the
  account's sessions on one workstation over the whole destination or the account, and on the portal it suspended the
  leaked link, while a tainted upload still got the document's quarantine (`target_when`).
- **MX-06 without precedents is trusted code's.** The Response agent's reply listed more than eight
  `open_questions`, which the reply's check refuses; trusted code proposed the same `end_sessions` for approval (D46).
  A reply-format failure older than this area; it changed no answer here.

Left open: the dashboard's own approvals of the new controls on the Docker labs (the purge's acknowledgement, the
gateway's five-minute lift seen live) wait for Person A in the dashboard; they are not counted here.
