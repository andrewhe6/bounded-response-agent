# Attack knowledge

Bounded Response reads a vetted subset of MITRE ATT&CK (what attackers do) and MITRE D3FEND (what counters
it). From it, trusted code says which techniques what was flagged is consistent with, what each option
counters, and works out plans of the operations a system declares that counter what was seen. All of it is
evidence and suggestion, never authority.

> **In the example.** After three wrong passwords, `198.51.100.7` signs in as `dana`. S2 flags it, consistent
> with T1110 Brute Force and T1078 Valid Accounts. A rate limit only slows the guessing and leaves the account's
> use open; disabling `dana` counters both but locks her out. Trusted code works out a lighter plan: block the
> client, then end `dana`'s sessions. The Response agent proposes it, and it waits for your approval, with
> multi-factor authentication named as what the app doesn't offer.

```mermaid
flowchart LR
    F["Flags and anomalies"] --> T["Techniques:<br/>tags, hypotheses"]
    T --> C["What each option<br/>counters (D3FEND)"]
    T --> P["Plans trusted<br/>code works out"]
    T --> M["What the system<br/>doesn't offer"]
    C --> R["Response agent"]
    P --> R
    M --> R
    R --> G["Policy Gate:<br/>an own option waits for you"]
```

## What it does

- It names the techniques a flag is consistent with, from the reviewed rules' lists: a **tag**.
- It lets the Investigation agent name others it sees in the events: a **hypothesis**, marked as such.
- It says, for each option, which techniques it counters, counters only in part, or leaves open.
- It works out plans the system's operations allow, and names countermeasures the system doesn't offer.
- It picks the playbooks the agents read: one for each tactic of a tagged technique, at most three, never from a
  hypothesis ([skills](../reference/model-inputs.md#the-skills-each-call-reads)). A playbook says what to weigh.

## How it works, step by step

1. **Tag.** Each rule, counted series and reviewed limit lists the techniques it is consistent with, or `[]`
   ([detection](detection.md#techniques-are-evidence)). A flag carries its rule's.
2. **Read.** The Investigation agent's input holds each tagged technique's vetted description and
   countermeasures, and the list it may name. Its report names up to four, each on its events.
3. **Weigh.** Beside the comparison, never inside it, trusted code adds each option's D3FEND techniques (the
   manifest's `d3fend`, or its kind's) and what they counter. A kind that only limits, a rate limit, counters
   in part.
4. **Work out plans.** At most four, each of declared operations on targets the evidence names: lighter steps
   that together counter everything seen, where no option does or only a heavier one; the same operation on
   each target, where one target alone leaves the others open; and a further step only if the activity goes on
   within five minutes, where the least disruptive option only limits it. None holds a protected target or
   goes past the policy's combined disruption.
5. **Name what is missing.** For each technique, the D3FEND techniques that would counter it and that no
   declared operation applies, reviewed ones first.
6. **Hand on.** The Response agent reads all of it. A plan it proposes, as is or changed, is its own option: the
   Policy Gate never lets that run without you the first time. A countermeasure it recommends is never sent.

## What it reads and what it produces

| It reads | It produces |
| --- | --- |
| `reference/attack/` (ATT&CK 20.1, D3FEND 1.6.0), pinned by the digest of its `SOURCE.json` | Tags on flags, incidents, evidence and records |
| The rules', series' and limits' technique lists; each action's `d3fend` or kind | The techniques beside a proposal (`techniques`): options, plans, what is missing |
| The Investigation agent's report | Hypotheses, kept apart from tags in the decision record |

## Settings and limits

| What | Value |
| --- | --- |
| Tags on a rule, series or limit; D3FEND techniques on an action | 6 |
| Techniques in a report; techniques weighed in a comparison | 4; 8 |
| Playbooks a model call reads | 3, from the tagged techniques' tactics, the first tagged first |
| Plans; steps in a plan | 4; 4 |
| A further step's wait | 300 seconds |
| A plan's combined disruption | the policy's `limits.plans.max_disruption` |

`python dev/attack_knowledge.py --check` checks the copy; `--refresh` trims it again from the releases, and
a reviewer pins the new digest. `python dev/coverage.py` writes [coverage](../systems/coverage.md).

## What it never does

- It never calls a tag or a hypothesis proof of intent, or lets one change an action, rank, tier, check or grant.
- It never runs a plan without you the first time, or a command, URL or control a system doesn't declare.
- Trusted code's own pick, when the Response agent's reply can't be used, never reads it.
- It never reads a scenario name or an answer key: no technique text a model reads carries one.

## Where to see it

- The dashboard's Evidence (*Consistent with*), the log's flag lines, and the incident.
- The Proposal card: the techniques, a *Techniques* column, the plans and what isn't offered.
- The inbox, `bounded-agent requests` and the hub: what a waiting request counters.

## Code and tests

| Part | Code |
| --- | --- |
| The vetted subset, tags and coverage | `product/techniques.py`, `dev/attack_knowledge.py`, `dev/coverage.py` |
| The playbooks, by tactic | `skills/playbook-*/SKILL.md`, `product/skills.py` |
| The read-only tool | `product/technique_tool.py` |
| What each option counters, plans, what is missing | `product/countermeasures.py` |
| Tests | `tests/core/test_techniques.py`, `test_technique_tags.py`, `test_investigation_techniques.py`, `test_countermeasures.py`, `test_skills.py` |

## Related docs

[Detection](detection.md) · [Investigation](investigation.md) · [Response](response.md) ·
[Policy Gate](policy-gate.md) · [Coverage](../systems/coverage.md) · [Glossary](../reference/glossary.md)
