"""Telemetry receiver for flat-plan tools (Claude Code): OTLP over HTTP with JSON bodies.

`POST /v1/otlp/v1/logs` turns each `claude_code.api_request` log record into one run (tokens, model, cache, timing; the cost is
the catalog's list price, an "API-equivalent" estimate and not the user's bill). `POST /v1/otlp/v1/metrics` only marks the
connection as alive. `GET /v1/otlp/status` says whether anything has arrived yet.

Both OTLP encodings are read, chosen by Content-Type: application/json, and application/x-protobuf (decoded by the small
dependency-free reader in otlp_proto.py into the same dict shape). gzip Content-Encoding is accepted on both.
Gemini CLI (`gemini_cli.api_response`) is mapped too; Codex events are counted as skipped until a real sample confirms its names.
Prompt and answer text is never stored unless the sender opts in (header `x-mcm-send-text: true`) AND the event carries it;
it then goes through the same redaction as auto-capture. Everything else is dropped.
"""

from __future__ import annotations

import hashlib
import json
import logging
import uuid
import zlib
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ValidationError
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from . import ingest, otlp_health, otlp_proto
from .autocapture import redact
from .config import get_settings
from .db import get_session
from .auth.access import current_project
from .models import Project, Run
from .schemas import RunCreate
from . import ratelimit

log = logging.getLogger("agent_memory.otlp")

router = APIRouter(prefix="/v1/otlp", tags=["flat-plan tools"])

MAX_BODY = 2 * 1024 * 1024
MAX_RECORDS = 500
MAX_TEXT = 60 * 1024
NAMESPACE = uuid.UUID("6d1f0a0e-5b7c-4d0e-9a53-0c1a7e2f4b11")  # fixed: the run ids below must be the same on every server
UNSUPPORTED_TYPE = ("This receiver reads OTLP as application/json or application/x-protobuf (http/json or http/protobuf), "
                    "optionally gzip-compressed. Check the tool's OTLP protocol setting.")


class OtlpStatus(BaseModel):
    first_event_at: datetime | None = None
    last_event_at: datetime | None = None


def _value(raw: Any) -> Any:
    """One OTLP AnyValue. int64 arrives as a string in JSON."""
    if not isinstance(raw, dict):
        return None
    if "stringValue" in raw:
        return str(raw["stringValue"])[:MAX_TEXT]
    if "intValue" in raw:
        try:
            return int(raw["intValue"])
        except (TypeError, ValueError):
            return None
    if "doubleValue" in raw:
        try:
            return float(raw["doubleValue"])
        except (TypeError, ValueError):
            return None
    if "boolValue" in raw:
        return raw["boolValue"] is True or str(raw["boolValue"]).lower() == "true"
    return None


def attributes(items: Any) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for item in items if isinstance(items, list) else []:
        if isinstance(item, dict) and isinstance(item.get("key"), str):
            out[item["key"]] = _value(item.get("value"))
    return out


def _int(value: Any) -> int:
    try:
        return max(int(float(value)), 0)
    except (TypeError, ValueError):
        return 0


def _text(value: Any, limit: int = 200) -> str | None:
    return str(value)[:limit] if value not in (None, "") else None


def event_name(attrs: dict[str, Any], body: Any) -> str:
    raw = attrs.get("event.name")
    if not raw and isinstance(body, dict):
        raw = _value(body)
    return str(raw or "").removeprefix("claude_code.")


