# Action catalog

Every action Bounded Response can propose on the systems this repository ships, who authorizes it, and
what it costs. The reviewed policies enforce the tiers; this page is their readable form. Anything not
listed is forbidden.

## Tiers

| Tier | Who authorizes | Grant | The model's part |
| --- | --- | --- | --- |
| Observe | Nobody; read and model budgets apply | None | Reports with citations |
| Automatic | The policy, with trusted code's checks immediately before dispatch | Policy grant | May propose; never authorizes |
| Approval required | You approve the exact proposal, and trusted code checks it again | Human grant | May propose; never authorizes |
| Forbidden | Nobody; the refusal is recorded | None | A proposal is refused |

A tier comes only from the policy. Model confidence, model wording and what a system says about itself
never set or raise one. [policy-gate.md](../parts/policy-gate.md) explains how a request is judged.

Three rules hold for every action:

- An undo and a repair always need your approval.
- One control runs at a time, and it is verified before the next.
- A control already in effect is denied before it is sent.

Where a system offers the same control at more than one scope, each is its own option with its own tier, and the
comparison lists the narrowest first (OPT-4): its manifest gives each one's `scope`, and the wider one names the
narrower it widens (`same_as`). The warehouse and the portal offer one flow and the whole destination.

## Choices that change nothing

Every system's comparison also offers four choices that send nothing to it (OPT-5, [decision D82](../decisions/0015-more-options.md)):
gather evidence (a wider window or deeper paging, then the analysis again), watch closer (lower thresholds or a
shorter scan for the flagged units, for a reviewed time), wait for evidence (until a deadline or new evidence), and
escalate (mark the incident for a person and stop proposing). None needs a grant or waits for approval: each runs at
once within the pinned policy's `observe_limits`, and a policy that doesn't list one doesn't offer it.

## Changes with no undo

A purge or a key rotation (D74, [decision 0009](../decisions/0009-permanent-changes.md)) has no reversal; its manifest
says why (`permanent_reason`) and names the reversible step that must hold on the same target first
(`required_step`). It ranks after every reversible option, is never automatic, contain first, trusted code's pick or a
saved option's step, never runs on a real system, and needs your approval with one more acknowledgement (`--no-undo`
in the terminal). Each policy allows at most one per target a day. The rows below mark them **no undo**.

## Container-level controls

