"""auth/scope.py: what a manager may do and where, and the new permission keys. Real Postgres, made-up data."""

import uuid

import pytest
from fastapi import HTTPException

from agent_memory.auth import scope, tree
from agent_memory.auth.permissions import (
    MANAGER_PERMISSIONS, NEVER_FOR_ADMINS, ORG_PERMISSIONS, PORTAL_PERMISSIONS, PROJECT_PERMISSIONS, ROLES, role_can,
)
from agent_memory.models import Membership, OrgNodeRole, Organisation, User

NEW_KEYS = {
    "tree.view": "viewer", "tree.edit": "admin", "analytics.view": "viewer", "advisor.view": "viewer", "advisor.edit": "admin",
    "accounts.manage": "admin", "managers.assign": "admin", "people.view_scoped": "admin", "invites.manage": "admin",
    "privacy.mode.set": "owner", "export.analytics": "admin", "me.view": "viewer",
}


def test_the_new_permission_keys_and_their_lowest_roles():
    for key, lowest in NEW_KEYS.items():
        assert ORG_PERMISSIONS[key][0] == lowest, key
        assert [r for r in ROLES if role_can(r, key)] == list(ROLES[ROLES.index(lowest):]), key
    assert PORTAL_PERMISSIONS == set(NEW_KEYS)
    assert not (PORTAL_PERMISSIONS & set(PROJECT_PERMISSIONS))


def test_content_view_is_never_granted_to_admin_owner_or_manager():
    assert "content.view" in NEVER_FOR_ADMINS
    assert not role_can("admin", "content.view") and not role_can("owner", "content.view")
    assert "content.view" not in MANAGER_PERMISSIONS and "content.view" not in ORG_PERMISSIONS
    assert all(key != "content.view" for key in NEW_KEYS)  # no new key is a way round it
    # a manager-style call never reaches it either (see test_a_manager_is_never_given_content_view below)


def test_manager_allow_list_is_small_and_has_no_edit_or_write_key():
    assert MANAGER_PERMISSIONS == {"tree.view", "analytics.view", "advisor.view", "people.view_scoped", "invites.manage", "me.view"}  # owner decision: read-only advice and accounts for their own part
    assert MANAGER_PERMISSIONS <= PORTAL_PERMISSIONS
    for key in ("tree.edit", "advisor.edit", "accounts.manage", "managers.assign", "privacy.mode.set", "export.analytics"):
        assert key not in MANAGER_PERMISSIONS


def test_key_and_demo_roles_get_none_of_the_new_keys():
    for key in NEW_KEYS:
        assert not role_can("key", key) and not role_can("demo", key) and not role_can(None, key)


async def _company(session):
    org = Organisation(name="Acme")
    session.add(org)
    await session.flush()
    users = {}
    for who, role in (("owner", "owner"), ("admin", "admin"), ("manager", "member"), ("viewer_manager", "viewer"),
                      ("member", "member"), ("viewer", "viewer")):
        u = User(google_sub=f"s-{who}-{uuid.uuid4()}", email=f"{who}@example.com")
        session.add(u)
        await session.flush()
        session.add(Membership(org_id=org.org_id, user_id=u.user_id, role=role))
        users[who] = u
    stranger = User(google_sub=f"s-x-{uuid.uuid4()}", email="x@example.com")
    session.add(stranger)
    await session.flush()
    users["stranger"] = stranger
    await session.commit()
    o = org.org_id
    tech = await tree.create_group(session, o, None, "Tech")
    platform = await tree.create_group(session, o, None, "Platform", parent_id=tech.team_id)
    api = await tree.create_group(session, o, None, "API", parent_id=platform.team_id)
    sales = await tree.create_group(session, o, None, "Sales")
    for who in ("manager", "viewer_manager"):
        session.add(OrgNodeRole(org_id=o, user_id=users[who].user_id, node_id=platform.team_id, role="manager"))
    # an admin with a manager row is still an admin: the row never narrows a company role
    session.add(OrgNodeRole(org_id=o, user_id=users["admin"].user_id, node_id=platform.team_id, role="manager"))
    await session.commit()
    return o, users, {"tech": tech.team_id, "platform": platform.team_id, "api": api.team_id, "sales": sales.team_id}


async def test_a_manager_sees_their_group_and_everything_inside_but_nothing_above_or_beside(session):
    o, u, g = await _company(session)
    m = u["manager"]
    for perm in ("tree.view", "analytics.view", "people.view_scoped", "invites.manage"):
        assert await scope.scoped_can(session, m, o, perm, g["platform"]), perm
        assert await scope.scoped_can(session, m, o, perm, g["api"]), perm  # inside
        assert not await scope.scoped_can(session, m, o, perm, g["tech"]), perm  # the parent total is never theirs
        assert not await scope.scoped_can(session, m, o, perm, g["sales"]), perm  # beside
        assert await scope.scoped_can(session, m, o, perm), perm  # in general: the route then filters
    assert await scope.visible_group_ids(session, m, o) == {g["platform"], g["api"]}
    assert await scope.visible_group_ids(session, u["owner"], o) is None and await scope.visible_group_ids(session, u["admin"], o) is None


