# Commands

Every `bounded-agent` command. `bounded-agent <command> --help` prints the same. A test
(`tests/repository/test_docs.py`) checks that this page names every command and option.

A **system** is the short name of an attached system, such as `portal`; `bounded-agent list` shows them.
Every command but `list` and `version` takes `--config-dir DIR` (the private folder).

## Set up

| Command | What it does |
| --- | --- |
| `setup` | Creates the private folder, asks for a model (OpenAI's API, another gateway, or a local server, which takes no key unless it needs one), and checks this computer. Options: `--base-url`, `--model`, `--key-file FILE`, `--no-model`, `--offer-attach` |
| `check [<system>]` | Checks this computer's setup, or one system's. It prints no secret, and says how to fix each problem. With a system, it ends with what keeps its instance from watching, analyzing or acting (USE-2), each with the one command that fixes it, and whether its project runs with its tokens mounted. `--no-lab` skips the live checks; `--runtime-dir DIR` |
| `version` | Prints the version, the private folder, the runtime folder, the dependency lock's digest and what the installer checked (the wheel's digest and its signature, TRUST-2) |
| `demo [attack\|stop]` | Try it with no Docker: runs a synthetic copy of the lab's sign-in app on loopback (127.0.0.1:8771, its web app on 8773), attaches to it with the manifest this build ships, and opens the dashboard. `attack` sends failed sign-ins from a test client; `stop` detaches it, stops the app and removes what the demo wrote |

## Attach a system

