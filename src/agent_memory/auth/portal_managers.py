"""Manager routes (lane 2E): who looks after which group. Admins and owners only (managers.assign).

A manager is a company member or viewer limited to one group and the groups inside it (org_node_roles, one row per person in v1).
Rules: an admin or owner is never made a manager (they already see the whole company); a person who is not an active member of this
company is "no such person" (404); a group that is not in this company is "no such group" (404); a second manager row for the same
person is refused (409), use PUT to move them. Every change writes an audit event with labels and ids only. The shapes are frozen in portal_schemas.py."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_session
from ..models import Membership, OrgEvent, OrgNodeRole, Team, User
from .access import ROLE_RANK, current_user
from .scope import NO_SUCH_GROUP, require_scoped

from .portal_schemas import *  # noqa: F401,F403  (the frozen request and response shapes)
from .portal_schemas import NotBuilt

router = APIRouter(tags=["managers"], responses={501: {"model": NotBuilt}})
O = "/v1/organisations/{org_id}"
NO_SUCH_PERSON = "No such person in this company"


async def _group(session: AsyncSession, org_id: uuid.UUID, group_id: uuid.UUID) -> Team:
    team = await session.get(Team, group_id)
    if team is None or team.org_id != org_id or team.deleted_at is not None:
        raise HTTPException(404, NO_SUCH_GROUP)
    return team


async def _person(session: AsyncSession, org_id: uuid.UUID, user_id: uuid.UUID) -> User:
    row = (await session.execute(select(User, Membership.role).join(Membership, Membership.user_id == User.user_id).where(
        Membership.org_id == org_id, Membership.status == "active", User.user_id == user_id))).first()
    if row is None:
        raise HTTPException(404, NO_SUCH_PERSON)
    if ROLE_RANK[row[1]] >= ROLE_RANK["admin"]:
        raise HTTPException(422, "An admin or owner already sees the whole company, so they cannot be limited to one group. Change their role first")
    return row[0]


def _out(user: User, team: Team) -> ManagerOut:
    return ManagerOut(user_id=user.user_id, name=user.name, group_id=team.team_id, group_name=team.name)


def _event(session: AsyncSession, org_id, actor, action: str, target, team: Team) -> None:
    session.add(OrgEvent(org_id=org_id, actor_user_id=actor, action=action, target_user_id=target,
                         detail={"group_id": str(team.team_id), "group_name": team.name}))


@router.get(O + "/managers", response_model=list[ManagerOut], summary="Who looks after which group", description="Needs: managers.assign.")
async def list_managers(org_id: uuid.UUID, user: User = Depends(current_user), session: AsyncSession = Depends(get_session)) -> list[ManagerOut]:
    await require_scoped(session, user, org_id, "managers.assign")
    rows = (await session.execute(
        select(User, Team).join(OrgNodeRole, OrgNodeRole.user_id == User.user_id).join(Team, Team.team_id == OrgNodeRole.node_id)
        .join(Membership, (Membership.user_id == User.user_id) & (Membership.org_id == OrgNodeRole.org_id))
        .where(OrgNodeRole.org_id == org_id, Team.deleted_at.is_(None), Membership.status == "active")
        .order_by(Team.depth, Team.name, User.name))).all()
    return [_out(u, t) for u, t in rows]


@router.post(O + "/managers", response_model=ManagerOut, status_code=201, summary="Make someone a manager of a group", description="Needs: managers.assign.")
async def add_manager(org_id: uuid.UUID, body: ManagerIn, user: User = Depends(current_user), session: AsyncSession = Depends(get_session)) -> ManagerOut:
    await require_scoped(session, user, org_id, "managers.assign")
    person, team = await _person(session, org_id, body.user_id), await _group(session, org_id, body.group_id)
    if await session.get(OrgNodeRole, (org_id, person.user_id)) is not None:
        raise HTTPException(409, "This person already looks after a group. Change their group instead")
    session.add(OrgNodeRole(org_id=org_id, user_id=person.user_id, node_id=team.team_id, role="manager", created_by=user.user_id))
    _event(session, org_id, user.user_id, "manager_assigned", person.user_id, team)
    await session.commit()
    return _out(person, team)


@router.put(O + "/managers/{user_id}", response_model=ManagerOut, summary="Change which group a manager looks after", description="Needs: managers.assign.")
async def change_manager(org_id: uuid.UUID, user_id: uuid.UUID, body: ManagerPut, user: User = Depends(current_user),
                         session: AsyncSession = Depends(get_session)) -> ManagerOut:
    await require_scoped(session, user, org_id, "managers.assign")
    row = await session.get(OrgNodeRole, (org_id, user_id))
    if row is None:
        raise HTTPException(404, "This person is not a manager")
    person, team = await _person(session, org_id, user_id), await _group(session, org_id, body.group_id)
    row.node_id = team.team_id
    _event(session, org_id, user.user_id, "manager_changed", person.user_id, team)
    await session.commit()
    return _out(person, team)


@router.delete(O + "/managers/{user_id}", status_code=204, summary="Take a manager's group away", description="Needs: managers.assign.")
async def remove_manager(org_id: uuid.UUID, user_id: uuid.UUID, user: User = Depends(current_user),
                         session: AsyncSession = Depends(get_session)) -> Response:
    await require_scoped(session, user, org_id, "managers.assign")
    row = await session.get(OrgNodeRole, (org_id, user_id))
    if row is None:
        raise HTTPException(404, "This person is not a manager")
    team = await session.get(Team, row.node_id)
    await session.delete(row)
    if team is not None:
        _event(session, org_id, user.user_id, "manager_removed", user_id, team)
    await session.commit()
    return Response(status_code=204)

# ruff: noqa: F405  (the frozen request and response shapes come in by star import on purpose; see portal_schemas.py)
