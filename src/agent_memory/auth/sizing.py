"""A team's totals against its plan limit, and a plan-size suggestion from them.

Everything here is a total over a team: company projects that belong to it, plus personal projects whose owners chose to count their
totals toward it, plus the anonymous archive of people who left. Never one person, never text.

The window and the share-used arithmetic are limits.py's (`current_window`, the per-measure `_amount`, the PERCENT calibration:
the dollars recorded before a reported share, divided by the share, give the size of the whole limit).

Totals and advice are withheld (not zeroed) for a team with fewer than MIN_GROUP contributing members, and for 7 days after any
change in who is in the team. The advice is a suggestion from the team's own totals, never a measurement, and never names a vendor
plan or a price: the admin types the plan's name and limits, we only compare use against them.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..insights.disclosure import HIDDEN_FEW as CODE_FEW, HIDDEN_HOLD
from ..insights.disclosure_params import DEFAULT_PARAMS
from ..insights.portal_adapter import combine, load_snapshot, reason_text
from ..limits import LOOKBACK_SHARE, _amount, current_window
from ..models import Membership, Project, Run, Team, TeamLimit, TeamUsageArchive

MIN_GROUP = DEFAULT_PARAMS.k  # one place for the number: insights/disclosure_params.py
SUPPRESS_DAYS = DEFAULT_PARAMS.hold_days
SESSION_HOURS, WEEK_HOURS = 5, 168
LABEL = "Suggestion, not a measurement"
CLOSING = " This is a suggestion from your own totals. Check the provider's current plans and prices."
UPSIZE_SHARE, DOWNSIZE_SHARE, FULL_WEEKS = 0.90, 0.25, 3
BASIS_NOTE = "This is the average of the last 4 full weeks. The week in progress is not counted."
HIDDEN_FEW = f"fewer than {MIN_GROUP} contributing members, totals hidden"
HIDDEN_CHANGE = f"someone joined, left or changed team in the last {SUPPRESS_DAYS} days, totals hidden"


async def team_project_ids(session: AsyncSession, team: Team) -> list[str]:
    """Company projects of the team, and personal projects whose still-active owner counts them toward it."""
    company = select(Project.project_id).where(Project.team_id == team.team_id, Project.organisation_id == team.org_id)
    personal = select(Project.project_id).join(
        Membership, (Membership.user_id == Project.owner_user_id) & (Membership.org_id == team.org_id)).where(
        Project.contributes_to_team_id == team.team_id, Project.organisation_id.is_(None),
        Membership.status == "active", Membership.team_id == team.team_id, Membership.share_usage.is_(True))
    return list((await session.execute(company.union(personal))).scalars())


async def contributing_members(session: AsyncSession, team: Team) -> int:
    return (await session.execute(select(func.count()).select_from(Membership).where(
        Membership.org_id == team.org_id, Membership.team_id == team.team_id, Membership.status == "active",
        Membership.share_usage.is_(True)))).scalar_one()


async def team_view(session: AsyncSession, team: Team, now: datetime, weeks: int = 4):
    """One group's published figures for the last `weeks` weeks, decided by the disclosure engine (never by a head count here).
    Returns the Combined result and the group's own result."""
    snap = await load_snapshot(session, team.org_id, now - timedelta(weeks=weeks), now, now, production_only=False, since_exclusive=True)
    done = combine(snap, series=False)
    return done, done.results.get(team.team_id)


async def withheld_reason(session: AsyncSession, team: Team, now: datetime, weeks: int = 4) -> str | None:
    """Why this team's totals must not be shown now, or None. The decision is the disclosure engine's."""
    _, r = await team_view(session, team, now, weeks)
    if r is None or r.shown:
        return None
    if r.reason_code == CODE_FEW:
        return HIDDEN_FEW
    if r.reason_code == HIDDEN_HOLD:
        return HIDDEN_CHANGE
    return reason_text(r.reason_code, DEFAULT_PARAMS).replace("Hidden for privacy: ", "").rstrip(".") + ", totals hidden"