def run_from_event(attrs: dict[str, Any], *, keep_text: bool) -> RunCreate | None:
    """The run for one api_request event, or None when it carries no usable id or model."""
    request_id, session_id = attrs.get("request_id"), str(attrs.get("session.id") or "")
    if request_id:
        ident = f"req:{request_id}"
    elif session_id and attrs.get("event.sequence") is not None:
        ident = f"seq:{session_id}:{attrs['event.sequence']}"
    else:
        return None
    model = _text(attrs.get("model"))
    if not model:
        return None
    repo = attrs.get("vcs.repository.name") or attrs.get("repository.name")
    group = hashlib.sha256(("claude-code:" + (str(repo) if repo else "claude-code")).encode("utf8")).hexdigest()
    prompt, output = "[not sent]", "[withheld]"
    if keep_text:
        if isinstance(attrs.get("prompt"), str) and attrs["prompt"]:
            prompt = redact(attrs["prompt"])
        for key in ("response", "response_text", "output"):
            if isinstance(attrs.get(key), str) and attrs[key]:
                output = redact(attrs[key])
                break
    return RunCreate(
        run_id=uuid.uuid5(NAMESPACE, ident), group_key=group, call_site="claude-code/" + (session_id[:8] or "session"),
        prompt=prompt, output=output, model=model, model_version=model, provider="anthropic",
        tokens_in=_int(attrs.get("input_tokens")), tokens_out=_int(attrs.get("output_tokens")),
        cache_read_tokens=_int(attrs.get("cache_read_tokens")), cache_write_tokens=_int(attrs.get("cache_creation_tokens")),
        cache_write_1h_tokens=_int(attrs.get("cache_creation_1h_tokens")),
        latency_ms=_int(attrs["duration_ms"]) if attrs.get("duration_ms") is not None else None,
        effort=_text(attrs.get("effort"), 20),
        agent=_text(attrs.get("agent.name") or attrs.get("query_source"), 100),
        trace_id=_text(attrs.get("prompt.id")), span_id=_text(request_id),
    )


GEMINI_RESPONSE = "gemini_cli.api_response"


def run_from_gemini(attrs: dict[str, Any], project_id: str, stamp: str, *, keep_text: bool) -> RunCreate | None:
    """The run for one `gemini_cli.api_response` event (attribute names from the Gemini CLI telemetry docs).

    UNVERIFIED: that `input_token_count` includes the cached tokens (assumed, like the Gemini API's promptTokenCount), so
    uncached input = input_token_count - cached_content_token_count. No request id is documented, so the run id comes from
    project + session + prompt + event time + model. The user's email and installation id are never read.
    """
    model = _text(attrs.get("model"))
    session_id, prompt_id = str(attrs.get("session.id") or ""), str(attrs.get("prompt_id") or "")
    if not model or not (session_id or prompt_id):
        return None
    stamp = stamp or str(attrs.get("event.timestamp") or "")
    cached = _int(attrs.get("cached_content_token_count"))
    output = ""
    if keep_text and isinstance(attrs.get("response_text"), str) and attrs["response_text"]:
        output = redact(attrs["response_text"])
    return RunCreate(
        run_id=uuid.uuid5(NAMESPACE, f"gemini:{project_id}:{session_id}:{prompt_id}:{stamp}:{model}"),
        group_key=hashlib.sha256(b"gemini-cli:gemini-cli").hexdigest(), call_site="gemini-cli/" + (session_id[:8] or "session"),
        prompt="[not sent]", output=output or "[withheld]", model=model, model_version=model, provider="gemini",
        tokens_in=max(_int(attrs.get("input_token_count")) - cached, 0),
        tokens_out=_int(attrs.get("output_token_count")) + _int(attrs.get("thoughts_token_count")),
        cache_read_tokens=cached,
        latency_ms=_int(attrs["duration_ms"]) if attrs.get("duration_ms") is not None else None,
        trace_id=_text(prompt_id),
    )


async def _touch(session: AsyncSession, project_id: str) -> None:
    now = datetime.now(UTC)
    await session.execute(update(Project).where(Project.project_id == project_id).values(
        otlp_last_event_at=now, otlp_first_event_at=func.coalesce(Project.otlp_first_event_at, now)))


async def _guard(request: Request, project: Project) -> bytes:
    """Rate, type and size checks; returns the body."""
    if ratelimit.OTLP_REQUESTS.take("otlp:" + project.project_id, ratelimit.OTLP_REQUESTS_PER_MINUTE) > 0:
        raise HTTPException(429, "Too many telemetry requests; the tool will retry", headers={"Retry-After": "5"})
    kind = request.headers.get("content-type", "application/json").split(";")[0].strip().lower()
    if kind not in ("application/json", "application/x-protobuf", "application/protobuf"):
        raise HTTPException(415, UNSUPPORTED_TYPE)
    request.state.otlp_protobuf = kind != "application/json"
    encoding = request.headers.get("content-encoding", "identity").strip().lower()
    if encoding not in ("identity", "gzip"):
        raise HTTPException(415, UNSUPPORTED_TYPE)
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > MAX_BODY:
        raise HTTPException(413, "Telemetry body over 2 MB")
    body = await request.body()
    if len(body) > MAX_BODY:
        raise HTTPException(413, "Telemetry body over 2 MB")
    if encoding == "gzip":  # bounded: a small body must not be allowed to inflate without limit
        try:
            unpacker = zlib.decompressobj(16 + zlib.MAX_WBITS)
            body = unpacker.decompress(body, MAX_BODY + 1)
        except zlib.error as exc:
            raise HTTPException(400, "Not valid gzip") from exc
        if unpacker.unconsumed_tail or len(body) > MAX_BODY:
            raise HTTPException(413, "Telemetry body over 2 MB")
    return body


