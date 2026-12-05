"""The company layout routes: who may see and change groups, and the stub routes that say "not built yet"."""

import uuid

import pytest

from agent_memory.api import app
from agent_memory.auth.portal_schemas import NOT_BUILT
from agent_memory.models import OrgNodeRole

from ._teams_helpers import company, invite, sign_in


@pytest.fixture(autouse=True)
def _dev(monkeypatch):
    monkeypatch.setenv("DEV_LOGIN", "true")


async def world(client, session):
    """A company with an owner, an admin, a manager of Tech, a member, a viewer; groups Tech > Platform and Sales."""
    org = await company(client)
    people = {"owner": "owner@example.com"}
    ids = {}
    for role, email in (("admin", "admin@example.com"), ("member", "manager@example.com"), ("member", "member@example.com"),
                        ("viewer", "viewer@example.com")):
        ids[email] = await invite(client, org, email, role)
    await sign_in(client, "owner@example.com")
    base = f"/v1/organisations/{org}/tree"
    tech = (await client.post(base + "/nodes", json={"name": "Tech", "kind": "Department"})).json()["group_id"]
    platform = (await client.post(base + "/nodes", json={"name": "Platform", "kind": "Team", "parent_id": tech})).json()["group_id"]
    sales = (await client.post(base + "/nodes", json={"name": "Sales", "kind": "Department"})).json()["group_id"]
    session.add(OrgNodeRole(org_id=uuid.UUID(org), user_id=uuid.UUID(ids["manager@example.com"]), node_id=uuid.UUID(tech), role="manager"))
    await session.commit()
    people.update({"admin": "admin@example.com", "manager": "manager@example.com", "member": "member@example.com", "viewer": "viewer@example.com"})
    return org, base, people, {"tech": tech, "platform": platform, "sales": sales}


async def test_the_owner_builds_and_reads_the_company_layout(client, session):
    org, base, people, g = await world(client, session)
    tree = (await client.get(base)).json()
    assert tree["can_edit"] is True and tree["your_group_id"] is None
    assert tree["caps"] == {"max_depth": 6, "max_inside_one_group": 200, "max_groups": 2000}
    by = {n["name"]: n for n in tree["groups"]}
    assert set(by) == {"Tech", "Platform", "Sales"} and by["Platform"]["parent_id"] == g["tech"] and by["Platform"]["depth"] == 2
    # the figures lane filled `status` from the disclosure engine: only a word, never a number (a group with nobody in it is hidden or rolled up)
    assert all(n["status"] in ("shown", "hidden_few", "hidden_dominant", "hidden_hold", "rolled_up", "unknown") for n in tree["groups"])
    assert "member_count" not in by["Tech"] and "members" not in str(by["Tech"]).lower().replace("member_", "")  # never a head count
    assert "as it is now" in tree["note"]


async def test_admin_can_edit_and_the_audit_trail_uses_group_words(client, session):
    org, base, people, g = await world(client, session)
    await sign_in(client, people["admin"])
    assert (await client.patch(f"{base}/nodes/{g['platform']}", json={"name": "Platform team"})).json()["name"] == "Platform team"
    moved = await client.patch(f"{base}/nodes/{g['platform']}", json={"parent_id": g["sales"]})
    assert moved.status_code == 200 and moved.json()["parent_id"] == g["sales"]
    top = await client.patch(f"{base}/nodes/{g['platform']}", json={"parent_id": None})
    assert top.json()["parent_id"] is None and top.json()["depth"] == 1
    assert (await client.patch(f"{base}/nodes/{g['tech']}", json={"parent_id": g["platform"]})).status_code == 200
    assert (await client.patch(f"{base}/nodes/{g['platform']}", json={"parent_id": g["tech"]})).status_code == 409  # inside itself
    assert (await client.post(base + "/nodes", json={"name": "sales"})).status_code == 409
    assert (await client.delete(f"{base}/nodes/{g['platform']}")).status_code == 409  # Tech is inside it
    assert (await client.delete(f"{base}/nodes/{g['platform']}?move_up=true")).status_code == 204
    events = (await client.get(f"/v1/organisations/{org}/events")).json()
    actions = {e["action"] for e in events}
    assert {"group_created", "group_renamed", "group_moved", "group_deleted"} <= actions and not any("node" in a for a in actions)


async def test_bulk_create_is_all_or_nothing(client, session):
    org, base, people, g = await world(client, session)
    ok = await client.post(base, json={"groups": [
        {"ref": "eng", "name": "Engineering", "kind": "Department"},
        {"ref": "be", "name": "Backend", "parent_ref": "eng"},
        {"ref": "fe", "name": "Frontend", "parent_ref": "eng"},
        {"ref": "sub", "name": "Docs", "parent_id": g["sales"]}]})
    assert ok.status_code == 201 and set(ok.json()["created"]) == {"eng", "be", "fe", "sub"}
    before = len((await client.get(base)).json()["groups"])
    bad = await client.post(base, json={"groups": [{"ref": "a", "name": "Fresh"}, {"ref": "b", "name": "Fresh"}]})
    assert bad.status_code == 409
    forward = await client.post(base, json={"groups": [{"ref": "x", "name": "X", "parent_ref": "later"}]})
    assert forward.status_code == 422
    assert len((await client.get(base)).json()["groups"]) == before  # nothing from the refused lists was made


