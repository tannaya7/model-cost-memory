"""The company layout routes: see the groups, add, rename, move and delete them.

Who may do what (permissions.py, scope.py): tree.view for anyone in the company (a manager sees only their own group and the groups
inside it, and not the id of the group above it); tree.edit for admins and owners only. A manager asking about a group outside their part
gets "no such group" (404), so siblings are not revealed. No head counts and no usage figures leave this module: `status` is the
publish() verdict for the group (shown, or why it is hidden).
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_session
from ..models import Team, User
from . import tree as layout
from .access import current_user
from .permissions import role_can
from .portal_schemas import GroupCreate, GroupPatch, TreeBulkIn, TreeBulkOut, TreeCaps, TreeNodeOut, TreeOut
from .scope import manager_group, require_scoped, visible_group_ids

router = APIRouter(tags=["company layout"])
BASE = "/v1/organisations/{org_id}/tree"
NOTE = "History follows the company layout as it is now. If you move a group, its past figures move with it."


def _node(t: Team, hide_parent: bool = False, status: str = "unknown") -> TreeNodeOut:
    return TreeNodeOut(group_id=t.team_id, parent_id=None if hide_parent else t.parent_id, name=t.name, kind=t.kind, depth=t.depth,
                       position=t.position, plan_name=t.plan_name, status=status)


async def _tree_out(session: AsyncSession, user: User, org_id: uuid.UUID, role: str) -> TreeOut:
    rows = (await session.execute(select(Team).where(Team.org_id == org_id, Team.deleted_at.is_(None))
                                  .order_by(Team.depth, Team.position, Team.name))).scalars().all()
    root = await manager_group(session, user.user_id, org_id, role)
    from .portal_analytics import _status, _view  # late: the figures lane imports this package; status comes from the same combine() call
    done, _, _ = await _view(session, org_id, "30d")

    def st(t: Team) -> str:
        r = done.results.get(t.team_id)
        return "unknown" if r is None else ("shown" if r.shown else _status(r.status))
    if root is not None:
        visible = await visible_group_ids(session, user, org_id) or set()
        groups = [_node(t, t.team_id == root, st(t)) for t in rows if t.team_id in visible]
    else:
        groups = [_node(t, False, st(t)) for t in rows]
    return TreeOut(groups=groups, caps=TreeCaps(max_depth=layout.MAX_DEPTH, max_inside_one_group=layout.MAX_CHILDREN, max_groups=layout.MAX_GROUPS),
                   your_group_id=root, can_edit=root is None and role_can(role, "tree.edit"), note=NOTE)


@router.get(BASE, response_model=TreeOut, summary="The company layout")
async def get_tree(org_id: uuid.UUID, user: User = Depends(current_user), session: AsyncSession = Depends(get_session)) -> TreeOut:
    role = await require_scoped(session, user, org_id, "tree.view")
    return await _tree_out(session, user, org_id, role)


@router.post(BASE, response_model=TreeBulkOut, status_code=201, summary="Add many groups at once")
async def bulk_create(org_id: uuid.UUID, body: TreeBulkIn, user: User = Depends(current_user),
                      session: AsyncSession = Depends(get_session)) -> TreeBulkOut:
    """Make a whole layout in one go (the setup wizard). All or nothing: if any row is refused, none are made."""
    role = await require_scoped(session, user, org_id, "tree.edit")
    made: dict[str, Team] = {}
    for i, row in enumerate(body.groups, start=1):
        if row.ref in made:
            raise HTTPException(422, f"Row {i}: the label {row.ref!r} is used twice")
        if row.parent_ref is not None and row.parent_ref not in made:
            raise HTTPException(422, f"Row {i}: the group it sits inside must come earlier in the list")
        parent_id = made[row.parent_ref].team_id if row.parent_ref is not None else row.parent_id
        made[row.ref] = await layout.create_group(session, org_id, user.user_id, row.name, kind=row.kind, parent_id=parent_id, commit=False)
    await session.commit()
    return TreeBulkOut(created={ref: t.team_id for ref, t in made.items()}, groups=(await _tree_out(session, user, org_id, role)).groups)


@router.post(BASE + "/nodes", response_model=TreeNodeOut, status_code=201, summary="Add a group")
async def create_group(org_id: uuid.UUID, body: GroupCreate, user: User = Depends(current_user),
                       session: AsyncSession = Depends(get_session)) -> TreeNodeOut:
    await require_scoped(session, user, org_id, "tree.edit")
    team = await layout.create_group(session, org_id, user.user_id, body.name, kind=body.kind, parent_id=body.parent_id, plan_name=body.plan_name)
    return _node(team)


@router.patch(BASE + "/nodes/{group_id}", response_model=TreeNodeOut, summary="Rename, change the kind of, or move a group")
async def patch_group(org_id: uuid.UUID, group_id: uuid.UUID, body: GroupPatch, user: User = Depends(current_user),
                      session: AsyncSession = Depends(get_session)) -> TreeNodeOut:
    await require_scoped(session, user, org_id, "tree.edit", group_id)
    sent = body.model_fields_set
    team = await layout.live_group(session, org_id, group_id)
    if "name" in sent and body.name is not None or "kind" in sent:
        team = await layout.rename_group(session, org_id, user.user_id, group_id, body.name if "name" in sent else None,
                                         kind=body.kind, set_kind="kind" in sent, commit=False)
    if "parent_id" in sent or "position" in sent:
        new_parent = body.parent_id if "parent_id" in sent else team.parent_id
        team = await layout.move_group(session, org_id, user.user_id, group_id, new_parent, position=body.position, commit=False)
    await session.commit()
    return _node(team)


@router.delete(BASE + "/nodes/{group_id}", status_code=204, summary="Delete a group")
async def delete_group(org_id: uuid.UUID, group_id: uuid.UUID,
                       move_up: bool = Query(default=False, description="Move the groups inside it, and its people and projects, up one place first"),
                       user: User = Depends(current_user), session: AsyncSession = Depends(get_session)) -> Response:
    """Only an empty group, unless move_up is set. Past figures stay in the group above."""
    await require_scoped(session, user, org_id, "tree.edit", group_id)
    await layout.delete_group(session, org_id, user.user_id, group_id, move_up=move_up)
    return Response(status_code=204)
