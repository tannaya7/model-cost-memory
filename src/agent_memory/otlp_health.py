"""Health signals from a tool's own telemetry (Claude Code): "something looks off here", never pass/fail.

A tool step that succeeded does not prove a good answer, and one that failed does not prove a bad one. So these labels are shown
next to a call and counted for display only. They are never read by the checks, the recommendation engine, the regression
detector, the "safe to switch" wording or any evidence tier (tests/test_health_signals.py greps for that).

Events (names after the `claude_code.` prefix):
  tool_result  success=false      -> TOOL_FAILED on the run with the same request_id
  api_error                       -> API_ERROR   on that run; with no run, counted per project and day
  api_refusal                     -> REFUSED     the same way
An event that arrives before its api_request run waits in `health_pending` (ten minutes) and is applied when the run is created.
Stored: a flag name and a request id. Never tool arguments, error text or anything the user typed.
"""

from __future__ import annotations

import logging
import re
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

log = logging.getLogger("agent_memory.otlp_health")

SOURCE = "claude_code"
FLAGS = ("TOOL_FAILED", "API_ERROR", "REFUSED")
LABEL = "Health signal, not a correctness check"
PENDING_MINUTES = 10
COUNTED_WITHOUT_RUN = ("API_ERROR", "REFUSED")
# Same fixed namespace as otlp.py (it builds run ids from it); copied so this module does not import otlp.py.
_NAMESPACE = uuid.UUID("6d1f0a0e-5b7c-4d0e-9a53-0c1a7e2f4b11")
_CODE = re.compile(r"[^a-z0-9_.:-]")


def safe_code(value: Any) -> str | None:
    """A short stable code (error_type or status_code as a string): lower-case [a-z0-9_.:-], at most 64 characters, else None."""
    if value in (None, "") or isinstance(value, bool):
        return None
    code = _CODE.sub("", str(value).strip().lower())[:64]
    return code or None


def flag_for(event_name: str, attrs: dict[str, Any]) -> str | None:
    """The flag an event stands for, or None when it is not a health event (or a tool that succeeded)."""
    if event_name == "tool_result":
        return "TOOL_FAILED" if str(attrs.get("success")).strip().lower() == "false" else None
    return {"api_error": "API_ERROR", "api_refusal": "REFUSED"}.get(event_name)


def _request_id(attrs: dict[str, Any]) -> str | None:
    raw = attrs.get("request_id")
    return str(raw)[:200] if raw not in (None, "") else None


async def _apply_to_run(session: AsyncSession, project_id: str, run_id: uuid.UUID, flag: str) -> bool:
    """Add the flag to the run if it is not there yet. True when the run exists in this project."""
    row = (await session.execute(text(
        "UPDATE runs SET health_flags = CASE WHEN CAST(:flag AS text) = ANY(health_flags) THEN health_flags "
        "ELSE array_append(health_flags, CAST(:flag AS text)) END "
        "WHERE run_id = :rid AND project_id = :pid RETURNING run_id"),
        {"flag": flag, "rid": run_id, "pid": project_id})).first()
    return row is not None


async def _count_day(session: AsyncSession, project_id: str, day, flag: str, delta: int) -> None:
    await session.execute(text(
        "INSERT INTO health_daily (project_id, day, source, flag, count) VALUES (:p, :d, :s, :f, GREATEST(:n, 0)) "
        "ON CONFLICT (project_id, day, source, flag) DO UPDATE SET count = GREATEST(health_daily.count + :n, 0)"),
        {"p": project_id, "d": day, "s": SOURCE, "f": flag, "n": delta})