async def test_permission_matrix_for_every_kind_of_caller(client, session):
    org, base, people, g = await world(client, session)
    new = {"name": "Extra"}
    expect = {  # who -> (read the tree, add, rename inside their part, rename outside it, delete outside it)
        "owner": (200, 201, 200, 200, 204),
        "admin": (200, 201, 200, 200, 204),
        "manager": (200, 403, 403, 404, 404),
        "member": (403, 403, 403, 403, 403),  # an employee does not read the company layout (decided 2026-12-04)
        "viewer": (200, 403, 403, 403, 403),
    }
    for who, (read, add, rename_in, rename_out, delete_out) in expect.items():
        await sign_in(client, people[who])
        got = await client.get(base)
        assert got.status_code == read, who
        assert (await client.post(base + "/nodes", json={**new, "name": f"Extra {who}"})).status_code == add, who
        assert (await client.patch(f"{base}/nodes/{g['platform']}", json={"kind": "Team"})).status_code == rename_in, who
        assert (await client.patch(f"{base}/nodes/{g['sales']}", json={"kind": "Department"})).status_code == rename_out, who
        assert (await client.delete(f"{base}/nodes/{g['sales']}?move_up=true")).status_code == delete_out, who
        if who in ("owner", "admin"):  # put Sales back for the next caller
            sales = await client.post(base + "/nodes", json={"name": "Sales", "kind": "Department"})
            g["sales"] = sales.json()["group_id"]
    # a stranger (signed in, in no company) and a signed-out caller
    await sign_in(client, "stranger@example.com")
    assert (await client.get(base)).status_code == 404
    assert (await client.post(base + "/nodes", json=new)).status_code == 404
    await client.post("/auth/logout")
    assert (await client.get(base)).status_code == 401


async def test_a_manager_sees_only_their_part_and_never_the_group_above(client, session):
    org, base, people, g = await world(client, session)
    await sign_in(client, people["manager"])
    tree = (await client.get(base)).json()
    assert tree["your_group_id"] == g["tech"] and tree["can_edit"] is False
    assert {n["name"] for n in tree["groups"]} == {"Tech", "Platform"}  # Sales does not exist for them
    assert next(n for n in tree["groups"] if n["name"] == "Tech")["parent_id"] is None
    assert (await client.patch(f"{base}/nodes/{g['sales']}", json={"name": "Peek"})).status_code == 404
    assert (await client.patch(f"{base}/nodes/{g['platform']}", json={"name": "Peek"})).status_code == 403


async def test_another_companys_group_is_a_404_even_for_an_owner(client, session):
    org, base, people, g = await world(client, session)
    other = await company(client, "Other")  # signs in as the same owner email, a second company
    assert (await client.patch(f"/v1/organisations/{other}/tree/nodes/{g['tech']}", json={"name": "Mine now"})).status_code == 404
    assert (await client.delete(f"/v1/organisations/{other}/tree/nodes/{g['tech']}")).status_code == 404


async def test_old_flat_team_routes_still_work_next_to_the_layout(client, session):
    org, base, people, g = await world(client, session)
    made = await client.post(f"/v1/organisations/{org}/teams", json={"name": "Flat"})
    assert made.status_code == 201
    tree = (await client.get(base)).json()
    flat = next(n for n in tree["groups"] if n["name"] == "Flat")
    assert flat["depth"] == 1 and flat["parent_id"] is None
    assert (await client.patch(f"{base}/nodes/{flat['group_id']}", json={"parent_id": g["tech"]})).status_code == 200  # closure row existed
    usage = await client.get(f"/v1/organisations/{org}/teams/usage")
    assert usage.status_code == 200


