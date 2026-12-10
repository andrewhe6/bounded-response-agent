# 0016: Revision 17, a publishable product

**Status: accepted, 2026-12-07 (decisions D83–D86).** Person A decided alone (D56), after answering questions about
what a finished Bounded Response needs: who it is for, which open tasks are essential, which model and notification
choices a team gets, how real systems are offered, and what the next release is. [CHECKLIST.md](https://github.com/andrewhe6/bounded-response-agent/blob/b35d2a705d98d3aac5260431ddcf1127fb929958/CHECKLIST.md)
is the plan that follows. None of these decisions changes a safety boundary in
[AGENTS.md](../../AGENTS.md#safety-boundaries): each holds as written.

- **D83. Revision 17: a publishable product.** Amends D57 and D68. The checklist holds only the open work that makes
  Bounded Response a product a small team that self-hosts its apps could install, trust and leave running, other
  than making the repositories public (D86). Its tasks are named FINAL-01 to FINAL-15, in priority order, in three
  tiers (what a team needs; honest and checked; released), and each names the ID it had; the areas of D57 and D68
  keep naming what is built, in the records. Nothing on the list runs for more than a day: RUN-3's 24 hours and week
  become a night of at most 12 hours with scripted models, and a real system's seven days of observing leave the
  list (D84). Retired: campaigns (CAMP-1 to CAMP-5), grading, more techniques and traffic (GRADE-1 to GRADE-6), and
  steady picks (LIVE-13). Closed: LIVE-10, on the offline tests, and SHIP-7, since `warehouse-v3.4.0` and later carry
  the adapter's label (3.3.1 stays untagged). New: the model's pick kept when only its open questions overflow, a
  security review, real systems said to be experimental, current docs with screenshots, and Person A's approvals
  live from every place. Notifications go by a signed webhook, email over SMTP and the desktop. The review's one yes
  still lets the kinds a pinned policy lists run automatically, as D11 and D67 say.
- **D84. Real systems, offered as experimental.** Amends D58 and D79. The release keeps what REAL-1 to REAL-6 built
  and tested offline, and says wherever a person meets it that it is experimental. One drill on a copy with
  synthetic data of a Compose app is checked live (FINAL-10); the templates for Linux hosts, remote Docker hosts and
  Kubernetes are said to be untested, for a drill on a copy only. Their drills and live checks, and a real system's
  seven days of observing and its review, leave the list. `AGENTS.md`'s safety boundaries hold as written, so a real
  system still means the owner's own Compose app on this computer, drilled on a copy first.
- **D85. The checked model, a local one, and a daily budget.** Amends decision 0002. The Mapper, Investigation and
  Response agents keep OpenAI's Responses API, with no new client: Chat Completions servers and Anthropic's Messages
  API leave the list. Setup's default model becomes `gpt-6-luna`, the model the live checks ran on through the
  team's gateway, once OpenAI's own API is shown to serve it; its gateway choice takes a local server that serves the
  Responses API on loopback, so no evidence leaves the computer. Each system gets a daily model budget, in calls and
  tokens, which replaces the month cap (never built); `model_calls_per_hour` stays.
- **D86. Version 6.0.0, then public.** Amends D61. The next release is `v6.0.0`, a MAJOR for the change that breaks a
  script (`attach --yes` stops at whether a drafted system's data is synthetic or real). It is checked on Windows and
  Linux; macOS is said to be expected to work but untested. Someone outside the team installs it while the
  repositories are private, with read access Person A gives; both go public when Person A chooses, after it
  (SHIP-5, off the list). Still no registry (D24).
