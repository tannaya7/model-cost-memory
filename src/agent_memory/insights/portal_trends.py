"""A daily trend per company group, and the 'spike' flag that reads from it.

The numbers live in group_daily_trends (0058): one row per group per UTC day with list-price dollars and the number of calls for the
group and every group inside it. `refresh` rebuilds them from the runs table; the scheduler does it every hour and the first read of a
company fills them if they are missing or old. Nothing here holds a person, an email or a project id.

Privacy: a trend is handed out only for a group the disclosure engine SHOWS for the period (`Combined.results[g].shown`). A hidden or
rolled-up group gets no series, no spike flag and no alert, so the flag can never tell the reader something about a small group.

Spike rule (a group's own history, nothing else): the last 3 complete days, per day on average, against the 14 complete days before them.
It is a spike when that is at least 2 times the usual and at least $10 a day (list price), and the usual is based on at least 5 days with use."""

from __future__ import annotations

from typing import TYPE_CHECKING
import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import delete, func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..models import GroupDailyTrend, Run
from .portal_adapter import Combined, load_snapshot

if TYPE_CHECKING:  # portal_story is only imported inside functions: importing it at the top made a circle
    from .portal_story import StoryAlert

HISTORY_DAYS = 60  # complete days kept and rebuilt
RECENT_DAYS = 3
BASE_DAYS = 14
SPIKE_RATIO = 2.0
SPIKE_FLOOR_USD = 10.0  # per day, on average, over the recent days
MIN_BASE_DAYS_WITH_USE = 5
SHOW_DAYS = 14  # the sparkline on the page
STALE_AFTER = timedelta(hours=1)
_TRIED: dict[uuid.UUID, datetime] = {}  # a company with no use at all is not rebuilt on every read


@dataclass
class Trend:
    points: list[tuple[date, float, int]] = field(default_factory=list)  # (day, spend, calls), the last SHOW_DAYS complete days
    spike: bool = False
    note: str | None = None
    recent_daily: float = 0.0
    usual_daily: float = 0.0


def _ancestors(snap, node):
    cur = node
    while cur is not None and cur in snap.groups:
        yield cur
        cur = snap.groups[cur].parent_id


async def refresh(session: AsyncSession, org_id: uuid.UUID, now: datetime | None = None) -> int:
    """Rebuild the last HISTORY_DAYS complete days for one company. Returns the number of rows written."""
    now = now or datetime.now(UTC)
    today = datetime.combine(now.date(), datetime.min.time(), tzinfo=UTC)
    since = today - timedelta(days=HISTORY_DAYS)
    snap = await load_snapshot(session, org_id, since, today, now)
    rows: dict[tuple[uuid.UUID, date], list] = {}
    if snap.project_unit:
        day = func.date_trunc("day", func.timezone("UTC", Run.created_at))
        found = (await session.execute(
            select(Run.project_id, day, func.coalesce(func.sum(Run.cost_usd), 0), func.count()).where(
                Run.project_id.in_(list(snap.project_unit)), Run.run_kind == "PRODUCTION", Run.state != "INGESTION_FAILED",
                Run.created_at >= since, Run.created_at < today).group_by(Run.project_id, day))).all()
        for pid, d, usd, calls in found:
            node = snap.unit_node.get(snap.project_unit[pid])
            for g in _ancestors(snap, node):
                cell = rows.setdefault((g, d.date()), [0.0, 0])
                cell[0] += float(usd)
                cell[1] += int(calls)
    await session.execute(delete(GroupDailyTrend).where(GroupDailyTrend.org_id == org_id, GroupDailyTrend.day >= since.date(),
                                                         GroupDailyTrend.day < today.date()))
    if rows:
        await session.execute(insert(GroupDailyTrend).values([
            dict(org_id=org_id, group_id=g, day=d, spend=round(v[0], 4), calls=v[1], refreshed_at=now) for (g, d), v in rows.items()]))
    await session.commit()
    return len(rows)


async def ensure_fresh(session: AsyncSession, org_id: uuid.UUID, now: datetime | None = None) -> None:
    """Backfill on first read: build the table if the company has none, or if the newest build is over an hour old."""
    now = now or datetime.now(UTC)
    newest = (await session.execute(select(func.max(GroupDailyTrend.refreshed_at)).where(GroupDailyTrend.org_id == org_id))).scalar()
    if newest is None or now - newest > STALE_AFTER:
        tried = _TRIED.get(org_id)
        if newest is None and tried is not None and now - tried < STALE_AFTER:
            return
        _TRIED[org_id] = now
        await refresh(session, org_id, now)


