# Install the bounded response agent

The agent installs like a program: one command, `bounded-agent`, in its own isolated environment,
from the wheel on the agent's GitHub release (decision D26). Nothing is published to a package
registry. Once it is installed, `bounded-agent setup` prepares this computer, and `bounded-agent
attach` connects the agent to a system ([connect-a-system.md](connect-a-system.md)).

This is an educational agent. Attach it only to local Docker Compose systems with synthetic data
whose owners agreed: never to a real system, account, firewall or host.

## 1. What to install first

| What | Why | Check that it works |
| --- | --- | --- |
| Python 3.14 | The agent runs on it | `py -3.14 --version` on Windows, `python3.14 --version` on macOS and Linux, prints `Python 3.14.x` |
| pipx | Installs the agent in its own environment and puts `bounded-agent` on your path | `pipx --version` prints a version |
| Docker Desktop (or Docker Engine with Compose v2) | The systems the agent attaches to run in it | `docker compose version` prints `Docker Compose version v2...` or later |
| An OpenAI-compatible model gateway and its API key | Monitor and Decision call it | You have its base URL (such as `https://gateway.example/v1`) and a key |

To install pipx:

- **Windows:** `py -3.14 -m pip install --user pipx`, then `py -3.14 -m pipx ensurepath`, and open a
  new terminal.
- **macOS:** `brew install pipx`, then `pipx ensurepath`.
- **Linux:** your distribution's `pipx` package, or `python3.14 -m pip install --user pipx`, then
  `pipx ensurepath`.

## 2. Install

Copy the wheel's link from the [latest release](https://github.com/andrewhe6/bounded-response-agent/releases/latest)
(the asset named `bounded_response_agent-<version>-py3-none-any.whl`) and install it:

```
pipx install --python 3.14 https://github.com/andrewhe6/bounded-response-agent/releases/download/v4.0.0/bounded_response_agent-4.0.0-py3-none-any.whl
```

A downloaded wheel installs the same way from its path (`pipx install --python 3.14
.\bounded_response_agent-4.0.0-py3-none-any.whl`), and so does the source at a release tag
(`pipx install --python 3.14 git+https://github.com/andrewhe6/bounded-response-agent@v4.0.0`).

**Success looks like** pipx saying `installed package bounded-response-agent 4.0.0` and that
`bounded-agent` is now available. Then:

```
> bounded-agent version
bounded-response-agent 4.0.0
configuration folder: ~/.bounded-response-conf
runtime folder: C:\Users\<you>\.bounded-response-runtime\default
```

## 3. First run

```
bounded-agent setup
```

It creates the private configuration folder outside every repository, asks for the model gateway's
base URL and the model name, and takes the API key without showing it. Then it checks this
computer. **Success looks like** each check printed as `[ OK ]` and `Setup OK.`, then the next
step. Run it again at any time: it keeps every file that exists and changes nothing.

Without a terminal (a script), give the answers as options: `bounded-agent setup --base-url <url>
--model <name> --key-file <a file holding the key>`. The key is copied, never printed.

Next: [attach the agent to a system](connect-a-system.md).

## Where the agent keeps its files

| Folder | What is in it | Default |
| --- | --- | --- |
| Private configuration folder | The model settings (`overrides.toml`) and the API key file; the local lock (`lock.json`) and its key (`lock.key`), which pin the manifests you review; and, in `systems/<system>/`, each attached system's settings, tokens, overrides and manifest. Never inside a repository, never printed | `~/.bounded-response-conf` (Windows: `C:\Users\<you>\.bounded-response-conf`); `BRA_CONFIG_DIR` or `--config-dir` chooses another |
| Runtime folder | Each system's agent: its store (`agent.sqlite3`), journals, log and process ID, in `<system>/` | `~/.bounded-response-runtime`; `BRA_RUNTIME_ROOT` chooses another, and `BRA_RUNTIME_DIR` or `--runtime-dir` one agent's own |
| System locks | One small file per system, so only one agent writes to it | `<temp>/bounded-response-agent/locks` |

## Upgrade

Install the new release's wheel over the old one; your folders are kept:

```
pipx install --force --python 3.14 <the new release's wheel URL>
bounded-agent version
```

Then run `bounded-agent check` to see that your settings still pass.

## Uninstall

```
pipx uninstall bounded-response-agent
```

**Success looks like** `uninstalled bounded-response-agent!`, and `bounded-agent` is no longer
found. Your folders stay. To remove them too, detach every system before you uninstall
(`bounded-agent detach <system>` stops its agent and removes its folders), or stop every agent
(`bounded-agent stop <system>`) and, once uninstalled, delete:

- the runtime folder, `~/.bounded-response-runtime` (the agents' stores and journals);
- the private configuration folder, `~/.bounded-response-conf`. It holds your API key and each
  attached system's tokens: delete it only when no system still uses those tokens.