async def _archive_use(session: AsyncSession, team_id, measure: str, since: datetime, until: datetime) -> float:
    column = {"TOKENS": TeamUsageArchive.tokens, "REQUESTS": TeamUsageArchive.requests}.get(measure, TeamUsageArchive.cost_usd)
    return float((await session.execute(select(func.coalesce(func.sum(column), 0)).where(
        TeamUsageArchive.team_id == team_id, TeamUsageArchive.week_start >= since.date(),
        TeamUsageArchive.week_start < until.date()))).scalar_one())


async def use(session: AsyncSession, team_id, pids: list[str], measure: str, since: datetime, until: datetime) -> float:
    """What the team used in (since, until], in the measure's unit."""
    live = 0.0
    if pids:
        live = float((await session.execute(select(_amount(measure)).select_from(Run).where(
            Run.project_id.in_(pids), Run.created_at > since, Run.created_at <= until))).scalar_one())
    return live + await _archive_use(session, team_id, measure, since, until)


async def _size(session: AsyncSession, tl: TeamLimit, team_id, pids: list[str]) -> float | None:
    """The size of the whole limit: as stated, or (PERCENT) worked out from the share the admin read off the plan page."""
    if tl.measure != "PERCENT":
        return float(tl.size)
    if tl.reported_used is None or tl.reported_at is None or float(tl.reported_used) <= 0:
        return None
    r_start, _ = current_window(tl, tl.reported_at)
    before = await use(session, team_id, pids, "PERCENT", r_start, tl.reported_at)
    return before / float(tl.reported_used) if before > 0 else None


async def window_state(session: AsyncSession, tl: TeamLimit, team_id, pids: list[str], now: datetime) -> dict:
    """The current window: share used, OK / AT_RISK / EXHAUSTED / UNKNOWN, hours to the reset (limits.forecast's rules)."""
    start, end = current_window(tl, now)
    hours_to_reset = (end - now).total_seconds() / 3600
    size = await _size(session, tl, team_id, pids)
    if not size:
        return {"share_used": None, "state": "UNKNOWN", "hours_to_reset": round(hours_to_reset, 1)}
    used = await use(session, team_id, pids, tl.measure, start, now)
    lookback = min(now - start, timedelta(hours=tl.window_hours) * LOOKBACK_SHARE)
    rate = (await use(session, team_id, pids, tl.measure, now - lookback, now) / (lookback.total_seconds() / 3600)
            if lookback > timedelta(0) else 0.0)
    remaining = size - used
    if remaining <= 0:
        state = "EXHAUSTED"
    elif rate > 0 and remaining / rate < hours_to_reset:
        state = "AT_RISK"
    else:
        state = "OK"
    return {"share_used": round(used / size, 4), "state": state, "hours_to_reset": round(hours_to_reset, 1)}


async def weekly_shares(session: AsyncSession, tl: TeamLimit, team_id, pids: list[str], now: datetime, weeks: int) -> list[dict]:
    """The share of the weekly limit used in each of the last `weeks` completed windows, oldest first."""
    size = await _size(session, tl, team_id, pids)
    start, _ = current_window(tl, now)
    width = timedelta(hours=tl.window_hours)
    out = []
    for k in range(weeks, 0, -1):
        s, e = start - width * k, start - width * (k - 1)
        share = round(await use(session, team_id, pids, tl.measure, s, e) / size, 4) if size else None
        out.append({"week_start": s.date().isoformat(), "start": s, "share_used": share})
    return out


async def first_data(session: AsyncSession, team_id, pids: list[str]) -> datetime | None:
    first = None
    if pids:
        first = (await session.execute(select(func.min(Run.created_at)).where(Run.project_id.in_(pids)))).scalar_one()
    old = (await session.execute(select(func.min(TeamUsageArchive.week_start)).where(TeamUsageArchive.team_id == team_id))).scalar_one()
    if old is not None:
        old_dt = datetime.combine(old, datetime.min.time(), tzinfo=UTC)
        first = old_dt if first is None else min(first, old_dt)
    return first


async def totals(session: AsyncSession, team_id, pids: list[str], since: datetime, now: datetime) -> dict:
    requests = int(await use(session, team_id, pids, "REQUESTS", since, now))
    tokens = int(await use(session, team_id, pids, "TOKENS", since, now))
    cost = round(await use(session, team_id, pids, "USD", since, now), 4)
    return {"requests": requests, "tokens": tokens, "cost_usd": cost}