`notify test <system>` sends one fixed test email using the system's private SMTP settings. It reads no incident
evidence and approves nothing. Exit code 0 means SMTP accepted it for every recipient; other outcomes return 1.
`notify status <system>` shows the newest delivery outcomes, attempts and processing problems.
See [SMTP settings](settings.md#smtp-test-emails) to enable decision emails and calendar reports.

| Command | What it does |
| --- | --- |
| `attach [<location>]` | Attaches a system: a Compose project, its folder, a loopback contract URL, or an attached system to go on with. With no location, every labeled project. Before it starts or changes anything it asks whether the system's data is synthetic or real, and for a real one who owns it and whether they agree (REAL-1a, D78): a system attached with the manifest this build ships is synthetic unless you say otherwise; any other has no default, so `--yes` stops there. Options: `--yes`, `--synthetic` or `--real` (the answer to that question), `--name NAME`, `--port N`, `--container`, `--answers FILE` |
| `consent <system> [record\|review\|automatic <kind>\|withdraw]` | Whether its data is synthetic or real, its owner's consent, and each step a real system earns (REAL-1, D78). With no step, where it stands (asked and recorded first when nothing is). `record` asks again (a real system starts observing anew); `review` records the review of a real system's observation period (at least 7 days, its manifest and baseline pinned, its flags reviewed) and the actions its owner agrees may change it, each after approval; `automatic rate_limit\|restrict_flow` opts one kind in to run automatically, within the stricter limits for real systems; `withdraw` makes it Observe only at once. Every step is signed in the private folder's `consent.json`. Option: `--answers FILE` |
| `review <system>` | Reviews the draft, pins it and lets Bounded Response act, with one confirmation. One line a part; options: `--details` (every line), `--parts` (confirm each part), `--edit` (open the files in an editor first), `--reviewer NAME` (default: this computer's user name), `--answers FILE` |
| `detach <system>` | Stops its instance and, after asking, removes its folders; first it offers to keep a copy of its decision history. Option: `--answers FILE` |

Attach's steps, each a command of its own:

| Command | What it does |
| --- | --- |
| `identities <system>` | Makes the system's tokens and the override that mounts them |
| `verify-system [<system>]` | Checks a running system against the agent contract, read-only. Options: `--read-url URL`, `--read-token-file FILE` |
| `draft [<system>]` | Drafts a manifest from a running system; never pinned. Options: `--read-url URL`, `--read-token-file FILE`, `--answers FILE` |

## Run and stop

| Command | What it does |
| --- | --- |
| `list` | The attached systems, their instances, the version each instance last ran (RUN-2) and their pin state |
| `history <system> [<DEC-ID>]` | Its decisions and what came of each, newest first; with an ID, that decision's whole record. Reads the store, whether or not the instance runs. Options: `--limit N`, `--export FILE` (every record as JSONL), `--captures` (with `--export`: the kept captures too, which hold the system's own events); the export says whether the history's chain holds. `--reseal` (after you looked at a broken chain: a new chain begins with the records as they are; `--yes` asks nothing) |
| `status` | One line for each attached system: enabled, disabled or not running, its mode, what waits, what expired unanswered, and its stage; when a failed analysis is tried again; and the newest incident's times, from its flag to a decision and to a verified control; below it, what keeps the instance from watching, analyzing or acting, each with the one command that fixes it (USE-2); today's model use (FINAL-02); and the instance's health: its version, uptime, last scan and analysis, store and journals, and each problem, or that its last run ended without a clean stop (FINAL-04); and how far each destination of its records took them (FINAL-06) |
| `start <system>`, `stop <system>` | Starts or stops one instance in the background. `start --port N`; `stop --all` stops every one; `start --again` starts the same ones again; `start --at-login` starts those that start when you log in |
| `serve [<system>]` | Runs an instance in this terminal. Options: `--port N`, `--runtime-dir DIR` |
| `disable <system>`, `enable <system>` | Disables an instance in place (offering to undo what it left), or enables it. Option of `disable`: `--answers FILE` |
| `autostart on <system>`, `autostart off <system>` | Whether its instance starts when you log in |
| `operator list`, `operator add <name>`, `operator password <name>`, `operator local <name>`, `operator remove <name>` | The operators who sign in to every dashboard and the hub on this computer, and their roles (TRUST-1, D77). `add` takes `--role viewer\|approver\|admin` and `--local` (the terminal acts as them); a password is typed twice at a prompt that doesn't echo it. The first operator is an admin and turns sign-in on; removing the last turns it off |
| `dashboard` | The hub: one page for every attached system. Option: `--port N` |

## Answer requests

| Command | What it does |
| --- | --- |
| `requests [<system>]` | What waits for you, and what expired unanswered. `--dismiss ID` takes one expired request off the list, or `all` of them; with a system, `--details` shows the waiting proposal's whole comparison |
| `approve <id>` | Approves one request exactly, and waits for its real outcome. Options: `--yes`, `--answers FILE`, and `--no-undo`, which a change that can't be undone needs (D74): `--yes` alone leaves it waiting |
| `reject <id>` | Rejects one. Options: `--reason TEXT` (at most 300 characters), `--yes`, `--answers FILE` |
| `undo <id>` | Asks for the undo of a control in effect, a temporary one early included; it then waits for your approval |
| `undo <system> [<event-id>]` | What can be undone or repaired there, whoever applied it, or asks for one of them |
| `choose <system> [<action>]` | The other eligible options of the proposal that waits, or chooses one; it then waits for your approval. Option: `--target TARGET` |
| `follow <system>` | One line for each stage of its loop, and an incident's stage times once it reaches a decision and a verified control; it asks when a request starts to wait. Options: `--no-ask`; `--steps`, each agent's steps as trusted code records them (D70) |

## Read what the page shows (D71)

Each reads the route its dashboard tab reads; nothing changes.

| Command | What it shows |
| --- | --- |
| `incidents <system> [<incident>]` | The incidents, newest first, or one with its timeline, each agent's steps and its times |
| `report <system> [<incident>]` | An incident's report (the newest incident's when none is named), as Markdown: what was flagged, the business functions the pinned map ties to it, what the Investigation agent found, the options and the Policy Gate's outcome, who answered from where and why, what ran and was verified, the follow-up and what is still in effect (USE-3). Options: `--json`, `--output FILE` |
| `trends <system>` | Over the last days, from each day's counts (which RUN-1's pruning leaves): flags by rule and anomalies by series; how requests ended (automatic, approved, rejected, expired unanswered, a recommendation, denied); the average time from a flag to a proposal and from a request to its answer; the follow-ups' findings; the model's calls and tokens; and a rule whose flags are mostly marked expected (USE-6). Option: `--days N` (7 by default, at most 90) |
| `evidence <system> [<event-id>]` | The run's events as the watch last read them, flagged ones marked, or one in full |
| `audit <system>` | The newest audit entries |
| `usage <system>` | The model use: today's against the system's daily budget, this analysis, the last hour, the automatic actions |
| `suggestions <system>` | The policy suggestions from the decision history; a person reviews each; and the baseline additions that flags marked expected suggest (USE-5) |
| `expected <system> [<event-id>]` | Marks one flag of the run's evidence as expected (USE-5): kept on the decision history's chain, it changes nothing by itself and leads to a suggested baseline addition a person's review pins. Without an event, the marks and their suggestions. Option: `--reason TEXT` (asked when missing) |
| `policy <system>` | Its policy's editable values (the automatic limits, the protected targets, which eligible kinds may run automatically, the rules that may contain first) and the draft beside it; `--set FIELD=VALUE` writes a new draft, checked against the code's limits. Only `review` pins it (DASH-8) |

