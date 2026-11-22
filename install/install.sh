#!/bin/sh
# Install the bounded response agent on macOS or Linux (plan task Q7, decision D26).
#
#   curl -LsSf https://github.com/andrewhe6/bounded-response-agent/releases/latest/download/install.sh | sh
#
# Or, with this file and a wheel you were given:
#
#   sh install.sh ./bounded_response_agent-4.0.0-py3-none-any.whl
#
# It installs uv if this computer has none (pinned below, from astral.sh), and uv installs Python
# 3.14 if needed and the agent in a folder of its own, with the `bounded-agent` command on your PATH.
# Then it checks for Docker and runs `bounded-agent setup`. It needs no sudo and changes nothing
# outside your home folder. BRA_WHEEL names another wheel (a file or a URL); BRA_NO_SETUP=1 skips
# the setup. Run it again to upgrade or repair: your settings are kept, and the running agents are
# stopped first (`bounded-agent stop --all`); start each again afterwards.

set -eu

VERSION="4.0.0"
UV_VERSION="0.13.7"
REPOSITORY="https://github.com/andrewhe6/bounded-response-agent"
WHEEL="${1:-${BRA_WHEEL:-$REPOSITORY/releases/download/v$VERSION/bounded_response_agent-$VERSION-py3-none-any.whl}}"

say() { printf '%s\n' "$*"; }
fail() { printf 'Install stopped: %s\n' "$*" >&2; exit 1; }

if ! command -v uv >/dev/null 2>&1; then
    say "Installing uv $UV_VERSION (it installs Python 3.14 and the agent in folders of their own) ..."
    if command -v curl >/dev/null 2>&1; then
        curl -LsSf "https://astral.sh/uv/$UV_VERSION/install.sh" | sh
    elif command -v wget >/dev/null 2>&1; then
        wget -qO- "https://astral.sh/uv/$UV_VERSION/install.sh" | sh
    else
        fail "neither curl nor wget is installed: install one, or install uv yourself (https://docs.astral.sh/uv/)."
    fi
    PATH="$HOME/.local/bin:$PATH"
    export PATH
    command -v uv >/dev/null 2>&1 || fail "uv was installed but isn't on PATH yet: open a new terminal and run this again."
fi

if command -v bounded-agent >/dev/null 2>&1; then
    # An upgrade: a running agent would go on running the old version.
    say "Stopping the running agents for the upgrade ..."
    bounded-agent stop --all || true
fi
say "Installing the agent from $WHEEL ..."
uv tool install --force --python 3.14 "$WHEEL" || { sleep 5; uv tool install --force --python 3.14 "$WHEEL"; } || fail "uv couldn't install the agent (its message is above). If a bounded-agent command still runs in another terminal (follow, dashboard, serve), stop it with Ctrl+C and run the installer again."
BIN="$(uv tool dir --bin)"
PATH="$BIN:$PATH"
export PATH
uv tool update-shell >/dev/null 2>&1 || true
bounded-agent version || fail "bounded-agent doesn't run (its message is above)."

if ! docker compose version >/dev/null 2>&1; then
    say "Docker with Compose v2 isn't found: install Docker Desktop, or Docker Engine with the Compose plugin, before you attach a system."
fi

if [ -n "${BRA_NO_SETUP:-}" ]; then
    say "Next: bounded-agent setup, then bounded-agent attach."
elif (: </dev/tty) 2>/dev/null; then
    bounded-agent setup </dev/tty || true
else
    say "No terminal to ask at: run bounded-agent setup next."
fi
say ""
say "Next: start your system in Docker, then run: bounded-agent attach"
say "(In a new terminal, if bounded-agent isn't found in this one.)"
