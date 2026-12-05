"""Write path: define jobs and record runs.

A run and its outbox row are written in one transaction, so there is never a recorded run without
the receipt the sync worker needs, and never a receipt without its run. The caller commits.
The outcome (PASS, FAIL or UNKNOWN, with a reason) is resolved here by the job's checker; it is never
accepted from the client. A run the checker cannot decide stays UNKNOWN until it is labelled later.
"""

from __future__ import annotations

import hashlib
import logging
import uuid
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from .checks import CheckResult, Outcome, check_run
from .checks.rules import TOKEN_COUNT_SOURCE, rules_reason, token_count_verdict
from .config import get_settings
from .data_quality import flags_for
from .costing import Price, compute_cost
from .pricing import PARTLY_PRICED, PRICED, modifier_factor, resolve_price
from .usage_ledger import sanitize_raw
from .pipeline import flow
from .options import normalize_effort
from .models import CallGroup, IngestDuplicate, Job, OutboxRow, Project, Run
from .privacy import sanitize_tool_calls, sample_text
from .schemas import JobCreate, RunCreate
from .security import GROUP_KEY_ID, keyed_group_hash, keyed_prompt_hash


log = logging.getLogger("agent_memory.ingest")


class UnknownJob(LookupError):
    """The run names a job that does not exist in this project."""


class DuplicateJob(ValueError):
    """A job with this name already exists in this project."""


class UnknownRun(LookupError):
    """No run with this id in this project."""


class AlreadyResolved(ValueError):
    """The run already has a PASS or FAIL outcome."""


def plain_prompt_hash(prompt: str) -> str:
    """The unkeyed SHA-256 of the prompt text. Never stored: it is only the first step of prompt_hash, and what rows made before
    keying kept. A plain hash can be guessed back from short or common prompts, which is why it is not stored any more."""
    return hashlib.sha256(prompt.encode("utf8")).hexdigest()


def prompt_hash(prompt: str, project_id: str, secret_key: str | None = None) -> str:
    """Stable key for de-duplicating and caching by prompt text, inside one project. Keyed by the server's secret and the project,
    so a prompt that was deleted after retention cannot be guessed from what is left, and the same prompt in two projects
    gives two different values."""
    return keyed_prompt_hash(project_id, plain_prompt_hash(prompt), get_settings().secret_key if secret_key is None else secret_key)


MAX_GROUPS_PER_PROJECT = 200  # candidate groups a project can hold; further new ones go to one "(overflow)" group
OVERFLOW_SITE = "(overflow)"
_OVERFLOW_PLAIN = "overflow"  # not hex, so no client value can ever hash to the overflow group's key
_MERGE_CHAIN_LIMIT = 10


def group_key_for(project_id: str, client_key: str, secret_key: str | None = None) -> str:
    """What the server stores for a group: the client's fingerprint re-keyed under this project's secret. Never logged or returned."""
    return keyed_group_hash(project_id, client_key, get_settings().secret_key if secret_key is None else secret_key)


async def _locked_group(session: AsyncSession, group_id) -> CallGroup:
    return (await session.execute(select(CallGroup).where(CallGroup.group_id == group_id).with_for_update())).scalar_one()


async def _new_or_overflow_group(session: AsyncSession, project: Project, key: str, body: RunCreate, now: datetime) -> CallGroup:
    """Create the group for a fingerprint not seen before (or the shared overflow group past the cap); when another request
    created it first, return that one."""
    held = (await session.execute(select(func.count()).select_from(CallGroup).where(
        CallGroup.project_id == project.project_id, CallGroup.status == "candidate", CallGroup.group_key.is_not(None)))).scalar_one()
    overflow = held >= MAX_GROUPS_PER_PROJECT
    if overflow:
        key = group_key_for(project.project_id, _OVERFLOW_PLAIN)
    sample = sample_text(body.prompt)
    created = (await session.execute(
        insert(CallGroup).values(
            project_id=project.project_id, group_key=key, key_id=GROUP_KEY_ID, call_site=OVERFLOW_SITE if overflow else body.call_site,
            model=body.model, first_seen=now, last_seen=now, run_count=0, sample=None if overflow else sample)
        .on_conflict_do_nothing(index_elements=["project_id", "group_key"]).returning(CallGroup.group_id))).scalar_one_or_none()
    if created is not None:
        return await session.get(CallGroup, created)
    return (await session.execute(select(CallGroup).where(
        CallGroup.project_id == project.project_id, CallGroup.group_key == key))).scalar_one()


