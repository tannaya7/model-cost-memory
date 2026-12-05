"""Fingerprint of the fixed instruction text (the system prompt) of an AI call.

Only the developer's own fixed instructions are used, never the end user's text. The text is normalised so that
harmless differences do not split one task into many groups, then hashed (SHA-256, lowercase hex). The server re-keys
the value with a per-project secret, so what is sent is a pseudonym, not the text.

The same rules are written in sdk/js/src/fingerprint.js. Both read sdk/fixtures/fingerprint_cases.json in their tests,
so Python and JavaScript always give identical keys.

Normalisation ("full"): Unicode NFC, CRLF/CR to LF, ISO dates and date-times to <date>, UUIDs to <uuid>, hex ids of
16 or more characters to <hex>, runs of whitespace to one space, trimmed. Case is kept. "whitespace" mode skips the
placeholders (TOKENHERON_NORMALISE=whitespace). No instruction text at all gives None (no key).
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from typing import Any

_B = r"(?<![0-9A-Za-z])"
_E = r"(?![0-9A-Za-z])"
_UUID = re.compile(_B + r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}" + _E)
_DATE = re.compile(
    _B + r"[0-9]{4}-[0-9]{2}-[0-9]{2}(?:[T ][0-9]{2}:[0-9]{2}(?::[0-9]{2}(?:\.[0-9]+)?)?(?:Z|[+-][0-9]{2}:?[0-9]{2})?)?" + _E
)
_HEX = re.compile(_B + r"[0-9a-fA-F]{16,}" + _E)
_SPACE = re.compile("[\t\n\v\f\r \u00a0\u2028\u2029\u3000]+")


def normalise(text: str, mode: str = "full") -> str:
    t = unicodedata.normalize("NFC", text).replace("\r\n", "\n").replace("\r", "\n")
    if mode != "whitespace":
        t = _UUID.sub("<uuid>", t)
        t = _DATE.sub("<date>", t)
        t = _HEX.sub("<hex>", t)
    return _SPACE.sub(" ", t).strip(" ")


def sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def fingerprint(text: Any, mode: str = "full") -> str | None:
    """64 lowercase hex characters, or None when there is no instruction text."""
    if not isinstance(text, str):
        return None
    normalised = normalise(text, mode)
    return sha256_hex(normalised) if normalised else None


def _get(obj: Any, *names: str) -> Any:
    for name in names:
        value = obj.get(name) if isinstance(obj, dict) else getattr(obj, name, None)
        if value is not None:
            return value
    return None


def _text_of(value: Any) -> str | None:
    """Text of a string, a content block / part with `text`, a Gemini Content with `parts`, or a list of those."""
    if value is None:
        return None
    if isinstance(value, str):
        return value
    if isinstance(value, (list, tuple)):
        pieces = [p for p in (_text_of(v) for v in value) if p]
        return "\n".join(pieces) if pieces else None
    text = _get(value, "text")
    if isinstance(text, str):
        return text
    parts = _get(value, "parts")
    return _text_of(parts) if parts is not None else None


def system_text(flavour: str, params: dict[str, Any]) -> str | None:
    """The fixed instruction text of a request. flavour: openai_chat, openai_responses, anthropic or gemini."""
    try:
        if flavour == "anthropic":
            return _text_of(params.get("system"))
        if flavour == "gemini":
            config = params.get("config")
            return _text_of(_get(config, "system_instruction", "systemInstruction") if config is not None else None)
        pieces: list[str] = []
        if flavour == "openai_responses" and isinstance(params.get("instructions"), str):
            pieces.append(params["instructions"])
        items = params.get("messages") if flavour == "openai_chat" else params.get("input")
        if isinstance(items, (list, tuple)):
            for item in items:
                if _get(item, "role") in ("system", "developer"):
                    text = _text_of(_get(item, "content"))
                    if text:
                        pieces.append(text)
        return "\n".join(pieces) if pieces else None
    except Exception:
        return None
