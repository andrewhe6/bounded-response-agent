"""`bounded-agent setup`: Bounded Response's first run on this computer (Q1c).

It creates the private folder (`BRA_CONFIG_DIR`, else ~/.bounded-response-conf)
outside every repository and asks which model Bounded Response's analyses use (Q7): OpenAI's API, another
OpenAI-compatible gateway that serves the Responses API or a local server on this computer that does (FINAL-01), or
none for now. For a model it writes
`overrides.toml` from the shipped template and takes the key without echoing it (or copies it from
a file, or, for OpenAI after a yes, from `OPENAI_API_KEY`) into the key file that `overrides.toml` names. A local
server gets a key only when the person says it needs one; otherwise the key file holds `NO_KEY`, which the client
sends with each request and the server ignores.
OpenAI takes the default model without asking (EASE-1, D67); `--model` names another. With none, Bounded Response still watches, detects
and flags, but analyzes nothing; running setup again adds a model. Then it makes the local lock's
key and runs the setup checker's first checks. Run again, it keeps every file that exists and
changes nothing; to change one, edit it or remove it and run setup again. It never prints the
key and never calls a model. It attaches no system by itself: on a first install the installer
passes `--offer-attach`, and setup then offers, at a terminal and when a Compose project runs, to
go on to the guided `bounded-agent attach`.
"""

from __future__ import annotations

import os
import re
import tomllib
from pathlib import Path
from typing import Callable

from bounded_agent import private
from bounded_agent.ask import Asker, NeedsAnswer
from product import paths

TEMPLATE = "config/overrides.example.toml"
DEFAULT_MODEL = "gpt-6-luna"  # D89: the model every live check ran on (through a gateway; OpenAI's own API unchecked)
ENV_KEY = "OPENAI_API_KEY"
# H2a, in one line (EASE-1): what an analysis sends the model's provider, before the person chooses one.
SENDS = ("With a model, each analysis sends its provider the system's events (client addresses and account names "
         "among them), its reviewed baseline and map, and the comparison; never your tokens, grants or records. A local "
         "server that runs the model on this computer keeps them here. Every field: docs/reference/model-inputs.md.")
MODEL = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/@-]{0,119}$")
OPENAI = "https://api.openai.com/v1"
PROVIDERS = [("openai", f"OpenAI's API ({OPENAI}): you need an OpenAI API key"),
             ("gateway", "another OpenAI-compatible gateway that serves the Responses API, or a local server on this "
                         "computer that does: you give its URL"),
             ("none", "none for now: Bounded Response watches and flags but analyzes nothing; run setup again to add one")]
# FINAL-01: what the key file holds for a local server that needs no key. The client sends a key with every request,
# and a server that needs none ignores it; `bounded-agent check` fails it beside a base URL off this computer.
NO_KEY = "no-key-for-a-local-server"


def gateway(value: str) -> str:
    """The base URL of a gateway or a local server, as the Investigation agent will load it: HTTPS unless on
    loopback, no credentials."""
    from product.investigation import _url

    if not value or any(character in value for character in '"\\\n'):
        raise ValueError("Type the base URL, such as https://gateway.example/v1, or http://127.0.0.1:1234/v1 for a "
                         "local server.")
    return _url(value)


def on_this_computer(base_url: str | None) -> bool:
    """FINAL-01: whether the model's base URL is a local server (loopback), as redaction reads it (D78)."""
    from product.consent import loopback

    return base_url is not None and loopback(base_url)


def model_name(value: str) -> str:
    if not MODEL.fullmatch(value):
        raise ValueError("A model name is letters, digits and . _ : / @ - (up to 120).")
    return value


def api_key(value: str) -> str:
    if not value or len(value) > 4096 or any(character.isspace() for character in value):
        raise ValueError("The key is one line with no spaces.")
    return value


def render(template: str, base_url: str, model: str) -> str:
    """The template with the person's gateway and model, and a header saying where it came from."""
    lines = template.splitlines()
    if lines and lines[0].startswith("# Copy this file"):
        lines[0] = "# Written by bounded-agent setup; edit it freely. Every key is required."
    text = "\n".join(lines) + "\n"
    text = re.sub(r'(?m)^model = ".*"$', f'model = "{model}"', text, count=1)
    return re.sub(r'(?m)^base_url = ".*"$', f'base_url = "{base_url}"', text, count=1)


