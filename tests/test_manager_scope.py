"""Managers: the routes that make and remove them, and what a manager can and cannot reach (own group and the groups inside it, never above or beside)."""

import json
import uuid

import pytest
from sqlalchemy import select

from agent_memory.models import OrgEvent, OrgNodeRole

from ._scope_world import EMAILS, scope_world
from ._teams_helpers import sign_in


@pytest.fixture(autouse=True)
def _dev(monkeypatch):
    monkeypatch.setenv("DEV_LOGIN", "true")


async def as_(client, who):
    await sign_in(client, EMAILS[who])


# --------------------------------------------------------------------------- the routes

async def test_admin_and_owner_make_change_list_and_remove_managers(client, session):
    w = await scope_world(client, session)
    base, g, ids = w["base"], w["g"], w["ids"]
    for who in ("owner", "admin"):
        await as_(client, who)
        listed = (await client.get(base + "/managers")).json()
        assert {(m["group_name"]) for m in listed} == {"Tech", "Sales"}
    await as_(client, "admin")
    r = await client.post(base + "/managers", json={"user_id": ids["viewer"], "group_id": g["Design"]})
    assert r.status_code == 201 and r.json()["group_name"] == "Design" and r.json()["user_id"] == ids["viewer"]
    r = await client.put(f"{base}/managers/{ids['viewer']}", json={"group_id": g["Data"]})
    assert r.status_code == 200 and r.json()["group_name"] == "Data"
    assert (await client.delete(f"{base}/managers/{ids['viewer']}")).status_code == 204
    assert ids["viewer"] not in {m["user_id"] for m in (await client.get(base + "/managers")).json()}
    assert (await client.delete(f"{base}/managers/{ids['viewer']}")).status_code == 404  # not a manager any more


async def test_only_admins_and_owners_may_use_the_manager_routes(client, session):
    w = await scope_world(client, session)
    base, g, ids = w["base"], w["g"], w["ids"]
    body = {"user_id": ids["viewer"], "group_id": g["Design"]}
    for who in ("manager", "manager2", "viewer", "member"):
        await as_(client, who)
        assert (await client.get(base + "/managers")).status_code == 403, who
        assert (await client.post(base + "/managers", json=body)).status_code == 403, who
        assert (await client.put(f"{base}/managers/{ids['member']}", json={"group_id": g["Design"]})).status_code == 403, who
        assert (await client.delete(f"{base}/managers/{ids['manager']}")).status_code == 403, who
    await as_(client, "stranger")
    assert (await client.get(base + "/managers")).status_code == 404
    assert (await client.get(base + "/managers")).status_code == 404
    await client.post("/auth/logout")
    assert (await client.get(base + "/managers")).status_code == 401
    # nothing changed
    await as_(client, "owner")
    assert len((await client.get(base + "/managers")).json()) == 2


async def test_the_rules_for_who_can_be_a_manager_of_what(client, session):
    w = await scope_world(client, session)
    base, g, ids = w["base"], w["g"], w["ids"]
    await as_(client, "admin")
    post = lambda uid, gid: client.post(base + "/managers", json={"user_id": uid, "group_id": gid})  # noqa: E731
    assert (await post(ids["admin"], g["Tech"])).status_code == 422  # an admin already sees everything
    assert (await post(ids["owner"], g["Tech"])).status_code == 422
    assert (await post(ids["manager"], g["Design"])).status_code == 409  # one manager row per person in v1: use PUT
    assert (await post(ids["stranger"], g["Tech"])).status_code == 404  # not in this company
    assert (await post(str(uuid.uuid4()), g["Tech"])).status_code == 404
    assert (await post(ids["viewer"], str(uuid.uuid4()))).status_code == 404  # no such group
    assert (await client.put(f"{base}/managers/{ids['member']}", json={"group_id": g["Tech"]})).status_code == 404  # not a manager yet
    assert (await client.put(f"{base}/managers/{ids['manager']}", json={"group_id": str(uuid.uuid4())})).status_code == 404
    # a group of another company is no such group
    await as_(client, "owner")
    other = (await client.post("/v1/organisations", json={"name": "Other Co"})).json()["org_id"]
    foreign = (await client.post(f"/v1/organisations/{other}/tree/nodes", json={"name": "Elsewhere"})).json()["group_id"]
    await as_(client, "admin")
    assert (await post(ids["viewer"], foreign)).status_code == 404
    assert len((await client.get(base + "/managers")).json()) == 2


async def test_every_change_is_in_the_audit_trail_with_labels_and_ids_only(client, session):
    w = await scope_world(client, session)
    base, g, ids = w["base"], w["g"], w["ids"]
    await as_(client, "admin")
    await client.post(base + "/managers", json={"user_id": ids["viewer"], "group_id": g["Design"]})
    await client.put(f"{base}/managers/{ids['viewer']}", json={"group_id": g["Data"]})
    await client.delete(f"{base}/managers/{ids['viewer']}")
    events = (await session.execute(select(OrgEvent).where(OrgEvent.action.like("manager_%")).order_by(OrgEvent.at))).scalars().all()
    assert [e.action for e in events] == ["manager_assigned", "manager_changed", "manager_removed"]
    for e in events:
        assert set(e.detail) == {"group_id", "group_name"} and str(e.target_user_id) == ids["viewer"] and str(e.actor_user_id) == ids["admin"]
        assert "@" not in json.dumps(e.detail)


