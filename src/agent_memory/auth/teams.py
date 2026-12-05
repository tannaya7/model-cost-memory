"""Teams inside a company: who is in which, each team's plan limits, totals for admins, plan-size advice, departures.

An admin sees a team's TOTALS (requests, tokens, list-price cost) and nothing smaller: never one person's usage, never prompt, answer or
tool-call text. Totals of a team with fewer than five contributing members stay hidden, and for 7 days after its membership changes.
Every route checks the caller's company role in the database; another company's team is a 404."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_session
from ..models import Membership, Project, Team, TeamLimit
from .access import current_user
from .departures import team_event
from .orgs import _event, _now, _require_role, remove_with_departure
from .permissions import role_can
from ..insights.disclosure_params import DEFAULT_PARAMS
from ..insights.portal_adapter import combine, load_snapshot, reason_text
from .sizing import (
    HIDDEN_CHANGE, HIDDEN_FEW, MIN_GROUP, SESSION_HOURS, WEEK_HOURS, first_data, team_limit, team_project_ids, team_sizing, weekly_shares, window_state,
)
from .team_schemas import (
    CountPut, DepartureIn, DepartureOut, HiddenTeam, MyProject, MyTeamOut, ProjectTeamPut, SizingOut, TeamCreate, TeamLimitIn,
    TeamLimitOut, TeamLimitsPut, TeamMemberPut, TeamOut, TeamPatch, TeamUsageOut, TeamUsageRow, TrendPoint, WeekShare, WindowShare,
)
from ..models import User

router = APIRouter(tags=["teams"])
MAX_TEAMS = 50
USAGE_BASIS = ("At list price, not an invoice. Totals cover the last {weeks} weeks up to now. The limit state is for this week so far, "
               "so it can differ from the plan-size suggestion, which uses the average of the last 4 full weeks.")


async def live_team(session: AsyncSession, org_id: uuid.UUID, team_id: uuid.UUID, *, user: User | None = None,
                    permission: str | None = None) -> Team:
    """The team (group) in this company, or 404. When the caller and a permission are given, a manager limited to one part of the company
    gets 404 for a group outside it and 403 for a permission they lack (auth/scope.py); callers that pass neither behave as before."""
    team = await session.get(Team, team_id)
    if team is None or team.org_id != org_id or team.deleted_at is not None:
        raise HTTPException(404, "No such team in this company")
    if user is not None and permission is not None:
        from .scope import require_scoped  # late: scope imports access, which many modules import first
        await require_scoped(session, user, org_id, permission, team_id)
    return team


async def _out(session: AsyncSession, team: Team) -> TeamOut:
    count = (await session.execute(select(func.count()).select_from(Membership).where(
        Membership.team_id == team.team_id, Membership.status == "active"))).scalar_one()
    out = TeamOut(team_id=team.team_id, name=team.name, plan_name=team.plan_name, member_count=count)
    for hours, field in ((SESSION_HOURS, "session"), (WEEK_HOURS, "week")):
        tl = await team_limit(session, team.team_id, hours)
        if tl is not None:
            setattr(out, field, TeamLimitOut(
                measure=tl.measure, size=None if tl.size is None else float(tl.size),
                percent=None if tl.reported_used is None else round(float(tl.reported_used) * 100, 1), resets_at=tl.resets_at))
    return out


async def _name_free(session: AsyncSession, org_id, name: str, except_id=None) -> None:
    taken = (await session.execute(select(Team.team_id).where(
        Team.org_id == org_id, func.lower(Team.name) == name.strip().lower(), Team.deleted_at.is_(None)))).scalars().all()
    if any(t != except_id for t in taken):
        raise HTTPException(409, "A team with that name already exists in this company")


@router.post("/v1/organisations/{org_id}/teams", response_model=TeamOut, status_code=201)
async def create_team(org_id: uuid.UUID, body: TeamCreate, user: User = Depends(current_user),
                      session: AsyncSession = Depends(get_session)) -> TeamOut:
    await _require_role(session, user, org_id, "teams.manage")
    name = body.name.strip()
    if not name:
        raise HTTPException(422, "A team needs a name")
    count = (await session.execute(select(func.count()).select_from(Team).where(
        Team.org_id == org_id, Team.deleted_at.is_(None)))).scalar_one()
    if count >= MAX_TEAMS:
        raise HTTPException(409, f"A company can have {MAX_TEAMS} teams at most")
    await _name_free(session, org_id, name)
    from .tree import create_group  # late: tree imports departures, which many modules import first
    team = await create_group(session, org_id, user.user_id, name, plan_name=body.plan_name, commit=False)  # closure and depth set by the one writer
    await _event(session, org_id, user.user_id, "team_created", None, team_id=str(team.team_id))
    await session.commit()
    return await _out(session, team)


@router.get("/v1/organisations/{org_id}/teams", response_model=list[TeamOut])
async def list_teams(org_id: uuid.UUID, user: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    await _require_role(session, user, org_id, "teams.view")
    rows = (await session.execute(select(Team).where(Team.org_id == org_id, Team.deleted_at.is_(None))
                                  .order_by(func.lower(Team.name)))).scalars().all()
    return [await _out(session, t) for t in rows]


@router.patch("/v1/organisations/{org_id}/teams/{team_id}", response_model=TeamOut)
async def patch_team(org_id: uuid.UUID, team_id: uuid.UUID, body: TeamPatch, user: User = Depends(current_user),
                     session: AsyncSession = Depends(get_session)) -> TeamOut:
    await _require_role(session, user, org_id, "teams.manage")
    team = await live_team(session, org_id, team_id)
    if body.name is not None:
        name = body.name.strip()
        if not name:
            raise HTTPException(422, "A team needs a name")
        await _name_free(session, org_id, name, team_id)
        team.name = name
    if "plan_name" in body.model_fields_set:
        team.plan_name = (body.plan_name or "").strip() or None
    await _event(session, org_id, user.user_id, "team_changed", None, team_id=str(team_id))
    await session.commit()
    return await _out(session, team)


@router.delete("/v1/organisations/{org_id}/teams/{team_id}", status_code=204)
async def delete_team(org_id: uuid.UUID, team_id: uuid.UUID, user: User = Depends(current_user),
                      session: AsyncSession = Depends(get_session)) -> Response:
    """Delete a group (a team). Groups inside it, its people and its projects move up one place; its limits are removed; its past usage joins the group above."""
    await _require_role(session, user, org_id, "teams.manage")
    team = await live_team(session, org_id, team_id)
    from .tree import delete_group  # late: tree imports departures, which many modules import first
    # groups inside, people and projects move up one place and past usage joins the parent: deleting a parent never orphans anything
    await delete_group(session, org_id, user.user_id, team.team_id, move_up=True, commit=False)
    await _event(session, org_id, user.user_id, "team_deleted", None, team_id=str(team_id))
    await session.commit()
    return Response(status_code=204)


@router.put("/v1/organisations/{org_id}/members/{user_id}/team")
async def set_member_team(org_id: uuid.UUID, user_id: uuid.UUID, body: TeamMemberPut, user: User = Depends(current_user),
                          session: AsyncSession = Depends(get_session)) -> dict:
    """Put a member in a team, or take them out (null). Changing team also switches off the member's counting of personal totals."""
    await _require_role(session, user, org_id, "teams.manage")
    m = await session.get(Membership, (org_id, user_id))
    if m is None or m.status != "active":
        raise HTTPException(404, "No such member")
    new = await live_team(session, org_id, body.team_id) if body.team_id else None
    old = m.team_id
    if (new.team_id if new else None) != old:
        await session.execute(update(Project).where(Project.owner_user_id == user_id, Project.organisation_id.is_(None),
                                                    Project.contributes_to_team_id.is_not(None)).values(contributes_to_team_id=None))
        m.share_usage = False  # a new team is a new decision
        m.team_id = new.team_id if new else None
        for t in {old, m.team_id} - {None}:
            team_event(session, org_id, user.user_id, t)
        await _event(session, org_id, user.user_id, "member_team_changed", user_id, team_id=str(m.team_id) if m.team_id else None)
    await session.commit()
    return {"user_id": str(user_id), "team_id": str(m.team_id) if m.team_id else None}


