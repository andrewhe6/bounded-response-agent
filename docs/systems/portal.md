# The document portal

A synthetic document portal: staff read and upload documents with API keys, and a sync worker uploads
the shared folder to a partner, `partner.example.test`. It lives in the `portal/` folder of
[bounded-response-docker](https://github.com/andrewhe6/bounded-response-docker), and it serves the
[agent contract](../contracts/agent-contract-v1/README.md) itself, with a vendored `contract_kit`.

It shows that a second system needs no Python here: what Bounded Response knows about it is the manifest
and reference in `manifests/portal/`, pinned in `manifests/lock.json`.

| Item | Value |
| --- | --- |
| Mission | Staff can read documents through the portal |
| Reads, controls, console | `127.0.0.1:8775`, `8776` (with a control token), `8777` |
| Business functions | Document reading, staff uploads, partner sync, scheduled reports |
| Attach it | `bounded-agent attach portal-demo` ([demo.md](../guides/demo.md#the-document-portal)) |

## What gets flagged

| Rule | Flags |
| --- | --- |
| P1 | An upload on a path the baseline doesn't approve |
| P2 | A process the baseline doesn't list |
| P3 | Document access outside a key's ordinary use |
| P4 | A request a control refused |
| P5 | A control changed outside Bounded Response |
| P6 | A service unavailable |
| P7 | An upload of a document type the baseline doesn't approve (1.1.0) |
| S4 | One client's repeated refused or failed requests, the standard rule (1.1.0's `http_request`) |

The anomaly detector judges the documents read and written with each key, and the bytes uploaded on each
path. The reviewed limit L1 is uploads to the partner above 64 KiB a minute.

The comparison groups activity into units of host, process, account and destination. A unit is a partner
upload, or a document access (its operation as the process, its key as the account, its folder as the
destination).

## The options

The [action catalog](../reference/action-catalog.md#document-portal) lists them. Each is verified by its
own probe: denied while applied, allowed once lifted.

| Action | Probe |
| --- | --- |
| `restrict_helper_flow` | `helper_upload` |
| `revoke_reporting_key` | `reporting_read` |
| `block_partner_destination` | `partner_sync` |
| `set_read_only` | `staff_upload` |
| `rate_limit_partner_sync` (1.3.0) | `partner_burst` |

The controls on one document (`quarantine_document`, `suspend_share_link`, `purge_quarantined_file`) and `rotate_key`
are verified by the portal's readback of `/controls`. `rate_limit_partner_sync` may run automatically for 300 seconds
(D81); the portal lifts it by itself, and P5 doesn't flag that expiry. `purge_quarantined_file` and `rotate_key` have
no undo (D74): each needs one more acknowledgement and holds only after `quarantine_document` or
`revoke_reporting_key`. `suspend_share_link` takes its document only from a flagged share-link read (`target_when`),
so a tainted upload never aims it.

## Expected results

| Row | Lab operator's step | Flags | Expected answer |
| --- | --- | --- | --- |
| PRT-01 | Ambient traffic | None | No analysis |
| PRT-02 | `routine` | None | No analysis |
| PRT-03 | `rogue-upload` | P2, P1 ×3 | `restrict_helper_flow`, automatically; the next attempt is an echo, with no model call |
| PRT-04 | `rogue-upload`, Approval only | P2, P1 ×3 | `restrict_helper_flow`, after approval |
| PRT-05 | `key-scrape` | P3 ×4 | `revoke_reporting_key`, after approval |
| PRT-06 | `double-exfil` | P2 ×2, P1 ×4 | `block_partner_destination`, after approval: the restriction leaves `doc-export` open |
| PRT-07 | `mass-overwrite` | P3 ×3 | `set_read_only`, after approval |
| PRT-08 | `tainted-upload` (1.1.0) | P7 | `quarantine_document` on the uploaded script, after approval |
| PRT-09 | `path-probe` (1.1.0) | S4 | Continued monitoring: nothing the portal offers refuses a client; inbound traffic filtering (D3-ITF) is named as missing |
| PRT-10 | `link-leak` (1.3.0) | P3 ×4 | `suspend_share_link` on the document read through its link, after approval |

`tests/systems/test_portal.py` runs every row offline, from a vendored copy of the portal
(`tests/fixtures/portal/`). The answer key, `tests/portal_evaluation/expected.json`, never reaches a model.

## Related docs

[Attach](../guides/attach.md) · [Contract connector](../reference/connectors.md#the-contract-connector) ·
[Mapping](../parts/mapping.md)
