"""The company layout: groups inside groups. THE ONLY WRITER of teams.parent_id, teams.depth and org_node_closure.

A group is a row of `teams`. parent_id NULL means directly under the company (depth 1). The closure table lists every group with every
group above it (and itself at depth 0), so "is X inside Y" is one indexed lookup. Every change here happens in one transaction, under a
per-company lock, and ends with the closure matching parent_id. `rebuild_closure` recomputes the closure from parent_id (repair, and the
check the tests run after hundreds of random moves).

Limits: 6 groups deep, 200 groups directly inside one group, 2,000 groups in a company, a name of 1 to 60 characters (the length the
database already allows), unique among its siblings regardless of case. Messages use the words people see: "group", "company layout".

Audit events carry ids and labels only: group_created, group_renamed, group_moved, group_deleted. A move or a delete that moves people
also writes the 7-day "membership changed" hold event for every group on the old and the new chain.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import func, select, text, update
from sqlalchemy import inspect as sa_inspect
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import Membership, OrgAccount, OrgEvent, OrgInvite, OrgNodeRole, Project, Team, TeamLimit, TeamUsageArchive
from .departures import team_event

MAX_DEPTH = 6
MAX_CHILDREN = 200
MAX_GROUPS = 2000
NAME_MAX = 60
KIND_MAX = 40
KINDS = ("Department", "Team", "Project", "Role", "Client")  # suggestions; any word up to KIND_MAX characters is allowed

TOO_DEEP = f"The company layout can be at most {MAX_DEPTH} groups deep."
TOO_MANY_INSIDE = f"A group can hold at most {MAX_CHILDREN} groups directly inside it."
TOO_MANY_GROUPS = f"A company can have at most {MAX_GROUPS} groups."
SAME_NAME = "A group with that name already exists in that place. Choose another name."
NO_SUCH_GROUP = "No such group in this company"
INSIDE_ITSELF = "A group cannot be moved inside itself or inside a group it contains."
NOT_EMPTY_GROUPS = "This group has other groups inside it. Move them first, or choose to move them up one place."
NOT_EMPTY_PEOPLE = "This group still has people or projects in it. Move them first, or choose to move them up one place."


def _now() -> datetime:
    return datetime.now(UTC)


def _clean_name(name: str | None) -> str:
    cleaned = (name or "").strip()
    if not cleaned:
        raise HTTPException(422, "A group needs a name")
    if len(cleaned) > NAME_MAX:
        raise HTTPException(422, f"A group's name can be at most {NAME_MAX} characters")
    return cleaned


def _clean_kind(kind: str | None) -> str | None:
    cleaned = (kind or "").strip()
    if not cleaned:
        return None
    if len(cleaned) > KIND_MAX:
        raise HTTPException(422, f"A group's kind can be at most {KIND_MAX} characters")
    return cleaned


async def lock_company(session: AsyncSession, org_id: uuid.UUID) -> None:
    """One tree change at a time per company, until this transaction ends."""
    await session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": f"layout:{org_id}"})


async def live_group(session: AsyncSession, org_id: uuid.UUID, group_id: uuid.UUID | None) -> Team:
    team = await session.get(Team, group_id) if group_id else None
    if team is None or team.org_id != org_id or team.deleted_at is not None:
        raise HTTPException(404, NO_SUCH_GROUP)
    await session.refresh(team)  # closure SQL below changes depth behind the ORM's back
    return team


async def _event(session: AsyncSession, org_id, actor, action: str, **detail) -> None:
    session.add(OrgEvent(org_id=org_id, actor_user_id=actor, action=action, target_user_id=None, detail=detail))


async def ancestors_of(session: AsyncSession, group_id: uuid.UUID, include_self: bool = True) -> list[uuid.UUID]:
    rows = (await session.execute(text(
        "SELECT ancestor_id FROM org_node_closure WHERE descendant_id = :g AND (:s OR depth > 0) ORDER BY depth"),
        {"g": group_id, "s": include_self})).scalars().all()
    return list(rows)


async def subtree_ids(session: AsyncSession, group_id: uuid.UUID) -> list[uuid.UUID]:
    """The group and every group inside it."""
    return list((await session.execute(text(
        "SELECT c.descendant_id FROM org_node_closure c JOIN teams t ON t.team_id = c.descendant_id "
        "WHERE c.ancestor_id = :g AND t.deleted_at IS NULL"), {"g": group_id})).scalars().all())


async def is_inside(session: AsyncSession, ancestor_id: uuid.UUID, group_id: uuid.UUID) -> bool:
    """True when group_id is ancestor_id or sits anywhere inside it."""
    return (await session.execute(text(
        "SELECT 1 FROM org_node_closure WHERE ancestor_id = :a AND descendant_id = :d"),
        {"a": ancestor_id, "d": group_id})).first() is not None


async def _live_count(session: AsyncSession, *where) -> int:
    return (await session.execute(select(func.count()).select_from(Team).where(Team.deleted_at.is_(None), *where))).scalar_one()


async def _name_free(session: AsyncSession, org_id, parent_id, name: str, except_id=None) -> None:
    rows = (await session.execute(select(Team.team_id).where(
        Team.org_id == org_id, Team.deleted_at.is_(None), func.lower(Team.name) == name.lower(),
        Team.parent_id.is_(None) if parent_id is None else Team.parent_id == parent_id))).scalars().all()
    if any(r != except_id for r in rows):
        raise HTTPException(409, SAME_NAME)


async def _next_position(session: AsyncSession, org_id, parent_id) -> int:
    top = (await session.execute(select(func.max(Team.position)).where(
        Team.org_id == org_id, Team.deleted_at.is_(None),
        Team.parent_id.is_(None) if parent_id is None else Team.parent_id == parent_id))).scalar_one()
    return 0 if top is None else top + 1


async def create_group(session: AsyncSession, org_id: uuid.UUID, actor, name: str, *, kind: str | None = None,
                       parent_id: uuid.UUID | None = None, plan_name: str | None = None, commit: bool = True) -> Team:
    name, kind = _clean_name(name), _clean_kind(kind)
    await lock_company(session, org_id)
    parent = await live_group(session, org_id, parent_id) if parent_id else None
    depth = 1 if parent is None else parent.depth + 1
    if depth > MAX_DEPTH:
        raise HTTPException(409, TOO_DEEP)
    if parent is not None and await _live_count(session, Team.parent_id == parent.team_id) >= MAX_CHILDREN:
        raise HTTPException(409, TOO_MANY_INSIDE)
    if await _live_count(session, Team.org_id == org_id) >= MAX_GROUPS:
        raise HTTPException(409, TOO_MANY_GROUPS)
    await _name_free(session, org_id, parent_id, name)
    team = Team(org_id=org_id, name=name, kind=kind, parent_id=parent_id, depth=depth, plan_name=(plan_name or "").strip() or None,
                position=await _next_position(session, org_id, parent_id))
    session.add(team)
    await session.flush()  # the database trigger adds the group's own closure row
    if parent is not None:
        await session.execute(text(
            "INSERT INTO org_node_closure (org_id, ancestor_id, descendant_id, depth) "
            "SELECT :o, ancestor_id, :n, depth + 1 FROM org_node_closure WHERE descendant_id = :p ON CONFLICT DO NOTHING"),
            {"o": org_id, "n": team.team_id, "p": parent.team_id})
    await _event(session, org_id, actor, "group_created", team_id=str(team.team_id),
                 parent_id=str(parent_id) if parent_id else None, kind=kind)
    if commit:
        await session.commit()
    return team


async def rename_group(session: AsyncSession, org_id: uuid.UUID, actor, group_id: uuid.UUID, name: str | None = None, *,
                       kind: str | None = None, set_kind: bool = False, commit: bool = True) -> Team:
    await lock_company(session, org_id)
    team = await live_group(session, org_id, group_id)
    if name is not None:
        name = _clean_name(name)
        await _name_free(session, org_id, team.parent_id, name, team.team_id)
        team.name = name
    if set_kind:
        team.kind = _clean_kind(kind)
    await _event(session, org_id, actor, "group_renamed", team_id=str(group_id), kind=team.kind)
    if commit:
        await session.commit()
    return team


async def _hold(session: AsyncSession, org_id, actor, group_ids) -> None:
    for g in dict.fromkeys(group_ids):
        team_event(session, org_id, actor, g)


async def _reparent(session: AsyncSession, org_id, team: Team, new_parent: Team | None) -> None:
    """Closure and depth work for one subtree move. Assumes every check has passed and the lock is held."""
    n = team.team_id
    await session.execute(text(
        "DELETE FROM org_node_closure WHERE descendant_id IN (SELECT descendant_id FROM org_node_closure WHERE ancestor_id = :n) "
        "AND ancestor_id NOT IN (SELECT descendant_id FROM org_node_closure WHERE ancestor_id = :n)"), {"n": n})
    if new_parent is not None:
        await session.execute(text(
            "INSERT INTO org_node_closure (org_id, ancestor_id, descendant_id, depth) "
            "SELECT :o, p.ancestor_id, s.descendant_id, p.depth + s.depth + 1 FROM org_node_closure p, org_node_closure s "
            "WHERE p.descendant_id = :p AND s.ancestor_id = :n"), {"o": org_id, "p": new_parent.team_id, "n": n})
    base = 0 if new_parent is None else new_parent.depth
    await session.execute(text(
        "UPDATE teams t SET depth = :b + 1 + s.depth FROM org_node_closure s WHERE s.ancestor_id = :n AND s.descendant_id = t.team_id"),
        {"b": base, "n": n})
    team.parent_id = None if new_parent is None else new_parent.team_id
    await session.flush()
    inside = set(await subtree_ids(session, n))
    for obj in list(session.identity_map.values()):  # their depth changed behind the ORM's back: reload on next read
        if isinstance(obj, Team) and obj is not team and sa_inspect(obj).identity[0] in inside:  # identity, not attributes: the row may be expired
            session.expire(obj, ["depth"])
    await session.refresh(team)


async def move_group(session: AsyncSession, org_id: uuid.UUID, actor, group_id: uuid.UUID, new_parent_id: uuid.UUID | None, *,
                     position: int | None = None, commit: bool = True) -> Team:
    """Move a group (with everything inside it) under another group, or to the top. Refuses cycles, a layout deeper than 6, and a
    group with 200 groups already inside it. Writes the 7-day hold for the old and new chains of groups."""
    await lock_company(session, org_id)
    team = await live_group(session, org_id, group_id)
    new_parent = await live_group(session, org_id, new_parent_id) if new_parent_id else None
    if new_parent is not None and await is_inside(session, team.team_id, new_parent.team_id):
        raise HTTPException(409, INSIDE_ITSELF)
    if new_parent_id == team.parent_id:  # same place: only the order may change
        if position is not None:
            team.position = position
        await _event(session, org_id, actor, "group_moved", team_id=str(group_id), from_parent_id=_s(team.parent_id), to_parent_id=_s(team.parent_id))
        if commit:
            await session.commit()
        return team
    height = (await session.execute(text("SELECT max(depth) FROM org_node_closure WHERE ancestor_id = :n"), {"n": team.team_id})).scalar_one() or 0
    if (0 if new_parent is None else new_parent.depth) + 1 + height > MAX_DEPTH:
        raise HTTPException(409, TOO_DEEP)
    if new_parent is not None and await _live_count(session, Team.parent_id == new_parent.team_id) >= MAX_CHILDREN:
        raise HTTPException(409, TOO_MANY_INSIDE)
    await _name_free(session, org_id, new_parent_id, team.name, team.team_id)
    old_chain = await ancestors_of(session, team.team_id, include_self=False)
    old_parent_id = team.parent_id
    await _reparent(session, org_id, team, new_parent)
    team.position = position if position is not None else await _next_position(session, org_id, new_parent_id)
    new_chain = await ancestors_of(session, team.team_id)
    await _hold(session, org_id, actor, [*old_chain, *new_chain])
    await _event(session, org_id, actor, "group_moved", team_id=str(group_id), from_parent_id=_s(old_parent_id), to_parent_id=_s(new_parent_id))
    if commit:
        await session.commit()
    return team


def _s(v):
    return str(v) if v else None


async def _has_people_or_projects(session: AsyncSession, org_id, group_id) -> bool:
    members = (await session.execute(select(func.count()).select_from(Membership).where(
        Membership.org_id == org_id, Membership.team_id == group_id, Membership.status == "active"))).scalar_one()
    projects = (await session.execute(select(func.count()).select_from(Project).where(
        (Project.team_id == group_id) | (Project.contributes_to_team_id == group_id)))).scalar_one()
    return members + projects > 0


async def delete_group(session: AsyncSession, org_id: uuid.UUID, actor, group_id: uuid.UUID, *, move_up: bool = False,
                       commit: bool = True) -> None:
    """Delete an empty group. With move_up, the groups inside it, its people and its projects move up to its parent first (to no group
    when it was at the top), and its past usage is added to the parent so earlier totals do not shrink. Otherwise a non-empty group is refused."""
    await lock_company(session, org_id)
    team = await live_group(session, org_id, group_id)
    children = (await session.execute(select(Team).where(Team.parent_id == group_id, Team.deleted_at.is_(None))
                                      .order_by(Team.position, Team.name))).scalars().all()
    people = await _has_people_or_projects(session, org_id, group_id)
    if not move_up:
        if children:
            raise HTTPException(409, NOT_EMPTY_GROUPS)
        if people:
            raise HTTPException(409, NOT_EMPTY_PEOPLE)
    parent = await live_group(session, org_id, team.parent_id) if team.parent_id else None
    chain = await ancestors_of(session, group_id)
    if move_up:
        if parent is not None and await _live_count(session, Team.parent_id == parent.team_id) - 1 + len(children) > MAX_CHILDREN:
            raise HTTPException(409, TOO_MANY_INSIDE)  # checked before anything moves
        names = [c.name.lower() for c in children]
        if len(set(names)) != len(names):
            raise HTTPException(409, SAME_NAME)
        for child in children:
            await _name_free(session, org_id, team.parent_id, child.name, child.team_id)
        for child in children:
            await _reparent(session, org_id, child, parent)
            child.position = await _next_position(session, org_id, team.parent_id)
        new_id = parent.team_id if parent else None
        # a new group is a new decision: counting of personal totals starts over, as when a person is moved by hand
        moved_people = (await session.execute(select(Membership.user_id).where(
            Membership.org_id == org_id, Membership.team_id == group_id))).scalars().all()
        if moved_people:
            await session.execute(update(Project).where(
                Project.owner_user_id.in_(moved_people), Project.organisation_id.is_(None),
                Project.contributes_to_team_id == group_id).values(contributes_to_team_id=None))
        await session.execute(update(Membership).where(Membership.org_id == org_id, Membership.team_id == group_id)
                              .values(team_id=new_id, share_usage=False))
        await session.execute(update(Project).where(Project.team_id == group_id).values(team_id=new_id))
        await session.execute(update(Project).where(Project.contributes_to_team_id == group_id).values(contributes_to_team_id=None))
        await session.execute(update(OrgInvite).where(OrgInvite.team_id == group_id).values(team_id=new_id))
        if parent is not None:
            await session.execute(text(
                "INSERT INTO team_usage_archive (team_id, week_start, requests, tokens, cost_usd) "
                "SELECT :p, week_start, requests, tokens, cost_usd FROM team_usage_archive WHERE team_id = :n "
                "ON CONFLICT (team_id, week_start) DO UPDATE SET requests = team_usage_archive.requests + EXCLUDED.requests, "
                "tokens = team_usage_archive.tokens + EXCLUDED.tokens, cost_usd = team_usage_archive.cost_usd + EXCLUDED.cost_usd"),
                {"p": parent.team_id, "n": group_id})
    await session.execute(TeamLimit.__table__.delete().where(TeamLimit.team_id == group_id))
    await session.execute(TeamUsageArchive.__table__.delete().where(TeamUsageArchive.team_id == group_id))
    await session.execute(OrgNodeRole.__table__.delete().where(OrgNodeRole.node_id == group_id))
    await session.execute(update(OrgAccount).where(OrgAccount.home_node_id == group_id).values(home_node_id=None))
    await session.execute(text("UPDATE org_account_nodes SET effective_to = CURRENT_DATE WHERE node_id = :n AND effective_to IS NULL"), {"n": group_id})
    await session.execute(text("DELETE FROM org_node_closure WHERE ancestor_id = :n OR descendant_id = :n"), {"n": group_id})
    team.deleted_at = _now()
    if people or children:
        await _hold(session, org_id, actor, chain)
    await _event(session, org_id, actor, "group_deleted", team_id=str(group_id), parent_id=_s(team.parent_id), moved_up=bool(move_up and (people or children)))
    if commit:
        await session.commit()


_CLOSURE_CTE = """
WITH RECURSIVE c(ancestor_id, descendant_id, depth) AS (
    SELECT team_id, team_id, 0 FROM teams WHERE org_id = :o AND deleted_at IS NULL
    UNION ALL
    SELECT c.ancestor_id, t.team_id, c.depth + 1 FROM c JOIN teams t ON t.parent_id = c.descendant_id
    WHERE t.deleted_at IS NULL AND t.org_id = :o AND c.depth < 6
)
"""
_CLOSURE_SQL = _CLOSURE_CTE + "SELECT ancestor_id, descendant_id, depth FROM c"


async def expected_closure(session: AsyncSession, org_id: uuid.UUID) -> set[tuple]:
    """What the closure should hold, worked out from parent_id with a recursive query."""
    return {(a, d, k) for a, d, k in (await session.execute(text(_CLOSURE_SQL), {"o": org_id})).all()}


async def stored_closure(session: AsyncSession, org_id: uuid.UUID) -> set[tuple]:
    rows = (await session.execute(text(
        "SELECT c.ancestor_id, c.descendant_id, c.depth FROM org_node_closure c JOIN teams t ON t.team_id = c.descendant_id "
        "WHERE c.org_id = :o AND t.deleted_at IS NULL"), {"o": org_id})).all()
    return {(a, d, k) for a, d, k in rows}


async def closure_is_consistent(session: AsyncSession, org_id: uuid.UUID) -> bool:
    return await expected_closure(session, org_id) == await stored_closure(session, org_id)


async def rebuild_closure(session: AsyncSession, org_id: uuid.UUID, *, commit: bool = True) -> int:
    """Recompute the closure and every group's depth from parent_id. Returns how many rows it holds. Safe to run any time."""
    await lock_company(session, org_id)
    await session.execute(text("DELETE FROM org_node_closure WHERE org_id = :o"), {"o": org_id})
    await session.execute(text(_CLOSURE_CTE + "INSERT INTO org_node_closure (org_id, ancestor_id, descendant_id, depth) "
                                              "SELECT :o, ancestor_id, descendant_id, depth FROM c"), {"o": org_id})
    await session.execute(text(
        "UPDATE teams t SET depth = 1 + (SELECT max(depth) FROM org_node_closure WHERE descendant_id = t.team_id) "
        "WHERE t.org_id = :o AND t.deleted_at IS NULL"), {"o": org_id})
    n = (await session.execute(text("SELECT count(*) FROM org_node_closure WHERE org_id = :o"), {"o": org_id})).scalar_one()
    if commit:
        await session.commit()
    return n
