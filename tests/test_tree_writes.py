"""The company layout writer (auth/tree.py): creating, renaming, moving and deleting groups, the limits, and a closure that always
matches the recursive truth. Real Postgres, made-up data."""

import random
import uuid

import pytest
from fastapi import HTTPException
from sqlalchemy import select, text

from agent_memory.auth import tree
from agent_memory.models import Membership, OrgEvent, Organisation, Project, Team, TeamUsageArchive, User


async def make_org(session, name="Acme"):
    org = Organisation(name=name)
    session.add(org)
    await session.flush()
    await session.commit()
    return org.org_id


async def make_user(session, email="a@example.com"):
    user = User(google_sub=f"sub-{uuid.uuid4()}", email=email)
    session.add(user)
    await session.flush()
    await session.commit()
    return user.user_id


async def refused(coro, status, words=None):
    with pytest.raises(HTTPException) as e:
        await coro
    assert e.value.status_code == status, e.value.detail
    if words:
        assert words in e.value.detail
    return e.value


async def test_create_builds_the_chain_and_depth(session):
    org = await make_org(session)
    a = await tree.create_group(session, org, None, "Tech", kind="Department")
    b = await tree.create_group(session, org, None, "Platform", kind="Team", parent_id=a.team_id)
    c = await tree.create_group(session, org, None, "API", parent_id=b.team_id)
    assert (a.depth, b.depth, c.depth) == (1, 2, 3) and a.parent_id is None and c.parent_id == b.team_id
    assert await tree.ancestors_of(session, c.team_id) == [c.team_id, b.team_id, a.team_id]
    assert set(await tree.subtree_ids(session, a.team_id)) == {a.team_id, b.team_id, c.team_id}
    assert await tree.is_inside(session, a.team_id, c.team_id) and not await tree.is_inside(session, c.team_id, a.team_id)
    assert await tree.closure_is_consistent(session, org)


async def test_a_group_made_the_old_flat_way_gets_its_own_closure_row(session):
    org = await make_org(session)
    session.add(Team(org_id=org, name="Flat"))
    await session.commit()
    assert await tree.closure_is_consistent(session, org)


async def test_names_are_unique_among_siblings_only_and_ignore_case(session):
    org = await make_org(session)
    a = await tree.create_group(session, org, None, "Tech")
    b = await tree.create_group(session, org, None, "Sales")
    await refused(tree.create_group(session, org, None, "tech"), 409, "already exists")
    await tree.create_group(session, org, None, "Support", parent_id=a.team_id)
    await tree.create_group(session, org, None, "support", parent_id=b.team_id)  # a different branch: allowed
    await refused(tree.create_group(session, org, None, "SUPPORT", parent_id=a.team_id), 409)
    await refused(tree.create_group(session, org, None, "   "), 422)
    await refused(tree.create_group(session, org, None, "x" * 61), 422)


async def test_rename_and_kind(session):
    org = await make_org(session)
    a = await tree.create_group(session, org, None, "Tech")
    await tree.create_group(session, org, None, "Sales")
    await tree.rename_group(session, org, None, a.team_id, "Engineering", kind="Department", set_kind=True)
    assert (await session.get(Team, a.team_id)).name == "Engineering"
    await refused(tree.rename_group(session, org, None, a.team_id, "sales"), 409)
    await tree.rename_group(session, org, None, a.team_id, None, kind=None, set_kind=True)
    assert (await session.get(Team, a.team_id)).kind is None


async def test_depth_cap_is_six_groups_deep(session):
    org = await make_org(session)
    parent, chain = None, []
    for i in range(6):
        g = await tree.create_group(session, org, None, f"L{i}", parent_id=parent)
        parent = g.team_id
        chain.append(g)
    assert chain[-1].depth == 6
    await refused(tree.create_group(session, org, None, "L7", parent_id=parent), 409, "6 groups deep")
    # moving a group that has its own children below a deep place is refused too
    top = await tree.create_group(session, org, None, "Other")
    child = await tree.create_group(session, org, None, "Child", parent_id=top.team_id)
    await tree.create_group(session, org, None, "Grandchild", parent_id=child.team_id)
    await refused(tree.move_group(session, org, None, top.team_id, chain[4].team_id), 409, "6 groups deep")
    await tree.move_group(session, org, None, top.team_id, chain[2].team_id)  # depth 4, 5, 6: fits
    assert (await session.get(Team, child.team_id, populate_existing=True)).depth == 5
    assert await tree.closure_is_consistent(session, org)


async def test_children_cap_is_200_per_group(session):
    org = await make_org(session)
    parent = await tree.create_group(session, org, None, "Big")
    for i in range(tree.MAX_CHILDREN):
        session.add(Team(org_id=org, name=f"c{i}", parent_id=parent.team_id, depth=2))
    await session.flush()
    await session.commit()
    await refused(tree.create_group(session, org, None, "one more", parent_id=parent.team_id), 409, "200 groups")
    other = await tree.create_group(session, org, None, "Mover")
    await refused(tree.move_group(session, org, None, other.team_id, parent.team_id), 409, "200 groups")


