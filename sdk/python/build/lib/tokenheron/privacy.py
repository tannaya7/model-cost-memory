"""Privacy rules for what is stored about a run.

Tool-call arguments can hold anything an agent passed to a tool: customer names, file contents, secrets.
So by default only each tool's name and call id are kept, which is enough to count and compare tool use.
A project must opt in (projects.store_tool_arguments) to keep arguments.

The same rule runs in the SDK (so arguments never leave the customer's application unless asked) and on
the server (so a client that sends them anyway still has them dropped).
"""

from __future__ import annotations

from typing import Any

MAX_TOOL_CALLS = 100
MAX_FIELD_CHARS = 200

_NAME_KEYS = ("name", "tool", "tool_name")
_ID_KEYS = ("id", "call_id", "tool_call_id", "tool_use_id")
_ARGUMENT_KEYS = ("arguments", "args", "input", "parameters")


def _first(entry: dict[str, Any], keys: tuple[str, ...]) -> Any:
    for key in keys:
        if entry.get(key) is not None:
            return entry[key]
    function = entry.get("function")
    if isinstance(function, dict):  # OpenAI style: {"id": ..., "function": {"name": ..., "arguments": ...}}
        for key in keys:
            if function.get(key) is not None:
                return function[key]
    return None


def _short(value: Any) -> str | None:
    return None if value is None else str(value)[:MAX_FIELD_CHARS]


SAMPLE_CHARS = 500


def sample_text(prompt: str | None) -> str | None:
    """A short example of a group's text for the person naming it, or None when the app sent no text. In the default privacy mode the
    recorder sends only a bracketed placeholder such as "[not sent]", which is not text. Whitespace is collapsed and the result cut
    at 500 characters."""
    if not prompt:
        return None
    collapsed = " ".join(prompt[:4 * SAMPLE_CHARS].split())
    if not collapsed or (collapsed.startswith("[") and collapsed.endswith("]") and len(collapsed) <= 80):
        return None
    return collapsed[:SAMPLE_CHARS]


def sanitize_tool_calls(calls: list[Any] | None, *, keep_arguments: bool = False) -> list[dict[str, Any]] | None:
    """Reduce tool calls to their names and ids (and arguments only when `keep_arguments`)."""
    if calls is None:
        return None
    cleaned: list[dict[str, Any]] = []
    for call in calls[:MAX_TOOL_CALLS]:
        if not isinstance(call, dict):
            continue
        name, call_id = _short(_first(call, _NAME_KEYS)), _short(_first(call, _ID_KEYS))
        if name is None and call_id is None:
            continue
        entry: dict[str, Any] = {"name": name, "id": call_id}
        # Where an MCP call came from, kept as labels only: the server the provider named, that the provider (not just
        # the tool's name) said so, and whether the call failed. Never the arguments or the result.
        server = _short(call.get("server"))
        if server and call.get("source") == "provider":
            entry["server"], entry["source"] = server, "provider"
        if isinstance(call.get("failed"), bool):
            entry["failed"] = call["failed"]
        if keep_arguments:
            arguments = _first(call, _ARGUMENT_KEYS)
            if arguments is not None:
                entry["arguments"] = arguments
        cleaned.append(entry)
    return cleaned
