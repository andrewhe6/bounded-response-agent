# Bounded Response Agent

Synthetic security investigation, response planning, and operator-approved containment.
The simulated MVP compares six alternatives and exposes 18 MCP tools.

## Setup

Install **Python 3.12 or newer**, then run from this repository:

```powershell
py project.py setup
py project.py check
py project.py serve
```

On macOS/Linux, use `python3` instead of `py`. Setup manages the existing Python
dependencies in `.venv`; subsequent launcher commands use that environment.
The dashboard opens at **http://127.0.0.1:8000**; MCP stays at `/mcp`.
Keep the terminal open. Stop the server with **Ctrl+C**.
`check` inspects live settings and credential availability without reading a key or
contacting the gateway. Configure live access as described below, or use scripted
demos while settings are unavailable.

## Use the dashboard

Start with **Next operator step** for current cooling/threat conditions and a link to
the relevant review, progress, or outcome. Status colors accompany explicit labels.

- Start in **Live LLM** with the default external-block scenario. Select demonstration conditions, click
  **Run Live API**, and confirm the cost of one bounded request.
- Review the six alternatives, exact scope, ordered steps, and five-minute deadline.
  **Approve** authorizes only that synthetic response; **Reject** records the decision.
- Watch three observations over four seconds per checkpoint. Backup monitoring must
  pass its checkpoint before isolation. Failed checks trigger bounded failure rollback.
- After verified containment, **Request Undo Review** builds a restoration proposal.
  **Approve Undo** is a separate decision that can reopen previous threat access.
- **Reset System** cancels and waits for cleanup, restores every synthetic state domain,
  and clears the dashboard. Use Reset before switching a modified scenario.
- Expand **Scripted demos** for 15 offline cases, Run All, or automated tests without an API key.

The stage strip tracks evidence, proposal, decision, and observed outcome. Current
state names the observed scenario independently of the next scenario selection.
The HST console, exact flow state, timelines, token counts, and expandable evidence
show what happened. Console summaries include action scope, passing observations,
restoration order, and omitted-entry counts; full evidence stays expandable.
Approval, execution, recovery, and undo make no additional LLM
requests. Provider failure or rejected output preserves the checked comparison and
cannot enable containment. There is one simulation and one job across all tabs.
Reset preserves saved traces and cannot refund already-sent API requests.

## Terminal shortcuts

```powershell
py project.py                         # All offline demos
py project.py demo mvp-backup          # Planning demonstration, no execution
py project.py test
py project.py check --config "C:\path\to\overrides.toml"  # Settings check only
py project.py live --scenario mvp-identity  # Proposal only; type YES to confirm
```

Scripted demos and terminal live runs use in-process MCP by default. Add `--http`
to use a separately running HTTP server. Bare `py project.py live` compares the
legacy `cooling-egress` scenario; the dashboard defaults to `mvp-egress`.
Node.js is needed only for the separate browser-controller check:
`node --test tests/dashboard_ui.test.cjs`.

For live setup, see [LLM configuration](GUIDE.md#llm-configuration). Existing private
configurations need `max_tool_calls >= 9`; **12 is recommended**. Insufficient limits
are rejected, and private settings are never silently increased.
Changing settings after opening live confirmation requires reviewing and confirming
the refreshed model and limits. No request is sent with an outdated confirmation.

Use the [live response workflow](GUIDE.md#live-response-workflow),
[development checks](GUIDE.md#baseline-and-offline-ci), and [COMMANDS.md](COMMANDS.md).
Demo/live results include a sanitized trace path under ignored `runtime/traces` when
the trace can be saved. A failed save shows a warning and preserves returned evidence
in the current session; the separate operator-decision save is required for execution.
Controls affect isolated process memory only; fixtures remain read-only.

## Development foundation

Read [ARCHITECTURE.md](ARCHITECTURE.md) for module ownership, evidence/control adapter
contracts, and the additional work required before a real network integration.
The current adapters use synthetic files or memory only. Policy, human approval,
execution, observations, and recovery remain deterministic and separately testable.
See [current verification](GUIDE.md#foundation-review-verification) for test results
and the limits of live-provider coverage.
