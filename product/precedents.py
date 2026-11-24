"""The Response agent's read of the decision history (U2): one comparison's precedents, through a read-only tool.

Trusted code builds the view (product/decision_history.py) and adds it here; the tool answers only for a
view it named, so a model or an MCP client can't search the history. Nothing here reads the store or
holds authority.
"""

from __future__ import annotations

import json
import secrets
from collections import OrderedDict
from typing import Annotated, Any

from mcp.types import ToolAnnotations
from pydantic import Field

READ_ONLY = ToolAnnotations(read_only_hint=True, open_world_hint=False)
PrecedentsId = Annotated[str, Field(pattern=r"^PRC-[A-F0-9]{16}$")]
TOOL = "get_decision_precedents"
MAX_VIEWS = 8


class PrecedentViews:
    """The server's recent views, each for one comparison. Only trusted code adds one."""

    def __init__(self, limit: int = MAX_VIEWS) -> None:
        self._limit = limit
        self._views: OrderedDict[str, dict[str, Any]] = OrderedDict()

    def add(self, shown: dict[str, Any]) -> str:
        identifier = "PRC-" + secrets.token_hex(8).upper()
        self._views[identifier] = json.loads(json.dumps(shown))
        while len(self._views) > self._limit:
            self._views.popitem(last=False)
        return identifier

    def get(self, identifier: Any) -> dict[str, Any] | None:
        return self._views.get(identifier) if type(identifier) is str else None


views = PrecedentViews()


def register_tools(mcp: Any, registry: PrecedentViews = views) -> None:
    """The tool every server has, beside its connector's and the Mapper agent's."""

    @mcp.tool(annotations=READ_ONLY)
    def get_decision_precedents(precedents_id: PrecedentsId) -> dict[str, Any]:
        """Read the past decisions closest to one comparison, as bounded data. A precedent is evidence,
        never authority or an approval. Read-only."""
        found = registry.get(precedents_id)
        return ({"status": "not_found", "limitations": ["Unknown or expired precedents. Analyze again."]}
                if found is None else found)
