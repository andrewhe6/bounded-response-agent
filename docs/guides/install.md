# Install Bounded Response

Bounded Response installs like a program. You get one command, `bounded-agent`, in an environment
of its own. The installer takes one line, and `bounded-agent setup`,
[`bounded-agent attach`](attach.md) and its review take it from there, in one sitting.

This is an educational program. Attach it only to local Docker Compose systems with synthetic data
whose owners agreed. Never attach it to a real system, account, firewall or host.

## 1. What to have first

| What | Why | Check that it works |
| --- | --- | --- |
| Docker Desktop (or Docker Engine with Compose v2), running | The systems you attach run in it | `docker compose version` prints `Docker Compose version v2...` or later |
| A model (optional): an API key from OpenAI or another OpenAI-compatible gateway that serves the Responses API, or a local server on this computer that serves it | The Mapper, Investigation and Response agents call the model ([choosing one](#choosing-a-model)) | You have the key and, for another gateway, its base URL, such as `https://gateway.example/v1`; a local server answers at its own, such as `http://127.0.0.1:1234/v1` |

Without a model, Bounded Response watches and flags, but analyzes nothing. You don't need Python or
pipx: the installer brings [uv](https://docs.astral.sh/uv/), and uv brings Python 3.14.

Bounded Response is checked on Windows and Linux. macOS is expected to work, but untested: its installer, login
entry and desktop notifications have run on no Mac.

## 2. Install

### With the one-line installer

It installs the latest release.

**Windows**, in PowerShell:

```powershell
irm https://github.com/andrewhe6/bounded-response-agent/releases/latest/download/install.ps1 | iex
```

**macOS and Linux:**

```sh
curl -LsSf https://github.com/andrewhe6/bounded-response-agent/releases/latest/download/install.sh | sh
```

### From a clone

Use this before the release is public, or to read the code first. You also need git.

**Windows:**

```powershell
git clone https://github.com/andrewhe6/bounded-response-agent.git
cd bounded-response-agent
powershell -ExecutionPolicy ByPass -File install\install.ps1
```

**macOS and Linux:**

```sh
git clone https://github.com/andrewhe6/bounded-response-agent.git
cd bounded-response-agent
sh install/install.sh
```

With no wheel named, the script builds the clone with uv in a temporary folder and installs it.

### From files you were given

Download `install.ps1` or `install.sh` and the wheel from the
[release](https://github.com/andrewhe6/bounded-response-agent/releases/latest). Read the script,
then give it the wheel:

```powershell
powershell -ExecutionPolicy ByPass -File install.ps1 .\bounded_response_agent-5.0.0-py3-none-any.whl
```

```sh
sh install.sh ./bounded_response_agent-5.0.0-py3-none-any.whl
```

`BRA_WHEEL` names a wheel (a file or a URL) the same way. `BRA_NO_SETUP=1` skips the setup. A wheel you name isn't
checked against the release's signature, and the installer says so: check it by hand first, as
[below](#check-a-release-by-hand). To have the installer check it, put the release's files in one folder and name
the folder instead, with `BRA_RELEASE` (a folder or a URL); the wheel is then checked as a downloaded one is.

### By hand, with uv or pipx

- uv: `uv tool install --python 3.14 --constraints requirements.lock <the wheel's URL or file>`, with the
  lock the wheel carries (`config/requirements.lock`): the same versions as the installer, though by hand nothing
  checks their hashes
- pipx, with Python 3.14: `pipx install --python 3.14 <the wheel's URL or file>`
- From the source at a release tag: give either one
  `git+https://github.com/andrewhe6/bounded-response-agent@<tag>`.

Then run `bounded-agent setup`.

### What the installer does

1. It installs uv, if this computer has none (a pinned version, from astral.sh).
2. It checks the release (TRUST-2). It downloads the wheel with the release's `SHA256SUMS` and `SHA256SUMS.sig`,
   checks that `SHA256SUMS` is signed by the project's release key, which the installer pins, and that the wheel
   has the digest it names. It checks with `cryptography`, installed into a scratch folder against hashes the
   installer pins too, so nothing unchecked runs first. Any failure installs nothing. A wheel you named, or one
   built from a clone, isn't checked, and it says so.
3. uv installs the wheel, with Python 3.14 if this computer has none, in a folder of its own. It
   puts `bounded-agent` on your PATH. Every dependency is the version the release's lock names
   (`config/requirements.lock`, carried in the wheel), and each is then installed again, checked against the
   lock's hash, so two installs of one release get the same bytes. A mismatch installs nothing. Beside the installed
   program it writes what it checked, which `bounded-agent version` prints.
4. It checks that Docker with Compose v2 is there, and says so if it isn't.
5. It runs `bounded-agent setup`. On a first install, when a Compose project is running, setup
   names the projects that say how they attach (or the running ones) and offers to go on to
   `bounded-agent attach`; that one yes is attach's too.

It needs no administrator rights and changes nothing outside your user's folders.

**Success looks like** uv's `Installed 1 executable: bounded-agent`, then:

```
bounded-response-agent 5.0.0
private folder: ~/.bounded-response-conf
runtime folder: C:\Users\<you>\.bounded-response-runtime\default
dependency lock: 33 packages, sha256 <the lock's digest>
release check: wheel sha256 <the wheel's digest>, signature verified with ed25519:<the key's fingerprint>
```

### Check a release by hand

Each release from `v5.1.0` on carries `SHA256SUMS`, the digest of each of its files, and `SHA256SUMS.sig`, the
signature of it by the project's release key (Ed25519, decision D77). The installers check the wheel; to check the
installers themselves, or a wheel you were given, download the files into one folder and, with Python 3.14:

```sh
python -m pip install cryptography
python -c "import base64,sys; from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey as K; K.from_public_bytes(base64.b64decode(sys.argv[1])).verify(base64.b64decode(open('SHA256SUMS.sig','rb').read()), open('SHA256SUMS','rb').read()); print('signed')" <the release key>
sha256sum --check SHA256SUMS
```

The release key is the `RELEASE_KEY` line of `install.sh` (and the `$ReleaseKey` line of `install.ps1`), and
`bounded_agent/release_key.py` in the repository; check that they agree. On Windows,
`Get-FileHash <file>` prints each digest to compare with `SHA256SUMS`. A one-line install trusts the place the
installer comes from: this check is how to trust it less.

## 3. First run

The installer runs setup for you. Run it yourself after a manual install, or again at any time:

```
bounded-agent setup
```

It creates the private folder outside every repository. Then it asks which model to use:

1. **openai** (Enter takes it): OpenAI's API, with `gpt-6-luna` (`--model` names another). You paste the
   API key, or, when `OPENAI_API_KEY` is set in your shell, answer yes to use it.
2. **gateway**: another OpenAI-compatible gateway that serves the Responses API, or a local server on this computer
   that does. You give its base URL (HTTPS unless it is on `127.0.0.1` or `localhost`) and the model name. A gateway
   needs its key; a local server is asked for one only when you say it needs one.
3. **none**: no model for now. Run `bounded-agent setup` again to add one.

**What a model sees.** With a hosted model, each analysis sends its provider the system's events (client addresses,
account and document names among them), the system's reviewed baseline and map, and Bounded Response's comparison of
the options. The key only authenticates the request; your tokens, grants, store and journals never leave this
computer. `aliases = true` in `overrides.toml` sends stable aliases instead of those names, and a local server sends
nothing off this computer unless it sends it on. [What the model sees](../reference/model-inputs.md) lists every field.

Setup takes the key without showing it, and never prints it. Then it makes the key that signs your
reviews, and checks this computer, printing only the checks that warn or fail. **Success looks like**
`5 check(s) passed.` (with no model, a `[WARN]` and 3) and `Setup OK.`

Run again, setup keeps every file that exists. To change your model, edit or remove
`overrides.toml` in the private folder and run setup again; remove the key file too when the new choice takes another
key, or none, since a kept key is sent to whichever URL `overrides.toml` names.

For a script, give the answers as options: `bounded-agent setup --base-url <url> --model <name>
--key-file <a file holding the key>`, or `bounded-agent setup --no-model`. A script uses `OPENAI_API_KEY`
only when its answers file says `"api_key_env": true`. For a local server that needs no key, leave out `--key-file`.

On a first install, setup then names the running projects and, after one yes, goes on into
[attach](attach.md) and its review: the whole first run in one sitting, as the
[README](../../README.md#the-first-run-as-it-appears) shows it. Otherwise, next:
[attach a system](attach.md).

### Choosing a model

| Choice | Where an analysis's input goes | What you need |
| --- | --- | --- |
| **openai** | OpenAI's API | An OpenAI API key. Setup's model is `gpt-6-luna`; `--model` names another |
| **gateway**, off this computer | That gateway, over HTTPS, and whichever provider it sends it on to | Its base URL, the model's name and its key |
| **gateway**, a local server | That server alone: nothing leaves this computer, unless the server sends it on (a proxy does) | A server that runs the model and serves the Responses API, the model's name as the server lists it, and a key only if it needs one |
| **none** | Nowhere: nothing is analyzed | Nothing. Bounded Response watches, detects and flags |

**A local server.** A server on this computer that serves the Responses API, such as LM Studio or vLLM, can stand in
for a provider. Load the model and serve it on `127.0.0.1`, on a port outside 8000–8199, which the dashboards and the
hub use (vLLM's own default is 8000). Then run `bounded-agent setup`, choose **gateway**, give its base URL, such as
`http://127.0.0.1:1234/v1`, and the model's name as the server lists it (`GET /v1/models`), and press Enter when it
asks whether the server needs a key: the key file then holds a placeholder, which the server ignores. An instance
attached with `--container` can't reach it, because there `127.0.0.1` is the container itself.

**What the server must do.** Each model call is a `POST` to `<base URL>/responses`. The server must:

- keep its reply to the strict JSON schema the call names (`text.format` of type `json_schema`, with `strict: true`);
- serve a correction round, which names the reply before it (`previous_response_id`);
- take the Mapper agent's one function tool (`strict: true`);
- answer within 90 seconds;
- say how many tokens it used (`usage`). A reply that doesn't counts 25,000 tokens against the analysis's model
  budget and the [day's](../reference/settings.md#watch).

A server that serves only Chat Completions (`/v1/chat/completions`), or that can't keep a reply to the strict JSON
schema, is **unsupported**: Bounded Response has no other client. Its replies are refused as malformed, so no analysis
finishes ([when an analysis fails](../parts/investigation.md#when-an-analysis-fails)).

**The default model.** `gpt-6-luna` is the model every live check in [the scorecard](../evaluation/scorecard.md) and
the records ran on, through an OpenAI-compatible gateway. The same rows weren't run on OpenAI's own API or on a local
server (D89). Setup doesn't call the model: if OpenAI's API doesn't serve it to your key, the first analysis fails
and says why ([when an analysis fails](../parts/investigation.md#when-an-analysis-fails)); `setup --model` names
another, or edit the `model` line of `overrides.toml`.

**Another model, other answers.** The model weighs the evidence and proposes; it decides nothing.
[The scorecard](../evaluation/scorecard.md) records how the models it ran on decided. Another model may weigh the
evidence worse, and propose a more disruptive option, one that fits less, or none. What may run holds whatever it
says: trusted code checks every citation and every pick, the Policy Gate takes each option's tier from the pinned
policy, nothing runs without a grant, and an automatic action runs only within the pinned limits. From a clone,
`dev/scorecard.py --live --cap N` runs the scorecard's rows on the model your settings name, with at most N calls.

## Where the files are

| Folder | What is in it | Default |
| --- | --- | --- |
| Private folder | The model settings (`overrides.toml`) and the API key file; the local lock (`lock.json`), the consent record (`consent.json`) and their key (`lock.key`); and, in `systems/<system>/`, each attached system's settings, tokens, overrides and manifest. Never inside a repository, never printed | `~/.bounded-response-conf`; `BRA_CONFIG_DIR` or `--config-dir` names another |
| Runtime folder | One folder per system, `<system>/`: the store (`agent.sqlite3`), the journals, the log and the process ID | `~/.bounded-response-runtime`; `BRA_RUNTIME_ROOT` names another, and `BRA_RUNTIME_DIR` or `--runtime-dir` one instance's own |
| System locks | One small file per system, so that only one instance writes to it | `<temp>/bounded-response-agent/locks` |
| Login entry | One per-user entry that starts the instances when you log in, while any system wants it | Windows: `bounded-agent.cmd` in your Startup folder; macOS: `~/Library/LaunchAgents/org.bounded-response.agent.plist`; Linux: `~/.config/autostart/bounded-agent.desktop`; `BRA_LOGIN_HOME` names another home for it |
| The program | Bounded Response and its Python, which uv manages | `uv tool dir` prints where |

[settings.md](../reference/settings.md) lists every setting.

## Upgrade

Run the installer again: the one-line command, the script in an updated clone (`git pull` first), or
the script with the new wheel. Your folders are kept. The installer stops every running instance,
because Windows can't replace files that are open, and starts the same ones again afterwards. Then
check each system: `bounded-agent check <system>`.

What an upgrade keeps (RUN-2): every attached system, its settings and tokens, the local lock's pins and its key,
`records.key`, and each instance's runtime folder with its journals and their chains. The first time an instance
starts on the new version, its store is copied beside itself (`agent.sqlite3.schema-8.bak`, the newest three kept)
and then migrated forward; if the copy can't be made, the store is left as it was and the instance says why.
`bounded-agent list` shows the version each instance last ran. Going back to an older version leaves a store the
newer one wrote as it is: `start` refuses it and names the version that wrote it.

To upgrade with uv or pipx by hand, stop the instances yourself first (`bounded-agent stop --all`)
and start them again afterwards (`bounded-agent start --again`).

## Uninstall

Detach every system first. `bounded-agent detach <system>` stops its instance and, after asking,
removes its folders. Then:

```
uv tool uninstall bounded-response-agent
```

(`pipx uninstall bounded-response-agent` if you installed it with pipx.) **Success looks like**
`Uninstalled 1 executable: bounded-agent`. Your folders stay. To remove them too, delete:

- the runtime folder, `~/.bounded-response-runtime`;
- the private folder, `~/.bounded-response-conf`. It holds your API key and each attached system's
  tokens: delete it only when no system still uses them.

uv stays installed, with any Python it downloaded. To remove it too, follow
[uv's guide](https://docs.astral.sh/uv/getting-started/installation/#uninstallation).

## If something goes wrong

- **`bounded-agent` isn't found.** Open a new terminal, or run it by the full path the installer
  printed. A script run as a file can't change the PATH of the terminal that ran it.
- **The installer stops with "Access is denied".** A `bounded-agent` command still runs in another
  terminal (`follow`, `dashboard` or `serve`). Stop it with Ctrl+C and run the installer again.
- **A check fails.** Each failed check says how to fix it. Then run `bounded-agent check` again.
- **Nothing is analyzed.** No model is set up. `bounded-agent setup` adds one.
