# v6.0.0: the release before going public, record

Decision D90 ([0017](../decisions/0017-going-public.md)): `v6.0.0` is released from `main`, then both repositories go
public. It carries everything built since `v5.0.0`. Nothing is published to a registry (D24). The live checks that
revision 17 planned before it were dropped (D87), and are listed [below](#not-checked) as not done.

## What breaks a script

One change, so a MAJOR: `bounded-agent attach --yes` on a drafted system stops at whether the system's data is
synthetic or real, unless `--synthetic` or `--real` says it (D78). A shipped lab manifest still says it for itself.

## What is in it

| Area | What it added | Record |
| --- | --- | --- |
| LIVE, FIX, SKILL, EASE, DEMO | Every live check `v5.0.0` left; the gaps they found; reviewed skills pinned by digest; a first run in one sitting and `bounded-agent demo`, with no Docker | [LIVE-milestone.md](LIVE-milestone.md), [FIX-checks.md](FIX-checks.md), [SKILL-skills.md](SKILL-skills.md), [DEMO-rehearsal.md](DEMO-rehearsal.md) |
| CODE, SPEED, DASH | Strict types and branch coverage for the deciding code, the suite on Linux; faster stages, contain first (no shipped policy names a rule); a dashboard that shows its work, every action in both places | [CODE-health.md](CODE-health.md), [SPEED-timing.md](SPEED-timing.md), [DASH-dashboard.md](DASH-dashboard.md) |
| RUN, FIX, USE | Bounded storage and upgrades that keep everything; the gaps left; why an instance isn't acting, incident reports, recipes, expected flags, trends | [FIX-gaps.md](FIX-gaps.md), [USE-everyday.md](USE-everyday.md) |
| TRUST | Operators with roles; a bill of materials and an audit; releases signed and checked by the installers | [TRUST-checks.md](TRUST-checks.md) |
| REAL | **Experimental, untested on a real system**: a real system's owner's consent, earned authority, redacted evidence, and its targets | [REAL-safeguards.md](REAL-safeguards.md), [REAL-targets.md](REAL-targets.md) |
| OPT | Choices that change nothing, the narrowest scope first, container-level controls, flow rate limits, changes with no undo (agent contract 1.5.0) | [OPT-options.md](OPT-options.md) |
| FINAL | A day's model budget, a local model server through setup's gateway choice, notifications (a webhook, email, the desktop), the watcher watched, the model's pick kept, records out, a security review, a night unattended | [FINAL-checks.md](FINAL-checks.md) |
| Going public (D87–D90) | One email channel, with daily, weekly and monthly reports; `gpt-6-luna` by setup's default; `check --before-start`; a security policy; no plan in the repository | [0017](../decisions/0017-going-public.md) |

The version moved to `6.0.0` in `pyproject.toml`, `product/__init__.py`, both installers, the README, the install
guide, the notification and records-out examples, and the three tests that check them.

## Not checked

Each of these was planned before the release and dropped (D87); the release's notes say so.

- **The default model on OpenAI's own API**, and a local model server: every live check ran `gpt-6-luna` through the
  team's OpenAI-compatible gateway (FINAL-01's record in [FINAL-checks.md](FINAL-checks.md)).
- **A drill on a synthetic copy** of a Compose app, as a real system's review asks (FINAL-10). Real systems stay
  experimental, tested offline only.
- **A first run live from the release's wheel**, on Windows and on Linux, and an upgrade over `v5.0.0` on Windows
  (FINAL-12). The offline suite builds the wheel, and upgrades the stores of `v4.0.0` and `v5.0.0` from fixtures.
- **Requests answered live from every place**, and OPT's new controls approved live (FINAL-13).
- **Someone outside the team** installing it from the guides alone (FINAL-15).
- **Email with a real mail server**: the merged email channel and its reports ran against a stand-in SMTP client in
  the tests only.
- **macOS**: expected to work, untested (D86).

## The release gate

*To be filled in once it runs.*

## Making the release

The maintainer's steps, after the pull request merges, each with their go-ahead
([making a release](../reference/releasing.md)): the gate again on `main`'s merge commit, `dev/release_assets.py
v6.0.0 --sign` (the release key's passphrase), the tag on that commit, the GitHub release with the files and these
notes, and this record's last section. Then both repositories go public.