async def test_the_group_a_manager_looks_after_follows_changes(client, session):
    w = await scope_world(client, session)
    base, g, ids = w["base"], w["g"], w["ids"]
    await as_(client, "manager")
    assert (await client.get(f"{base}/tree/nodes/{g['Tech']}/analytics")).status_code == 200
    await as_(client, "admin")
    await client.put(f"{base}/managers/{ids['manager']}", json={"group_id": g["Design"]})
    await as_(client, "manager")
    assert (await client.get(f"{base}/tree/nodes/{g['Tech']}/analytics")).status_code == 404
    assert (await client.get(f"{base}/tree/nodes/{g['Design']}/analytics")).status_code == 200
    await as_(client, "admin")
    await client.delete(f"{base}/managers/{ids['manager']}")
    await as_(client, "manager")  # now an ordinary employee: no group figures at all
    assert (await client.get(f"{base}/tree/nodes/{g['Design']}/analytics")).status_code == 403
    # deleting a group takes its manager away too (an empty group)
    await as_(client, "owner")
    empty = (await client.post(f"{base}/tree/nodes", json={"name": "Empty", "kind": "Team"})).json()["group_id"]
    await client.post(base + "/managers", json={"user_id": ids["viewer"], "group_id": empty})
    assert (await client.delete(f"{base}/tree/nodes/{empty}")).status_code == 204
    assert (await session.execute(select(OrgNodeRole).where(OrgNodeRole.user_id == uuid.UUID(ids["viewer"])))).first() is None


# --------------------------------------------------------------------------- what a manager reaches

ANALYTICS = ("/home", "/breakdown?by=team", "/breakdown?by=department", "/models/mix", "/alerts")


async def test_analytics_in_scope_and_out_of_scope_matrix(client, session):
    w = await scope_world(client, session)
    base, g = w["base"], w["g"]
    inside, outside = ("Tech", "Platform", "Data"), ("Sales", "Design")
    for who, mine, other in (("manager", inside, outside), ("manager2", ("Sales",), ("Tech", "Platform", "Data", "Design"))):
        await as_(client, who)
        for name in mine:
            assert (await client.get(f"{base}/tree/nodes/{g[name]}/analytics")).status_code == 200, (who, name)
        for name in other:
            assert (await client.get(f"{base}/tree/nodes/{g[name]}/analytics")).status_code == 404, (who, name)
        for path in ANALYTICS:
            blob = json.dumps((await client.get(base + path)).json())
            for name in other:
                assert f'"{name}"' not in blob, (who, path, name)


async def test_a_manager_never_sees_the_company_total_or_the_group_above(client, session):
    w = await scope_world(client, session)
    base = w["base"]
    await as_(client, "manager")
    home = (await client.get(base + "/home")).json()
    spent = next(t for t in home["tiles"] if t["key"] == "spent")["value"]
    assert spent == 20.0  # Platform 10 + Data 10; the company has 40
    await as_(client, "owner")
    assert next(t for t in (await client.get(base + "/home")).json()["tiles"] if t["key"] == "spent")["value"] == 40.0


async def test_tree_matrix_a_manager_sees_only_their_part_and_not_the_group_above(client, session):
    w = await scope_world(client, session)
    base, g = w["base"], w["g"]
    await as_(client, "manager")
    t = (await client.get(base + "/tree")).json()
    assert {n["name"] for n in t["groups"]} == {"Tech", "Platform", "Data"}
    assert t["can_edit"] is False and t["your_group_id"] == g["Tech"]
    assert next(n for n in t["groups"] if n["name"] == "Tech")["parent_id"] is None
    await as_(client, "manager2")
    assert {n["name"] for n in (await client.get(base + "/tree")).json()["groups"]} == {"Sales"}
    await as_(client, "owner")
    assert len((await client.get(base + "/tree")).json()["groups"]) == 5
    # a manager cannot edit the layout anywhere, in or out of their part
    await as_(client, "manager")
    for name in ("Tech", "Platform", "Sales"):
        assert (await client.patch(f"{base}/tree/nodes/{g[name]}", json={"name": "Hacked"})).status_code in (403, 404)
        assert (await client.delete(f"{base}/tree/nodes/{g[name]}")).status_code in (403, 404)
    assert (await client.post(f"{base}/tree/nodes", json={"name": "Mine", "parent_id": g["Tech"]})).status_code == 403
    await as_(client, "owner")
    assert {n["name"] for n in (await client.get(base + "/tree")).json()["groups"]} >= {"Tech", "Platform", "Sales"}  # nothing changed


