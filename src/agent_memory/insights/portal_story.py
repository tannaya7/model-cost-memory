"""What the company Home and Alerts say: the saving headline and the heads-ups, from the SAME numbers as the plan advisor and the disclosure engine.

Nothing here adds up use on its own account:
- Plan advice (too big, too small, over its weekly limit, the saving headline) comes from insights/advisor_data.py + advisor.py. The advisor
  already refuses a group the privacy engine hides (`advice.state == HIDDEN`), so a hidden group has no advice and so no alert and no saving.
- A spending spike is looked for only in groups the disclosure engine SHOWS for the period (`Combined.results[g].shown`). A group that is
  not shown gets no spike line, and no line names it.
- A group that is hidden never gets a line of its own. We do not roll hidden groups into a "needs a look" line either: such a line is
  derived from a hidden group's use, so it would tell the reader something about a group the engine chose not to show.

The result is cached for 60 seconds per company (all groups at once; the route then narrows it to the caller's branch). Nothing here returns
a person id, an email or a private project id."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from statistics import mean

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import Run
from . import advisor as adv
from . import advisor_data as data
from .portal_adapter import Combined

TTL_SECONDS = 60
SPIKE_FACTOR = 3.0
SPIKE_FLOOR_USD = 50.0
SPIKE_DAYS = 60
LIMIT_WEEKS = 2  # a group that reached its limit in this many of the last four weeks is "over its limit"
MIN_SAVING_ALERT_USD = 20.0


@dataclass
class StoryAlert:
    kind: str
    group_id: uuid.UUID
    group_name: str
    title: str
    why: str
    severity: str  # "act" or "look"
    at: datetime


@dataclass
class Story:
    advice: dict[uuid.UUID, adv.GroupAdvice] = field(default_factory=dict)
    alerts: list[StoryAlert] = field(default_factory=list)


_CACHE: dict[uuid.UUID, tuple[float, Story]] = {}


def clear_cache(org_id: uuid.UUID | None = None) -> None:
    if org_id is None:
        _CACHE.clear()
    else:
        _CACHE.pop(org_id, None)


def money(x: float) -> str:
    return adv.money(x)


def _ancestors(snap, node):
    cur = node
    while cur is not None and cur in snap.groups:
        yield cur
        cur = snap.groups[cur].parent_id


async def _daily(session: AsyncSession, snap, now: datetime) -> dict[uuid.UUID, dict[date, float]]:
    """List-price dollars per day per group (and per group above it), for the last SPIKE_DAYS (60) complete days. Internal: only used after
    the caller has checked the group is shown."""
    if not snap.project_unit:
        return {}
    since = datetime.combine(now.date() - timedelta(days=SPIKE_DAYS), datetime.min.time(), tzinfo=UTC)
    today = datetime.combine(now.date(), datetime.min.time(), tzinfo=UTC)
    day = func.date_trunc("day", func.timezone("UTC", Run.created_at))
    rows = (await session.execute(
        select(Run.project_id, day, func.coalesce(func.sum(Run.cost_usd), 0)).where(
            Run.project_id.in_(list(snap.project_unit)), Run.run_kind == "PRODUCTION", Run.state != "INGESTION_FAILED",
            Run.created_at >= since, Run.created_at < today).group_by(Run.project_id, day))).all()
    out: dict[uuid.UUID, dict[date, float]] = {}
    for pid, d, usd in rows:
        node = snap.unit_node.get(snap.project_unit[pid])
        for g in _ancestors(snap, node):
            out.setdefault(g, {})
            out[g][d.date()] = out[g].get(d.date(), 0.0) + float(usd)
    return out


def _spikes(done: Combined, daily: dict[uuid.UUID, dict[date, float]], now: datetime) -> list[StoryAlert]:
    snap = done.snap
    first = now.date() - timedelta(days=SPIKE_DAYS)
    days = [first + timedelta(days=i) for i in range(SPIKE_DAYS)]
    found: dict[uuid.UUID, tuple[date, float, float]] = {}
    for g, series in daily.items():
        if g not in snap.groups or not done.results[g].shown:
            continue  # a group the engine does not show gets no line at all
        peak_day = max(series, key=lambda d: series[d])
        peak = series[peak_day]
        others = [series.get(d, 0.0) for d in days if d != peak_day]
        base = mean(others) if others else 0.0
        if peak >= SPIKE_FLOOR_USD and peak > SPIKE_FACTOR * max(base, 1e-9) and base > 0:
            found[g] = (peak_day, peak, base)
    out = []
    for g, (d, peak, base) in found.items():
        # the same spike also lifts every group above: say it once, at the group where it happened
        if any(c != g and c in found and found[c][0] == d and g in set(_ancestors(snap, c)) for c in found):
            continue
        name = snap.groups[g].name
        out.append(StoryAlert(
            "spend_spike", g, name, f"Spending jumped in {name} on {d:%A %d %B}",
            f"That day cost about {money(peak)} at list price, about {peak / base:.0f} times a usual day ({money(base)}).", "look",
            datetime.combine(d, datetime.min.time(), tzinfo=UTC)))
    return out


def _plan_alerts(done: Combined, advice: dict[uuid.UUID, adv.GroupAdvice], now: datetime) -> list[StoryAlert]:
    out = []
    for g, a in advice.items():
        if a.state == adv.HIDDEN or g not in done.snap.groups or not done.results[g].shown:
            continue
        name = done.snap.groups[g].name
        if a.state not in (adv.ADVICE, adv.STAY):
            continue
        if a.weeks_hit_limit >= LIMIT_WEEKS:
            out.append(StoryAlert(
                "over_weekly_limit", g, name, f"{name} keeps going over its weekly plan limit",
                f"It reached the limit in {a.weeks_hit_limit} of the last {adv.LOOKBACK_WEEKS} weeks, so heavy users may be slowed down or billed extra. "
                + ("A bigger plan fits better." if a.direction == "upgrade" else "Open the plan advisor to see the options."), "act", now))
        elif a.direction == "upgrade":
            extra = f" About {money(a.overflow_cost_now)} a month of extra use is being billed." if a.overflow_cost_now and a.overflow_cost_now >= 20 else ""
            out.append(StoryAlert("plan_too_small", g, name, f"The plan for {name} looks too small",
                                  f"Use is close to or above what the plan covers.{extra} Open the plan advisor to see a bigger plan. Estimate.", "act", now))
        elif a.direction == "downgrade" and (a.saving_base or 0) >= MIN_SAVING_ALERT_USD:
            lo, hi = money(a.saving_low or 0), money(a.saving_high or 0)
            span = f"about {money(a.saving_base)} a month" + ("" if lo == hi else f" (somewhere between {lo} and {hi})")
            out.append(StoryAlert("plan_too_big", g, name, f"The plan for {name} looks too big",
                                  f"It pays for more than it uses: a cheaper plan could save {span}. Estimate.", "look", now))
    return out


async def _limit_alerts(session: AsyncSession, done: Combined, daily: dict, now: datetime, have: set) -> list[StoryAlert]:
    """A group with a weekly dollar limit stated on it (team_limits) that used more than that in a recent full week. The use comes from the
    same per-day figures as the spike check, and only for groups the engine shows."""
    from ..auth.sizing import WEEK_HOURS
    from ..limits import current_window
    from ..models import TeamLimit
    snap = done.snap
    ids = [g for g in snap.groups if done.results[g].shown and g not in have]
    if not ids:
        return []
    out = []
    rows = (await session.execute(select(TeamLimit).where(TeamLimit.team_id.in_(ids), TeamLimit.window_hours == WEEK_HOURS, TeamLimit.measure == "USD"))).scalars()
    for tl in rows:
        size = float(tl.size)
        series = daily.get(tl.team_id, {})
        start, _end = current_window(tl, now)
        width = timedelta(hours=tl.window_hours)
        shares = []
        for k in (1, 2):
            s0 = start - width * k
            used = sum(v for d, v in series.items() if s0 <= datetime.combine(d, datetime.min.time(), tzinfo=UTC) < s0 + width)
            shares.append(used / size if size > 0 else 0.0)
        over = [x for x in shares if x > 1.0]
        if not over:
            continue
        name = snap.groups[tl.team_id].name
        out.append(StoryAlert("over_weekly_limit", tl.team_id, name, f"{name} went over its weekly plan limit",
                              f"Last week it used about {max(shares[0], 1.0) if shares[0] > 1 else shares[1]:.1f} times the weekly limit set for it "
                              f"({money(size)}). People may be slowed down or billed extra.", "act", now))
    return out


async def build(session: AsyncSession, org_id: uuid.UUID, done: Combined, now: datetime | None = None) -> Story:
    """The cached story for the company: advice per group (the advisor's own numbers) and every heads-up of the last 60 days."""
    now = now or datetime.now(UTC)
    hit = _CACHE.get(org_id)
    if hit is not None and time.monotonic() - hit[0] < TTL_SECONDS:
        return hit[1]
    loaded = await data.load(session, org_id)
    pairs, _roll = data.advise_all(loaded)
    advice = {f.group_id: a for f, a in pairs}
    daily = await _daily(session, done.snap, now)
    alerts = _plan_alerts(done, advice, now)
    alerts += await _limit_alerts(session, done, daily, now, {a.group_id for a in alerts if a.kind == "over_weekly_limit"})
    alerts += _spikes(done, daily, now)
    from . import portal_trends  # a group's last 3 days against its own usual 14 (new, from the daily trends table)
    alerts += await portal_trends.trend_alerts(session, org_id, done, now, {a.group_id for a in alerts if a.kind == "spend_spike"})
    story = Story(advice, sorted(alerts, key=lambda x: (x.severity != "act", -x.at.timestamp())))
    _CACHE[org_id] = (time.monotonic(), story)
    return story


def saving_tile(story: Story, groups: set[uuid.UUID] | None) -> dict:
    """The Home 'save' tile from the advisor's roll-up, over the groups the caller may see. Only groups with visible advice can add to it."""
    results = [a for g, a in story.advice.items() if groups is None or g in groups]
    roll = adv.roll_up(results)
    if roll.groups_advised == 0:
        return dict(value=None, low=None, high=None, text="Not enough information yet", depends_on_unseen=None)
    if roll.saving_high <= 0 and roll.saving_base <= 0:
        return dict(value=None, low=None, high=None, text="No saving found yet", depends_on_unseen=None)
    return dict(value=roll.saving_base, low=roll.saving_low, high=roll.saving_high, text=None, depends_on_unseen=roll.depends_on_unseen)
