# Security

Bounded Response watches a system and may change it within limits a person reviewed, so a flaw in it can matter more
than a flaw in an ordinary tool. Please report one privately.

## Reporting a vulnerability

Use GitHub's private reporting: **Security → Report a vulnerability** on this repository. Please don't open a public
issue, pull request or discussion for it. Include:

- the version (`bounded-agent version`) and the operating system;
- what an attacker controls (an event's field, a log line, a model's reply, a request to a loopback port, a file in the
  private folder) and what they gain;
- the smallest steps that show it, on a lab or an app with synthetic data, never on a system you don't own.

This is an educational project, maintained on a best-effort basis by its authors. A report is answered when it is read,
and a fix goes into the next release, which says what was fixed once it is out.

## What is in scope

- This repository: the `bounded-agent` program, its dashboard, hub and MCP server, the agents' instructions, the Policy
  Gate and the grants, the connectors, the adapter template, the contract kit, the installers and the release's files.
- Anything that lets a model, an event, a log line or a web page get an action past the Policy Gate, a grant, the
  operator's mode or a real system's standing; reach a secret, a token or the private folder; or send evidence where
  [what the model sees](docs/reference/model-inputs.md) says it doesn't go.

Out of scope: the risks [the threat model](docs/reference/threat-model.md) records as accepted, unless a report shows
one is worse than it says; the [lab systems](https://github.com/andrewhe6/bounded-response-docker), which are built to be
attacked (their own flaws are welcome as issues there); and a model proposing a poor option that the Policy Gate's
limits still hold.

## Supported versions

Only the latest release gets fixes. A release's files are signed, and the installer checks them:
[check a release by hand](docs/guides/install.md#check-a-release-by-hand) says how to check them yourself.
