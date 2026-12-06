"""The type checker's configuration (CODE-1): strict for the trusted code that decides, basic for the rest of
the code the wheel ships, and a development tool only. The release gate runs it (dev/release_check.py); this
keeps its configuration from being loosened without a test saying so."""

from __future__ import annotations

import tomllib
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
PROJECT = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))
MYPY = PROJECT["tool"]["mypy"]

# The trusted code that decides: the Policy Gate, the grants, the automatic checks, the operations journal and
# the chains.
DECIDING = {"product.gate", "product.grants", "product.autonomy", "product.operations", "product.chain",
            "product.consent"}
# What `mypy --strict` turns on that a module's own section can name.
STRICT = {"disallow_any_generics", "disallow_subclassing_any", "disallow_untyped_calls", "disallow_untyped_defs",
          "disallow_incomplete_defs", "check_untyped_defs", "disallow_untyped_decorators", "warn_return_any",
          "no_implicit_reexport", "strict_equality", "extra_checks"}


def test_the_deciding_code_is_checked_strictly() -> None:
    strict = [section for section in MYPY.get("overrides", []) if set(section["module"]) & DECIDING]
    assert len(strict) == 1 and set(strict[0]["module"]) == DECIDING
    assert {flag for flag in STRICT if strict[0].get(flag) is True} == STRICT
    assert not any(value is False for value in strict[0].values())
    for name in DECIDING:
        assert (REPO / (name.replace(".", "/") + ".py")).is_file(), name


def test_the_code_the_wheel_ships_is_checked_and_only_vendored_copies_are_left_out() -> None:
    assert set(MYPY["files"]) == {"product", "webapp", "bounded_agent", "integrations", "contract_kit", "templates",
                                  "server.py"}
    # The demo's sign-in app and the warehouse's contract are copies whose bytes their SOURCE.json hashes.
    assert set(MYPY["exclude"]) == {"^bounded_agent/demo_app/", "^integrations/warehouse/contract/"}
    for folder in ("bounded_agent/demo_app", "integrations/warehouse/contract"):
        assert (REPO / folder / "SOURCE.json").is_file(), folder
    assert not any(key.startswith(("ignore_", "disable_error_code")) for key in MYPY)
    assert not any(key in ("ignore_errors", "ignore_missing_imports", "disable_error_code")
                   for section in MYPY.get("overrides", []) for key in section)


def test_it_is_a_pinned_development_tool() -> None:
    requirements = (REPO / "requirements.txt").read_text(encoding="utf-8").splitlines()
    pinned = [line for line in requirements if line.startswith("mypy")]
    assert pinned == ["mypy==2.4.1"] and pinned[0] in PROJECT["project"]["optional-dependencies"]["test"]
    assert not any(item.startswith("mypy") for item in PROJECT["project"]["dependencies"])
