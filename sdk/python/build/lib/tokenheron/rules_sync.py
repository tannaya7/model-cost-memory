"""Keeps a project's task rules in memory and judges answers with them, inside the app.

The rules come from GET /v1/check-rules, fetched lazily in a background thread the first time an answer needs judging, again every
5 minutes, and when an answer belongs to a group the server was not yet asked about. The last good copy is kept. Judging itself
never touches the network: offline, a failed fetch or an unknown group simply give no verdict, and the run stays unknown on the
server. Only `{passed, reasons, rules_version}` is ever sent, never the answer. Never raises into the application.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any, Callable

import httpx

from .rules_eval import evaluate

log = logging.getLogger("agent_memory.rules_sync")

REFRESH_SECONDS = 300.0
MISS_SECONDS = 10.0
MAX_ASKED = 50


def was_cut_off(response: Any) -> bool:
    """True when the provider stopped the answer at its output limit (OpenAI, Anthropic, Gemini and Responses shapes)."""

    def get(obj: Any, name: str) -> Any:
        return obj.get(name) if isinstance(obj, dict) else getattr(obj, name, None)

    try:
        if get(response, "stop_reason") == "max_tokens":
            return True
        choices = get(response, "choices")
        if isinstance(choices, list) and choices and get(choices[0], "finish_reason") == "length":
            return True
        candidates = get(response, "candidates")
        if isinstance(candidates, list) and candidates:
            reason = get(candidates[0], "finish_reason") or get(candidates[0], "finishReason")
            if reason is not None and str(reason).upper().endswith("MAX_TOKENS"):
                return True
        return get(response, "status") == "incomplete" and get(get(response, "incomplete_details"), "reason") == "max_output_tokens"
    except Exception:
        return False


class RulesClient:
    def __init__(
        self, api_url: str, api_key: str, *, transport: httpx.BaseTransport | None = None, now: Callable[[], float] = time.monotonic,
        refresh_seconds: float = REFRESH_SECONDS, miss_seconds: float = MISS_SECONDS, timeout: float = 3.0,
    ) -> None:
        self._url = api_url.rstrip("/") + "/v1/check-rules"
        self._key = api_key
        self._transport = transport
        self._now = now
        self._refresh_s, self._miss_s, self._timeout = refresh_seconds, miss_seconds, timeout
        self._lock = threading.Lock()
        self._by_group: dict[str, Any] = {}
        self._by_job: dict[str, Any] = {}
        self._etag: str | None = None
        self._last: float | None = None
        self._thread: threading.Thread | None = None
        self._asked: set[str] = set()
        self._wanted: list[str] = []

    # ------------------------------------------------------------------ fetching (background thread)

    def _start(self) -> None:
        """Called with the lock held. At most one fetch runs at a time."""
        if self._thread is not None and self._thread.is_alive():
            return
        self._last = self._now()
        groups = list(self._wanted[-MAX_ASKED:])
        self._thread = threading.Thread(target=self._fetch, args=(groups,), name="mcm-rules", daemon=True)
        self._thread.start()

    def _fetch(self, groups: list[str]) -> None:
        try:
            params = {"groups": ",".join(groups)} if groups else None
            headers = {"X-API-Key": self._key}
            if self._etag:
                headers["If-None-Match"] = self._etag
            with httpx.Client(transport=self._transport, timeout=self._timeout) as client:
                reply = client.get(self._url, params=params, headers=headers)
            if reply.status_code == 304:
                with self._lock:
                    self._asked.update(groups)
                return
            if reply.status_code >= 300:
                return
            data = reply.json()
            if isinstance(data, dict) and isinstance(data.get("by_group"), dict) and isinstance(data.get("by_job"), dict):
                with self._lock:
                    self._by_group, self._by_job = data["by_group"], data["by_job"]
                    self._etag = reply.headers.get("etag")
                    self._asked.update(groups)
        except Exception:  # offline, a bad reply: keep the last good copy
            log.debug("could not fetch the task rules", exc_info=True)

    def wait_idle(self, timeout: float = 3.0) -> None:
        """For tests and short scripts: wait for a fetch that is running."""
        thread = self._thread
        if thread is not None:
            thread.join(timeout)

    # ------------------------------------------------------------------ judging (no network)

    def judge(self, kind: str, key: str | None, text: Any, truncated: bool | None = False) -> dict[str, Any] | None:
        """`kind` is "group" (key = the group_key the package sends) or "job" (a task name). Returns the check_result to send, or None."""
        try:
            if not isinstance(text, str) or not key:
                return None
            with self._lock:
                age = None if self._last is None else self._now() - self._last
                entry = (self._by_job if kind == "job" else self._by_group).get(key)
                unasked = kind == "group" and key not in self._asked
                if unasked and key not in self._wanted:
                    self._wanted.append(key)
                if age is None or age > self._refresh_s or (entry is None and unasked and age > self._miss_s):
                    self._start()
            if not isinstance(entry, dict) or not isinstance(entry.get("rules"), list):
                return None
            verdict = evaluate(entry["rules"], text, truncated=truncated)
            if verdict is None:
                return None
            return {"passed": verdict[0], "reasons": verdict[1], "rules_version": str(entry.get("check_version"))}
        except Exception:
            return None