async def record_health_event(session: AsyncSession, project, event_name: str, attrs: dict[str, Any]) -> bool:
    """Handle one telemetry event. True when it was a health event that was recorded or queued, False when ignored."""
    flag = flag_for(event_name, attrs)
    if flag is None or flag not in FLAGS:
        return False
    project_id = project.project_id
    request_id = _request_id(attrs)
    code = safe_code(attrs.get("error_type") if flag == "TOOL_FAILED" else attrs.get("status_code") or attrs.get("error_type"))
    today = datetime.now(UTC).date()
    if request_id is None:
        # Nothing to attach it to. A run-less error is still worth counting; a failed tool step alone is not.
        if flag in COUNTED_WITHOUT_RUN:
            await _count_day(session, project_id, today, flag, 1)
            log.info("health event counted", extra={"project_id": project_id, "flag": flag, "code": code})
            return True
        return False
    if await _apply_to_run(session, project_id, uuid.uuid5(_NAMESPACE, f"req:{request_id}"), flag):
        log.info("health flag set", extra={"project_id": project_id, "flag": flag, "code": code})
        return True
    # No run yet: wait for it. The daily count is made once (only when the waiting row is new) and taken back when the run turns up.
    new = (await session.execute(text(
        "INSERT INTO health_pending (project_id, request_id, flag) VALUES (:p, :r, :f) ON CONFLICT DO NOTHING RETURNING flag"),
        {"p": project_id, "r": request_id, "f": flag})).first()
    if new is not None and flag in COUNTED_WITHOUT_RUN:
        await _count_day(session, project_id, today, flag, 1)
    log.info("health event waiting for its run", extra={"project_id": project_id, "flag": flag, "code": code})
    return True


async def apply_pending(session: AsyncSession, project_id: str, request_id: str | None, run: Any) -> int:
    """After an api_request run is created: apply and delete the flags that arrived first. Returns how many were applied."""
    if not request_id:
        return 0
    rid = getattr(run, "run_id", run)
    rows = (await session.execute(text(
        "DELETE FROM health_pending WHERE project_id = :p AND request_id = :r RETURNING flag, received_at"),
        {"p": project_id, "r": str(request_id)[:200]})).all()
    applied = 0
    for flag, received_at in rows:
        if flag not in FLAGS:
            continue
        if await _apply_to_run(session, project_id, rid, flag):
            applied += 1
            if flag in COUNTED_WITHOUT_RUN:
                await _count_day(session, project_id, received_at.astimezone(UTC).date(), flag, -1)
    return applied


async def purge_pending(session: AsyncSession, *, minutes: int = PENDING_MINUTES) -> int:
    """Delete waiting rows older than `minutes`. Their run never came; any daily count already made stays."""
    result = await session.execute(text("DELETE FROM health_pending WHERE received_at < :cut"),
                                   {"cut": datetime.now(UTC) - timedelta(minutes=minutes)})
    await session.commit()
    return result.rowcount


async def job_health(session: AsyncSession, project_id: str, job_id, days: int) -> dict[str, Any]:
    """Counts for one task over the window. Calls held in an unnamed group have no task and are not in it."""
    since = datetime.now(UTC) - timedelta(days=days)
    calls, flagged = (await session.execute(text(
        "SELECT count(*), count(*) FILTER (WHERE cardinality(health_flags) > 0) FROM runs "
        "WHERE project_id = :p AND job_id = :j AND created_at >= :s"), {"p": project_id, "j": job_id, "s": since})).one()
    by_flag = {f: 0 for f in FLAGS}
    for flag, n in (await session.execute(text(
            "SELECT f, count(*) FROM runs, unnest(health_flags) AS f "
            "WHERE project_id = :p AND job_id = :j AND created_at >= :s GROUP BY f"),
            {"p": project_id, "j": job_id, "s": since})).all():
        if flag in by_flag:
            by_flag[flag] = n
    without_run = (await session.execute(text(
        "SELECT COALESCE(sum(count), 0) FROM health_daily WHERE project_id = :p AND flag = 'API_ERROR' AND day >= :d"),
        {"p": project_id, "d": since.date()})).scalar_one()
    return {"days": days, "calls": calls, "flagged": flagged, "by_flag": by_flag,
            "api_errors_without_run": int(without_run), "label": LABEL}
