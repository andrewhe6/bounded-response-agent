# 0010: What a joined flag owes the person

**Status: accepted, 2026-12-04 (decision D75), by Person A (D56)**, before task FIX-13 was built. FIX-13 in
[CHECKLIST.md](https://github.com/andrewhe6/bounded-response-agent/blob/b35d2a705d98d3aac5260431ddcf1127fb929958/CHECKLIST.md) asked for this decision first: found live in the FIX checks
([record](../releases/FIX-checks.md#what-the-checks-found)), the sign-in app's S2 flagged carol's sign-ins from one
address after another while `block_client -> 198.51.100.20` waited for approval; each flag named carol and a new
address, not the request's target, so each started an analysis that proposed the same block again, about three
model calls a minute. A broader join was tried then and reverted, since nothing said what a joined flag is owed if
the request it joined isn't approved.

## D75: a joined flag is analyzed again if its request is rejected or expires

Amends D64.

- **What joins.** A flag joins a request that waits for a person, with no model call, when it names that request's
  target (as D64 says) or a unit that request's analysis weighed (a target its comparison's options named), by a
  rule and techniques that analysis covered. A flag on a unit the analysis didn't weigh, by another rule or with
  another technique, is analyzed as before.
- **The request says so.** The request lists the units its joined flags named, and how many joined, on the
  dashboard's card, in the inbox and in the terminal, with what happens next.
- **Rejected or expired: analyzed again.** When the request is rejected (from any place) or expires, its joined
  flags are re-raised together, as one new analysis: never joined again, within the hourly cap (D64). After a
  rejection, that analysis's Response agent is shown the rejected options and may not pick them again, as a
  re-think (D41, D65). A flag that left the analysis's window by then says so (D45).
- **Approved: the follow-up covers them.** An approved request runs as it was approved; what goes on after its
  control, on the joined units too, is the follow-up's to analyze (D41).
- **Evidence, never authority.** A joined flag changes no option, rank, tier, check or grant; it only decides
  whether an analysis starts now or after the person's answer.
- **What it costs.** While a request waits, a flag that joins it starts no analysis, so an automatic action its
  unit might have had waits for the person's answer or the request's expiry (at most 15 minutes); contain first
  (D73) still answers a named rule's flag at once. Threat-model T61.
