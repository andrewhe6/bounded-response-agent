# 0009: Changes with no undo

**Status: accepted by Person A on 2026-12-06, as written; built by OPT-7.** Two details settled in the building: the
manifest names the reversible step `required_step` (the contract's `requires`; the manifest's `requires` is already a
comparison precondition, which an exact permanent action uses for the same step), and the warehouse's wipe requires the
export's own quarantine (`quarantine_export`, OPT-2a), a step of the same target. On a real system (D78) a permanent
action is denied, whatever its owner agreed to.

**Proposed, 2026-12-03 (decision D74), for Person A to accept or change (D56).** Asked by Person A on
2026-12-03, with DASH-12: some attacks call for a change that can't be undone, and the dashboard should mark it.
DASH-12 marks what is already true (a repair has no reversal; an undo the system no longer allows). Offering new
changes with no undo crosses D31 ("every new action gets a reversal, or the reason it has none") as the code reads
it today, where the manifest loader and the agent contract allow a missing reversal for a repair alone. Task OPT-7
in [CHECKLIST.md](https://github.com/andrewhe6/bounded-response-agent/blob/b35d2a705d98d3aac5260431ddcf1127fb929958/CHECKLIST.md) builds it only once this is accepted.

## Proposed: D74, permanent actions

- **What may be permanent.** A forward action whose manifest entry says `reversal: null` and gives
  `permanent_reason` (at most 200 characters, shown to the operator and the Response agent as data). Agent contract
  1.5.0, a MINOR version: the field is optional, so a 1.4.0 manifest stays valid; the kit's schema, its
  conformance suite and [the contract](../contracts/agent-contract-v1/README.md) first.
- **Never without a person.** A permanent action is never automatic, never contain first (D73) and never trusted
  code's own pick (D46): `AUTONOMY_ELIGIBLE` can't name one, a policy that lists one as eligible fails its review, and
  the Policy Gate refuses an automatic grant for one. It always needs the operator's exact approval, and the page,
  the hub and the terminal each ask for one more acknowledgement ("I understand this change can't be undone").
- **Last among the options.** It ranks as more disruptive than every reversible option of the system, so a
  re-think's rule (D41, D65) never reaches it from a reversible rejection without saying why, and the comparison
  lists it last.
- **A reversible step first, where there is one.** Each permanent action names the reversible control that must be
  in effect, verified, on the same target before it may be proposed (`requires`): a file is purged only once it is
  quarantined, an export wiped only once its flow is restricted. The gate checks it from the latest capture.
- **Verified, never rolled back.** The Execution agent verifies it by readback as any control; a failed verification
  can't roll it back, so it is reported as failed, the incident waits for a person, and a repair runs only if the
  system declares one. The decision history records it as any decision (D49), and a failure counts against it.
- **Threat model.** A new row: a wrong approval of a change that can't be taken back. What limits it: the
  acknowledgement, never automatic, ranked last, the reversible step first, and the synthetic labs alone (the
  safety boundaries stand until REAL-1).

## The labs' permanent actions (OPT-7)

Each lab release adds them in a MINOR version, with control events, `/controls` readback, a probe, the console and a
`verify.py` group, as OPT-2 does:

| Action | Systems | What it does | Its reversible step first |
| --- | --- | --- | --- |
| `purge_quarantined_file` | range, portal | Deletes a quarantined file for good | `quarantine_file` / `quarantine_document` |
| `rotate_key` | range, portal | Issues a new API key and destroys the old one | `revoke_key` / `revoke_reporting_key` |
| `purge_sessions` | sign-in app, range | Invalidates every refresh token of one account; it signs in fresh | `end_sessions` |
| `wipe_staged_export` | warehouse | Deletes the staged archive on workstation-07 | `quarantine_export` (as built) |
