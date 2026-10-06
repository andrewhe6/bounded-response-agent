# Bounded Response Agent

Synthetic security investigation, response planning, and approved simulated containment.

## Setup

Install **Python 3.12 or newer**. Open a terminal in this repository and run:

```powershell
py project.py setup
```

On macOS/Linux, use `python3` instead of `py` in every command below.
Setup manages the Python environment for you.

## Start the dashboard

```powershell
py project.py serve
```

Your browser opens at **http://127.0.0.1:8000**.

- Each demo on the **left** has a descriptive name and its expected flow. Run one, all seven, or the test suite.
- **Reset System** cancels the active run, restores synthetic flows, and clears the dashboard.
- Follow the **HST** console on the **right**. Expand progress, individual results, or tool evidence for details.
- For a real LLM run, select a scenario and click **Run Live API**, then confirm the token cost. Your private LLM configuration is loaded automatically.
- For **External Threat: Preserve Cooling**, a validated live proposal enables **Approve Simulated Block** and **Reject Recommendation**. Approve blocks the synthetic threat flow, verifies cooling, and rolls back on failure. Reject changes no flows. These steps make no additional API requests.

Demos and automated tests need no API key and make no real LLM calls.
Run All stops at the first failed demo. Only one run can be active at a time.
Reset cannot refund tokens for a live request already sent.
Approval expires after five minutes; a new run invalidates unused approval.

Keep the terminal open. Stop the server with **Ctrl+C**; closing the browser tab leaves it running.
If the browser does not open, visit the address above yourself.

## Terminal shortcuts

```powershell
py project.py                       # All offline demos
py project.py demo mission-aware    # One demo
py project.py test
py project.py live                  # Configured LLM; type YES to confirm
```

For first-time live setup, follow [LLM configuration](GUIDE.md#llm-configuration).
For optional browser-controller checks and CI, see [development checks](GUIDE.md#baseline-and-offline-ci).

## More help

- [GUIDE.md](GUIDE.md): dashboard behavior, scenarios, tools, tests, configuration, and troubleshooting.
- [COMMANDS.md](COMMANDS.md): quick command reference.

Demo and live results include their saved trace path. Generated traces stay in ignored `runtime/traces`.