def key_path(overrides: Path, text: str | None = None) -> Path:
    """The key file `overrides.toml` (or the text about to be written there) names, beside it unless absolute."""
    try:
        name = tomllib.loads(text if text is not None else overrides.read_text(encoding="utf-8-sig")).get("api_key_file")
    except (OSError, UnicodeError, tomllib.TOMLDecodeError):
        raise ValueError("overrides.toml can't be read; fix it or remove it and run setup again.") from None
    if type(name) is not str or not 1 <= len(name) <= 500:
        raise ValueError("overrides.toml names no api_key_file.")
    path = Path(name).expanduser()
    return path if path.is_absolute() else overrides.parent / path


def key_value(asker: Asker, *, openai: bool, local: bool = False, environ=os.environ) -> str:
    """The model's key, never printed: from the file the answers name, typed without echo, or, for OpenAI,
    the `OPENAI_API_KEY` this shell has set, once the person says yes (EASE-1). A script uses that only
    when its answers say `"api_key_env": true`. A local server (FINAL-01) is asked for a key only when the person
    says it needs one, as a script's answers do with `"api_key_needed": true`; otherwise it gets `NO_KEY`."""
    if local and not asker.has("api_key_file") and not asker.yes(
            "api_key_needed", "Does the local server need an API key? (most need none)", default=False):
        return NO_KEY
    found = (environ.get(ENV_KEY) or "").strip() if openai and not asker.has("api_key_file") else ""
    try:
        found = api_key(found) if found else ""
    except ValueError:
        found = ""
    if found and asker.yes("api_key_env", f"Use the {ENV_KEY} this shell has set? (copied into the key file, "
                                          "never shown)", default=asker.interactive):
        return found
    return asker.secret("api_key", "The model's API key (not shown)", check=api_key)


def _base_url(overrides: Path) -> str | None:
    """The base URL the kept `overrides.toml` names, or None."""
    try:
        value = tomllib.loads(overrides.read_text(encoding="utf-8-sig")).get("base_url")
    except (OSError, UnicodeError, tomllib.TOMLDecodeError):
        return None
    return value if type(value) is str else None


def wrote_key(key: Path, value: str) -> str:
    """What setup says of the key file it wrote: never the key, and a local server's placeholder named as one."""
    if value == NO_KEY:
        return (f"Wrote the key file {key.name} with a placeholder, as the local server needs no key; if it needs one, "
                "put it on the file's first line instead.")
    return f"Wrote the key file {key.name} (not shown)."


def setup(asker: Asker, *, say: Callable[[str], None] = print) -> int:
    """The folder and its two files; 1 when something can't be made (and says what to do)."""
    folder = paths.config_dir()
    hint = paths.config_hint()
    repository = private.repository_of(folder)
    if repository is not None:
        say(f"{hint} is inside the git repository {repository}: private settings stay outside every "
            "repository. Set BRA_CONFIG_DIR to another folder, or use --config-dir.")
        return 1
    say(f"{'Created' if private.folder(folder) else 'Kept'} the private folder {hint}.")
    overrides = folder / "overrides.toml"
    if overrides.exists():
        say("Kept overrides.toml (never overwritten).")
        key = key_path(overrides)
        if key.exists():
            say(f"Kept the key file {key.name} (never shown or overwritten).")
        else:
            kept = _base_url(overrides)
            value = key_value(asker, openai=kept == OPENAI, local=on_this_computer(kept))
            private.write(key, value + "\n")
            say(wrote_key(key, value))
    else:
        say(SENDS)
        provider = "gateway" if asker.has("base_url") else asker.choose(
            "model_provider", "Which model should Bounded Response use for its analyses?", PROVIDERS,
            default="openai" if asker.interactive else None)
        if provider == "none":
            say("No model for now: Bounded Response watches, detects and flags, but analyzes nothing. To add one later, "
                "run bounded-agent setup again.")
        else:
            base_url = OPENAI if provider == "openai" else asker.text(
                "base_url", "The base URL of the gateway or local server (an OpenAI-compatible Responses API)",
                check=gateway)
            local = on_this_computer(base_url)
            # EASE-1: OpenAI takes the default model unasked; `--model` (the answer `model`) names another. A local
            # server's has no default (FINAL-01): only the server knows the names it serves.
            model = (model_name(str(asker.answers.get("model", DEFAULT_MODEL)).strip()) if base_url == OPENAI else
                     asker.text("model", "The model's name, as the local server lists it" if local else "The model name",
                                default=None if local else DEFAULT_MODEL, check=model_name))
            text = render(paths.shipped(TEMPLATE).read_text(encoding="utf-8"), base_url, model)
            key = key_path(overrides, text)
            # Every answer first, the key included: a setup stopped half way writes nothing.
            new_key = None if key.exists() else key_value(asker, openai=base_url == OPENAI, local=local)
            private.write(overrides, text)
            say(f"Wrote overrides.toml: model {model} at {base_url}"
                + ("; to use another, edit its model line." if base_url == OPENAI else "."))
            if local:
                say("That server is on this computer: what an analysis sends goes to it alone, unless it sends it on.")
            if new_key is None:
                say(f"Kept the key file {key.name} (never shown or overwritten).")
            else:
                private.write(key, new_key + "\n")
                say(wrote_key(key, new_key))
    from bounded_agent import review
    from integrations.contract import local_lock

    made = not (folder / local_lock.KEY).exists()
    review.key(folder)  # the local lock's signing key (Q4b, D27)
    say("Made the local lock's key (it signs the manifests you review and pin)." if made else
        "Kept the local lock's key.")
    return 0


