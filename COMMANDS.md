# Command Reference

Run commands from the repository folder. Use `python3` instead of `py` on macOS/Linux.

| Task | Command |
| --- | --- |
| Set up or refresh dependencies | `py project.py setup` |
| Check live readiness without reading a key or making an API call | `py project.py check` |
| Check another private configuration | `py project.py check --config "C:\path\to\overrides.toml"` |
| Open the dashboard and start HTTP MCP | `py project.py serve` |
| Serve without opening a browser tab | `py project.py serve --no-browser` |
| Serve HTTP MCP without the dashboard | `py project.py serve --headless` |
| Serve stdio for an external MCP client | `py project.py serve --stdio` |
| Run all scripted cases | `py project.py` |
| List cases | `py project.py cases` |
| Run one case | `py project.py demo mission-conflict` |
| Compare backup/isolation offline | `py project.py demo mvp-backup` |
| Run all tests | `py project.py test` |
| Run browser-controller tests with Node.js | `node --test tests/dashboard_ui.test.cjs` |
| Run one test file | `py project.py test tests/test_events.py` |
| Check review and recovery regressions | `py project.py test tests/test_review.py` |
| Check source/control adapters, partial failures and repeated resets | `py project.py test tests/test_foundation.py` |
| Filter tests | `py project.py test -- -k "stale or unavailable"` |
| Run the configured LLM | `py project.py live` |
| Compare another scenario with the LLM | `py project.py live --scenario cooling-lateral` |
| Propose identity containment | `py project.py live --scenario mvp-identity` |
| Investigate an event with the LLM | `py project.py live "Review synthetic event evt-002."` |
| Use another private LLM configuration | `py project.py live --config "C:\path\to\overrides.toml"` |
| Run a case over HTTP | `py project.py demo mission-aware --http` |
| Run all cases over HTTP | `py project.py demo all --http` |
| Use an existing HTTP listener on another port | `py project.py demo mvp-backup --http --mcp-url http://127.0.0.1:8001/mcp` |
| Show help | `py project.py --help` |

`live` requires typing `YES` and can spend gateway tokens. Demos and tests make no
real LLM/API calls. Stop an HTTP server with `Ctrl+C`.
The dashboard is at `http://127.0.0.1:8000`; MCP remains at `/mcp`.
Dashboard live runs use the private configuration and require confirmation per run.
`check` reports settings readiness; gateway functionality is verified only by a
confirmed live request. CLI and dashboard share settings parsing. Changes after
opening the cost dialog require a fresh confirmation.
Planning requires nine evidence calls; private `max_tool_calls` must be at least 9
(12 recommended). All 15 scripted cases and tests are credential-free.

Bare `py project.py` runs every scripted case; `py project.py demo` runs only
`mission-aware`. Bare `py project.py live` plans `cooling-egress`, while the dashboard
defaults to `mvp-egress`. Demo/live CLI commands use in-process MCP unless `--http`
is supplied. HTTP examples require a server in another terminal; `--mcp-url` requires
`--http`. Node.js is required for controller tests only; no npm packages are needed.

Approved execution and manual undo use the dashboard: select the scenario and fixed
fault preset before confirming Live API, review the exact sequence, then Approve or
Reject. After verified containment, Request Undo Review and separately Approve Undo.
Reset is required before switching a modified scenario. Terminal live commands
propose decisions without granting operator authority.

For a clearly labeled rehearsal without real API calls:

```powershell
.\.venv\Scripts\python.exe tests/fixtures/approval_http_server.py --port 8001
node --test tests/dashboard_ui.test.cjs
```

Stop the rehearsal with Ctrl+C and use `py project.py serve` for the normal live path.
The fixture labels its provider `synthetic-mocked-model`; its displayed request/token
counts are synthetic test values, not paid usage or proof of gateway functionality.

For the normal dashboard on another loopback port, use the project environment:

```powershell
.\.venv\Scripts\python.exe -m mcp_server.server --transport streamable-http --host 127.0.0.1 --port 8001 --path /mcp --no-browser
```

Open `http://127.0.0.1:8001` manually. This command starts a foreground server; run
HTTP clients from another terminal. On macOS/Linux, use `.venv/bin/python` for direct
module and rehearsal commands.

If the Windows launcher or sandbox prevents local MCP sockets from starting, run the
existing environment directly in a local terminal:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

See [GUIDE.md](GUIDE.md) for case explanations, [LLM configuration](GUIDE.md#llm-configuration),
[HTTP instructions](GUIDE.md#http-and-stdio), and troubleshooting.
See [ARCHITECTURE.md](ARCHITECTURE.md) for adapter contracts and extension boundaries.