async def route_group(session: AsyncSession, project: Project, body: RunCreate) -> tuple[Job | None, CallGroup | None]:
    """Where a call with no explicit job goes. (job, group): a named group gives its job; a candidate group (returned locked, so
    naming cannot slip between the check and the insert) holds the call; (None, ignored group) means store nothing."""
    key = group_key_for(project.project_id, body.group_key)
    now = datetime.now(UTC)
    group = None
    for _ in range(6):
        if group is None:
            group = (await session.execute(select(CallGroup).where(
                CallGroup.project_id == project.project_id, CallGroup.group_key == key))).scalar_one_or_none()
            if group is None:
                group = await _new_or_overflow_group(session, project, key, body, now)
        for _hop in range(_MERGE_CHAIN_LIMIT):
            if group.status == "merged" and group.merged_into is not None:
                group = await session.get(CallGroup, group.merged_into)
            else:
                break
        if group.status == "candidate":
            fresh = await _locked_group(session, group.group_id)
            if fresh.status != "candidate":
                await session.refresh(fresh)
                group = fresh
                continue
            return None, fresh
        if group.status == "named" and group.job_id is not None:
            return await session.get(Job, group.job_id), group
        return None, group  # ignored (or a merge chain that ends nowhere): hold nothing
    raise RuntimeError("could not settle a call group")  # unreachable in practice: a group changes status a few times at most


async def create_job(session: AsyncSession, project: Project, body: JobCreate) -> Job:
    job = Job(
        project_id=project.project_id, name=body.name, description=body.description,
        check_kind=body.check_kind, check_config=body.check_config, retest_consent=body.retest_consent,
    )
    session.add(job)
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        raise DuplicateJob(body.name) from exc
    return job


async def update_job_description(session: AsyncSession, job: Job, description: str | None) -> Job:
    """Set or clear a job's description. The caller commits."""
    job.description = description
    await session.flush()
    return job


async def find_price(
    session: AsyncSession, model: str, model_version: str, provider: str | None = None
) -> Price | None:
    """The price in force now for this call, or None when unpriced (see pricing.resolve_price)."""
    return (await resolve_price(session, model, model_version, provider)).price


def rules_outcome(job: Job, body: RunCreate) -> tuple[CheckResult, str | None]:
    """The outcome of a call to a task judged by rules. The package's own verdict is trusted (it saw the real answer; only the
    verdict travels), unless it was reached with older rules than the task has now. With no verdict, rules are applied to the stored
    (possibly redacted or capped) text as a fallback, marked SERVER_RULES; with no text either, a task whose rules are all `non_empty` is judged from the token count (SERVER_TOKEN_COUNT);
    otherwise the run stays unknown."""
    sent = body.check_result
    if sent is not None:
        if int(sent.rules_version) < (job.check_version or 1):
            return CheckResult(Outcome.UNKNOWN, "judged with older rules than this task has now"), None
        outcome = Outcome.PASS if sent.passed else Outcome.FAIL
        return CheckResult(outcome, rules_reason(sent.passed, sent.reasons)), "CLIENT_RULES"
    if body.output and body.output.strip() and body.output != "[withheld]":
        result = check_run(job.check_kind, job.check_config, body.output, None)
        return result, (None if result.outcome is Outcome.UNKNOWN else "SERVER_RULES")
    decided = token_count_verdict(job.check_config, tokens_out=body.tokens_out, usage_shape=body.usage_shape,
                                  tool_call_count=len(body.tool_calls) if body.tool_calls else 0)
    if decided is not None:  # only `non_empty` rules, no text to read: the token count decides, marked lower confidence
        return decided, TOKEN_COUNT_SOURCE
    return CheckResult(Outcome.UNKNOWN, "waiting for the package to judge this answer"), None


def stored_run_id(project_id: str, run_id) -> uuid.UUID:
    """The id a run is stored under when another project already holds the id the caller sent."""
    return uuid.uuid5(uuid.NAMESPACE_URL, f"tokenheron:{project_id}:{run_id}")


