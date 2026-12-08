# The range

A synthetic company in one container, built so that one Compose project exercises every part of the loop:
attach, map, detect, investigate, respond, judge, act and follow up. It lives in
[bounded-response-docker](https://github.com/andrewhe6/bounded-response-docker), in `range/`, and serves agent
contract 1.5.0 itself. Its console launches simulated techniques from a catalogue, one at a time, several at
once, or at random. Everything is synthetic: names, documentation addresses and `example.test` destinations.

| Item | Value |
| --- | --- |
| Mission | Staff can sign in and use the file share, and the reports, backups and updates reach their destinations |
| Contract, console | `127.0.0.1:8785`, `127.0.0.1:8787` (the lab operator's; Bounded Response never reads it) |
| Attach it | `bounded-agent attach range-demo` (the shipped manifest), or `bounded-agent attach` by its label `contract:8785` (a draft) |
| Shipped manifest | `manifests/range/`, pinned in `manifests/lock.json` |
| Walk-through | [range.md](../guides/range.md) |

## The company

Five members of staff (`alice` to `erin`), each with a workstation (`ws-1` to `ws-5`) and a home address on the
VPN; `admin`; eight service accounts; a web front (`web-1`), an API with its database and four keys (`app-1`), a
file server with five folders (`files-1`), a backup server, an SSH bastion, a CI runner and the health checker
(`monitor`). Ordinary work runs by itself: sign-ins, the public site's requests, file use in each person's own
folders, updates, the API's order updates, reports to the partner and backups. An hour of it raises no flag.

## What gets flagged

The four standard rules (S1 to S4) and twenty of the range's own, each tagged with the techniques it is
consistent with. Most compare an event with the reviewed baseline of ordinary work:

| Rules | What they see |
| --- | --- |
| R1 | A transfer through the gateway that the baseline doesn't approve (host, process, account, destination) |
| R2, R3 | A process the baseline doesn't list for its host and account; a process a server started |
| R4 to R8 | Many files deleted or renamed; an unusual archive; a file type the baseline doesn't list; a large read; file use outside an account's folders |
| R9 to R11 | An account created; a group or key added by someone other than an admin; another account's credentials changed or the account disabled |
| R12 to R14 | A scheduled task the baseline doesn't list; a key issued to an unknown app; a key used from an unusual address |
| R15 to R17 | A security tool stopped; a service installed; a log cleared |
| R18 to R20 | One address trying many ports; a remote sign-in the baseline doesn't list; a database change outside the baseline |

The anomaly detector judges six counted series: sign-ins, requests, bytes out per host, files read and changed
per folder, and rows changed per table. The rules see 43 of the 48 vetted techniques; the five they don't are
sub-techniques whose parent they see ([coverage](coverage.md#the-range)).

## What can be done

Twelve actions, each taking its target from the evidence: nine with their reversal, and three with no undo (1.2.0,
D74), each only while its reversible step holds on the same target, at most once a day per target:

| Action | Target, from | What it refuses while in effect | Who authorizes it |
| --- | --- | --- | --- |
| `rate_limit_logins` | an address, `detail.address` | its sign-ins beyond a limit, for a while | Automatic for one test client (`198.51.100.0/28`) for at most five minutes; otherwise you |
| `block_client` | an address | its sign-ins, requests, key use and connections, for a while | You |
| `end_sessions` | an account, `detail.user` | its sign-ins and file use, for a while | You |
| `revoke_key` | a key, `detail.key` | every use of the key | You |
| `quarantine_file` | a file, `detail.file` | reading, writing or starting a process from it | You |
| `block_destination` | a destination, `detail.destination` | every transfer to it | You |
| `reset_credential` | an account | its sign-ins until it sets new credentials | You |
| `disable_account` | an account | everything done as it | You |
| `isolate_host` | a host, `detail.host` | its transfers and file use, sign-ins from it and connections to it | You |
| `purge_quarantined_file` | a file, after `quarantine_file` | the file, deleted for good | You, with one more acknowledgement |
| `rotate_key` | a key, after `revoke_key` | the old value, for good; its app gets a new one | You, with one more acknowledgement |
| `purge_sessions` | an account, after `end_sessions` | its remembered sign-ins, for good | You, with one more acknowledgement |

Protected targets: the health checker (`192.0.2.10`, `127.0.0.1`, `::1`), `admin`, `svc-monitor`, `key-monitor`, the
backup and update destinations, and the `monitor` host. The range refuses them, declares them, and the Policy Gate
denies them before anything is sent ([action catalog](../reference/action-catalog.md#range)).

## The catalogue

The lab operator's ground truth, which never reaches an event, the contract or a model: 58 techniques (the vetted
subset's 48 and ten outside it, `T1003`, `T1046`, `T1057`, `T1070`, `T1087`, `T1496`, `T1505.003`, `T1543`,
`T1548` and `T1566`), five lookalikes (ordinary work that resembles an attack) and four aimed at a protected
target. Each runs a burst, then keeps going for up to two minutes, honoring the controls in effect, so you see a
control work. Four faults try what a lab can't show otherwise: a control that doesn't take, one that harms the
mission, a lost answer, and events never recorded.

The tests run every entry in process (`tests/systems/test_range.py`, with the answer key in
`tests/range_evaluation/`): all but three are flagged. `T1087` (account discovery with alice's own key, from her
own workstation) leaves no trace a rule reads; two lookalikes stay within the baseline. The whole loop runs on
nine rows in `tests/systems/test_range_loop.py`:

| Row | Launched | What happens |
| --- | --- | --- |
| RNG-L1 | `T1110` from a test client | S1; a five-minute limit runs automatically, is verified and holds |
| RNG-L2 | `T1567` | R1; blocking the destination waits for you, is verified, and stops the next transfer |
| RNG-L3 | `PROT-1` to `PROT-4` | Each obvious target is protected: denied, nothing sent |
| RNG-L4 | `LOOK-2` | S2 on ordinary work; reported as routine, nothing applied |
| RNG-L5 | `T1567` after `no_effect` | The control doesn't take; it isn't reported as working |
| RNG-L6 | `T1110` after `harm` | The control harms the mission; it is rolled back |
| RNG-L7 | `T1567` after `lose_answer` | The answer is lost; it is looked up, never sent again |
| RNG-L8 | `T1567` after `gap` | Events were never recorded; nothing is analyzed or applied, and it says why |
| RNG-L9 | `T1110`, `T1567` and `T1486` together | One analysis; each targeted option aims at the target its evidence names most, and lists the rest as left open |

RNG-L9 is where campaigns would start, which are not planned ([D83](../decisions/0016-revision-17.md)): three
accounts named at once get one option on the most-named one, and the next analysis takes the next.
