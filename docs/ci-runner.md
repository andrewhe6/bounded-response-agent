# CI without billing: the self-hosted runner

All CI in both repositories runs on a self-hosted GitHub Actions runner.
No job ever runs on a GitHub-hosted runner.

**Why.** The repositories are private. On private repositories, GitHub-hosted
runners draw from the account's metered Actions minutes, and Windows minutes
count double. Self-hosted runners don't use those minutes. GitHub announced a
per-minute platform fee for self-hosted runners in private repositories, then
postponed it in December 2025. If it returns, this decision has to be revisited.

## The rule

- Every workflow job uses `runs-on: [self-hosted, bounded-response]`.
- No job targets a GitHub-hosted label (`ubuntu-*`, `windows-*`, `macos-*`), a
  runner expression such as `${{ matrix.os }}`, or a reusable workflow.
- [`tests/test_ci_workflows.py`](../tests/test_ci_workflows.py) enforces this
  offline. It fails any job whose labels don't include `self-hosted`, because a
  GitHub-hosted runner never carries that label.
- **Backstop.** The repo owner sets the account's Actions budget to $0 under
  GitHub **Settings → Billing and licensing → Budgets and alerts**, with "stop
  usage when budget limit is reached" enabled. Then even a mistaken hosted job
  can't create a charge.

## The runner

| Item | Value |
| --- | --- |
| Repository | `andrewhe6/bounded-response-agent` |
| Name | `person-a-laptop` (Person A's Windows laptop) |
| Labels | `self-hosted`, `Windows`, `X64`, `bounded-response` |
| Version | `actions/runner` v2.338.2, win-x64, SHA-256 checked against the release notes |
| Install directory | `C:\actions-runner\bounded-response-agent` (outside every repo) |
| Runs as | The laptop user's own account, not a service |

Jobs run only while the runner is running. A job queued while it's stopped waits
and starts when the runner comes back, for up to 24 hours.

- **Start:** run `C:\actions-runner\bounded-response-agent\run.cmd`, and leave
  the window open (minimizing it is fine).
- **Stop:** press Ctrl+C in that window.
- **Start at logon (optional):** put a shortcut to `run.cmd` in the Windows
  Startup folder (`shell:startup`), with its working directory set to the
  install directory and its window set to minimized.
- **Remove:** run `config.cmd remove --token <token>` in the install directory.
  Get the token from the repo's **Settings → Actions → Runners → Remove**, then
  delete the directory.

GitHub gives a personal account's runners to one repository each.
bounded-response-docker registers one runner of its own (P1.2e), in its own
directory under `C:\actions-runner\`, with the same `bounded-response` label.
That runner serves both of its apps' workflows; that repo's `CI_SETUP.md`
describes it.

## What a CI run does

1. Checks out the commit, without persisting credentials.
2. Creates a fresh Python 3.14 virtual environment in the job's temp directory
   (`py -3.14`).
3. Installs `requirements.txt`.
4. Runs `pytest -q -p no:cacheprovider` with nothing deselected. During this
   step, `USERPROFILE` and `HOME` point at an empty temp directory, so tests
   can't read the private `~/.bounded-response-conf` or the API key.

## Security notes

- The runner executes whatever a workflow on a pushed branch or pull request
  says, with the laptop user's permissions. Only the two collaborators can push.
  Pull requests from forks of a private repository don't run workflows unless
  that setting is enabled, so leave it off.
- The empty home directory protects against accidental reads, not deliberate
  ones. It isn't a sandbox. Review workflow and test changes as you would any
  code that runs on your machine.
- The runner's credentials live in the install directory, never in a repo.
