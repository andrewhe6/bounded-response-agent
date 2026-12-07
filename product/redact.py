"""Redaction (REAL-1c, decision D78): what a hosted model, a report or an export reads of a real system's evidence.

Before evidence from a system whose data isn't known to be synthetic leaves for a model that isn't on this computer,
trusted code replaces every secret, token and email address in it with a mark, after the aliases (H2b) have
replaced every client, account and document the events name. A report and an export of such a system are redacted
the same way, without aliases. A mark carries no part of what it replaced and can't be mapped back, so a reply can't
name a redacted value as a target: the targets a reply names come through the aliases, which are.

What is replaced (each match whole):

- a private key's block (`-----BEGIN ... PRIVATE KEY-----` to its end), a JSON Web Token (`eyJ...`), an
  `Authorization` header's or a cookie's value, and `Bearer`/`Basic` credentials;
- a value given beside a name that says it is secret (`password=`, `"api_key": "..."`, `token: ...`, `secret`,
  `session`, `cookie`, `credential`, `private_key`, `access_key`, `client_secret`);
- a well-known kind of key by its shape (an AWS access key ID, a GitHub, GitLab or Slack token, an `sk-` API key);
- an email address.

What stays: event IDs, reference IDs, digests, hosts, addresses, processes and destinations, which the analysis needs
and the aliases already cover where they name a person. Redaction is a safeguard, not a guarantee: a secret in a
shape it doesn't know, or personal data that isn't an email address (a name in free text), passes, as
[model-inputs.md](../docs/reference/model-inputs.md) says. Pure; standard library only.
"""

from __future__ import annotations

import re
from typing import Any, Callable

SECRET_MARK, EMAIL_MARK = "[redacted-secret]", "[redacted-email]"
MAX_TEXT = 4 * 1024 * 1024
_NAMES = (r"pass(?:word|wd|phrase)?|pwd|secret|client_secret|token|access_token|refresh_token|id_token|api[_-]?key|"
          r"apikey|access[_-]?key|secret[_-]?key|private[_-]?key|session(?:id|_id)?|cookie|set-cookie|credentials?|"
          r"auth(?:orization)?|x-api-key")
PATTERNS: tuple[tuple[re.Pattern[str], str | None], ...] = (
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|$)", re.S), None),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{4,}"), None),
    (re.compile(r"(?i)\b(Bearer|Basic|Token)\s+[A-Za-z0-9._~+/=-]{8,}"), r"\1 "),
    # "name": "value", name=value, name: value; the name stays, the value goes (quoted or up to a delimiter)
    (re.compile(r"(?i)((?<![A-Za-z0-9])(?:" + _NAMES + r")\\?[\"']?\s*[:=]\s*\\?[\"']?)"
                r"(?!\[redacted)([^\s\"'&,;}\\]{1,512})"), r"\1"),
    (re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"), None),
    (re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}|glpat-[A-Za-z0-9_-]{20,}|"
                r"xox[abprs]-[A-Za-z0-9-]{10,}|sk-[A-Za-z0-9_-]{20,})"), None),
)
EMAIL = re.compile(r"(?<![\w.+-])[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9-]{1,63}(?:\.[A-Za-z0-9-]{1,63})*\.[A-Za-z]{2,24}\b")


def text(value: str) -> str:
    """The text with every secret, token and email address it holds replaced by a mark."""
    if not value or len(value) > MAX_TEXT:
        return value if len(value) <= MAX_TEXT else SECRET_MARK
    for pattern, keep in PATTERNS:
        value = pattern.sub(SECRET_MARK if keep is None else _kept(keep), value)
    return EMAIL.sub(EMAIL_MARK, value)


def _kept(template: str) -> Callable[[re.Match[str]], str]:
    """What replaces a match whose name stays: the name, then the mark."""
    def replaced(match: re.Match[str]) -> str:
        return match.expand(template) + SECRET_MARK
    return replaced


def deep(value: Any) -> Any:
    """Every string in a JSON-shaped value redacted, its keys included; the shape is kept."""
    if isinstance(value, str):
        return text(value)
    if isinstance(value, dict):
        return {text(key) if isinstance(key, str) else key: deep(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [deep(item) for item in value]
    return value