@router.put("/v1/organisations/{org_id}/projects/{project_id}/team")
async def set_project_team(org_id: uuid.UUID, project_id: str, body: ProjectTeamPut, user: User = Depends(current_user),
                           session: AsyncSession = Depends(get_session)) -> dict:
    """A company project belongs to one team (or none). Its calls then count in that team's totals."""
    await _require_role(session, user, org_id, "teams.manage")
    project = await session.get(Project, project_id)
    if project is None or project.organisation_id != org_id:
        raise HTTPException(404, "No such project in this company")
    new = await live_team(session, org_id, body.team_id) if body.team_id else None
    old = project.team_id
    project.team_id = new.team_id if new else None
    for t in {old, project.team_id} - {None}:
        team_event(session, org_id, user.user_id, t)
    await session.commit()
    return {"project_id": project_id, "team_id": str(project.team_id) if project.team_id else None}


def _limit_row(team_id, hours: int, body: TeamLimitIn, now: datetime) -> dict:
    if body.measure == "PERCENT":
        if body.percent is None:
            raise HTTPException(422, "For a percentage limit, say what percent the plan page shows as used now")
        values = {"size": None, "reported_used": Decimal(str(round(body.percent / 100, 4))), "reported_at": now}
    else:
        if body.size is None:
            raise HTTPException(422, "Say the limit's size in tokens, requests or dollars, or choose percent")
        values = {"size": Decimal(str(body.size)), "reported_used": None, "reported_at": None}
    resets = body.resets_at or now + timedelta(hours=hours)
    if resets.tzinfo is None:
        resets = resets.replace(tzinfo=UTC)
    return {"team_id": team_id, "window_hours": hours, "measure": body.measure, "resets_at": resets, **values}


