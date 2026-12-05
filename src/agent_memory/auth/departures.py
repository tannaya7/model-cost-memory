"""What happens to a leaving person's counted totals, and to the company keys they could have seen.

A person's personal projects are theirs. Only a personal project they chose to count toward their team
(`contributes_to_team_id`) is touched here, and never its text going to anyone:

- `anonymous_totals` (default): the weekly totals are copied into `team_usage_archive` with nobody attached, the project stops
  counting. The person's project is not deleted and not handed over; the archive keeps the team's history whole.
- `delete`: those projects and everything recorded in them are deleted, as deleting an account does. No totals are kept.
- `handover_no_text`: prompts, answers, tool calls, examples, summaries, the stored provider key and the webhook of each such
  project are deleted first; then the project shell and its numbers go to a named admin, in the company, in the team.
  Text is never transferred.

Company project keys the person could have seen are always replaced (admins and owners could see every key; others, the keys of
their own team's projects). New keys are returned once to the admin who handled the departure.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import (
    CallGroup, Job, Membership, OrgEvent, OrgInvite, Project, ProviderKey, RecommendationSummary, Run, Team, TeamUsageArchive, TaskSummary,
)
from ..projects import rotate_key, unique_slug_for
from ..retention import delete_project

CHOICES = ("delete", "anonymous_totals", "handover_no_text")


def team_event(session: AsyncSession, org_id, actor, team_id) -> None:
    """Record that a team's membership changed. Totals of that team stay hidden for 7 days after the latest one."""
    session.add(OrgEvent(org_id=org_id, actor_user_id=actor, action="team_membership_changed", detail={"team_id": str(team_id)}))


async def contributing_projects(session: AsyncSession, org_id, user_id) -> list[Project]:
    return list((await session.execute(
        select(Project).join(Team, Team.team_id == Project.contributes_to_team_id).where(
            Project.owner_user_id == user_id, Project.organisation_id.is_(None), Team.org_id == org_id))).scalars())


async def archive_totals(session: AsyncSession, team_id, project_ids: list[str]) -> None:
    """Add these projects' weekly totals to the team's archive: numbers only, no project, no person."""
    if not project_ids:
        return
    week = func.date_trunc("week", Run.created_at)
    rows = (await session.execute(
        select(week, func.count(), func.coalesce(func.sum(Run.tokens_in + Run.tokens_out + Run.cache_read_tokens + Run.cache_write_tokens), 0),
               func.coalesce(func.sum(Run.cost_usd), 0)).where(Run.project_id.in_(project_ids)).group_by(week))).all()
    for wk, n, tokens, cost in rows:
        stmt = insert(TeamUsageArchive).values(team_id=team_id, week_start=wk.date(), requests=int(n), tokens=int(tokens),
                                               cost_usd=Decimal(str(cost)))
        await session.execute(stmt.on_conflict_do_update(
            index_elements=["team_id", "week_start"],
            set_={"requests": TeamUsageArchive.requests + stmt.excluded.requests, "tokens": TeamUsageArchive.tokens + stmt.excluded.tokens,
                  "cost_usd": TeamUsageArchive.cost_usd + stmt.excluded.cost_usd}))


async def strip_text(session: AsyncSession, project_id: str) -> None:
    """Delete everything a person wrote or stored in a project, keeping the numbers."""
    jobs = select(Job.job_id).where(Job.project_id == project_id).scalar_subquery()
    await session.execute(update(Run).where(Run.project_id == project_id).values(
        prompt=None, output=None, tool_calls=None, expected=None, embedding=None, content_removed_at=datetime.now(UTC)))
    await session.execute(update(CallGroup).where(CallGroup.project_id == project_id).values(sample=None))
    await session.execute(delete(TaskSummary).where(TaskSummary.job_id.in_(jobs)))
    await session.execute(delete(RecommendationSummary).where(RecommendationSummary.job_id.in_(jobs)))
    await session.execute(delete(ProviderKey).where(ProviderKey.project_id == project_id))
    await session.execute(update(Project).where(Project.project_id == project_id).values(webhook_url=None, webhook_secret=None))


async def withdraw_open_invites(session: AsyncSession, org_id, email: str | None) -> int:
    """Withdraw every open invite in this company for this address (status becomes withdrawn). Other addresses are untouched.
    Returns how many were withdrawn; running it again withdraws none."""
    if not email:
        return 0
    res = await session.execute(update(OrgInvite).where(
        OrgInvite.org_id == org_id, func.lower(OrgInvite.email) == email.strip().lower(),
        OrgInvite.used_at.is_(None), OrgInvite.revoked_at.is_(None)).values(revoked_at=datetime.now(UTC)))
    return res.rowcount or 0


async def keys_to_review(session: AsyncSession, org_id, m: Membership) -> list[dict]:
    """The company projects whose keys this person could have seen (same rule as the departure): names and ids only, never a key.
    Call it before the membership is ended, while the team is still known."""
    seen = select(Project).where(Project.organisation_id == org_id)
    if m.role not in ("admin", "owner"):
        seen = seen.where(Project.team_id == m.team_id) if m.team_id is not None else seen.where(Project.project_id.is_(None))
    return [{"project_id": p.project_id, "name": p.name} for p in (await session.execute(seen.order_by(Project.created_at))).scalars()]


async def apply_departure(session: AsyncSession, org_id, actor, m: Membership, choice: str, *, rotate: bool,
                          handover_to=None) -> list[dict]:
    """Settle the leaving person's counted totals and (if asked) replace company keys. Runs inside the caller's transaction,
    before the membership is ended. Returns the new keys, to be shown once."""
    team_id = m.team_id
    mine = await contributing_projects(session, org_id, m.user_id)
    ids = [p.project_id for p in mine]
    new_keys: list[dict] = []
    if choice == "delete":
        for pid in ids:
            await delete_project(session, pid)
    elif choice == "anonymous_totals":
        if team_id is not None:
            await archive_totals(session, team_id, ids)
        for p in mine:
            p.contributes_to_team_id = None
    elif choice == "handover_no_text":
        target = handover_to or actor
        for p in mine:
            await strip_text(session, p.project_id)
            slug = await unique_slug_for(session, target, p.name, org_id)
            p.owner_user_id, p.organisation_id, p.team_id, p.contributes_to_team_id, p.slug = target, org_id, team_id, None, slug
            key = rotate_key(p)  # the person knew the old one
            new_keys.append({"project_id": p.project_id, "name": p.name, "key": key})
    else:
        raise ValueError(choice)
    if rotate:
        seen = select(Project).where(Project.organisation_id == org_id)
        if m.role not in ("admin", "owner"):
            seen = seen.where(Project.team_id == team_id) if team_id is not None else seen.where(Project.project_id.is_(None))
        done = {k["project_id"] for k in new_keys}
        for p in (await session.execute(seen)).scalars():
            if p.project_id in done:
                continue
            key = rotate_key(p)
            new_keys.append({"project_id": p.project_id, "name": p.name, "key": key})
    await session.flush()
    if team_id is not None:
        team_event(session, org_id, actor, team_id)
    m.team_id, m.share_usage = None, False
    return new_keys
