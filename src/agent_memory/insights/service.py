"""InsightsService: spend by job, cost per success per model, pass rate by input-size band and
by prompt_version (technical plan 3.4). Groupings and statistics only: the same data always gives
the same answer, and no model generates any of it.

Spend counts PRODUCTION runs only: that is what the application paid for. Re-test spend is reported
by the re-test runner against its own cap. The breakdowns count every checked run (PASS or FAIL),
each with its run count and 95% interval, so a band with five runs is not read as a verdict.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import func, literal_column, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import Job, Run
from ..pipeline.decay import family_key
from ..recommend.stats import wilson, z_for

BANDS = (("under 8k", 0, 8_000), ("8k to 32k", 8_000, 32_000), ("over 32k", 32_000, None))


@dataclass
class JobSpend:
    job: str
    runs: int
    spend_usd: float
    share: float  # of the project's spend in the window, 0..1
    unpriced_runs: int = 0  # runs with no known price: not in spend_usd


UNNAMED_CALLS = "Unnamed calls"  # not a valid job name (it has a space), so it can never clash with a real task


async def spend_by_job(
    session: AsyncSession, project_id: str, *, days: int = 30, now: datetime | None = None
) -> list[JobSpend]:
    """Every job in the project, most expensive first, over the last `days` days."""
    since = (now or datetime.now(UTC)) - timedelta(days=days)
    rows = (
        await session.execute(
            select(Job.name, func.count(Run.run_id), func.coalesce(func.sum(Run.cost_usd), 0),
                   func.count(Run.run_id).filter(Run.cost_usd.is_(None)))
            .select_from(Job)
            .outerjoin(Run, (Run.job_id == Job.job_id) & (Run.run_kind == "PRODUCTION") & (Run.created_at >= since))
            .where(Job.project_id == project_id)
            .group_by(Job.name)
        )
    ).all()
    # Calls held in groups nobody has named yet: real spend, but in no task's numbers, so shown as one bucket of their own.
    held = (await session.execute(
        select(func.count(Run.run_id), func.coalesce(func.sum(Run.cost_usd), 0), func.count(Run.run_id).filter(Run.cost_usd.is_(None)))
        .where(Run.project_id == project_id, Run.job_id.is_(None), Run.run_kind == "PRODUCTION", Run.created_at >= since))).one()
    if held[0]:
        rows = [*rows, (UNNAMED_CALLS, held[0], held[1], held[2])]
    total = sum(float(spend) for _, _, spend, _ in rows)
    spends = [
        JobSpend(job=name, runs=runs, spend_usd=float(spend), share=float(spend) / total if total else 0.0,
                 unpriced_runs=unpriced)
        for name, runs, spend, unpriced in rows
    ]
    return sorted(spends, key=lambda s: (-s.spend_usd, s.job))


@dataclass
class DayPoint:
    day: date
    job: str
    model: str
    runs: int  # production runs that day
    passed: int
    failed: int  # UNKNOWN runs are in runs but in neither passed nor failed
    spend_usd: float  # priced runs only
    tokens_in: int = 0  # uncached input
    tokens_out: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    unpriced_runs: int = 0  # runs with cost_usd NULL (no known price): not in spend_usd
    failed_spend_usd: float = 0.0  # actual cost of the runs whose outcome is FAIL


async def daily(session: AsyncSession, project_id: str, *, days: int = 60, job_id=None,
                now: datetime | None = None) -> list[DayPoint]:
    """Production runs, outcomes and spend per UTC day, job and model, oldest first: what the web app
    draws as quality and spend over time."""
    since = (now or datetime.now(UTC)) - timedelta(days=days)
    day = func.date_trunc("day", func.timezone("UTC", Run.created_at)).label("day")
    job_name = func.coalesce(Job.name, literal_column("'" + UNNAMED_CALLS + "'"))  # inline text, so GROUP BY matches the select
    query = (
        select(day, job_name, Run.model, func.count(Run.run_id),
               func.count(Run.run_id).filter(Run.outcome == "PASS"),
               func.count(Run.run_id).filter(Run.outcome == "FAIL"),
               func.coalesce(func.sum(Run.cost_usd), 0),
               func.coalesce(func.sum(Run.tokens_in), 0), func.coalesce(func.sum(Run.tokens_out), 0),
               func.coalesce(func.sum(Run.cache_read_tokens), 0), func.coalesce(func.sum(Run.cache_write_tokens), 0),
               func.count(Run.run_id).filter(Run.cost_usd.is_(None)),
               func.coalesce(func.sum(Run.cost_usd).filter(Run.outcome == "FAIL"), 0))
        .outerjoin(Job, Job.job_id == Run.job_id)
        .where(Run.project_id == project_id, Run.run_kind == "PRODUCTION", Run.created_at >= since)
        .group_by(day, job_name, Run.model)
        .order_by(day, job_name, Run.model)
    )
    if job_id is not None:
        query = query.where(Run.job_id == job_id)
    return [DayPoint(day=d.date(), job=j, model=m, runs=n, passed=p, failed=f, spend_usd=float(s),
                     tokens_in=int(ti), tokens_out=int(to), cache_read_tokens=int(cr), cache_write_tokens=int(cw),
                     unpriced_runs=int(up), failed_spend_usd=float(fs))
            for d, j, m, n, p, f, s, ti, to, cr, cw, up, fs in (await session.execute(query)).all()]


@dataclass
class Breakdown:
    model: str
    group: str  # the input-size band or the prompt version
    runs: int
    passed: int
    pass_rate: float
    pass_rate_low: float
    pass_rate_high: float
    mean_cost_usd: float | None  # over priced runs; None when none is priced
    cost_per_success_usd: float | None


def _band(tokens_in: int) -> str:
    """Band of the whole input size: uncached + cache reads + cache writes (F22), so a heavily cached
    100k-token prompt is not 'under 8k'."""
    return next(name for name, low, high in BANDS if tokens_in >= low and (high is None or tokens_in < high))


def _rows(groups: dict, confidence: float) -> list[Breakdown]:
    z = z_for(confidence)
    out = []
    for (model, group), (runs, passed, cost, priced) in sorted(groups.items()):
        rate = passed / runs
        low, high = wilson(rate, runs, z)
        mean = cost / priced if priced else None
        out.append(Breakdown(model, group, runs, passed, rate, low, high, mean,
                             mean / rate if rate and mean is not None else None))
    return out


async def job_insights(
    session: AsyncSession, job: Job, *, days: int = 90, now: datetime | None = None, confidence: float = 0.95
) -> dict[str, list[Breakdown]]:
    """Per model: overall, by input-size band and by prompt version, over the last `days` days."""
    since = (now or datetime.now(UTC)) - timedelta(days=days)
    rows = (
        await session.execute(
            select(Run.model, Run.model_version, Run.tokens_in + Run.cache_read_tokens + Run.cache_write_tokens,
                   Run.prompt_version, Run.outcome, Run.cost_usd)
            .where(Run.job_id == job.job_id, Run.outcome.in_(("PASS", "FAIL")), Run.invalid_at.is_(None),
                   Run.created_at >= since)
        )
    ).all()
    overall: dict = {}
    by_band: dict = {}
    by_prompt: dict = {}
    for r in rows:
        model = family_key(r.model, r.model_version)
        for groups, group in ((overall, "all"), (by_band, _band(r[2])),
                              (by_prompt, r.prompt_version or "unversioned")):
            runs, passed, cost, priced = groups.get((model, group), (0, 0, 0.0, 0))
            known = r.cost_usd is not None
            groups[(model, group)] = (runs + 1, passed + (r.outcome == "PASS"),
                                      cost + (float(r.cost_usd) if known else 0.0), priced + known)
    return {"overall": _rows(overall, confidence), "by_input_size": _rows(by_band, confidence),
            "by_prompt_version": _rows(by_prompt, confidence)}
