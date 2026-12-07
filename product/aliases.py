"""Aliases, as a choice (section H, H2b; threat T51): what the model reads names no client, account or document.

With `aliases = true` in the model settings (`overrides.toml`; off by default), each agent that calls a model keeps
one table for its run. Before a request leaves, trusted code learns every client address, account name and document
name its input's events and records carry (by their field: `address`, `client`, `user`, `account`, `by`,
`document`, `file`) and replaces each occurrence, anywhere in the input, with a stable alias: `client-1`,
`account-2`, `document-1`. When the reply comes back, before anything checks or records it, each alias is mapped
back to its real value, so the Policy Gate, the grants and the dashboard see real targets only. A reply that names an
alias the table never gave out is refused, as any invalid reply is: a model can't invent a target this way.

The instructions are never changed, and neither are event IDs, reference IDs, hosts, processes or destinations.
An alias carries no meaning of its own: the model still sees which events share an account or an address.

For a system whose data isn't known to be synthetic (REAL-1c, D78), aliases are on whatever the settings say, and a
model that isn't on this computer reads the input redacted too (product/redact.py), after the aliases: its secrets,
tokens and email addresses replaced by marks no reply can map back.

Standard library only.
"""

from __future__ import annotations

import json
import re
from typing import Any

KINDS = {"address": "client", "client": "client", "user": "account", "account": "account", "by": "account",
         "document": "document", "file": "document"}
ALIAS = re.compile(r"(?<![\w-])(client|account|document)-(\d{1,4})(?![\w-])")
MAX_VALUES = 2000


class UnknownAlias(ValueError):
    """A reply named an alias the table never gave out."""


class Table:
    """One run's aliases: real value to alias, and back; and whether what leaves is redacted too (REAL-1c)."""

    def __init__(self, redact: bool = False) -> None:
        self.redact = redact
        self.alias: dict[str, str] = {}
        self.real: dict[str, str] = {}
        self.counts: dict[str, int] = {}
        self._pattern: re.Pattern[str] | None = None

    def learn(self, value: Any) -> None:
        """Every value a field that names a client, an account or a document holds, anywhere in `value`."""
        if isinstance(value, dict):
            for key, item in value.items():
                if key in KINDS and type(item) is str:
                    self.add(KINDS[key], item)
                else:
                    self.learn(item)
        elif isinstance(value, list):
            for item in value:
                self.learn(item)

    def add(self, kind: str, value: str) -> None:
        value = value.strip()
        if not 2 <= len(value) <= 200 or value in self.alias or ALIAS.fullmatch(value) or len(self.alias) >= MAX_VALUES:
            return
        self.counts[kind] = self.counts.get(kind, 0) + 1
        alias = f"{kind}-{self.counts[kind]}"
        self.alias[value], self.real[alias] = alias, value
        self._pattern = None

    def hide(self, text: str) -> str:
        if self.redact:
            from product import redact
            return redact.text(self._hidden(text))
        return self._hidden(text)

    def _hidden(self, text: str) -> str:
        if not self.alias:
            return text
        if self._pattern is None:
            names = sorted(self.alias, key=len, reverse=True)
            # Whole values only: 198.51.100.7 is not part of 198.51.100.70, and dana not part of dana2.
            self._pattern = re.compile(r"(?<![\w.@-])(" + "|".join(re.escape(name) for name in names) + r")(?![\w@-]|\.\w)")
        return self._pattern.sub(lambda match: self.alias[match[1]], text)

    def show(self, text: str) -> str:
        unknown = sorted({match[0] for match in ALIAS.finditer(text) if match[0] not in self.real})
        if unknown:
            raise UnknownAlias(f"the reply names {', '.join(unknown[:3])}, which no evidence names")
        return ALIAS.sub(lambda match: self.real[match[0]], text)


def table(settings: Any) -> Table | None:
    """A run's table when the model settings ask for aliases, or the instance's system isn't known to be synthetic
    (REAL-1c, product/consent.py); None otherwise."""
    from product import consent

    standing = consent.served()
    if standing is not None:
        settings = consent.model_settings(settings, standing)
    if getattr(settings, "aliases", False) is not True:
        return None
    return Table(redact=getattr(settings, "redact", False) is True)


def hide_request(request: dict[str, Any], aliases: Table | None) -> dict[str, Any]:
    """The request as it leaves: its input learned and hidden. The instructions are left as they are."""
    if aliases is None:
        return request
    data = request.get("input")
    if type(data) is str:
        try:
            aliases.learn(json.loads(data))
        except ValueError:
            pass
        return {**request, "input": aliases.hide(data)}
    if type(data) is list:  # a tool's output, given back
        hidden = []
        for item in data:
            if type(item) is dict and type(item.get("output")) is str:
                try:
                    aliases.learn(json.loads(item["output"]))
                except ValueError:
                    pass
                item = {**item, "output": aliases.hide(item["output"])}
            hidden.append(item)
        return {**request, "input": hidden}
    return request


def show(text: Any, aliases: Table | None) -> Any:
    """A reply's text with each alias mapped back; UnknownAlias when it names one the table never gave out."""
    return aliases.show(text) if aliases is not None and type(text) is str else text
