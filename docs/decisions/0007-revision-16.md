# 0007: Revision 16, faster and clearer

**Status: accepted, 2026-12-02 (decisions D68–D71).** Person A decided alone (D56), after answering questions about
how to clean up the checklist and what to add to it: faster detection, investigation and response, and a dashboard
that shows what the agents are doing, asks for a decision only once there is one to make, and does what the
terminal does. [CHECKLIST.md](https://github.com/andrewhe6/bounded-response-agent/blob/b35d2a705d98d3aac5260431ddcf1127fb929958/CHECKLIST.md) is the plan that follows. None of these decisions changes a
safety boundary in [AGENTS.md](../../AGENTS.md#safety-boundaries); the proposal at the end would, and is not in
force.

- **D68. Revision 16: fewer areas.** Amends D57. The checklist keeps five tiers by priority: ship what is built;
  faster and clearer (new); make it robust; a product for small teams; and later, real systems and breadth, which
  were tiers 4 and 5. It has fourteen areas instead of nineteen: EASE's open tasks join SHIP and LIVE, SKILL's join
  LIVE, FAULT joins RUN, NOTIFY and EXPORT become OUT, TEAM and SIGN become TRUST, TRAFFIC joins GRADE, and USE's
  attach and policy pages join the new DASH area, beside the new SPEED area. Done tasks leave the checklist for
  [the records index](../releases/README.md), which lists each area's pull requests. A task keeps its ID when it
  changes tier; one that moves to another area takes that area's next number, and the records index lists the move.
- **D69. Decide once the Response agent is done.** Amends D36 and D39. A request can be approved, rejected or
  answered with another option, from any place (the dashboard, the hub, the terminal or MCP), only while nothing is
  being decided for its incident: no Response agent round, correction or re-think, no answer of trusted code's
  (D46) and no gate check is running for it. Until then each place shows the request, not answerable, with what the
  agents are doing, and its lifetime doesn't run. Requests of other incidents stay answerable, and an approval among
  them waits for the running stage, as it has since FIX-10. *Amended by Person A on 2026-12-03 (DASH-11):* no place
  offers such a request until it can be answered, and each says that one more will show; an answer given while
  another step runs is taken at once and runs as soon as that step ends, instead of being sent again.
- **D70. The agents' steps on the page.** The dashboard, the hub and the terminal show each agent's steps as trusted
  code records them: model rounds, what was read, the skills given, a reply refused and why, a correction, trusted
  code's answer, the gate's outcome for each option, and the Execution agent's journal entry, dispatch and checks.
  They are shown live and kept with the incident, within bounds. A model's text among them is untrusted data, shown
  as text, never as markup. No prompt, skill text, secret, token, grant or scenario label is shown, and with aliases
  on, names are shown as trusted code maps them back. Showing them asks for no extra model call or token, and the
  agents are not asked to write reasoning of their own.
- **D71. Every action in both places.** Amends D47, which asked only that what a dashboard does works from the
  terminal. Every per-system command has a dashboard control, every cross-system one a hub control, and every view a
  command, over the same route with the same checks and record. Three stay in the terminal, and the page shows each
  one's exact command with the reason: setup's model key, which never passes through a browser; `serve`; and
  `history --reseal`. The built-in demo's `demo attack` is shown the same way, as text and never a button:
  `AGENTS.md`'s line that lab operator actions stay out of the dashboard stands. A reference table lists each
  action's places, and a test fails when one is missing.

## Proposed: contain first

*2026-12-02: accepted as D73 ([0008](0008-tier-2.md)) and built by task SPEED-5.* The text below is the proposal
as it was written.

For a flag from a reviewed rule that the policy names, on a kind that both the code registry (`AUTONOMY_ELIGIBLE`)
and the pinned policy list as eligible, trusted code would send the automatic action through the Policy Gate as soon
as the flag is raised, before the analysis, with every automatic check but the model's pick. The analysis that
follows would keep it, undo it or propose more. It would amend D11 (an automatic action runs only inside an
analysis) and D46 (with no model, nothing is proposed), and it would act on a rule's flag alone, which `AGENTS.md`
says is never proof of intent. It would stay within the Policy Gate's automatic limits and never act at a protected
target; Approval only and Observe only would prevent it; and it would count against the automatic budget and the
decision history's caution (D49). The rehearsals measured 38–42 s from an attack to a verified automatic control;
this would bring it to seconds.