@router.put("/v1/organisations/{org_id}/teams/{team_id}/limits", response_model=TeamOut)
async def put_team_limits(org_id: uuid.UUID, team_id: uuid.UUID, body: TeamLimitsPut, user: User = Depends(current_user),
                          session: AsyncSession = Depends(get_session)) -> TeamOut:
    """State the plan by name and its limits: a size in tokens, requests or dollars, or the percent the plan page shows."""
    await _require_role(session, user, org_id, "teams.manage")
    team = await live_team(session, org_id, team_id)
    now = _now()
    if "plan_name" in body.model_fields_set:
        team.plan_name = (body.plan_name or "").strip() or None
    for hours, spec in ((SESSION_HOURS, body.session), (WEEK_HOURS, body.week)):
        if spec is None:
            continue
        row = _limit_row(team_id, hours, spec, now)
        existing = await team_limit(session, team_id, hours)
        if existing is None:
            session.add(TeamLimit(**row))
        else:
            for k, v in row.items():
                setattr(existing, k, v)
    await _event(session, org_id, user.user_id, "team_limits_changed", None, team_id=str(team_id))
    await session.commit()
    return await _out(session, team)


@router.get("/v1/organisations/{org_id}/teams/usage", response_model=TeamUsageOut)
async def teams_usage(org_id: uuid.UUID, weeks: int = Query(default=4, ge=1, le=12), user: User = Depends(current_user),
                      session: AsyncSession = Depends(get_session)) -> TeamUsageOut:
    """Totals per team, for teams of five or more contributing members. Smaller or recently changed teams show only their name and the
    reason. Totals are company-project use plus the totals of personal projects their owners chose to count; never one person, never text."""
    await _require_role(session, user, org_id, "teams.usage")
    now = _now()
    teams = (await session.execute(select(Team).where(Team.org_id == org_id, Team.deleted_at.is_(None))
                                   .order_by(func.lower(Team.name)))).scalars().all()
    # every number below comes from one disclosure-engine call over the whole company, so groups cannot be laid over each other
    snap = await load_snapshot(session, org_id, now - timedelta(weeks=weeks), now, now, production_only=False, since_exclusive=True)
    done = combine(snap, series=False)
    shown, hidden = [], []
    for team in teams:
        r = done.results[team.team_id]
        if not r.shown:
            reason = (HIDDEN_FEW if r.reason_code == "hidden_few" else HIDDEN_CHANGE if r.reason_code == "hidden_hold"
                      else (reason_text(r.reason_code, DEFAULT_PARAMS) or "").replace("Hidden for privacy: ", "").rstrip(".") + ", totals hidden")
            hidden.append(HiddenTeam(team_id=team.team_id, name=team.name, plan_name=team.plan_name, reason=reason))
            continue
        pids = await team_project_ids(session, team)
        t = {"requests": r.totals["calls"], "tokens": r.totals["tokens"], "cost_usd": round(r.totals["usd"], 4)}
        sess_l, week_l = await team_limit(session, team.team_id, SESSION_HOURS), await team_limit(session, team.team_id, WEEK_HOURS)
        sess = await window_state(session, sess_l, team.team_id, pids, now) if sess_l else None
        wk = await window_state(session, week_l, team.team_id, pids, now) if week_l else None
        trend = []
        if week_l:
            first = await first_data(session, team.team_id, pids)
            trend = [TrendPoint(week_start=w["week_start"], share_used=w["share_used"] if first and w["start"] >= first else None)
                     for w in await weekly_shares(session, week_l, team.team_id, pids, now, weeks)]
        shown.append(TeamUsageRow(
            team_id=team.team_id, name=team.name, plan_name=team.plan_name, members_band="5+", shown=True, **t,
            session=WindowShare(**(sess or {"share_used": None, "state": "UNKNOWN"})),
            week=WeekShare(**(wk or {"share_used": None, "state": "UNKNOWN", "hours_to_reset": None})), weekly_trend=trend))
    return TeamUsageOut(min_group=MIN_GROUP, weeks=weeks, teams=shown, hidden=hidden, cost_basis=USAGE_BASIS.format(weeks=weeks))