async def team_limit(session: AsyncSession, team_id, hours: int) -> TeamLimit | None:
    return (await session.execute(select(TeamLimit).where(TeamLimit.team_id == team_id, TeamLimit.window_hours == hours))).scalar_one_or_none()


def _pct(x: float) -> str:
    return f"{round(x * 100)}%"


def verdict_for(shares: list[float | None]) -> dict:
    """The rule, on the shares of the last completed weeks (oldest first, None for a week with no known share)."""
    seen = [s for s in shares if s is not None]
    n = len(seen)
    over_80 = sum(1 for s in seen if s >= 0.8)
    avg = sum(seen) / n if n else None
    if n < FULL_WEEKS:
        return {"verdict": "unknown", "weeks_over_80": over_80, "weeks_observed": n, "avg_share": avg}
    over_90 = sum(1 for s in seen if s >= UPSIZE_SHARE)
    full = sum(1 for s in seen if s >= 1.0)
    if over_90 >= 3 or full >= 2:
        verdict = "upsize"
    elif max(seen) < DOWNSIZE_SHARE:
        verdict = "downsize"
    else:
        verdict = "fits"
    return {"verdict": verdict, "weeks_over_80": over_80, "weeks_observed": n, "avg_share": avg,
            "weeks_over_90": over_90, "weeks_full": full,
            "avg_high": (sum(x for x in seen if x >= UPSIZE_SHARE) / over_90) if over_90 else None}


def sentence_for(name: str, v: dict) -> str:
    n, avg = v["weeks_observed"], v["avg_share"]
    if v["verdict"] == "unknown":
        return f"{name}: not enough data yet. At least {FULL_WEEKS} full weeks are needed before a suggestion is made."
    if v["verdict"] == "upsize":
        if v.get("weeks_full", 0) >= 2 and v.get("weeks_over_90", 0) < 3:
            return f"{name} used up its weekly limit in {v['weeks_full']} of the last {n} weeks: consider a bigger plan." + CLOSING
        return (f"{name} used {_pct(v['avg_high'])} of its weekly limit in {v['weeks_over_90']} of the last {n} weeks: "
                "consider a bigger plan.") + CLOSING
    if v["verdict"] == "downsize":
        return f"{name} used {_pct(avg)} of its weekly limit: a cheaper plan may fit." + CLOSING
    return f"{name} used about {_pct(avg)} of its weekly limit: the current plan seems to fit." + CLOSING


async def team_sizing(session: AsyncSession, team: Team, now: datetime | None = None) -> dict:
    now = now or datetime.now(UTC)
    head = {"team": {"team_id": str(team.team_id), "name": team.name, "plan_name": team.plan_name}, "label": LABEL}
    empty = {"weeks_over_80": 0, "weeks_observed": 0, "avg_share": None}
    reason = await withheld_reason(session, team, now)
    if reason:
        return {**head, "verdict": "unknown", **empty, "sentence": f"{team.name}: {reason}. No advice is given for it.", "withheld": reason}
    tl = await team_limit(session, team.team_id, WEEK_HOURS)
    if tl is None:
        return {**head, "verdict": "unknown", **empty, "withheld": None,
                "sentence": f"{team.name}: not enough data yet. State the plan's weekly limit to get a suggestion."}
    pids = await team_project_ids(session, team)
    first = await first_data(session, team.team_id, pids)
    weeks = await weekly_shares(session, tl, team.team_id, pids, now, 4)
    shares = [w["share_used"] if first is not None and w["start"] >= first else None for w in weeks]
    v = verdict_for(shares)
    return {**head, "verdict": v["verdict"], "weeks_over_80": v["weeks_over_80"], "weeks_observed": v["weeks_observed"],
            "avg_share": None if v["avg_share"] is None else round(v["avg_share"], 4), "withheld": None,
            "sentence": sentence_for(team.name, v) + " " + BASIS_NOTE}


def week_of(day: date) -> date:
    return day - timedelta(days=day.weekday())
