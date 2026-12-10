# 0013: Real systems' safeguards

**Status: accepted, 2026-12-06 (decision D78), when Person A (D56) merged the pull request that builds task REAL-1
(the safeguards, #43); D84 ([0016](0016-revision-17.md)) then offered real systems as experimental.** It was
proposed the same day, for that merge to accept, in [CHECKLIST.md](https://github.com/andrewhe6/bounded-response-agent/blob/b35d2a705d98d3aac5260431ddcf1127fb929958/CHECKLIST.md). D58 planned real systems and said the safety boundaries hold as
written until REAL-1; this decision says how a system is known to be synthetic or real, how a real one earns its
authority, what of its data leaves this computer, and how the boundaries read once it is built. REAL-2 to REAL-6
(the systems themselves) still need it merged first.

## D78: consent, earned authority and real data

Amends D17, D26, D27 and D58.

### Synthetic or real, and the owner's consent (REAL-1a)

- **Attach asks.** Before it starts or changes anything, `bounded-agent attach` asks whether the system's data is
  synthetic (a lab, a test copy) or real. A system with a shipped manifest defaults to synthetic, since only the labs
  ship one, and can't be recorded as real; any other system has no default, so `--yes` alone can't answer it:
  `--synthetic` or `--real` does. For a real system it asks who its owner is and whether they agreed that Bounded
  Response may read what attach found (named in the record) and propose changes to it. That agreement has no
  default either, so no script gives it for a person.
- **The consent record.** `consent.json` in the private folder holds one entry per system: its kind, for a real
  system its owner and what may be read, and its steps (recorded, reviewed, automatic, withdrawn), each with when and
  by whom. Each entry is signed with the local lock's key (D27), as the local lock is, and bound to its system's name,
  so an entry edited by hand, copied to another system or written without the key doesn't verify.
- **No record.** A system with no entry is synthetic only when its manifest says so: a manifest's optional
  `"data": "synthetic"`, which the shipped manifests carry and their pins cover. Anything else observes only, and its
  status names `bounded-agent consent <system>`. A real entry beside a manifest that says synthetic observes only too:
  one of the two is wrong.
- **Detach** removes the system's entry with its pins.

### Authority that is earned (REAL-1b)

- **The standing.** Trusted code reads a system's standing from its consent record and its manifest: synthetic, real
  or unknown, and the highest mode it allows (its ceiling). The mode in force is the operator's mode (D17), capped by
  the ceiling. The operator can always step down at once; a switch above the ceiling is refused with its reason, and
  the dashboard, the terminal and the hub show why.
- **Observe only first.** A real system starts in Observe only: the grant authority refuses every grant, and every
  option the Policy Gate is asked about is denied, so nothing runs and nothing waits for approval.
- **A reviewed observation period.** After seven days, `bounded-agent consent <system> review` opens: it needs the
  system's manifest pinned in the local lock, shows the flags of those days, asks whether they were reviewed, and asks
  which of the manifest's actions the owner agreed may change the system. Those actions (with their reversals) are
  recorded, and the system moves to Approval only. Only they may run, each with the operator's exact approval.
- **Automatic, a kind at a time.** `bounded-agent consent <system> automatic <kind>` opts one kind in, with the
  owner's agreement, only after the review and only for a kind an agreed action has. Until then a real system's
  policy lists no action as eligible. A later review replaces the earlier one's changes and opt-ins.
- **A stricter policy.** A real system uses its pinned policy with its owner's limits on top, never more permissive:
  the Policy Gate denies, and the grants refuse, an action the owner didn't agree to; automatic actions run only for
  an opted-in kind, one at a time, at most one an hour, ten minutes apart, each for at most two minutes; and contain
  first (D73) never runs.
- **Withdrawal.** `bounded-agent consent <system> withdraw` records that the owner withdrew their consent: Observe
  only at once, as when the mode is switched there. Recording consent again starts a new observation period.
- **Unreadable.** A consent file that can't be read, an entry that doesn't verify, or a lock key that is missing
  leaves every system it would describe in Observe only, never in more.

### Real data (REAL-1c)

- **Aliases always.** The aliases (H2b) are on for every system that isn't known to be synthetic, whatever the
  settings say.
- **Redaction.** Before evidence from such a system reaches a model that isn't on this computer (its base URL isn't
  loopback), trusted code replaces every secret, token and email address it can recognize with a mark. A report and an
  export of such a system's records are redacted the same way, without aliases. A mark carries nothing of what it
  replaced and can't be mapped back, so a reply can't name it as a target.
- **What still leaves.** Redaction is a safeguard, not a guarantee: [model-inputs.md](../reference/model-inputs.md)
  names what still reaches a hosted model. A local model keeps all of it on this computer; setup offering one first
  waits for MODEL-2.

### The boundaries (REAL-1d)

- `AGENTS.md`'s safety boundaries say that a real system may be attached only with its owner's recorded consent and
  only within its standing; everything else they say holds for it too, and no rule a lab has is relaxed for it.
- Threat-model rows T67 to T71 name a forged or missing consent, an observation period skipped, real data sent to a
  hosted model, a control on the wrong real system, and a lab's manifest used on a real one.
- What D58's targets still need (Linux hosts, remote Docker hosts, Kubernetes) is REAL-2 to REAL-6.
