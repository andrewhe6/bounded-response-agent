# Project Commands

These commands are written for Windows PowerShell. Unless a section says
otherwise, run them from the project directory:

```powershell
Set-Location "C:\Users\user\Projects\bounded-response-agent"
```

## Initial setup

Create the virtual environment once:

```powershell
py -m venv .venv
```

Install or refresh the project dependencies:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Confirm which Python installation the project is using:

```powershell
.\.venv\Scripts\python.exe --version
```

## Check the local LLM configuration

These checks confirm that the files exist without displaying the API key:

```powershell
Test-Path -LiteralPath "C:\Users\user\.bounded-response-conf\overrides.toml"
Test-Path -LiteralPath "C:\Users\user\.bounded-response-conf\llm_gateway_key.txt"
```

Both commands should return `True`.

List the filenames without showing their contents:

```powershell
Get-ChildItem -LiteralPath "C:\Users\user\.bounded-response-conf" -Force |
    Select-Object Name, Length
```

Do not run `Get-Content` against the key file, and do not paste the key into a
PowerShell command, screenshot, trace, or Git-tracked file.

## Start the MCP server

Open the first PowerShell window, move to the project, and start the server:

```powershell
Set-Location "C:\Users\user\Projects\bounded-response-agent"
.\.venv\Scripts\python.exe -m mcp_server.server --transport streamable-http
```

Leave this window open. A successful startup includes:

```text
Uvicorn running on http://127.0.0.1:8000
```

Press `Ctrl+C` in this window when you want to stop the server.

## Run offline demonstrations

Keep the MCP server running in the first window. Open a second PowerShell
window and move to the project:

```powershell
Set-Location "C:\Users\user\Projects\bounded-response-agent"
```

Run the dependent tool-call demonstration:

```powershell
.\.venv\Scripts\python.exe -m bounded_response.agent `
    --config "C:\Users\user\.bounded-response-conf\overrides.toml" `
    --offline-scenario dependent
```

Run a different list-and-inspect tool combination:

```powershell
.\.venv\Scripts\python.exe -m bounded_response.agent `
    --config "C:\Users\user\.bounded-response-conf\overrides.toml" `
    --offline-scenario alternate
```

Run the missing-evidence demonstration:

```powershell
.\.venv\Scripts\python.exe -m bounded_response.agent `
    --config "C:\Users\user\.bounded-response-conf\overrides.toml" `
    --offline-scenario unknown
```

These scenarios call the local MCP tools but use a scripted controller instead
of an LLM. They do not use API tokens.

## Run the tests

The following command creates a unique temporary directory under `.venv` for
each test run. This avoids the Windows temporary-directory permission problem
seen on this computer:

```powershell
$pytestTemp = Join-Path $PWD (".venv\pytest-user-" + [guid]::NewGuid().ToString("N"))
.\.venv\Scripts\python.exe -m pytest --basetemp $pytestTemp
```

Run only the agent and gateway-configuration tests:

```powershell
$pytestTemp = Join-Path $PWD (".venv\pytest-agent-" + [guid]::NewGuid().ToString("N"))
.\.venv\Scripts\python.exe -m pytest tests\test_agent.py --basetemp $pytestTemp
```

Run one test file when working on a particular component:

```powershell
$pytestTemp = Join-Path $PWD (".venv\pytest-component-" + [guid]::NewGuid().ToString("N"))
.\.venv\Scripts\python.exe -m pytest tests\test_detector.py --basetemp $pytestTemp
```

## Make a guarded live LLM request

First confirm that the MCP server is still running. Then, in the second
PowerShell window, run:

```powershell
.\.venv\Scripts\python.exe -m bounded_response.agent `
    --config "C:\Users\raine\.bounded-response-conf\overrides.toml" `
    "Review synthetic event evt-002 and recommend a bounded response."
```

The program displays the API-round and output-token limits before making a
request. Type `YES` exactly when you are ready to spend gateway tokens. Any
other response cancels before the API request.

For the first live test, keep the confirmation prompt. Do not add `--yes`.

## Inspect generated traces

List the five newest trace files:

```powershell
Get-ChildItem -LiteralPath "runtime\traces" -Filter "*.json" |
    Sort-Object LastWriteTime -Descending |
    Select-Object -First 5 Name, LastWriteTime, Length
```

Display the newest sanitized trace:

```powershell
$latestTrace = Get-ChildItem -LiteralPath "runtime\traces" -Filter "*.json" |
    Sort-Object LastWriteTime -Descending |
    Select-Object -First 1
Get-Content -LiteralPath $latestTrace.FullName
```

Traces should contain tool arguments, tool results, the model name, the final
answer, and token usage. They must not contain the API key.

## Show command-line help

```powershell
.\.venv\Scripts\python.exe -m bounded_response.agent --help
.\.venv\Scripts\python.exe -m mcp_server.server --help
```

## Check repository status

This displays local changes without committing or uploading anything:

```powershell
git status -sb
```

Never commit `.env`, local override files, API keys, generated events, or raw
traces.

## Common problems

### Connection refused at `127.0.0.1:8000`

The MCP server is not running. Start it in the first PowerShell window and
leave that window open.

### Override file not found

Check the exact filenames:

```powershell
Get-ChildItem -LiteralPath "C:\Users\raine\.bounded-response-conf" -Force |
    Select-Object Name, Length
```

The expected names are `overrides.toml` and `llm_gateway_key.txt`, without an
additional `.txt` extension.

### Empty key-file error

Open the key file in Notepad and place only the gateway key on one line:

```powershell
notepad "C:\Users\raine\.bounded-response-conf\llm_gateway_key.txt"
```

Do not add quotes, `OPENAI_API_KEY=`, comments, the model name, or the gateway
URL.

### Cancel a live run

At the confirmation prompt, enter anything other than `YES`. If a request is
already running, press `Ctrl+C`.
