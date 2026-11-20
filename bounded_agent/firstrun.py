"""`bounded-agent setup`: the agent's first run on this computer (Q1c).

It creates the private configuration folder (`BRA_CONFIG_DIR`, else ~/.bounded-response-conf)
outside every repository, writes `overrides.toml` from the shipped template with the model gateway
the person names, takes the gateway's key without echoing it (or copies it from a file) into the
key file that `overrides.toml` names, and runs the setup checker's first checks. Run again, it
keeps every file that exists and changes nothing; to change one, edit it or remove it and run
setup again. It never prints the key, never calls a model and attaches no system: that is
`bounded-agent attach`.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path
from typing import Callable

from bounded_agent import private
from bounded_agent.ask import Asker, NeedsAnswer
from product import paths

TEMPLATE = "config/overrides.example.toml"
DEFAULT_MODEL = "gpt-4.1-nano"
MODEL = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/@-]{0,119}$")


def gateway(value: str) -> str:
    """The gateway's base URL, as the Monitor will load it: HTTPS unless on loopback, no credentials."""
    from product.monitor import _url

    if not value or any(character in value for character in '"\\\n'):
        raise ValueError("Type the gateway's base URL, such as https://gateway.example/v1.")
    return _url(value)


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


def key_path(overrides: Path) -> Path:
    """The key file `overrides.toml` names, beside it unless absolute."""
    try:
        name = tomllib.loads(overrides.read_text(encoding="utf-8-sig")).get("api_key_file")
    except (OSError, UnicodeError, tomllib.TOMLDecodeError):
        raise ValueError("overrides.toml can't be read; fix it or remove it and run setup again.") from None
    if type(name) is not str or not 1 <= len(name) <= 500:
        raise ValueError("overrides.toml names no api_key_file.")
    path = Path(name).expanduser()
    return path if path.is_absolute() else overrides.parent / path


def setup(asker: Asker, *, say: Callable[[str], None] = print) -> int:
    """The folder and its two files; 1 when something can't be made (and says what to do)."""
    folder = paths.config_dir()
    hint = paths.config_hint()
    repository = private.repository_of(folder)
    if repository is not None:
        say(f"{hint} is inside the git repository {repository}: private settings stay outside every "
            "repository. Set BRA_CONFIG_DIR to another folder, or use --config-dir.")
        return 1
    say(f"{'Created' if private.folder(folder) else 'Kept'} the configuration folder {hint}.")
    overrides = folder / "overrides.toml"
    if overrides.exists():
        say("Kept overrides.toml (never overwritten).")
    else:
        template = paths.shipped(TEMPLATE).read_text(encoding="utf-8")
        base_url = asker.text("base_url", "The model gateway's base URL (an OpenAI-compatible Responses API)",
                              check=gateway)
        model = asker.text("model", "The model name", default=DEFAULT_MODEL, check=model_name)
        private.write(overrides, render(template, base_url, model))
        say(f"Wrote overrides.toml: model {model} at {base_url}.")
    key = key_path(overrides)
    if key.exists():
        say(f"Kept the key file {key.name} (never shown or overwritten).")
    else:
        value = asker.secret("api_key", "The model gateway's API key (not shown)", check=api_key)
        private.write(key, value + "\n")
        say(f"Wrote the key file {key.name} (not shown).")
    from bounded_agent import review
    from integrations.contract import local_lock

    made = not (folder / local_lock.KEY).exists()
    review.key(folder)  # the local lock's signing key (Q4b, D27)
    say("Made the local lock's key (it signs the manifests you review and pin)." if made else
        "Kept the local lock's key.")
    return 0


def main(*, base_url: str | None = None, model: str | None = None, key_file: Path | None = None,
         asker: Asker | None = None, check: bool = True) -> int:
    given = {"base_url": base_url, "model": model, "api_key_file": str(key_file) if key_file else None}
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
    status = check_setup.report(check_setup.base_checks())
    if not status:
        print("Next: bounded-agent attach, to attach the agent to a system (docs/install.md).")
    return status