async def test_company_cap_is_2000_groups(session, monkeypatch):
    org = await make_org(session)
    monkeypatch.setattr(tree, "MAX_GROUPS", 3)  # the real number is checked by count, so a small one proves the rule
    for i in range(3):
        await tree.create_group(session, org, None, f"g{i}")
    await refused(tree.create_group(session, org, None, "g3"), 409, "at most")


def test_the_published_limits():
    assert (tree.MAX_DEPTH, tree.MAX_CHILDREN, tree.MAX_GROUPS) == (6, 200, 2000)


async def test_a_group_cannot_move_inside_itself_or_what_it_contains(session):
    org = await make_org(session)
    a = await tree.create_group(session, org, None, "A")
    b = await tree.create_group(session, org, None, "B", parent_id=a.team_id)
    c = await tree.create_group(session, org, None, "C", parent_id=b.team_id)
    await refused(tree.move_group(session, org, None, a.team_id, a.team_id), 409, "inside itself")
    await refused(tree.move_group(session, org, None, a.team_id, c.team_id), 409, "inside itself")
    await refused(tree.move_group(session, org, None, b.team_id, c.team_id), 409)
    assert await tree.closure_is_consistent(session, org)


async def test_moving_to_the_top_and_into_another_company_is_refused(session):
    org, other = await make_org(session), await make_org(session, "Other")
    a = await tree.create_group(session, org, None, "A")
    b = await tree.create_group(session, org, None, "B", parent_id=a.team_id)
    foreign = await tree.create_group(session, other, None, "Foreign")
    await tree.move_group(session, org, None, b.team_id, None)
    assert (await session.get(Team, b.team_id)).parent_id is None and (await session.get(Team, b.team_id)).depth == 1
    await refused(tree.move_group(session, org, None, b.team_id, foreign.team_id), 404)
    await refused(tree.move_group(session, org, None, foreign.team_id, a.team_id), 404)


async def test_a_move_writes_the_hold_for_both_chains_and_an_audit_event_with_ids_only(session):
    org, actor = await make_org(session), await make_user(session)
    a = await tree.create_group(session, org, actor, "A")
    a2 = await tree.create_group(session, org, actor, "A2", parent_id=a.team_id)
    b = await tree.create_group(session, org, actor, "B")
    mover = await tree.create_group(session, org, actor, "Mover", parent_id=a2.team_id)
    await tree.move_group(session, org, actor, mover.team_id, b.team_id)
    held = {e.detail["team_id"] for e in (await session.execute(select(OrgEvent).where(OrgEvent.action == "team_membership_changed"))).scalars()}
    assert held == {str(x.team_id) for x in (a, a2, b, mover)}
    ev = (await session.execute(select(OrgEvent).where(OrgEvent.action == "group_moved"))).scalar_one()
    assert set(ev.detail) == {"team_id", "from_parent_id", "to_parent_id"}
    assert ev.detail["from_parent_id"] == str(a2.team_id) and ev.detail["to_parent_id"] == str(b.team_id)
    actions = {e.action for e in (await session.execute(select(OrgEvent))).scalars()}
    assert actions >= {"group_created", "group_moved"} and not any("node" in x for x in actions)


async def test_delete_refuses_a_group_that_is_not_empty(session):
    org = await make_org(session)
    a = await tree.create_group(session, org, None, "A")
    b = await tree.create_group(session, org, None, "B", parent_id=a.team_id)
    await refused(tree.delete_group(session, org, None, a.team_id), 409, "other groups inside")
    await tree.delete_group(session, org, None, b.team_id)
    user = await make_user(session)
    session.add(Membership(org_id=org, user_id=user, role="member", team_id=a.team_id))
    await session.commit()
    await refused(tree.delete_group(session, org, None, a.team_id), 409, "people or projects")
    await tree.delete_group(session, org, None, a.team_id, move_up=True)
    assert (await session.get(Team, a.team_id)).deleted_at is not None
    assert (await session.get(Membership, (org, user))).team_id is None
    assert await tree.closure_is_consistent(session, org)


