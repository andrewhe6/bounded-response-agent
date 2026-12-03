# SPEED: stage times, before and after

Each incident records when each of its stages began and ended (SPEED-1, [product/timing.py](../../product/timing.py)):
the first flagged event to its flag, the wait to settle, the Investigation agent with each model round and tool call,
the Response agent with each round and correction, the Policy Gate, the request or the automatic action, any wait
behind another stage, the control checked and sent, its verification, and the follow-up. The dashboard shows them on
the incident's steps, `status` and `follow` say the totals, and each decision's record keeps them.

`dev/timing.py` runs scorecard rows on the vendored labs in process, through a real dashboard, with the watch at its
own pace (a scan every 2 s, the dashboard open). A run ends at its decision: a verified automatic action, or a
request that waits for a person, which is never answered. Its scripted models answer after a fixed delay a round;
`--live` calls the model of the private settings within a cap.

## Baseline (SPEED-1, 2026-12-02)

### Live: 4 runs, 8 model calls of a cap of 16

Model `gpt-6-luna` through the private settings' gateway; one run each of MX-02 (the warehouse helper's upload),
MX-05 (the stager), SGN-01 (a burst of failed sign-ins) and RNG-01 (the range's brute force). Every run took one
model round a stage.

| Scenario | Decision | Settle | Investigation (its round) | Response (its round) | Gate | Flag to a decision | Flag to verified |
| --- | --- | --- | --- | --- | --- | --- | --- |
| MX-02 | automatic `restrict_network_flow` | 2.0 s | 20.4 s (20.1 s) | 12.6 s (12.5 s) | 0.00 s | 35.1 s | 35.1 s |
| MX-05 | a request | 2.0 s | 21.6 s (21.5 s) | 21.4 s (21.2 s) | 0.01 s | 45.0 s | |
| SGN-01 | a request | 2.0 s | 9.4 s (9.3 s) | 24.4 s (24.3 s) | 0.00 s | 35.8 s | |
| RNG-01 | a request | 2.0 s | 12.1 s (12.0 s) | 21.1 s (20.9 s) | 0.00 s | 35.2 s | |

Tool calls took 0.03–0.11 s, the automatic checks 0.03 s, the control checked and sent 0.02 s and its verification
0.05 s. SGN-01 and RNG-01 ended in a request where the scorecard's answer key expects the automatic rate limit: the
model picked another option this time (LIVE-13 measures how often).

### Where the time goes

Of 35–45 s from a flag to a decision, the two model rounds take 30–43 s (about 95 %), the wait to settle 2 s, and
everything trusted code does (captures, tools, the comparison, the Policy Gate, the automatic checks, the write and
its verification) under 1 s. In process the activity is flagged within the scan it happens in; on a Docker lab the
scan waits up to 2 s, and with ambient traffic settling takes three quiet scans (about 6 s), as the demo's
rehearsals measured (38–42 s to a verified automatic control, 46–64 s to a waiting proposal,
[record](DEMO-rehearsal.md#what-the-final-rehearsals-measured)).

### Scripted: 3 runs of each of six scenarios, 2 s a model round

All 18 runs reached their decision. Medians (the slowest within 0.1 s of each):

| Scenario | Settle | Investigation | Response | Flag to a decision | Flag to verified |
| --- | --- | --- | --- | --- | --- |
| MX-02 | 2.00 s | 2.07 s | 2.13 s | 6.28 s | 6.38 s |
| MX-05 | 2.00 s | 2.07 s | 2.12 s | 6.26 s | |
| SGN-01 | 2.00 s | 2.05 s | 2.08 s | 6.18 s | 6.22 s |
| SGN-02 | 2.00 s | 2.05 s | 2.07 s | 6.15 s | |
| RNG-01 | 2.00 s | 2.09 s | 2.16 s | 6.36 s | 6.42 s |
| RNG-02 | 2.00 s | 2.07 s | 2.14 s | 6.28 s | |

With the model's 4 s taken out, trusted code's part of a decision is about 2.2 s, of which 2 s is the wait to
settle: the next scan after the flag. The in-process labs have no ambient traffic, so one quiet scan settles them.

### Targets, set from this baseline

Person A asked for the targets to be set once the baseline was measured. From the numbers above:

| What | Baseline | Target | The lever |
| --- | --- | --- | --- |
| Activity to its flag on a system that serves contract 1.4.0 | up to one scan, 2 s | under 1 s | SPEED-2 |
| The wait to settle with ambient traffic | three quiet scans, about 6 s | the quiet seconds setting, 3 s | SPEED-2 |
| Flag to a verified automatic action, for a reviewed rule's flag of an eligible kind | 35 s | under 5 s | SPEED-5 |
| Flag to a decision (a proposal or an automatic action after the analysis) | 35–45 s | a median 20 % lower, live, on the same scenarios | SPEED-3 |
| An approval given while an analysis runs, to its dispatch | up to a whole analysis | the running model call's end | SPEED-4 |

SPEED-6 measures them again, live, beside this baseline.

## Faster analyses (SPEED-3, 2026-12-02)

- **3a, evidence in the first request.** Already the design: the Investigation agent's first request carries the
  window's newest 100 events, every reviewed record and the environment, and offers no tool, so the usual
  analysis is one round; every live run of the baseline was. A test now holds it
  (`tests/core/test_model_inputs.py`). The Response agent's request carries its evidence the same way.
- **3b, requests that cache.** Each request puts what doesn't change between calls first, in a fixed order
  (the Investigation agent's reference catalog, records and vetted techniques; the Response agent's policy,
  baseline, records and exact targets), and the run's report and evidence last, so the provider's prompt cache
  can serve the prefix. The analysis's budget counts the input tokens the cache served, and the Model use tab
  shows them. [model-inputs.md](../reference/model-inputs.md) says the order.
- **3c, the Response agent's input ready early.** In the live baseline the Response agent's own work around its
  round (its capture, its tools, the comparison, the precedents, the techniques) took 0.04–0.05 s of its 12–24 s
  (its span less its round and tool call). Built after that measurement: see
  [below](#the-response-agents-input-ready-early-speed-3c-2026-12-02).
- **3d, fewer refused replies.** The demo's rehearsals had one reply in five refused for an open question that
  broke its check ([record](DEMO-rehearsal.md)), and a reply whose fields broke their limits went straight to
  trusted code's pick (D46): only a citation error got a correction. Now a reply whose fields break their limits
  gets the same one correction, with the check's words; a reply the policy refuses gets none, and no check
  changes. SPEED-6's live runs count the corrections (each incident records them, SPEED-1).

## No waiting behind an analysis (SPEED-4, 2026-12-02)

An approval given while an analysis runs was answered `busy`, sent again every 2 s by every client (FIX-10), and
held the watch (#34) until the whole analysis ended: up to 35–45 s live. Now a running analysis holds after its
Investigation stage while such an approval (or an undo or a repair) waits: it keeps its own state aside, lets the
approval go, and puts its state back. When the control changed the system under its capture, the analysis stops as
stale and the watch reads again, as for any stale analysis. An approval sent during the Response stage still goes
at the analysis's end, a few hundredths of a second after its round. So the wait is at most the stage that runs,
10–24 s in the baseline, instead of the whole analysis. Writes still go one at a time, under the writer lease and
through the operations journal; threat-model T55 says what could go wrong and what stops it.

## The Response agent's input, ready early (SPEED-3c, 2026-12-02)

While the Investigation agent runs, trusted code takes the Response agent's capture of the same window and works
out what doesn't depend on the report: the tool-listing check, the reads, the comparison of every option, the flow
review, the precedents from the decision history and each option's Policy Gate outcome. The Response stage takes
it when the accepted report binds the same evidence (its digest, run, window and end); otherwise it works it out
as before. Every check that depends on the report (the reference's digest among them) still runs after it, and so
does every check after the reply. The time it takes shows as `response_ready` in the incident's times, and the Response
stage records `preflight_ready` when it used it.

What it saves is the 0.04–0.05 s measured live, so it changes no target. It adds one thing to the Response agent's
request: `gate_outcomes`, each option's outcome from the Policy Gate (automatic, approval, denied or a
recommendation) with its reason, so the model sees what the gate would say before it picks
([model-inputs.md](../reference/model-inputs.md)). The gate still judges the pick that comes back.

Checked live on 2026-12-02 with `dev/timing.py --live`, the same model as SPEED-6: MX-02 and SGN-01 once (5 calls
of a cap of 8), then SGN-01 again (2 calls of a cap of 4), 7 calls in all. The input was ready in 0.06–0.20 s, while
the Investigation agent's round took 12.8–20.4 s, and the Response agent's request went 0.003–0.007 s after the
Investigation agent ended. MX-02's control was verified automatically 44.0 s after its flag; SGN-01's request was
left unanswered, as approving is Person A's. In the first SGN-01 run the Response agent's reply was refused once,
for leaving out the other options, and corrected. The Response skill didn't say yet what `gate_outcomes` is, so now
it does, and says that `other_options` still names every other action; in the second run the reply went through
at once. One run each can't say more than that. The sign-in lab's own clock runs ten minutes behind, so its "first
flagged event to its flag" reads about 600 s there; its activity to its flag was 0.00 s.

## Analyses side by side (SPEED-4, 2026-12-02)

Separate activity flagged while an analysis runs no longer waits for that analysis to end. When its flags have
settled and their activity (the rule, and the client, account, host or source the event names) is not what a
running analysis covers, it gets an analysis of its own beside the running one, in an incident of its own, up to
`[watch] parallel_analyses` at once (2; 1 keeps one at a time). Each analysis runs in a slot of its own: its
Investigation and Response states, its captures, its approval request and its model budget, every one within
decision 0002's cap and all of them within the hourly cap (D64), which counts their calls. A request it ends in
joins Your turn and is answered on its incident; it never holds up an approval of another. When it can't finish
(the model can't be reached, the system changed), its flags go back to the watch. The same activity waits for the
analysis that covers it, as before.

Writes still go one at a time, under the writer lease and through the operations journal, and the automatic checks
refuse while another control runs. No analysis acts automatically on a target another running analysis proposes
for: that one waits for a person. A control one analysis runs makes another wait at its next boundary and read the
system again if the control changed it. Threat-model T58 says what could go wrong and what stops it;
`tests/webapp/test_side_by_side.py` holds it.

What it saves is the whole analysis that separate activity waited behind: 35–50 s live (SPEED-6). The scripted
scenarios run one activity at a time, so `dev/timing.py` doesn't measure it. It ran live once, in DASH-9's third
round on the range: the transfers' process was flagged 12 s into the page's analysis, and its own analysis
proposed 55 s later, at 21:22:38 UTC; behind the page's analysis it would have started only at 21:22:21, when
that one proposed. Both proposed the same block, and one request waited
([record](DASH-dashboard.md#measured-live-the-answers-dash-9-2026-12-03)).

## Measured live, after (SPEED-6, 2026-12-02)

`dev/timing.py --live` on the same in-process labs, now with the watch's own loop (as a server runs it, waiting for
the next event between scans on a system that serves contract 1.4.0), model `gpt-6-luna`. Two runs: the analyses
as they are now (16 model calls of a cap of 30), and contain first with every scenario's rule named, as a reviewed
policy that named it would (2 model calls of a cap of 12, both the analysis that follows, begun before the run
closed). Requests were left unanswered: approving is Person A's, so approval to a verified control isn't measured
live here (SPEED-4's boundary is tested offline).

| Scenario | Activity to flag | Settle | Investigation (round) | Response (round) | Flag to a decision | With contain first: flag to verified |
| --- | --- | --- | --- | --- | --- | --- |
| MX-02, the helper's upload | 0.03 s | 1.00 s | 28.4 s (28.0 s) | 14.7 s (14.6 s) | 44.2 s, verified 44.2 s | 0.60 s |
| MX-05, the stager | 0.03 s | 1.00 s | 25.9 s (25.8 s) | 23.4 s (23.3 s) | 50.3 s | |
| MX-06, the drop | 0.03 s | 1.00 s | 19.9 s (19.8 s) | 25.6 s (25.4 s) | 46.5 s | |
| SGN-01, the burst | 0.00 s | 1.01 s | 12.3 s (12.3 s) | 25.7 s (25.6 s) | 39.1 s | 0.30 s |
| RNG-01, brute force | 0.00 s | 1.01 s | 19.6 s (19.5 s) | 23.8 s (23.7 s) | 44.4 s | 0.35 s |
| RNG-02, exfiltration | 0.00 s | 1.01 s | 17.2 s (17.1 s) | 20.8 s (20.7 s) | 39.0 s | |
| RNG-03, ransomware | 0.00 s | 127 s | 85.2 s, two analyses (33.0 s a round) | 60.4 s, two (33.4 s) | 192.9 s | |

Against the baseline and its targets:

| What | Baseline | Target | After |
| --- | --- | --- | --- |
| Activity to its flag | up to one scan, 2 s | under 1 s | 0.00–0.03 s in process (SPEED-2's waiting read wakes the loop) |
| The wait to settle | 2 s in process; about 6 s with ambient traffic | 3 s | 1.0 s in process; `settle_seconds` (3) bounds it with traffic |
| Flag to a verified automatic action, contain first | 35 s | under 5 s | 0.30–0.60 s, no model call before it |
| Flag to a decision after the analysis | 35–45 s | a median 20 % lower | 39–50 s: not met. The model's rounds took 12–28 s each this time against 9–24 s in the baseline; trusted code's part fell from about 2.2 s to about 1.2 s |
| A reply refused, and corrected | one in five in the rehearsals | one correction enough | no reply was refused in these 10 analyses (and none in the baseline's 4): too few to show a change |

RNG-03's launch keeps going for minutes: new flags kept coming, so it settled after 127 s and its incident took two
analyses. The model's own time dominates every analysis: what this tier could cut around it (the scan, settling,
trusted code's own work) is now about a second, and the large step is contain first, for the kinds and rules a
reviewed policy allows. The prompt cache's effect (SPEED-3b) didn't show at this sample size: the round times moved
more between runs than any saving.

Live model calls for SPEED: 8 (baseline) + 16 + 2 = 26.
