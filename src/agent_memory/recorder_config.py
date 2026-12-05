"""Settings for the zero-code recorder, read once.

Order (first one that sets a value wins): arguments, environment (TOKENHERON_API_URL, TOKENHERON_API_KEY, TOKENHERON_SEND_TEXT,
TOKENHERON_NORMALISE), ./.tokenheron/config, ~/.tokenheron/config. The files hold KEY=value lines (# comments allowed).
No API key means the recorder does nothing, quietly.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

DEFAULT_API_URL = "http://127.0.0.1:8000"
KEYS = ("TOKENHERON_API_URL", "TOKENHERON_API_KEY", "TOKENHERON_SEND_TEXT", "TOKENHERON_NORMALISE")
# The names and folder this product used before it was called TokenHeron. They still work, after the new ones.
LEGACY_KEYS = tuple(k.replace("TOKENHERON_", "MCM_", 1) for k in KEYS)


@dataclass(frozen=True)
class RecorderConfig:
    api_url: str = DEFAULT_API_URL
    api_key: str = ""
    send_text: bool = False
    normalise: str = "full"  # or "whitespace"


def parse_config_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    try:
        lines = path.read_text(encoding="utf8").splitlines()
    except (OSError, UnicodeDecodeError):
        return values
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.removeprefix("export ").strip().upper()
        if key in KEYS or key in LEGACY_KEYS:
            values[key] = value.strip().strip("\"'")
    return values


def _truthy(value: Any) -> bool:
    return str(value).strip().lower() in ("1", "true", "yes", "on")


def load_config(
    args: Mapping[str, Any] | None = None,
    *,
    env: Mapping[str, str] | None = None,
    cwd: Path | None = None,
    home: Path | None = None,
) -> RecorderConfig:
    """Merge the four sources. `args` uses the keys api_url, api_key, send_text, normalise (None = not set)."""
    env = os.environ if env is None else env
    args = args or {}
    home_dir = home if home is not None else Path.home()
    here = cwd or Path.cwd()
    files = [parse_config_file(here / ".tokenheron" / "config"), parse_config_file(home_dir / ".tokenheron" / "config"),
             parse_config_file(here / ".mcm" / "config"), parse_config_file(home_dir / ".mcm" / "config")]

    def pick(arg: str, key: str) -> Any:
        if args.get(arg) is not None:
            return args[arg]
        for name in (key, key.replace("TOKENHERON_", "MCM_", 1)):  # the older MCM_* names keep working
            if env.get(name):
                return env[name]
            for values in files:
                if values.get(name):
                    return values[name]
        return None

    url = pick("api_url", "TOKENHERON_API_URL") or DEFAULT_API_URL
    send_text = pick("send_text", "TOKENHERON_SEND_TEXT")
    mode = str(pick("normalise", "TOKENHERON_NORMALISE") or "full").strip().lower()
    return RecorderConfig(
        api_url=str(url).rstrip("/"),
        api_key=str(pick("api_key", "TOKENHERON_API_KEY") or ""),
        send_text=send_text is True or (send_text is not None and _truthy(send_text)),
        normalise="whitespace" if mode == "whitespace" else "full",
    )