async def test_delete_with_move_up_lifts_children_people_projects_and_past_usage(session):
    org, user = await make_org(session), await make_user(session)
    top = await tree.create_group(session, org, None, "Top")
    mid = await tree.create_group(session, org, None, "Mid", parent_id=top.team_id)
    leaf = await tree.create_group(session, org, None, "Leaf", parent_id=mid.team_id)
    session.add(Membership(org_id=org, user_id=user, role="member", team_id=mid.team_id, share_usage=True))
    session.add(Project(project_id="p-mid", api_key_hash="x", organisation_id=org, team_id=mid.team_id))
    from datetime import date
    session.add_all([TeamUsageArchive(team_id=mid.team_id, week_start=date(2026, 1, 5), requests=5, tokens=50, cost_usd=1),
                     TeamUsageArchive(team_id=top.team_id, week_start=date(2026, 1, 5), requests=1, tokens=10, cost_usd=2)])
    await session.commit()
    await tree.delete_group(session, org, None, mid.team_id, move_up=True)
    assert (await session.get(Team, leaf.team_id)).parent_id == top.team_id and (await session.get(Team, leaf.team_id, populate_existing=True)).depth == 2
    m = await session.get(Membership, (org, user))
    assert m.team_id == top.team_id and m.share_usage is False  # a new group is a new decision
    assert (await session.get(Project, "p-mid")).team_id == top.team_id
    arch = (await session.execute(select(TeamUsageArchive).where(TeamUsageArchive.team_id == top.team_id))).scalar_one()
    assert (arch.requests, arch.tokens, float(arch.cost_usd)) == (6, 60, 3.0)
    assert (await session.execute(select(TeamUsageArchive).where(TeamUsageArchive.team_id == mid.team_id))).first() is None
    held = {e.detail["team_id"] for e in (await session.execute(select(OrgEvent).where(OrgEvent.action == "team_membership_changed"))).scalars()}
    assert held == {str(mid.team_id), str(top.team_id)}
    assert await tree.closure_is_consistent(session, org)


async def test_delete_a_top_group_with_move_up_leaves_people_with_no_group(session):
    org, user = await make_org(session), await make_user(session)
    top = await tree.create_group(session, org, None, "Top")
    kid = await tree.create_group(session, org, None, "Kid", parent_id=top.team_id)
    session.add(Membership(org_id=org, user_id=user, role="member", team_id=top.team_id))
    await session.commit()
    await tree.delete_group(session, org, None, top.team_id, move_up=True)
    assert (await session.get(Team, kid.team_id)).parent_id is None and (await session.get(Team, kid.team_id)).depth == 1
    assert (await session.get(Membership, (org, user))).team_id is None


async def test_move_up_refuses_when_two_children_share_a_name_with_a_sibling_of_the_parent(session):
    org = await make_org(session)
    top = await tree.create_group(session, org, None, "Top")
    mid = await tree.create_group(session, org, None, "Mid", parent_id=top.team_id)
    await tree.create_group(session, org, None, "Same", parent_id=mid.team_id)
    await tree.create_group(session, org, None, "same", parent_id=top.team_id)
    await refused(tree.delete_group(session, org, None, mid.team_id, move_up=True), 409, "already exists")


async def test_rebuild_closure_repairs_a_damaged_closure(session):
    org = await make_org(session)
    a = await tree.create_group(session, org, None, "A")
    b = await tree.create_group(session, org, None, "B", parent_id=a.team_id)
    await tree.create_group(session, org, None, "C", parent_id=b.team_id)
    await session.execute(text("DELETE FROM org_node_closure WHERE org_id = :o AND depth > 0"), {"o": org})
    await session.execute(text("UPDATE teams SET depth = 1 WHERE org_id = :o"), {"o": org})
    await session.commit()
    assert not await tree.closure_is_consistent(session, org)
    assert await tree.rebuild_closure(session, org) == 6  # 3 selves + 3 above-rows
    assert await tree.closure_is_consistent(session, org)
    assert sorted(t.depth for t in (await session.execute(select(Team).where(Team.org_id == org))).scalars()) == [1, 2, 3]


async def test_closure_equals_a_recursive_query_after_500_random_moves(session):
    rng = random.Random(20261202)
    org = await make_org(session)
    ids = []
    for i in range(40):  # a random forest, built through the writer
        parent = rng.choice([None, *ids[-12:]]) if ids else None
        for _ in range(5):
            try:
                g = await tree.create_group(session, org, None, f"g{i}", parent_id=parent)
                ids.append(g.team_id)
                break
            except HTTPException:
                parent = None
    moved = refused_count = 0
    for step in range(500):
        node = rng.choice(ids)
        target = rng.choice([None, *ids])
        try:
            await tree.move_group(session, org, None, node, target)
            moved += 1
        except HTTPException as e:
            assert e.status_code == 409  # a cycle, too deep, or a name clash: never a broken tree
            refused_count += 1
            await session.rollback()
        if step % 100 == 99:
            assert await tree.closure_is_consistent(session, org), f"closure drifted by step {step}"
    assert moved > 100 and refused_count > 0
    assert await tree.closure_is_consistent(session, org)
    # depth always equals the number of groups above plus one, and never exceeds the cap
    rows = (await session.execute(text(
        "SELECT t.depth, 1 + max(c.depth) FROM teams t JOIN org_node_closure c ON c.descendant_id = t.team_id "
        "WHERE t.org_id = :o GROUP BY t.team_id, t.depth"), {"o": org})).all()
    assert rows and all(d == h and d <= 6 for d, h in rows)
    # the stored parent_id agrees with the closure's depth-1 rows
    pairs = {(a, d) for a, d in (await session.execute(text("SELECT ancestor_id, descendant_id FROM org_node_closure WHERE org_id = :o AND depth = 1"), {"o": org})).all()}
    assert pairs == {(t.parent_id, t.team_id) for t in (await session.execute(select(Team).where(Team.org_id == org))).scalars() if t.parent_id}