NEXT = ("Next: try it on a demo with no Docker (bounded-agent demo), or start your system in Docker "
        "(docker compose up -d), then run: bounded-agent attach")


def running_projects(projects=None) -> list:
    """The Compose projects Docker runs on this computer (the fixed, read-only `docker compose ls`)."""
    from bounded_agent import compose

    try:
        found = projects() if projects else compose.projects()
    except (compose.DockerUnavailable, OSError, ValueError):
        return []
    return [project for project in found if project.status.startswith("running")]


def labeled_now() -> list:
    """The running projects whose services say how they attach (attach's own read-only look), or none."""
    from bounded_agent import attach, compose

    try:
        return attach.labeled_projects(lambda text: None)
    except (compose.DockerUnavailable, OSError, ValueError):
        return []


def offer(asker: Asker, running: list, labeled: list) -> tuple[bool, Asker]:
    """EASE-2 (D67): one question that names what attach would take; its yes answers attach's own
    "Attach these N projects, watching only?". Returns the answer and the asker attach goes on with."""
    if labeled:
        names = ", ".join(item.project.name for item in labeled)
        question = (f"{len(labeled)} Compose project(s) say how they attach ({names}). Attach Bounded Response to "
                    f"{'it' if len(labeled) == 1 else 'them'} now, watching only until you review?")
    else:
        names = ", ".join(project.name for project in running[:6]) + (", ..." if len(running) > 6 else "")
        question = f"A Compose project runs on this computer ({names}). Attach Bounded Response to it now?"
    if not asker.yes("attach_now", question, default=True):
        return False, asker
    return True, Asker({"attach_labeled": True} if labeled else {})


def main(*, base_url: str | None = None, model: str | None = None, key_file: Path | None = None,
         no_model: bool = False, asker: Asker | None = None, check: bool = True, offer_attach: bool = False,
         projects=None, attach=None, labeled=None) -> int:
    given = {"base_url": base_url, "model": model, "api_key_file": str(key_file) if key_file else None,
             "model_provider": "none" if no_model else None}
    asker = asker or Asker({key: value for key, value in given.items() if value})
    try:
        status = setup(asker)
    except (NeedsAnswer, ValueError) as error:
        print(f"Setup stopped: {error}")
        return 1
    if status or not check:
        return status
    from bounded_agent import check_setup

    print("Checking this computer ...")
    status = check_setup.report(check_setup.base_checks(), quiet=True)  # EASE-1: only what warns or fails
    if status:
        return status
    # A first install goes on to attach when a person is there to answer and a project runs.
    running = running_projects(projects) if offer_attach and asker.interactive else []
    if running:
        go, onward = offer(asker, running, (labeled or labeled_now)())
        if go:
            if attach is None:
                from bounded_agent.attach import attach
            return attach(None, onward)
    from bounded_agent import systems
    print("Next: bounded-agent status shows your attached systems." if systems.attached() else NEXT)
    return 0
