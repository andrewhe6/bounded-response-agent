# Install the bounded response agent

The agent installs like a program: one command, `bounded-agent`, in an environment of its own,
from the wheel on the agent's GitHub release (decisions D24, D26). Nothing is published to a
package registry. The release's installer does it in one line, and `bounded-agent setup` and
`bounded-agent attach` take it from there ([connect-a-system.md](connect-a-system.md)).

This is an educational agent. Attach it only to local Docker Compose systems with synthetic data
whose owners agreed: never to a real system, account, firewall or host.

## 1. What to have first

| What | Why | Check that it works |
| --- | --- | --- |
| Docker Desktop (or Docker Engine with Compose v2), running | The systems the agent attaches to run in it | `docker compose version` prints `Docker Compose version v2...` or later |
| A model's API key: OpenAI's, or another OpenAI-compatible gateway's that serves the Responses API (optional) | Investigation and Response call it to analyze what the agent flags | You have the key (and, for another gateway, its base URL, such as `https://gateway.example/v1`). Without one, the agent watches and flags, but analyzes nothing |

You don't need Python or pipx: the installer brings [uv](https://docs.astral.sh/uv/), and uv
brings Python 3.14.

## 2. Install

**Windows**, in PowerShell (it runs in your own session, so `bounded-agent` works there at once):

```powershell
irm https://github.com/andrewhe6/bounded-response-agent/releases/latest/download/install.ps1 | iex
```

**macOS and Linux:**

```sh
curl -LsSf https://github.com/andrewhe6/bounded-response-agent/releases/latest/download/install.sh | sh
```

The installer:

1. installs uv, if this computer has none (a pinned version, from astral.sh, into your user's
   folders);
2. has uv install the agent's wheel from the release, with Python 3.14 if this computer has
   none, in a folder of its own, and put `bounded-agent` on your PATH;
3. checks that Docker with Compose v2 is there, and says so if it isn't;
4. runs `bounded-agent setup` (step 3 below); on a first install, when a Compose project is
   running, setup then offers to go straight on to `bounded-agent attach`.

It needs no administrator rights or sudo, and changes nothing outside your user's folders.

**Success looks like** uv's `Installed 1 executable: bounded-agent`, then:

```
bounded-response-agent 4.0.0
configuration folder: ~/.bounded-response-conf
runtime folder: C:\Users\<you>\.bounded-response-runtime\default
```

Run as a file (below), the script can't change the PATH of the terminal that ran it: when that
terminal can't find `bounded-agent` yet, it says so and prints the command's full path. A new
terminal finds it.