def _parse(body: bytes, request: Request | None = None, *, metrics: bool = False) -> dict:
    if request is not None and getattr(request.state, "otlp_protobuf", False):
        try:
            if metrics:
                otlp_proto.check_wellformed(body)
                return {}
            return otlp_proto.decode_logs(body)
        except otlp_proto.ProtoError as exc:
            raise HTTPException(400, "Not a valid OTLP protobuf body") from exc
    try:
        data = json.loads(body or b"{}")
    except (ValueError, UnicodeDecodeError) as exc:
        raise HTTPException(400, "Not valid JSON") from exc
    if not isinstance(data, dict):
        raise HTTPException(400, "Expected a JSON object")
    return data


def _records(data: dict):
    for resource in data.get("resourceLogs") or []:
        res = attributes((resource.get("resource") or {}).get("attributes"))
        for scope in resource.get("scopeLogs") or []:
            for record in scope.get("logRecords") or []:
                yield res, record


@router.post("/v1/logs", status_code=200)
async def receive_logs(request: Request, project: Project = Depends(current_project),
                       session: AsyncSession = Depends(get_session)) -> dict:
    data = _parse(await _guard(request, project), request)
    records = list(_records(data))
    if len(records) > MAX_RECORDS:
        raise HTTPException(413, f"More than {MAX_RECORDS} log records in one request")
    keep_text = request.headers.get("x-mcm-send-text", "").strip().lower() in ("1", "true", "yes")
    limit = get_settings().runs_per_day_per_project

    async def count_today(since: datetime) -> int:
        return (await session.execute(select(func.count()).where(
            Run.project_id == project.project_id, Run.run_kind == "PRODUCTION", Run.created_at >= since))).scalar_one()

    stored = skipped = invalid = rejected = 0
    for res, record in records:
        attrs = {**res, **attributes(record.get("attributes"))}
        attrs.pop("user.email", None)  # personal data: dropped here, before anything else can read, store or log it
        name = event_name(attrs, record.get("body"))
        if name != "api_request" and name != GEMINI_RESPONSE:
            await otlp_health.record_health_event(session, project, name, attrs)  # health signals: flags only, see otlp_health.py
            skipped += 1
            continue
        try:
            if name == GEMINI_RESPONSE:
                body = run_from_gemini(attrs, project.project_id, str(record.get("timeUnixNano") or ""), keep_text=keep_text)
            else:
                body = run_from_event(attrs, keep_text=keep_text)
        except ValidationError:
            body = None
        if body is None:
            invalid += 1
            continue
        if not await ratelimit.DAILY_RUNS.admit(project.project_id, limit, count_today):
            rejected += 1
            continue
        if await ingest.record_run(session, project, body):
            stored += 1
            await otlp_health.apply_pending(session, project.project_id, attrs.get("request_id"), body)
        else:
            ratelimit.DAILY_RUNS.forget(project.project_id)
    if rejected and not stored:
        await session.rollback()
        raise HTTPException(429, f"This project has recorded its {limit:,} runs for today (UTC)")
    await _touch(session, project.project_id)
    await session.commit()
    log.info("otlp logs", extra={"project_id": project.project_id, "stored": stored, "skipped": skipped,
                                 "invalid": invalid, "rejected": rejected})
    if rejected:
        return {"partialSuccess": {"rejectedLogRecords": rejected, "errorMessage": "daily run limit reached"}}
    return {"partialSuccess": {}}


@router.post("/v1/metrics", status_code=200)
async def receive_metrics(request: Request, project: Project = Depends(current_project),
                          session: AsyncSession = Depends(get_session)) -> dict:
    _parse(await _guard(request, project), request, metrics=True)  # metrics are not stored: they only show the connection is alive
    await _touch(session, project.project_id)
    await session.commit()
    return {"partialSuccess": {}}


@router.get("/status", response_model=OtlpStatus)
async def status(project: Project = Depends(current_project)) -> OtlpStatus:
    return OtlpStatus(first_event_at=project.otlp_first_event_at, last_event_at=project.otlp_last_event_at)
