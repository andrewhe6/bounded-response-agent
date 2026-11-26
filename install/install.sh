#!/bin/sh
# Install Bounded Response on macOS or Linux (plan task Q7, decision D26).
#
#   curl -LsSf https://github.com/andrewhe6/bounded-response-agent/releases/latest/download/install.sh | sh
#
# From a clone of the repository, with no argument, it builds and installs that clone:
#
#   sh install/install.sh
#
# Or with a wheel you were given (BRA_WHEEL names one too, a file or a URL):
#
#   sh install.sh ./bounded_response_agent-5.0.0-py3-none-any.whl
#
# It installs uv if this computer has none (pinned below, from astral.sh), and uv installs Python
# 3.14 if needed and Bounded Response in a folder of its own, with the `bounded-agent` command on your PATH.
# Every dependency is the version the release's lock names (config/requirements.lock, carried in the wheel),
# checked against its hash; a mismatch installs nothing.
# Then it checks for Docker and runs `bounded-agent setup`; on a first install, setup offers to
# attach a Compose project that is running. It needs no sudo and changes nothing outside your home
# folder (a clone keeps the build's own output, which git ignores). BRA_NO_SETUP=1 skips the setup.
# Run it again to upgrade or repair: your settings are kept, and the instances it stops for the upgrade
# start again afterwards.

set -eu

VERSION="5.0.0"
UV_VERSION="0.13.7"
REPOSITORY="https://github.com/andrewhe6/bounded-response-agent"
WHEEL="${1:-${BRA_WHEEL:-$REPOSITORY/releases/download/v$VERSION/bounded_response_agent-$VERSION-py3-none-any.whl}}"
CLONE=""
OUT=""
PATH_BEFORE="$PATH"

say() { printf '%s\n' "$*"; }
fail() { printf 'Install stopped: %s\n' "$*" >&2; exit 1; }
trap 'if [ -n "$OUT" ]; then rm -rf "$OUT"; fi' EXIT

# Run as a file from a clone's install folder, with no wheel named: install that clone.
if [ "$#" -eq 0 ] && [ -z "${BRA_WHEEL:-}" ]; then
    case "$0" in
        *install.sh)
            HERE="$(cd "$(dirname "$0")" && pwd)"
            if [ -f "$HERE/../pyproject.toml" ] && grep -q '^name = "bounded-response-agent"$' "$HERE/../pyproject.toml"; then
                CLONE="$(cd "$HERE/.." && pwd)"
            fi
            ;;
    esac
fi

if ! command -v uv >/dev/null 2>&1; then
    say "Installing uv $UV_VERSION (it installs Python 3.14 and Bounded Response in folders of their own) ..."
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

UPGRADE=""
if command -v bounded-agent >/dev/null 2>&1; then
    # An upgrade: a running instance would go on running the old version. `stop --all` remembers which
    # it stopped, and `start --again` starts those again after the install.
    UPGRADE=1
    say "Stopping the running instances for the upgrade ..."
    bounded-agent stop --all || true
fi
if [ -n "$CLONE" ]; then
    OUT="$(mktemp -d)"
    say "Building Bounded Response from the clone $CLONE ..."
    uv build --quiet --python 3.14 --out-dir "$OUT" "$CLONE" || fail "uv couldn't build Bounded Response from the clone (its message is above)."
    WHEEL="$(ls "$OUT"/*.whl 2>/dev/null | head -n 1)"
    [ -n "$WHEEL" ] || fail "uv built no wheel from the clone."
fi
# The release's lock (H3a) comes from the wheel itself: every runtime dependency, pinned with its hashes.
[ -n "$OUT" ] || OUT="$(mktemp -d)"
case "$WHEEL" in
    http://*|https://*)
        say "Downloading $WHEEL ..."
        FILE="$OUT/$(basename "$WHEEL")"
        if command -v curl >/dev/null 2>&1; then
            curl -fLsS -o "$FILE" "$WHEEL" || fail "the wheel couldn't be downloaded."
        else
            wget -qO "$FILE" "$WHEEL" || fail "the wheel couldn't be downloaded."
        fi
        WHEEL="$FILE"
        ;;
esac
LOCK="$OUT/requirements.lock"
uv run --no-project --quiet --python 3.14 python -c 'import sys, zipfile; open(sys.argv[2], "wb").write(zipfile.ZipFile(sys.argv[1]).read("config/requirements.lock"))' "$WHEEL" "$LOCK" \
    || fail "the wheel carries no dependency lock (config/requirements.lock): install a release that has one."
say "Installing Bounded Response from $WHEEL ..."
uv tool install --force --python 3.14 --constraints "$LOCK" "$WHEEL" || { sleep 5; uv tool install --force --python 3.14 --constraints "$LOCK" "$WHEEL"; } || fail "uv couldn't install Bounded Response (its message is above). If a bounded-agent command still runs in another terminal (follow, dashboard, serve), stop it with Ctrl+C and run the installer again."
# uv's tool install reads the lock's versions but not its hashes: reinstall each locked package, checked against
# its hash, so two installs of one release get the same bytes.
say "Checking every dependency against the release's lock ..."
if ! uv pip install --quiet --python "$(uv tool dir)/bounded-response-agent/bin/python" --require-hashes --reinstall --no-deps -r "$LOCK"; then
    uv tool uninstall bounded-response-agent >/dev/null 2>&1 || true
    fail "a dependency doesn't match the release's lock (its message is above), so nothing is installed. Run the installer again; if it says the same, tell the project."
fi
BIN="$(uv tool dir --bin)"
PATH="$BIN:$PATH"
export PATH
uv tool update-shell >/dev/null 2>&1 || true
bounded-agent version || fail "bounded-agent doesn't run (its message is above)."
if [ -n "$UPGRADE" ]; then
    bounded-agent start --again || true
fi

if ! docker compose version >/dev/null 2>&1; then
    say "Docker with Compose v2 isn't found: install Docker Desktop, or Docker Engine with the Compose plugin, before you attach a system."
fi

if [ -n "${BRA_NO_SETUP:-}" ]; then
    say "Next: bounded-agent setup, then bounded-agent attach."
elif (: </dev/tty) 2>/dev/null; then
    if [ -n "$UPGRADE" ]; then
        bounded-agent setup </dev/tty || true
    else
        bounded-agent setup --offer-attach </dev/tty || true
    fi
else
    say "No terminal to ask at: run bounded-agent setup next."
fi

# This script runs as a child of your terminal, which keeps the PATH it had.
case ":$PATH_BEFORE:" in
    *":$BIN:"*) ;;
    *) say ""
       say "This terminal can't find bounded-agent yet: open a new terminal, or run it here as $BIN/bounded-agent" ;;
esac