async def test_a_manager_is_denied_everything_not_on_their_list_even_if_their_role_would_allow_it(session):
    o, u, g = await _company(session)
    m = u["manager"]  # a company member
    assert role_can("member", "advisor.view") and role_can("member", "analytics.view")  # the rank alone would say yes
    for perm in ("advisor.edit", "tree.edit", "accounts.manage", "managers.assign", "privacy.mode.set", "export.analytics"):
        assert not await scope.scoped_can(session, m, o, perm, g["platform"]), perm
        assert not await scope.scoped_can(session, m, o, perm), perm
    # the one read the owner allowed: their own part only, never the parent or a sibling (routes answer 404 there)
    assert await scope.scoped_can(session, m, o, "advisor.view", g["platform"]) and await scope.scoped_can(session, m, o, "advisor.view", g["api"])
    assert not await scope.scoped_can(session, m, o, "advisor.view", g["tech"]) and not await scope.scoped_can(session, m, o, "advisor.view", g["sales"])


async def test_a_manager_is_never_given_content_view(session):
    o, u, g = await _company(session)
    for who in ("manager", "viewer_manager", "admin", "owner"):
        assert not await scope.scoped_can(session, u[who], o, "content.view", g["platform"]), who
        assert not await scope.scoped_can(session, u[who], o, "content.view"), who


async def test_the_company_role_is_the_ceiling(session):
    o, u, g = await _company(session)
    vm = u["viewer_manager"]  # a viewer who manages a group
    assert await scope.scoped_can(session, vm, o, "analytics.view", g["platform"])
    assert not await scope.scoped_can(session, vm, o, "invites.manage", g["platform"])  # a viewer cannot invite
    assert not await scope.scoped_can(session, vm, o, "analytics.view", g["sales"])
    admin = u["admin"]  # has a manager row, still sees the whole company and can edit
    assert await scope.scoped_can(session, admin, o, "tree.edit", g["sales"]) and await scope.scoped_can(session, admin, o, "analytics.view", g["sales"])
    assert await scope.manager_group(session, admin.user_id, o) is None


async def test_people_who_are_not_managers_follow_the_company_role_only(session):
    o, u, g = await _company(session)
    expect = {"owner": {"tree.view", "tree.edit", "analytics.view", "advisor.view", "advisor.edit", "accounts.manage", "managers.assign",
                        "people.view_scoped", "invites.manage", "privacy.mode.set", "export.analytics", "me.view"},
              "admin": {"tree.view", "tree.edit", "analytics.view", "advisor.view", "advisor.edit", "accounts.manage", "managers.assign",
                        "people.view_scoped", "invites.manage", "export.analytics", "me.view"},
              "member": {"me.view"},  # an employee: only their own pages (decided 2026-12-04)
              "viewer": {"tree.view", "analytics.view", "advisor.view", "me.view"}}
    for who, allowed in expect.items():
        got = {p for p in NEW_KEYS if await scope.scoped_can(session, u[who], o, p, g["sales"])}
        assert got == allowed, (who, got ^ allowed)
    assert not any([await scope.scoped_can(session, u["stranger"], o, p, g["sales"]) for p in NEW_KEYS])


async def test_require_scoped_answers_404_outside_the_part_and_403_for_a_missing_right(session):
    o, u, g = await _company(session)

    async def code(user, perm, node=None):
        try:
            await scope.require_scoped(session, user, o, perm, node)
            return 200
        except HTTPException as e:
            return e.status_code

    assert await code(u["manager"], "tree.view", g["api"]) == 200
    assert await code(u["manager"], "tree.view", g["sales"]) == 404  # beside: not revealed
    assert await code(u["manager"], "tree.edit", g["sales"]) == 404  # scope is checked before the right
    assert await code(u["manager"], "tree.edit", g["api"]) == 403
    assert await code(u["viewer"], "tree.edit", g["sales"]) == 403
    assert await code(u["stranger"], "tree.view") == 404
    assert await code(u["owner"], "privacy.mode.set") == 200 and await code(u["admin"], "privacy.mode.set") == 403


async def test_a_deleted_group_ends_the_managers_scope(session):
    o, u, g = await _company(session)
    await tree.delete_group(session, o, None, g["api"])
    assert await scope.visible_group_ids(session, u["manager"], o) == {g["platform"]}
    await tree.delete_group(session, o, None, g["platform"])
    assert await scope.manager_group(session, u["manager"].user_id, o) is None  # no group left: no scope, and the row is gone
    assert not await scope.scoped_can(session, u["manager"], o, "tree.edit", g["sales"])


async def test_live_team_applies_the_scope_only_when_asked(session):
    from agent_memory.auth.teams import live_team

    o, u, g = await _company(session)
    assert (await live_team(session, o, g["sales"])).name == "Sales"  # unchanged for every old caller
    with pytest.raises(HTTPException) as e:
        await live_team(session, o, g["sales"], user=u["manager"], permission="tree.view")
    assert e.value.status_code == 404
    assert (await live_team(session, o, g["api"], user=u["manager"], permission="tree.view")).name == "API"