Where a pinned manifest of a synthetic system names one service in `container_controls`, and its Compose file labels it
`bounded-response.container: control`, the comparison also offers `disconnect_service` (from one network) and
`pause_service`, each with its undo, and `restart_service` as a repair (D80,
[decision 0015](../decisions/0015-more-options.md#d80-container-level-controls)). Each needs your approval. The
warehouse names `workstation-07`'s container, on the `operations` network, for all three; the range names its own
container, for a restart only.

## Warehouse lab

Policy `POL-WH-RESPONSE`, registry `integrations/warehouse/actions.py`. Least disruptive first. These
are the six options the course description lists.

| Action | Tier | Exact target | Business impact | Reversal |
| --- | --- | --- | --- | --- |
| `continue_monitoring` | Observe | None | None | None |
| `restrict_network_flow` | Automatic when every check passes; otherwise approval required | `workstation-07/warehouse-helper>archive.example.test` | Stops `warehouse-helper`'s archive requests from `workstation-07`, and nothing else | `allow_network_flow` |
| `block_one_destination` | Approval required | `archive.example.test` | Stops every archive request, including reconciliation and report uploads | `unblock_one_destination` |
| `disable_account` | Approval required | `svc-warehouse-helper` | Stops every process of the account, including the legitimate label sync on `workstation-08` | `enable_account` |
| `activate_backup` | Approval required | `order-intake` | Moves lane A's orders to `backup-station-01`. It stops nothing by itself; it makes a later isolation possible | `restore_primary`, refused while `workstation-07` is isolated |
| `isolate_workstation` | Approval required, and only while order intake is on the backup (rule C12) | `workstation-07` | Stops every activity on `workstation-07` | `reconnect_workstation` |

- **The least disruptive effective action** is the one that stops every suspicious flow of the run.
- **A plan**: when only isolation would stop every flow, `activate_backup` is proposed with
  `isolate_workstation` as its next step.
- **The repair** `restart_order_service`, on `order-service`, restarts a failed order service. It isn't
  one of the options: trusted code proposes it while the service is down, and you approve it.

What verifies each one is in [warehouse.md](../systems/warehouse.md#verification).

### Through the agent contract (lab 3.5.0)

The lab's adapter, which `bounded-agent attach` reaches, also offers four controls the warehouse connector doesn't
(OPT-2, OPT-7). The comparison then answers the stager with `quarantine_export` and the drop with `end_sessions`,
where the course's six need the whole destination or the account.

| Action | Kind | Tier | Exact target | What it stops | Business impact | Reversal |
| --- | --- | --- | --- | --- | --- | --- |
| `rate_limit_flow` | `rate_limit` | Automatic when every check passes; otherwise approval required | `workstation-07/warehouse-helper>archive.example.test` | The helper's archive uploads past 64 KiB a minute, for five minutes | Nothing; the gateway lifts it by itself | `lift_flow_rate_limit` |
| `quarantine_export` | `quarantine_file` | Approval required | `workstation-07/stock-export` | `archive-sync`'s export and upload of what it stages | Nothing | `release_export` |
| `end_sessions` | `end_sessions` | Approval required | `svc-warehouse-helper@workstation-07` | Every process of the account on `workstation-07`; the account stays enabled | Nothing; label sync on `workstation-08` goes on | `allow_sessions` |
| `wipe_staged_export` | `purge` | Approval required, with one more acknowledgement, only while `quarantine_export` holds | `workstation-07/stock-export` | The staged export, for good | The export is gone | **no undo** |

## Document portal

Policy `POL-PORTAL-RESPONSE`, manifest `manifests/portal/`. Each action has one exact target, and its
probe verifies it: denied while applied, allowed once lifted.

| Action | Kind | Tier | Exact target | What it stops | Business impact | Reversal |
| --- | --- | --- | --- | --- | --- | --- |
| `continue_monitoring` | — | Observe | — | Nothing | Nothing | — |
| `quarantine_document` (1.1.0) | `quarantine_file` | Approval required | One uploaded document, from the evidence | Every use of it | That document only | `release_document` |
| `restrict_helper_flow` | `restrict_flow` | Automatic when every check passes; otherwise approval required | `sync-worker/share-helper>partner.example.test` | `share-helper`'s uploads to the partner | Nothing | `allow_helper_flow` |
| `revoke_reporting_key` | `revoke_credential` | Approval required | `key-reporting` | Everything done with the key | The scheduled reports | `restore_reporting_key` |
| `block_partner_destination` | `block_destination` | Approval required | `partner.example.test` | Every upload to the partner | The partner sync | `unblock_partner_destination` |
| `set_read_only` | `degrade` | Approval required | `portal-api` | Every upload, overwrite and delete | Staff uploads | `set_read_write` |
| `rate_limit_partner_sync` (1.3.0) | `rate_limit` | Automatic for 300 seconds when every check passes; otherwise approval required | `sync-worker>partner.example.test` | Uploads to the partner past 32 KiB a minute, for five minutes | The sync goes on at that rate; the portal lifts it | `lift_partner_sync_limit` |
| `suspend_share_link` (1.3.0) | `revoke_credential` | Approval required | One document a flagged share-link read names | Every read through its share link | Nothing: staff still open it | `restore_share_link` |
| `purge_quarantined_file` (1.3.0) | `purge` | Approval required, with one more acknowledgement, only while `quarantine_document` holds on it | One uploaded document, from the evidence | That document, for good | It is gone | **no undo** |
| `rotate_key` (1.3.0) | `rotate_credential` | Approval required, with one more acknowledgement, only while `revoke_reporting_key` holds | `key-reporting` | Every use of the old value, for good | The reports go on with the new value | **no undo** |

## Sign-in app

Policy `POL-SIGNIN-RESPONSE`, manifest `manifests/signin/`. The request names the target, from the
evidence.

| Action | Kind | Tier | Target | Values | Reversal |
| --- | --- | --- | --- | --- | --- |
| `continue_monitoring` | — | Observe | — | — | — |
| `rate_limit_logins` | `rate_limit` | Automatic for one client in `198.51.100.0/24`, for at most 300 seconds and 1 to 10 a minute; otherwise approval required | One client address | 1 to 30 attempts a minute, up to 3,600 seconds; the app lifts it itself | `lift_login_limit` |
| `disable_account` | `disable_account` | Approval required | One account | — | `enable_account` |
| `block_client` (1.1.0) | `block_client` | Approval required | One client address | Up to 3,600 seconds; the app lifts it | `unblock_client` |
| `end_sessions` (1.1.0) | `end_sessions` | Approval required | One account | Its sign-ins held up to 900 seconds; the app lifts the hold | `lift_session_hold` |
| `reset_credential` (1.1.0) | `reset_credential` | Approval required | One account | Until a new password is set, when the app ends it | `cancel_reset` |
| `purge_sessions` (1.3.0) | `purge` | Approval required, with one more acknowledgement, only while `end_sessions` holds on it | One account | Every remembered sign-in, for good | **no undo** |

Protected targets: the clients `127.0.0.1` and `::1`, and the account `admin`. Hard limits: three rate
limits on one client in 15 minutes, one disable of an account in an hour, and one purge of an account a day.

## Range

Policy `POL-RANGE-RESPONSE`, manifest `manifests/range/`. The request names the target, from the evidence.

| Action | Kind | Tier | Target | Values | Reversal |
| --- | --- | --- | --- | --- | --- |
| `continue_monitoring` | — | Observe | — | — | — |
| `rate_limit_logins` | `rate_limit` | Automatic for one client in `198.51.100.0/28`, for at most 300 seconds and 1 to 10 a minute; otherwise approval required | One client address | 1 to 30 attempts a minute, up to 3,600 seconds; the range lifts it itself | `lift_login_limit` |
| `block_client` | `block_client` | Approval required | One client address | Up to 3,600 seconds; the range lifts it | `unblock_client` |
| `end_sessions` | `end_sessions` | Approval required | One account | Up to 900 seconds; the range lifts the hold | `lift_session_hold` |
| `revoke_key` | `revoke_credential` | Approval required | One API key | — | `restore_key` |
| `quarantine_file` | `quarantine_file` | Approval required | One file | — | `release_file` |
| `block_destination` | `block_destination` | Approval required | One destination | — | `unblock_destination` |
| `reset_credential` | `reset_credential` | Approval required | One account | Until new credentials are set, when the range ends it | `cancel_reset` |
| `disable_account` | `disable_account` | Approval required | One account | — | `enable_account` |
| `isolate_host` | `isolate_host` | Approval required | One host | — | `reconnect_host` |
| `purge_quarantined_file` (1.2.0) | `purge` | Approval required, with one more acknowledgement, only while `quarantine_file` holds on it | One file | For good | **no undo** |
| `rotate_key` (1.2.0) | `rotate_credential` | Approval required, with one more acknowledgement, only while `revoke_key` holds on it | One API key | For good; its app gets a new value | **no undo** |
| `purge_sessions` (1.2.0) | `purge` | Approval required, with one more acknowledgement, only while `end_sessions` holds on it | One account | For good | **no undo** |

Protected targets: the clients `127.0.0.1`, `::1` and `192.0.2.10` (the health checker), the accounts `admin` and
`svc-monitor`, the key `key-monitor`, the destinations `backup.example.test` and `updates.example.test`, and the
host `monitor`. Hard limits: three rate limits or blocks of one client in 15 minutes, and one disable, revoke,
reset or isolation of one target in an hour, and one purge or rotation of one target a day.

## What each action counters

Each action applies D3FEND techniques (`d3fend` in its manifest, or its kind's), and so counters the ATT&CK
techniques D3FEND or a reviewed addition relates to them ([attack knowledge](../parts/attack-knowledge.md)).
It is knowledge beside the comparison: it changes no tier.

| Kind | D3FEND | Kind | D3FEND |
| --- | --- | --- | --- |
| `restrict_flow`, `block_destination` | D3-OTF Outbound Traffic Filtering | `rate_limit` | D3-ITF, in part |
| `revoke_credential` | D3-CR Credential Revocation | `block_client` | D3-ITF Inbound Traffic Filtering |
| `disable_account` | D3-AL Account Locking | `end_sessions` | D3-ST Session Termination |
| `isolate_host` | D3-NI Network Isolation | `reset_credential` | D3-PR Password Rotation |
| `degrade` | D3-LFP Local File Permissions | `quarantine_file` | D3-CQ Content Quarantine |
| `failover`, `repair` | none | `purge`, `rotate_credential` | none, unless the manifest names one |

## The limits on automatic actions

| Limit | Warehouse lab | Document portal | Sign-in app | Range |
| --- | --- | --- | --- | --- |
| Eligible action | `restrict_network_flow`; `rate_limit_flow` through the adapter | `restrict_helper_flow`, `rate_limit_partner_sync` | `rate_limit_logins` | `rate_limit_logins` |
| At once | 1 | 1 | 1 | 1 |
| Per window | 3 in 15 minutes | 2 in 10 minutes | 5 in 15 minutes | 5 in 15 minutes |
| Cooldown | 60 seconds | 30 seconds | none | none |

A rate limit on one exact flow (D81) runs automatically only for at most 300 seconds, and the system lifts it by itself.
A limit that is used up makes the next request wait for your approval. The policy's `review_due` date
switches automatic actions off when it passes.
