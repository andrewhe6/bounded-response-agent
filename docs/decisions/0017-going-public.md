# 0017: Going public

**Status: accepted, 2026-12-10 (decisions D87–D90).** Person A decided alone (D56), before both repositories go public,
after answering questions about the plan, the email that `main` had twice, the default model and the release. None of
these decisions changes a safety boundary in [AGENTS.md](../../AGENTS.md#safety-boundaries): each holds as written.

- **D87. No plan in the repository.** Amends D83. `CHECKLIST.md` is removed, and the open work it held is dropped rather
  than moved: FINAL-01's check on OpenAI's own API, FINAL-10's drill, FINAL-11's re-read, the first run and the
  approvals live (FINAL-12, FINAL-13) and someone outside the team (FINAL-15). What is built stays in
  [the records](../releases/README.md), which say what wasn't checked; the last checklist stays at its
  [permanent address][last-checklist]. A change is still built on a branch, checked locally (D12) and merged by
  Person A through a pull request ([AGENTS.md](../../AGENTS.md#change-control)).
- **D88. One email channel.** Amends D60. A second way to send email (its own settings file and password, decision
  emails and a queue in the store, a `notify` command that clashed with FINAL-03's) merged after FINAL-03's channels and
  stopped every `bounded-agent` command. It folds into the `[notify]` table's email channel: a waiting request is
  already said there; its daily, weekly and monthly reports become `reports` in `[notify.email]`, sent by email only,
  on a schedule the instance keeps in its store; the channels' view and their test are on the hub too. One place sets
  up SMTP, and one password file holds its secret.
- **D89. `gpt-6-luna` by default.** Amends D85. Setup's default model is `gpt-6-luna`, the model every live check in
  the records ran on, through the team's OpenAI-compatible gateway; OpenAI's own API wasn't checked, and the install
  guide says so.
- **D90. `v6.0.0` first, then public.** Amends D86. `v6.0.0` is released from `main` once the release gate passes with
  `--linux`, `--browser`, `--labs` and `--docker`, with the live checks above said in its notes as not done; then both
  repositories go public, as Person A chooses. The lab repository is an optional demo: Bounded Response installs and
  runs without it. A security policy says how to report a vulnerability privately.

[last-checklist]: https://github.com/andrewhe6/bounded-response-agent/blob/b35d2a705d98d3aac5260431ddcf1127fb929958/CHECKLIST.md
