# Command Reference

Run commands from the repository folder. Use `python3` instead of `py` on macOS/Linux.

| Task | Command |
| --- | --- |
| Set up or refresh dependencies | `py project.py setup` |
| Open the dashboard and start HTTP MCP | `py project.py serve` |
| Serve without opening a browser tab | `py project.py serve --no-browser` |
| Serve HTTP MCP without the dashboard | `py project.py serve --headless` |
| Serve stdio for an external MCP client | `py project.py serve --stdio` |
| Run all scripted cases | `py project.py` |
| List cases | `py project.py cases` |
| Run one case | `py project.py demo mission-conflict` |
| Run all tests | `py project.py test` |
| Run one test file | `py project.py test tests/test_events.py` |
| Filter tests | `py project.py test -- -k "stale or unavailable"` |
| Run the configured LLM | `py project.py live` |
| Compare another scenario with the LLM | `py project.py live --scenario cooling-lateral` |
| Investigate an event with the LLM | `py project.py live "Review synthetic event evt-002."` |
| Use another private LLM configuration | `py project.py live --config "C:\path\to\overrides.toml"` |
| Run a case over HTTP | `py project.py demo mission-aware --http` |
| Show help | `py project.py --help` |

`live` requires typing `YES` and can spend gateway tokens. Demos and tests make no
real LLM/API calls. Stop an HTTP server with `Ctrl+C`.
The dashboard is at `http://127.0.0.1:8000`; MCP remains at `/mcp`.
Dashboard live runs use the private configuration and require confirmation per run.

See [GUIDE.md](GUIDE.md) for case explanations, [LLM configuration](GUIDE.md#llm-configuration),
[HTTP instructions](GUIDE.md#http-and-stdio), and troubleshooting.
