"""Decode MCP replies without coupling response execution to the LLM client."""
from __future__ import annotations

from typing import Any, Mapping


def tool_result_data(result: Any) -> dict[str, Any]:
    if result.is_error:
        return {
            "status": "tool_error",
            "limitations": ["The MCP tool rejected the call; no valid evidence was returned."],
        }
    if result.structured_content is not None:
        if isinstance(result.structured_content, Mapping):
            return dict(result.structured_content)
        return {"status": "tool_error", "limitations": ["MCP returned invalid structured evidence."]}

    content = [
        item.model_dump(mode="json") if hasattr(item, "model_dump") else str(item)
        for item in result.content
    ]
    return {
        "status": "tool_error" if result.is_error else "ok",
        "content": content,
    }