STUBS = [  # (method, path, body or None, the lane that fills it)
    ("GET", "/v1/organisations/{o}/tree/nodes/{g}/analytics", None, "2A"),
    ("GET", "/v1/organisations/{o}/home", None, "2A"),
    ("GET", "/v1/organisations/{o}/breakdown", None, "2A"),
    ("GET", "/v1/organisations/{o}/breakdown/export.csv", None, "2A"),
    ("GET", "/v1/organisations/{o}/models/mix", None, "2A"),
    ("GET", "/v1/organisations/{o}/me/usage", None, "2A"),
    ("GET", "/v1/organisations/{o}/alerts", None, "2A"),
    ("GET", "/v1/organisations/{o}/notifications", None, "2A"),
    ("PUT", "/v1/organisations/{o}/notifications", {}, "2A"),
    ("GET", "/v1/organisations/{o}/privacy", None, "2A"),
    ("PUT", "/v1/organisations/{o}/privacy", {"mode": "protected"}, "2A"),
    ("PUT", "/v1/organisations/{o}/tree/nodes/{g}/plan", {"account_id": "{g}", "seats": 1}, "2B"),
    ("GET", "/v1/organisations/{o}/advisor", None, "2B"),
    ("POST", "/v1/organisations/{o}/advisor/whatif", {"choices": []}, "2B"),
    ("GET", "/v1/organisations/{o}/advisor/scenarios", None, "2B"),
    ("POST", "/v1/organisations/{o}/advisor/scenarios", {"name": "x", "choices": []}, "2B"),
    ("DELETE", "/v1/organisations/{o}/advisor/scenarios/{g}", None, "2B"),
    ("POST", "/v1/organisations/{o}/advisor/scenarios/{g}/apply", None, "2B"),
    ("GET", "/v1/organisations/{o}/accounts", None, "2B"),
    ("POST", "/v1/organisations/{o}/accounts", {"name": "a", "provider": "p", "kind": "api_key"}, "2B"),
    ("PATCH", "/v1/organisations/{o}/accounts/{g}", {}, "2B"),
    ("DELETE", "/v1/organisations/{o}/accounts/{g}", None, "2B"),
    ("PUT", "/v1/organisations/{o}/accounts/{g}/nodes", {"seat_groups": []}, "2B"),
    ("GET", "/v1/plans/catalog", None, "2B"),
    ("PUT", "/v1/plans/catalog", {"plan_key": "k", "provider": "p", "name": "n", "seat_kind": "individual"}, "2B"),
    ("POST", "/v1/plans/catalog", {"plan_key": "k", "provider": "p", "name": "n", "seat_kind": "individual"}, "2B"),
    ("GET", "/v1/organisations/{o}/managers", None, "2E"),
    ("POST", "/v1/organisations/{o}/managers", {"user_id": "{g}", "group_id": "{g}"}, "2E"),
    ("PUT", "/v1/organisations/{o}/managers/{g}", {"group_id": "{g}"}, "2E"),
    ("DELETE", "/v1/organisations/{o}/managers/{g}", None, "2E"),
    ("POST", "/v1/organisations/{o}/invites/bulk", {"rows": [{"email": "a@example.com"}]}, "2D"),
    ("POST", "/v1/organisations/{o}/invites/{g}/refresh", None, "2D"),
    ("GET", "/v1/organisations/{o}/invites/{g}/link", None, "2D"),
    ("GET", "/v1/invites/{g}/check", None, "2D"),
    ("POST", "/v1/join/exchange", {"code": "ABCD-EFGH-JKLM"}, "2D"),
    ("POST", "/v1/organisations/{o}/join/code", None, "2D"),
    ("GET", "/v1/organisations/{o}/connect-line", None, "2D"),
    ("GET", "/v1/organisations/{o}/onboarding/status", None, "2D"),
    ("POST", "/v1/demo/start", None, "2C"),
    ("GET", "/v1/demo/company", None, "2C"),
]


def _fill(value, o, g):
    if isinstance(value, str):
        return value.replace("{o}", o).replace("{g}", g)
    if isinstance(value, dict):
        return {k: _fill(v, o, g) for k, v in value.items()}
    return value


# The routes that still answer 501 (every other entry in STUBS was filled by its lane and is covered by that lane's own tests).
STILL_STUBS = {("GET", "/v1/organisations/{o}/notifications"), ("PUT", "/v1/organisations/{o}/notifications")}


async def test_every_stub_route_answers_501_in_plain_words(client):
    o = g = str(uuid.uuid4())
    still = [row for row in STUBS if (row[0], row[1]) in STILL_STUBS]
    assert len(still) == len(STILL_STUBS)
    for method, path, body, lane in still:
        r = await client.request(method, _fill(path, o, g), json=_fill(body, o, g) if body is not None else None)
        assert r.status_code == 501, (method, path, r.status_code, r.text)
        assert r.json() == {"detail": NOT_BUILT} and NOT_BUILT == "This part is not built yet.", (method, path)


def test_every_stub_is_in_the_published_contract_and_the_list_is_complete():
    import re

    paths = app.openapi()["paths"]
    shape = lambda p: re.sub(r"\{[^}]*\}", "{}", p)  # noqa: E731
    published = {(shape(p), m.upper()) for p, ops in paths.items() for m in ops}
    wanted = {(shape(path.replace("{o}", "{org_id}")), method) for method, path, _b, _l in STUBS}
    assert wanted <= published, wanted - published
    assert len(STUBS) == 40 and len(wanted) == 40
    tree_paths = {p for p in paths if p.startswith("/v1/organisations/{org_id}/tree")}
    assert "/v1/organisations/{org_id}/tree" in tree_paths and len(tree_paths) >= 4