async def test_people_matrix_onboarding_and_invites_stay_inside_the_part(client, session):
    w = await scope_world(client, session)
    base, g = w["base"], w["g"]
    await as_(client, "manager")
    names = {x["group_name"] for x in (await client.get(base + "/onboarding/status")).json()["groups"]}
    assert names and names <= {"Tech", "Platform", "Data"}
    rows = [{"email": "new1@example.com", "role": "member", "group_id": g["Platform"]},
            {"email": "new2@example.com", "role": "member", "group_id": g["Sales"]},
            {"email": "new3@example.com", "role": "admin", "group_id": g["Platform"]}]
    res = (await client.post(base + "/invites/bulk?dry_run=true", json={"rows": rows})).json()["results"]
    assert res[0]["result"] == "invited" and res[1]["result"] != "invited" and res[2]["result"] != "invited"
    await as_(client, "admin")
    assert {x["group_name"] for x in (await client.get(base + "/onboarding/status")).json()["groups"]} >= {"Tech", "Sales", "Design"}


async def test_export_matrix_a_manager_gets_no_spreadsheet(client, session):
    w = await scope_world(client, session)
    base = w["base"]
    for who in ("manager", "manager2", "viewer", "member"):
        await as_(client, who)
        for path in ("/breakdown/export.csv?by=team", "/overview/export.csv"):
            r = await client.get(base + path)
            assert r.status_code in (403, 501), (who, path, r.status_code)  # 501 only while lane 2A has not built the breakdown file
            assert "text/csv" not in r.headers.get("content-type", ""), (who, path)
    await as_(client, "admin")
    r = await client.get(base + "/overview/export.csv")
    assert r.status_code == 200 and "text/csv" in r.headers["content-type"]


async def test_projects_matrix_a_manager_reaches_only_projects_of_their_part_read_only(client, session):
    w = await scope_world(client, session)
    base = w["base"]
    for who, mine, other in (("manager", "Platform", "Sales"), ("manager2", "Sales", "Platform")):
        await as_(client, who)
        listed = (await client.get("/v1/projects", params={"workspace": w["org"]})).json()
        assert [(p["project_id"], p["role"]) for p in listed] == [(w["pids"][mine], "viewer")], who
        assert (await client.get("/v1/jobs", headers={"X-Project-Id": w["pids"][mine]})).status_code == 200
        assert (await client.get("/v1/jobs", headers={"X-Project-Id": w["pids"][other]})).status_code == 404
        names = {p["name"] for p in (await client.get(base + "/overview")).json()["projects"]}
        assert names == {f"{mine} app"}, (who, names)
    await as_(client, "admin")
    assert len((await client.get("/v1/projects", params={"workspace": w["org"]})).json()) == 2


async def test_the_walk_helpers_manager_row_is_the_only_thing_that_narrows(client, session):
    """A member with no manager row is an employee: no group figures. The row, and nothing else, gives the narrowed access."""
    w = await scope_world(client, session)
    await as_(client, "member")
    assert (await client.get(f"{w['base']}/home")).status_code == 403


# --------------------------------------------------------------------------- owner decision: a manager READS the advice and accounts of their branch

async def test_a_manager_reads_the_advice_of_their_own_branch_only_and_cannot_write(client, session):
    w = await scope_world(client, session)
    base, g = w["base"], w["g"]
    await as_(client, "manager")
    r = await client.get(base + "/advisor")
    assert r.status_code == 200
    body = r.json()
    inside = {g["Tech"], g["Platform"], g["Data"]}
    assert {x["group_id"] for x in body["rows"]} <= inside
    assert body["saving_low_usd"] is None and body["saving_high_usd"] is None  # no company-wide figure
    assert (await client.get(base + "/accounts")).status_code == 200
    assert (await client.get(base + "/advisor/readings", params={"group_id": g["Sales"]})).status_code == 404  # outside: same as a made-up id
    assert (await client.get(base + "/advisor/readings", params={"group_id": str(uuid.uuid4())})).status_code == 404
    assert (await client.get(base + "/advisor/scenarios")).status_code == 403  # company-wide totals
    assert (await client.post(base + "/accounts", json={"name": "x", "provider": "p", "kind": "api_key"})).status_code == 403
    assert (await client.post(base + "/advisor/snapshots")).status_code == 403


async def test_the_breakdown_download_is_for_admins_and_has_no_person(client, session):
    w = await scope_world(client, session)
    base = w["base"]
    await as_(client, "admin")
    r = await client.get(base + "/breakdown/export.csv", params={"by": "team"})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    head = r.text.lstrip("﻿").splitlines()[0]
    assert head.startswith("row,name,period,status") and "email" not in head and "user" not in head
    for who in ("manager", "viewer", "member"):
        await as_(client, who)
        assert (await client.get(base + "/breakdown/export.csv")).status_code == 403