@router.get("/v1/organisations/{org_id}/teams/{team_id}/sizing", response_model=SizingOut)
async def team_sizing_route(org_id: uuid.UUID, team_id: uuid.UUID, user: User = Depends(current_user),
                            session: AsyncSession = Depends(get_session)) -> SizingOut:
    """A suggestion about the team's plan size from its own totals. Not a measurement; names no vendor plan or price."""
    await _require_role(session, user, org_id, "teams.usage")
    return SizingOut(**await team_sizing(session, await live_team(session, org_id, team_id)))


@router.post("/v1/organisations/{org_id}/members/{user_id}/departure", response_model=DepartureOut)
async def depart_member(org_id: uuid.UUID, user_id: uuid.UUID, body: DepartureIn, user: User = Depends(current_user),
                        session: AsyncSession = Depends(get_session)) -> DepartureOut:
    """Remove a member and decide what happens to the personal-project totals they counted toward their team: delete them, keep
    them as anonymous team totals (default), or hand the numbers to an admin after all text is deleted. The company project keys they
    could have seen are replaced, and the new keys are shown once, here."""
    await _require_role(session, user, org_id, "departures.handle")
    if not body.rotate_keys:
        raise HTTPException(422, "The company's project keys the person could have seen are always replaced")
    if body.handover_to is not None:
        target_role = await session.get(Membership, (org_id, body.handover_to))
        if target_role is None or target_role.status != "active" or not role_can(target_role.role, "departures.handle"):
            raise HTTPException(422, "Hand over to an active admin or owner of this company")
    keys = await remove_with_departure(session, org_id, user, user_id, body.space, rotate=True, handover_to=body.handover_to, record=True)
    return DepartureOut(space=body.space, new_keys=keys)


@router.get("/v1/organisations/{org_id}/me/team", response_model=MyTeamOut)
async def my_team(org_id: uuid.UUID, user: User = Depends(current_user), session: AsyncSession = Depends(get_session)) -> MyTeamOut:
    """Your own team and which of your personal projects count toward it. Nobody else's."""
    await _require_role(session, user, org_id, "usage.share")
    m = await session.get(Membership, (org_id, user.user_id))
    team = await session.get(Team, m.team_id) if m.team_id else None
    mine = (await session.execute(select(Project).where(Project.owner_user_id == user.user_id, Project.organisation_id.is_(None))
                                  .order_by(Project.created_at))).scalars().all()
    return MyTeamOut(team_id=team.team_id if team else None, team_name=team.name if team else None, share_usage=m.share_usage,
                     projects=[MyProject(project_id=p.project_id, name=p.name,
                                         counted=team is not None and p.contributes_to_team_id == team.team_id) for p in mine])


@router.put("/v1/organisations/{org_id}/me/projects/{project_id}/team-count", response_model=MyTeamOut)
async def count_my_project(org_id: uuid.UUID, project_id: str, body: CountPut, user: User = Depends(current_user),
                           session: AsyncSession = Depends(get_session)) -> MyTeamOut:
    """Count one of your personal projects' TOTALS toward your team, or stop. Off by default. Never text; never shown as yours."""
    await _require_role(session, user, org_id, "usage.share")
    m = await session.get(Membership, (org_id, user.user_id))
    project = await session.get(Project, project_id)
    if project is None or project.owner_user_id != user.user_id or project.organisation_id is not None:
        raise HTTPException(404, "No such personal project among yours")
    if body.count and m.team_id is None:
        raise HTTPException(409, "You are not in a team yet. Ask an admin to put you in one")
    project.contributes_to_team_id = m.team_id if body.count else None
    await session.flush()
    any_counted = (await session.execute(select(func.count()).select_from(Project).where(
        Project.owner_user_id == user.user_id, Project.organisation_id.is_(None),
        Project.contributes_to_team_id == m.team_id))).scalar_one() > 0 if m.team_id else False
    m.share_usage = any_counted
    if m.team_id is not None:
        team_event(session, org_id, None, m.team_id)  # no actor: the audit trail must not show who switched counting on or off
    await session.commit()
    return await my_team(org_id, user, session)
