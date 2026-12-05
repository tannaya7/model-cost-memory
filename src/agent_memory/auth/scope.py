"""A manager's part of the company: one choke point for "may this person do this to this group?".

A manager is a company member with one row in org_node_roles: their group and every group inside it. Rules, all deny-by-default:

- The company role is the ceiling. An admin or owner is never narrowed. A manager row on a viewer or member adds only what is listed in
  permissions.MANAGER_PERMISSIONS, and only inside their part of the company.
- A group outside the manager's part answers 404 (not 403), so the existence of sibling groups is not revealed.
- A manager never gets content.view, never an advisor or account write, never tree edits, never a parent group's totals (the parent is not in scope).
- Every portal permission not on the manager list is refused for a manager even if their company role alone would allow it.

This module only answers questions. The routes call `require_scoped` (or `scoped_can`) and `visible_group_ids`.
"""

from __future__ import annotations

import uuid

from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import OrgNodeRole, Team, User
from .access import role_in
from .permissions import MANAGER_PERMISSIONS, NEVER_FOR_ADMINS, ORG_PERMISSIONS, PORTAL_PERMISSIONS, ROLE_RANK, role_can

NEVER_FOR_MANAGERS = NEVER_FOR_ADMINS  # content.view: a manager reads no one's text
NO_SUCH_GROUP = "No such group in this company"
# An employee (a member with no group to manage) may use only me.view of the portal permissions. Everything else is for viewers up.
EMPLOYEE_NEVER = PORTAL_PERMISSIONS - {"me.view"}
EMPLOYEE_MESSAGE = "This page is for admins and managers. Your own numbers are on your own page."


async def is_employee(session: AsyncSession, user_id: uuid.UUID, org_id: uuid.UUID, role: str | None) -> bool:
    """A member who manages no group."""
    return role == "member" and await manager_group(session, user_id, org_id, role) is None


async def manager_group(session: AsyncSession, user_id: uuid.UUID, org_id: uuid.UUID, role: str | None = None) -> uuid.UUID | None:
    """The group this person manages, or None. Admins and owners are never scoped, so they get None too."""
    if role is None:
        role = await role_in(session, user_id, org_id)
    if role is None or ROLE_RANK[role] >= ROLE_RANK["admin"]:
        return None
    return (await session.execute(
        select(OrgNodeRole.node_id).join(Team, Team.team_id == OrgNodeRole.node_id).where(
            OrgNodeRole.org_id == org_id, OrgNodeRole.user_id == user_id, Team.deleted_at.is_(None)))).scalar_one_or_none()


async def in_scope(session: AsyncSession, root_id: uuid.UUID, group_id: uuid.UUID) -> bool:
    """Whether group_id is the manager's group or sits inside it."""
    return (await session.execute(text(
        "SELECT 1 FROM org_node_closure WHERE ancestor_id = :a AND descendant_id = :d"),
        {"a": root_id, "d": group_id})).first() is not None


async def visible_group_ids(session: AsyncSession, user: User, org_id: uuid.UUID) -> set[uuid.UUID] | None:
    """None when the person sees the whole company layout; otherwise the groups a manager may see."""
    root = await manager_group(session, user.user_id, org_id)
    if root is None:
        return None
    return set((await session.execute(text(
        "SELECT c.descendant_id FROM org_node_closure c JOIN teams t ON t.team_id = c.descendant_id "
        "WHERE c.ancestor_id = :a AND t.deleted_at IS NULL"), {"a": root})).scalars().all())


async def scoped_can(session: AsyncSession, user: User, org_id: uuid.UUID, permission: str, node_id: uuid.UUID | None = None) -> bool:
    """May this person use this permission, on this group (or, with no group, in general)? Never raises."""
    role = await role_in(session, user.user_id, org_id)
    if role is None:
        return False
    root = await manager_group(session, user.user_id, org_id, role)
    if root is None:  # not a manager: the company role decides, exactly as before
        if role == "member" and permission in EMPLOYEE_NEVER:
            return False  # an employee sees only their own pages: the rank ladder alone would let a member into the portal
        return role_can(role, permission)
    # a manager (a member or viewer limited to one part of the company)
    if permission in NEVER_FOR_MANAGERS:
        return False
    if permission not in PORTAL_PERMISSIONS:
        return role_can(role, permission)  # older company permissions are unchanged
    if permission not in MANAGER_PERMISSIONS:
        return False
    if permission == "invites.manage" and ROLE_RANK[role] < ROLE_RANK["member"]:
        return False  # the company role is the ceiling: a viewer cannot invite
    if permission == "me.view":
        return role_can(role, permission)
    return node_id is None or await in_scope(session, root, node_id)


async def require_scoped(session: AsyncSession, user: User, org_id: uuid.UUID, permission: str, node_id: uuid.UUID | None = None) -> str:
    """The caller's company role, or 404 (not in this company, or the group is outside a manager's part) or 403 (the role cannot do this)."""
    role = await role_in(session, user.user_id, org_id)
    if role is None:
        raise HTTPException(404, "No such company among yours")
    if node_id is not None:
        root = await manager_group(session, user.user_id, org_id, role)
        if root is not None and not await in_scope(session, root, node_id):
            raise HTTPException(404, NO_SUCH_GROUP)
    if not await scoped_can(session, user, org_id, permission, node_id):
        raise HTTPException(403, f"Your role ({role}) cannot do this: {(ORG_PERMISSIONS.get(permission) or ('', permission))[1].lower()}")
    return role