**From a clone.** Before the release is public, or to read the script first, run it from a clone of
this repository with no argument: it builds the clone with uv (into a temporary folder; the clone
keeps the build's own `*.egg-info`, which git ignores) and installs that.

```powershell
powershell -ExecutionPolicy ByPass -File install\install.ps1
```

```sh
sh install/install.sh
```

**From files you were given.** Download `install.ps1` or `install.sh` and the
wheel (`bounded_response_agent-4.0.0-py3-none-any.whl`) from the
[release](https://github.com/andrewhe6/bounded-response-agent/releases/latest), read the script,
then give it the wheel:

```powershell
powershell -ExecutionPolicy ByPass -File install.ps1 .\bounded_response_agent-4.0.0-py3-none-any.whl
```

```sh
sh install.sh ./bounded_response_agent-4.0.0-py3-none-any.whl
```

`BRA_WHEEL` names a wheel (a file or a URL) the same way, and `BRA_NO_SETUP=1` skips the setup.

**By hand, with uv or pipx.** If you already have uv:
`uv tool install --python 3.14 <the wheel's URL or file>`. With pipx and Python 3.14:
`pipx install --python 3.14 <the wheel's URL or file>`. The source at a release tag installs the
same way (`git+https://github.com/andrewhe6/bounded-response-agent@v4.0.0`). Then run
`bounded-agent setup`.

## 3. First run

The installer runs it for you; run it yourself after a manual install, or again at any time:

```
bounded-agent setup
```

It creates the private configuration folder outside every repository, then asks which model the
agent's analyses use:

1. **openai**: OpenAI's API. Its URL is filled in; you give the model name (Enter takes
   `gpt-4.1-nano`) and paste the API key.
2. **gateway**: another OpenAI-compatible gateway that serves the Responses API. You give its base
   URL (HTTPS unless it is on `127.0.0.1`), the model name and the key.
3. **none**: no model for now. The agent watches, detects and flags, but analyzes nothing, and
   `bounded-agent check` warns about it. Run `bounded-agent setup` again to add one.

The key is taken without showing it, and never printed. Then setup makes the key that signs the
manifests you review (the local lock's) and checks this computer. **Success looks like** each
check printed as `[ OK ]` (or `[WARN]` for no model) and `Setup OK.`, then the next step. Run
again, it keeps every file that exists and changes nothing; to change your model, edit or remove
`overrides.toml` in the configuration folder and run setup again.

On a first install the installer runs `bounded-agent setup --offer-attach`: at a terminal, when
Docker runs a Compose project (the read-only `docker compose ls`), it asks "Attach the agent to it
now? [Y/n]" and a yes goes on to the guided `bounded-agent attach`. `bounded-agent attach` also runs
setup itself on a computer where it hasn't run, so after a manual install you can go straight to
attaching.

Without a terminal (a script), give the answers as options: `bounded-agent setup --base-url <url>
--model <name> --key-file <a file holding the key>`, or `bounded-agent setup --no-model`. The key
is copied, never printed.

Next: [attach the agent to a system](connect-a-system.md): `bounded-agent attach --yes`, then
`bounded-agent review <system>` to let it act.

## Where the agent keeps its files

| Folder | What is in it | Default |
| --- | --- | --- |
| Private configuration folder | The model settings (`overrides.toml`) and the API key file; the local lock (`lock.json`) and its key (`lock.key`), which pin the manifests you review; and, in `systems/<system>/`, each attached system's settings, tokens, overrides and manifest. Never inside a repository, never printed | `~/.bounded-response-conf` (Windows: `C:\Users\<you>\.bounded-response-conf`); `BRA_CONFIG_DIR` or `--config-dir` chooses another |
| Runtime folder | Each system's agent: its store (`agent.sqlite3`), journals, log and process ID, in `<system>/` | `~/.bounded-response-runtime`; `BRA_RUNTIME_ROOT` chooses another, and `BRA_RUNTIME_DIR` or `--runtime-dir` one agent's own |
| System locks | One small file per system, so only one agent writes to it | `<temp>/bounded-response-agent/locks` |
| Login entry | One per-user entry that starts the agents at login, while any system wants it (`bounded-agent autostart`) | Windows: `bounded-agent.cmd` in your Startup folder; macOS: `~/Library/LaunchAgents/org.bounded-response.agent.plist`; Linux: `~/.config/autostart/bounded-agent.desktop`; `BRA_LOGIN_HOME` names another home for it |
| The program | The agent and its Python, which uv manages | `uv tool dir` prints where; uv's own Python downloads are in `uv python dir` |

## Upgrade

Run the installer again (the one-line command, the script in an updated clone, or the script with
the new wheel); your folders are kept. It first stops every running agent (`bounded-agent stop
--all`, which remembers which it stopped): on Windows a running agent holds its files open, and the
upgrade couldn't replace them. After the install it starts those agents again (`bounded-agent
start --again`). Then check that each system's settings still pass: `bounded-agent check <system>`.

If it stops with "Access is denied", a `bounded-agent` command still runs in another terminal
(`follow`, `dashboard`, `serve`): stop it with Ctrl+C and run the installer again.

Upgrading with uv or pipx by hand, stop the agents yourself first (`bounded-agent stop --all`),
and start them again afterwards (`bounded-agent start --again`).

## Uninstall

Detach every system first: `bounded-agent detach <system>` stops its agent and, after asking,
removes its folders. Then:

```
uv tool uninstall bounded-response-agent
```

(`pipx uninstall bounded-response-agent` if you installed it with pipx.) **Success looks like**
`Uninstalled 1 executable: bounded-agent`, and `bounded-agent` is no longer found. Your folders
stay. To remove them too, delete:

- the runtime folder, `~/.bounded-response-runtime` (the agents' stores and journals);
- the private configuration folder, `~/.bounded-response-conf`. It holds your API key and each
  attached system's tokens: delete it only when no system still uses those tokens.

uv itself stays installed, with any Python it downloaded; to remove it too, follow
[uv's guide](https://docs.astral.sh/uv/getting-started/installation/#uninstallation).