async def refresh_all(sessions: async_sessionmaker[AsyncSession]) -> int:
    """The scheduler's hourly job: every company that has groups."""
    async with sessions() as session:
        ids = (await session.execute(text("SELECT DISTINCT org_id FROM teams WHERE deleted_at IS NULL"))).scalars().all()
    total = 0
    for org_id in ids:
        async with sessions() as session:
            total += await refresh(session, org_id)
    return total


def judge(series: dict[date, tuple[float, int]], today: date) -> Trend:
    """Pure: the sparkline points and the spike verdict for one group's per-day figures."""
    from .portal_story import money
    days = [today - timedelta(days=i) for i in range(SHOW_DAYS, 0, -1)]
    trend = Trend(points=[(d, series.get(d, (0.0, 0))[0], series.get(d, (0.0, 0))[1]) for d in days])
    recent = [series.get(today - timedelta(days=i), (0.0, 0))[0] for i in range(1, RECENT_DAYS + 1)]
    base_days = [today - timedelta(days=i) for i in range(RECENT_DAYS + 1, RECENT_DAYS + BASE_DAYS + 1)]
    base = [series.get(d, (0.0, 0))[0] for d in base_days]
    trend.recent_daily = sum(recent) / RECENT_DAYS
    trend.usual_daily = sum(base) / BASE_DAYS
    if sum(1 for x in base if x > 0) >= MIN_BASE_DAYS_WITH_USE and trend.usual_daily > 0 \
            and trend.recent_daily >= SPIKE_FLOOR_USD and trend.recent_daily >= SPIKE_RATIO * trend.usual_daily:
        trend.spike = True
        trend.note = (f"The last {RECENT_DAYS} days cost about {money(trend.recent_daily)} a day, about {trend.recent_daily / trend.usual_daily:.0f} times "
                      f"this group's usual {money(trend.usual_daily)} a day.")
    return trend


async def trends_for(session: AsyncSession, org_id: uuid.UUID, done: Combined, now: datetime | None = None) -> dict[uuid.UUID, Trend]:
    """A Trend for every group the engine shows for this period. Hidden groups are left out."""
    now = now or datetime.now(UTC)
    await ensure_fresh(session, org_id, now)
    shown = {g for g in done.snap.groups if done.results[g].shown}
    if not shown:
        return {}
    first = now.date() - timedelta(days=SHOW_DAYS + RECENT_DAYS + BASE_DAYS)
    rows = (await session.execute(select(GroupDailyTrend.group_id, GroupDailyTrend.day, GroupDailyTrend.spend, GroupDailyTrend.calls).where(
        GroupDailyTrend.org_id == org_id, GroupDailyTrend.group_id.in_(shown), GroupDailyTrend.day >= first))).all()
    per: dict[uuid.UUID, dict[date, tuple[float, int]]] = {g: {} for g in shown}
    for g, d, spend, calls in rows:
        per[g][d] = (float(spend), int(calls))
    return {g: judge(s, now.date()) for g, s in per.items() if s}


async def trend_alerts(session: AsyncSession, org_id: uuid.UUID, done: Combined, now: datetime, have: set[uuid.UUID]) -> list[StoryAlert]:
    """One plain 'spike' heads-up per shown group whose recent use jumped above its own usual. `have`: groups that already carry a spike line."""
    from .portal_story import StoryAlert
    out = []
    trends = await trends_for(session, org_id, done, now)
    flagged = {g for g, t in trends.items() if t.spike}
    for g in flagged - have:
        # the same jump lifts every group above: say it once, at the lowest group that shows it
        if any(c != g and g in set(_ancestors(done.snap, c)) for c in flagged):
            continue
        name = done.snap.groups[g].name
        out.append(StoryAlert("team_spike", g, name, f"Use in {name} is well above its usual", (trends[g].note or "") + " Worth a look.", "look",
                              datetime.combine(now.date() - timedelta(days=1), datetime.min.time(), tzinfo=UTC)))
    return out