async def record_run(
    session: AsyncSession, project: Project, body: RunCreate, *, run_kind: str = "PRODUCTION", retest_id=None,
    unknown_reason: str | None = None,
) -> bool:
    """Store a run and its outbox row. Returns False when this run_id was already recorded.

    `unknown_reason` (server-side callers only, never the API) records the run as UNKNOWN without
    checking it, e.g. a re-test answer cut off at its output limit: failing it would blame the model
    for the limit, and passing a partial answer would be worse.

    The answer key (`expected`) is kept only when the job has re-test consent, because a re-test can
    only check a replayed run against the same answers; otherwise it is used for the check and dropped.
    """
    # Where the call goes: an explicit job always wins (an unknown one is still an error); otherwise the saved mapping of its
    # group; otherwise it is held in a group nobody has named yet (job stays None, outcome unknown).
    group: CallGroup | None = None
    if body.job:
        job = (
            await session.execute(select(Job).where(Job.project_id == project.project_id, Job.name == body.job))
        ).scalar_one_or_none()
        if job is None:
            raise UnknownJob(body.job)
    else:
        job, group = await route_group(session, project, body)
        if job is None and group.status != "candidate":
            # Ignored: accepted, not stored (the caller still counts it for the daily limit).
            log.info("call in an ignored group not stored", extra={"group_id": str(group.group_id), "project_id": project.project_id})
            return True
    keep_expected = body.expected if job is not None and job.retest_consent and job.check_kind == "ANSWER_KEY" else None

    provider = body.provider.strip().lower() if body.provider else None
    resolution = await resolve_price(session, body.model, body.model_version, provider)
    usage_raw = sanitize_raw(body.usage_raw)
    # A response with no usage block reports nothing: its zero counts are unknown, so pricing them would store
    # $0 ("free"). Such a run keeps an unknown cost unless the caller sent one.
    usage_unreported = body.usage_shape == "none" and not (
        body.tokens_in or body.tokens_out or body.cache_read_tokens or body.cache_write_tokens)
    caller_cost = Decimal(str(body.cost_usd)) if body.cost_usd is not None else None
    factor, unmodelled = modifier_factor(
        body.usage_shape, body.model_version or body.model, usage_raw,
        prompt_tokens=body.tokens_in + body.cache_read_tokens + body.cache_write_tokens)
    version_id = None
    if resolution.price is not None and not usage_unreported:
        cost = compute_cost(resolution.price, body.tokens_in, body.tokens_out, body.cache_read_tokens,
                            body.cache_write_tokens, body.cache_write_1h_tokens, factor or Decimal(1))
        version_id = resolution.version_id
        price_status = PARTLY_PRICED if unmodelled else PRICED
    else:
        # No usable catalog price, or nothing reported: unknown, not free. Storing 0 would make the model win
        # every cost comparison. A cost the caller sent is used and labelled as theirs.
        cost = caller_cost
        price_status = "CALLER_COST" if caller_cost is not None else (
            "NO_USAGE" if usage_unreported else resolution.status)
        factor = None

    check_source: str | None = None  # who decided a rule-checked run (CLIENT_RULES / SERVER_RULES), else NULL
    if unknown_reason is not None:
        result = CheckResult(Outcome.UNKNOWN, unknown_reason)
    elif job is None:
        result = CheckResult(Outcome.UNKNOWN, "held until its group of calls is named")
    elif job.check_kind == "RULES":
        result, check_source = rules_outcome(job, body)
    else:  # an answer key or schema check is decided here, whatever check_result a client sent
        result = check_run(job.check_kind, job.check_config, body.output, body.expected)
    state = "CAPTURED" if result.outcome is Outcome.UNKNOWN else "CHECKED"

    digest = prompt_hash(body.prompt, project.project_id)
    # run_id is the table's one global key. If ANOTHER project already holds this id, this project's call is stored under an id
    # made from both (the same every time, so a resend is still recognised as a duplicate), never dropped and never mixed.
    holder = (await session.execute(select(Run.project_id).where(Run.run_id == body.run_id))).scalar_one_or_none()
    run_key = body.run_id if holder in (None, project.project_id) else stored_run_id(project.project_id, body.run_id)
    inserted = (
        await session.execute(
            insert(Run)
            .values(
                run_id=run_key, job_id=job.job_id if job else None, group_id=group.group_id if group else None,
                project_id=project.project_id, prompt=body.prompt,
                prompt_hash=digest, model=body.model, model_version=body.model_version,
                prompt_version=body.prompt_version, effort=normalize_effort(body.effort), tokens_in=body.tokens_in, tokens_out=body.tokens_out,
                cache_read_tokens=body.cache_read_tokens, cache_write_tokens=body.cache_write_tokens,
                cost_usd=cost, latency_ms=body.latency_ms, output=body.output,
                tool_calls=sanitize_tool_calls(body.tool_calls, keep_arguments=project.store_tool_arguments),
                outcome=result.outcome.value, outcome_reason=result.reason, check_source=check_source, state=state, run_kind=run_kind,
                retest_id=retest_id, expected=keep_expected, provider=provider,
                agent=body.agent, feature=body.feature, trace_id=body.trace_id, span_id=body.span_id, parent_span_id=body.parent_span_id,
                tools_tokens=body.tools_tokens,
                tool_call_count=len(body.tool_calls) if body.tool_calls is not None else None,
                usage_shape=body.usage_shape, usage_raw=usage_raw, reasoning_tokens=body.reasoning_tokens,
                price_version_id=version_id, price_status=price_status, price_factor=factor,
                cache_write_1h_tokens=body.cache_write_1h_tokens or None,
                tool_use_input_tokens=body.tool_use_input_tokens,
                data_flags=flags_for(usage_raw=usage_raw, tokens_out=body.tokens_out, reasoning_tokens=body.reasoning_tokens,
                                     cache_write_tokens=body.cache_write_tokens, cache_write_1h_tokens=body.cache_write_1h_tokens) or None,
            )
            .on_conflict_do_nothing(index_elements=["run_id"])
            .returning(Run.run_id)
        )
    ).scalar_one_or_none()
    if inserted is None:
        # The same call arrived again (an SDK retry, a replayed delivery). It is ignored, as before, and now counted per project and UTC day.
        await session.execute(
            insert(IngestDuplicate).values(project_id=project.project_id, day=datetime.now(UTC).date(), duplicates=1)
            .on_conflict_do_update(index_elements=["project_id", "day"], set_={"duplicates": IngestDuplicate.duplicates + 1}))
        log.info("duplicate run ignored", extra={"run_id": str(run_key), "job_id": str(job.job_id) if job else None,
                                                 "project_id": project.project_id})
        return False
    log.info(
        "run recorded",
        extra={"run_id": str(run_key), "job_id": str(job.job_id) if job else None, "project_id": project.project_id,
               "model": body.model, "model_version": body.model_version, "outcome": result.outcome.value,
               "from_state": None, "to_state": state, "cost_usd": float(cost) if cost is not None else None},
    )
    source = "Trial runner" if run_kind == "RETEST" else "RunRecorder"
    if group is not None:
        # The group's counter moves only when the run was really stored, so a repeated run_id is never counted twice.
        await session.execute(update(CallGroup).where(CallGroup.group_id == group.group_id).values(
            run_count=CallGroup.run_count + 1, last_seen=func.now(), model=body.model))
    if job is None:
        flow.emit(session, project.project_id, "sdk", f"{source} captured a call to '{body.model}' and held it in an unnamed group",
                  run_id=run_key, data={"model": body.model, "run_kind": run_kind})
    else:
        session.add(OutboxRow(run_id=run_key, op="UPSERT", payload={"run_id": str(run_key), "prompt_hash": digest}))
        flow.emit(session, project.project_id, "sdk", f"{source} captured a call to '{body.model}' for '{job.name}'",
                  run_id=run_key, data={"job": job.name, "model": body.model, "run_kind": run_kind})
    flow.emit(session, project.project_id, "api", "POST /v1/runs accepted: stored and queued for indexing",
              run_id=run_key, data={"cost_usd": float(cost) if cost is not None else None,
                                        "tokens_in": body.tokens_in})
    verdict = {"PASS": "Check passed", "FAIL": "Check failed", "UNKNOWN": "Waiting for a label"}[result.outcome.value]
    flow.emit(session, project.project_id, "check", f"{verdict}: {result.reason}" if result.reason else verdict,
              run_id=run_key, data={"outcome": result.outcome.value})
    return True


async def label_run(
    session: AsyncSession, project: Project, run_id, outcome: str, reason: str | None
) -> Run:
    """Resolve an UNKNOWN run with a PASS or FAIL supplied later."""
    run = (
        await session.execute(select(Run).where(Run.run_id.in_([run_id, stored_run_id(project.project_id, run_id)]), Run.project_id == project.project_id))
    ).scalar_one_or_none()
    if run is None or run.job_id is None:  # a call held in an unnamed group has no task to be judged against yet
        raise UnknownRun(str(run_id))
    if run.outcome != Outcome.UNKNOWN.value:
        raise AlreadyResolved(str(run_id))
    before = run.state
    run.outcome = outcome
    run.outcome_reason = f"labelled {outcome}" + (f": {reason}" if reason else "")
    if run.state == "CAPTURED":
        run.state = "CHECKED"
    log.info("run labelled", extra={"run_id": str(run.run_id), "job_id": str(run.job_id) if run.job_id else None,
                                    "project_id": project.project_id, "outcome": outcome,
                                    "from_state": before, "to_state": run.state})
    return run
