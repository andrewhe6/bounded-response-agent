# Everyday use

What a small team uses once a system is attached: why an instance isn't acting, an incident's report, flags marked
expected, the trends over days, the model's use today and notifications. Each works from the terminal, the dashboard and, where it spans systems, the hub,
with the same words ([every action in both places](../reference/places.md)).

## Why isn't it acting?

`bounded-agent check <system>`, `bounded-agent status`, the hub's view of each system and the dashboard's *Controls*
list what keeps an instance from watching, analyzing or acting (USE-2), each with the stage it stops and the one
command that fixes it:

| Reason | It stops | The fix |
| --- | --- | --- |
| Its instance isn't running, or it is disabled, or its watch is off | watching | `bounded-agent start`, `enable`, `watch <system> on` |
| The system doesn't answer, or refuses Bounded Response's identity (its tokens not mounted) | watching | The command that starts it with the override, as attach printed it |
| No model, the hourly cap reached, or today's model budget spent | analyzing | `bounded-agent setup`; `bounded-agent usage <system>` says when the cap frees; the day's frees at 00:00 UTC, or raise `model_calls_per_day` and `model_tokens_per_day` in the `[watch]` table, then restart the instance |
| Analyses wait for an open dashboard (`analyze_headless` off) | analyzing, in the terminal | Set it in the `[watch]` table, then restart the instance |
| The manifest not pinned, or edited since its review; no control token; no control declared | acting | `bounded-agent review <system>`; `bounded-agent identities <system>` |
| Observe only; another instance holds the writer lease; an operation not reconciled yet; no store | acting | `bounded-agent mode <system> approval`; `bounded-agent list`; `bounded-agent follow <system>` |
| Approval only; records edited outside Bounded Response; bounded autonomy's budget spent | acting automatically | `bounded-agent mode <system> bounded`; `history <system> --reseal`, once you have looked |

A running instance gives its own list (`readiness` in its overview); one that doesn't run is read from its files.
`check <system>` also looks, with the read-only `docker compose ls`, whether the project runs with its tokens mounted.

## Incident reports

`bounded-agent report <system> [<incident>]`, or an incident's drawer (*Report (Markdown)*, *Report (JSON)*), writes
one incident as a report to pass on (USE-3): its flagged events, flags, anomalies and techniques; the business
functions the pinned map ties to the flagged units; what the Investigation agent found; each decision's options,
the chosen one and its Policy Gate outcome; who approved or rejected it, from where and why, or what the automatic
checks said; what the Execution agent did and verified; the follow-up's finding; and what is still in effect, with
the command that undoes it. `--json` writes JSON, and `--output FILE` a file. It is built from Bounded Response's
records and the incident's timeline only, never a capture, a prompt, a raw model reply, a grant or a token, and a
value that looks like a secret or names a scenario is replaced (threat-model T44).

## Flags marked expected

A flag that is normal (a load test, a nightly export) can be marked as expected (USE-5, D76): from an incident's drawer
(*Mark a flag as expected*), or `bounded-agent expected <system> <event-id> --reason TEXT`. The mark is kept in the
store, on this history's chain, and in the audit journal, with who marked it, from where and why. It changes nothing
by itself: the flag stays in the history and in every count, and no option, rank, tier, check, grant or analysis
changes. The marks lead the Policy view and `bounded-agent suggestions <system>` to suggest a baseline addition: for
each rule and each exact flow, client or account its marked flags share, an `except` entry for that rule
([the rules](../parts/detection.md#the-rules)), with how many flags in the analysis window it would have left out. A
suggestion that names no client, account or flow (it would quiet the whole rule), or that would cover a protected
target, is listed as refused, with why. Only a person adds one to the reviewed baseline and pins it with
`bounded-agent review <system>` (D27); a manifest that ships with this build changes only by a reviewed pull request
(threat-model T53).

## Trends

The dashboard's *Trends*, the hub's view of each system (*The last 7 days*) and `bounded-agent trends <system>
[--days N]` show, over days (USE-6): flags by rule and anomalies by series; how requests ended (ran automatically,
approved, rejected, expired unanswered, a recommendation, denied by the Policy Gate); the average time from a flag to
a proposal and from a request to its answer; the follow-ups' findings; and the model's calls and tokens, beside each
system's daily model budget (100 calls and 1,000,000 tokens a UTC day by default, every agent's together; once spent,
no model is called until 00:00 UTC). Each analysis also has its own cap, and the hourly cap holds the watch. A rule
whose flags are mostly marked expected is named, with its suggested exception in the Policy view.

## Model use today

`bounded-agent status`, `bounded-agent usage <system>`, `bounded-agent check <system>` and the dashboard's *Model use*
show today's model calls and tokens against the system's daily budget (`[watch] model_calls_per_day` and
`model_tokens_per_day`). Once either is spent, no model is called until 00:00 UTC, whoever asks: the watch keeps its
flags until they leave the window, *Analyze now* and a map are refused, a rejection is answered by the fixed order,
and a follow-up is decided by the Detection agent's check alone. Detection, contain first, the controls in effect and
your approvals go on. Each place says when it frees and which settings raise it; a raised setting applies once the
instance starts again.

The numbers come from each day's counts in the store, which trusted code adds to as things happen; RUN-1's pruning of
old incidents, requests and decisions leaves them, for 400 days. They hold counts and times only: no secret, label or
event text.

## Notifications

An instance can tell a person who isn't watching that a request waits, an automatic action ran, a control failed its
verification, an incident was escalated, the instance stopped or was disabled, or a record's chain broke (FINAL-03,
D60): by a webhook signed with a key you keep, by email, or on this computer's desktop. Add a `[notify]` table to the
system's `integrations.toml` in the private folder ([settings](../reference/settings.md#notify)), start the instance
again, and try it with `bounded-agent notify <system> test` or *Send a test* in Controls.

A notification only tells. It names what happened with Bounded Response's own words and identifiers, never a target or
the evidence, and links to the dashboard on `127.0.0.1`; you answer there, in the terminal or in the hub, never from
the notification. [Notifications](../reference/notifications.md) shows a webhook's body and how its receiver checks the
signature.