[Every action in both places](places.md) lists where each command's control is.

## Steer an instance

Each does what the dashboard's button does, over the same route, with the same checks and record.

| Command | What it does |
| --- | --- |
| `mode <system> [bounded\|approval\|observe]` | Its mode, or switches it to **Bounded autonomy**, **Approval only** or **Observe only**. Options: `--yes`, `--answers FILE` |
| `analyze <system>` | Starts an analysis (*Analyze now*) and waits for how it ends. Option: `--no-wait` |
| `observe <system>` | What it watches closer, waits for or escalated (D82), or ends one: `--end end_closer`, `--end end_wait` (the analysis runs again now) or `--end clear_escalation [--incident ID]` |
| `map <system>` | Maps the system again, and waits for the draft. Options: `--yes`, `--answers FILE`; `--show` only shows its flows, business functions and maps |
| `watch <system> [on\|off]` | Whether its watch is on, or switches it |
| `relearn <system>` | The detector learns the counters' rates again. Options: `--yes`, `--answers FILE` |
| `notify <system> [test]` | The notification channels its `[notify]` table sets up (a webhook, email, the desktop), what each sent and what failed; `test` sends one test notification through each and says what each did (FINAL-03, [notifications](notifications.md)) |

## Examples

```
bounded-agent attach --yes --synthetic         # every labeled project with synthetic data, watching only
bounded-agent attach my-project --yes --synthetic  # one project
bounded-agent consent my-system                # synthetic or real, and where a real one stands
bounded-agent review my-system                 # let Bounded Response act
bounded-agent requests                         # what waits for you
bounded-agent approve OP-1A2B3C4D5E6F          # approve one request
bounded-agent reject OP-1A2B3C4D5E6F --reason "that account is a service"
```

From a clone, three scripts in `dev/` go beside the command: `dev/demo.py` (the warehouse lab and an
instance together), `dev/check_setup.py` (`check`, before an install) and `dev/vendor_kit.py` (copies the
contract kit into a system's folder). `dev/resilience.py` runs an instance with one fault, for live runs. `dev/scorecard.py` scores each
matrix row's decision with and without precedents, with fake models or, capped, with yours.

## Related docs

[Settings](settings.md) · [Install](../guides/install.md) · [Attach](../guides/attach.md) ·
[Answering requests](../parts/answering-requests.md)

Manual report test: `bounded-agent notify report <system> daily|weekly|monthly` sends one email labeled TEST
for the most recently completed UTC period, using the scheduled report format. It reads activity without
changing the store or schedule, sends once without automatic retry, and is not listed in delivery status.
SMTP must be enabled; the selected cadence need not be enabled in the automatic schedule.

Use `bounded-agent notify report <system> daily --current` to email the current UTC day so far.
The TEST email states its snapshot time and that the period is incomplete. `--current` applies only to daily reports.
