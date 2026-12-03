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
- **3c, the Response agent's input ready early: measured, not built.** In the live baseline the Response agent's
  own work around its round (its capture, its tools, the comparison, the precedents, the techniques) took
  0.04–0.05 s of its 12–24 s (its span less its round and tool call). Working it out while the Investigation agent
  runs would save at most that, for a change to how the two agents' stages overlap; the task stays open for
  Person A to close.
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

Not built: analyses of separate incidents side by side. The instance holds one Investigation and Response slot and
one open incident, so two analyses at once need a slot each and per-incident state throughout; the checklist
suggests it as a task of its own.
