# The policy and the model budget

A system's **policy** is reviewed data: which actions Bounded Response may propose for that system, which need your
approval, which may run automatically and within what limits, and which targets it never touches. Code sets the
ceiling of every limit, and a policy can only tighten it. The **model budget** caps every model call an instance
makes. Neither moves because a model asks: a tier comes only from the pinned policy.

## Where it is, and how it is pinned

Each system's reviewed reference holds one policy, in its `response_policies` (an ID like `POL-SIGNIN-RESPONSE`).
It counts only while the reference is the pinned one:

| System | Its reference | Pinned in |
| --- | --- | --- |
| The warehouse lab, through its own connector | `reference/warehouse_reference.json` | `integrations/warehouse/grant.py`: `REVIEWED_POLICY_SHA256`, the SHA-256 of the policy record as canonical JSON (sorted keys, no spaces, UTF-8) |
| A system with a shipped manifest: the portal, the sign-in app, the range, the warehouse through its adapter | `manifests/<system>/reference.json` | `manifests/lock.json`: the SHA-256 of the file's bytes |
| A system you attached | `reference.json` in its folder, `systems/<system>/` in the private folder | The local lock, once you [review it](../guides/attach.md#4-let-it-act-review-and-pin) |

A policy that isn't the pinned one grants nothing: the system observes only, no grant is issued, and a grant held or
a request waiting under the old one is cleared, with the reason shown. An offline test recomputes every shipped
digest, so an edit nobody reviewed fails the suite.

## What a policy holds

| Key | What it says | Bounds |
| --- | --- | --- |
| `id`, `title` | Its ID (`POL-` and up to 40 capitals, digits or hyphens) and a short title | A title of at most 240 characters |
| `allowed_actions` | Every action Bounded Response may propose or choose for this system; any other is denied | At most 40 |
| `approval_required_for` | The allowed actions that change the system: each needs a grant, so your approval unless it may run automatically | At most 40, each one allowed; never one of the choices that change nothing |
| `constraints`, `limitations` | Text the Response agent reads. Text never allows anything | At most 20 and 12 lines of at most 240 characters |
| `autonomy` | What may run automatically ([below](#automatic-actions)) | Optional: without it, nothing does |
| `limits` | Protected targets, each action's automatic and hard limits, and how far a plan may go ([below](#limits)) | Optional |
| `history` | How long a past decision counts against an option ([below](#history)) | Optional: 24 hours and every kind without it |
| `observe_limits` | The limits of the choices that change nothing ([below](#choices-that-change-nothing)) | Needed for each one it allows |

## Automatic actions

```json
"autonomy": {"eligible_actions": ["rate_limit_logins"], "max_in_flight": 1, "max_per_window": 5,
             "window_seconds": 900, "cooldown_seconds": 0, "review_due": "2027-05-20"}
```

| Key | What it says | Bounds in code |
| --- | --- | --- |
| `eligible_actions` | The actions that may run with no approval of their own | At most 4, each in `approval_required_for` and of a kind the code lets run automatically: restricting one exact flow, or a rate limit the system lifts itself |
| `max_in_flight` | Automatic actions running at once | 1 |
| `max_per_window`, `window_seconds` | How many may run in a window | 1 to 10, in 60 seconds to a day |
| `cooldown_seconds` | The least time between two | 0 to 3,600 |
| `review_due` | When the automatic part must be reviewed again: past it, nothing runs automatically and every action waits for you | A date |
| `contain_first_rules` | The reviewed rules whose flag trusted code may answer at once with its own pick, before any model | Optional, at most 8 rule IDs; no shipped policy names one |

An action runs automatically only when the code's registry, the system's manifest (`autonomy: true`) and
`eligible_actions` all name it, the [Policy Gate](../parts/policy-gate.md) judges the request within its automatic
limits, and every [automatic check](../parts/policy-gate.md#the-automatic-checks) passes. An undo, a repair and a
change with no undo never do.

## Limits

```json
"limits": {
  "protected": {"client": ["127.0.0.1", "::1"], "account": ["admin"]},
  "actions": {"rate_limit_logins": {
    "automatic": {"targets": ["198.51.100.0/24"], "max_duration_seconds": 300,
                  "parameters": {"per_minute": {"minimum": 1, "maximum": 10}}},
    "hard": {"max_duration_seconds": 3600, "max_per_target": {"count": 3, "window_seconds": 900}}}},
  "plans": {"automatic_steps": 1, "max_disruption": 6}}
```

- **`protected`**: for each target type, up to 32 patterns: an exact target, an address range or a prefix ending in
  `*`. A request at one is denied, whoever made it.
- **`actions.<name>.automatic`**: what a request must fit to run automatically: its targets, its longest duration (1
  second to a day), and bounds for up to 4 values (0 to 1,000,000). What it doesn't name waits for you.
- **`actions.<name>.hard`**: what stops everyone, you included: the longest duration, and at most `count` (1 to 100)
  acts on one target in `window_seconds` (60 seconds to a day). At most 20 actions have limits.
- **`plans`**: how many steps of a plan may run automatically (1 to 4, 1 without it) and how much disruption its steps
  may add up to (1 to 36, 36 without it).

## History

```json
"history": {"caution_seconds": 86400,
            "counts": ["rejected", "failed", "rolled_back", "unknown", "side_effect", "operator_undo"]}
```

An option that was rejected, failed its verification, was rolled back, has an outcome nobody could confirm, was undone
for a side effect, or that you undid before Bounded Response proposed an undo, waits for you on the same unit for
`caution_seconds`: at least 24 hours, the floor in code, and at most 30 days. `counts` lists all six. The
[decision history](../parts/decision-history.md#what-counts-against-an-option) says what counts.

## Choices that change nothing

Gather evidence, watch closer, wait for evidence and escalate are offered only where `allowed_actions` lists them, and
each of the first three only with its limits in `observe_limits`:

| Choice | Keys | Widest in code |
| --- | --- | --- |
| `watch_closer` | `max_seconds`, `default_seconds`, `threshold_percent`, `scan_seconds` | 30 minutes; rule thresholds at most halved (50 to 100 percent); a scan at most every 2 seconds (2 to 30) |
| `wait_for_evidence` | `max_seconds`, `default_seconds` | 60 minutes |
| `gather_evidence` | `per_incident`, `window_factor`, `paging_factor` | Once per incident; the window and the paging at most doubled |

A default is never longer than its maximum. Escalation needs no limits.

## A real system's policy

For a system whose data is real, trusted code narrows and tightens the pinned policy, never widens it
([real systems](../guides/real-systems.md)):

- `consented_actions` names the only actions that may change it: those its owner agreed to, with their reversals;
- an action runs automatically only if its owner agreed to it and opted its kind in: one at a time, at most one an
  hour, ten minutes apart, for at most two minutes, and never contain first.

## Changing a policy

1. Edit the reference's policy record, and move the reference's `version`.
2. In the same commit, pin the new digest: `REVIEWED_POLICY_SHA256` for the warehouse lab, `manifests/lock.json` for a
   shipped manifest's system; an offline test recomputes each. For a system you attached, run
   `bounded-agent review <system>` again.
3. Loosening a limit past its ceiling in code, or letting another kind of action run automatically, also needs a
   reviewed change to the code.

What waits under the old digest, a proposal or a grant, is cleared when the instance reads the new one.

## The model budget

| Scope | Cap | When it is reached |
| --- | --- | --- |
| One analysis: the Investigation and Response agents together | 8 calls, 150,000 tokens | It stops with `budget_exhausted` and no report; after the Investigation agent's report, trusted code's pick waits for your approval |
| One mapping by the Mapper agent | 4 calls, 100,000 tokens, its own | It stops and writes no draft |
| One system's UTC day: every agent's calls, whoever asked | `[watch] model_calls_per_day` (100) and `model_tokens_per_day` (1,000,000) | No model call until 00:00 UTC. Detection, flags, contain first, the controls in effect, approvals, undos, verification and reconciliation go on |
| What the watch starts in an hour | `[watch] model_calls_per_hour` (60) | No analysis or follow-up starts from a scan, and the flags are kept until they leave the window. Analyze now, a re-think and a map still start, within their own caps and the day's |
| One call | `max_output_tokens` in the model settings (300 to 8,000) | The provider ends the reply |

- **Before each call** an estimate is reserved against the analysis and the day: `max_output_tokens` plus the previous
  call's input tokens, or 20,000 for an analysis's first call. A call that would pass a cap isn't made.
- **After it** the usage the provider reports is counted; a call without usage counts as 25,000 tokens, an accounting
  gap. The day's counts are kept in the store, so a restart keeps them.
- **Re-thinks and follow-ups.** At most two re-thinks an incident, within the budget of the analysis whose proposal
  was rejected; at most three follow-ups, each within an analysis's own budget. With it spent, or no model, the
  fixed order answers a rejection and the Detection agent's check alone decides a follow-up.
- **A model that can't be reached** keeps the flags, and is tried again after 30 seconds, then 1, 2, 4, 8 and 15
  minutes, then every 15, until the flags leave the window; a try that reaches nothing costs nothing. A model that
  answers badly is tried once more, after 30 seconds.
- **A spent budget is never something to approve.**
- **The scorecard's live runs** (`dev/scorecard.py --live`) need `--cap`, the most calls in all, and each run keeps
  the analysis's cap.

The [settings](settings.md#watch) list the `[watch]` keys and their ranges.
