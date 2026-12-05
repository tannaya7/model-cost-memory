"""Who may make join codes, fix lost invite links, bulk invite and read onboarding status: owner, admin, manager (in and out of their part),
member, viewer, a stranger (signed in, in no company) and nobody signed in."""

import uuid

import pytest

from ._join_helpers import PEOPLE, world
from ._teams_helpers import sign_in


@pytest.fixture(autouse=True)
def _dev(monkeypatch):
    monkeypatch.setenv("DEV_LOGIN", "true")


async def _invite(client, org, email, group, role="member"):
    await sign_in(client, PEOPLE["owner"])
    r = await client.post(f"/v1/organisations/{org}/invites", json={"email": email, "role": role, "team_id": group})
    assert r.status_code == 201, r.text
    return r.json()["invite"]["invite_id"]


async def test_everyone_can_make_their_own_code_and_a_stranger_cannot(client, session):
    org, ids, g = await world(client, session)
    for who in ("owner", "admin", "manager", "member", "viewer"):
        await sign_in(client, PEOPLE[who])
        r = await client.post(f"/v1/organisations/{org}/join/code")
        assert r.status_code == 201, who
        assert r.json()["command"].startswith("npx tokenheron join ") and r.json()["code"] in r.json()["command"]
        line = await client.get(f"/v1/organisations/{org}/connect-line")
        assert line.status_code == 200 and "tokenheron join" in line.json()["command"]
    await sign_in(client, PEOPLE["stranger"])
    assert (await client.post(f"/v1/organisations/{org}/join/code")).status_code == 404
    assert (await client.get(f"/v1/organisations/{org}/connect-line")).status_code == 404
    await client.post("/auth/logout")
    assert (await client.post(f"/v1/organisations/{org}/join/code")).status_code == 401


@pytest.mark.parametrize("who,target,expected", [
    ("owner", "member", 201), ("owner", "admin", 201), ("owner", "sales", 201),
    ("admin", "member", 201), ("admin", "sales", 201), ("admin", "owner", 403), ("admin", "viewer", 201),
    ("manager", "member", 201),    # inside their part (Tech > Platform)
    ("manager", "viewer", 201),
    ("manager", "sales", 404),     # outside their part: the answer does not say the person exists
    ("manager", "admin", 404),     # an admin has no group, so is outside any manager's part
    ("member", "viewer", 403), ("viewer", "member", 403), ("stranger", "member", 404),
])
async def test_making_a_code_for_someone_else(client, session, who, target, expected):
    org, ids, g = await world(client, session)
    await sign_in(client, PEOPLE[who])
    r = await client.post(f"/v1/organisations/{org}/join/code", json={"user_id": ids[target]})
    assert r.status_code == expected, r.text


async def test_a_manager_can_only_aim_a_code_into_their_own_part(client, session):
    org, ids, g = await world(client, session)
    await sign_in(client, PEOPLE["manager"])
    inside = await client.post(f"/v1/organisations/{org}/join/code", json={"user_id": ids["member"], "group_id": g["platform"]})
    assert inside.status_code == 201
    outside = await client.post(f"/v1/organisations/{org}/join/code", json={"user_id": ids["member"], "group_id": g["sales"]})
    assert outside.status_code == 404
    nowhere = await client.post(f"/v1/organisations/{org}/join/code", json={"user_id": ids["member"], "group_id": str(uuid.uuid4())})
    assert nowhere.status_code == 404


@pytest.mark.parametrize("who,expected", [("owner", 200), ("admin", 200), ("manager", 200), ("member", 403), ("viewer", 403), ("stranger", 404)])
async def test_onboarding_status_and_bulk_invites_are_for_people_who_invite(client, session, who, expected):
    org, ids, g = await world(client, session)
    await sign_in(client, PEOPLE[who])
    assert (await client.get(f"/v1/organisations/{org}/onboarding/status")).status_code == expected
    r = await client.post(f"/v1/organisations/{org}/invites/bulk?dry_run=true", json={"rows": [{"email": "new1@example.com", "group_id": g["platform"]}]})
    assert r.status_code == expected, r.text
    await client.post("/auth/logout")
    assert (await client.get(f"/v1/organisations/{org}/onboarding/status")).status_code == 401


async def test_a_manager_sees_only_their_own_part_of_the_onboarding_status(client, session):
    org, ids, g = await world(client, session)
    await sign_in(client, PEOPLE["owner"])
    everyone = (await client.get(f"/v1/organisations/{org}/onboarding/status")).json()["groups"]
    assert {x["group_name"] for x in everyone} == {"Tech", "Platform", "Sales"}
    await sign_in(client, PEOPLE["manager"])
    mine = (await client.get(f"/v1/organisations/{org}/onboarding/status")).json()["groups"]
    assert {x["group_name"] for x in mine} == {"Tech", "Platform"} and g["sales"] not in str(mine)


async def test_onboarding_status_is_words_only_and_follows_the_funnel(client, session):
    org, ids, g = await world(client, session)
    await sign_in(client, PEOPLE["owner"])
    first = (await client.get(f"/v1/organisations/{org}/onboarding/status")).json()["groups"]
    sales = {x["group_name"]: x for x in first}["Sales"]
    assert set(sales) == {"group_id", "group_name", "invited", "joined", "connected"}
    assert sales["joined"] == "all" and sales["connected"] == "none"  # one member, nobody has sent a first call yet
    # a waiting invite makes joined "some"; a first call from the member's seat makes connected "all" for a one-person group
    await _invite(client, org, "waiting@example.com", g["sales"])
    r = (await client.get(f"/v1/organisations/{org}/onboarding/status")).json()["groups"]
    assert {x["group_name"]: x for x in r}["Sales"]["joined"] == "some"
    assert {x["group_name"]: x for x in r}["Sales"]["invited"] == "all"
    text = str(r)
    assert PEOPLE["sales"] not in text and ids["sales"] not in text and "waiting@example.com" not in text  # no name, no address, no count


async def test_the_lost_link_fix_is_for_people_who_invite_and_a_manager_stays_in_their_part(client, session):
    org, ids, g = await world(client, session)
    inside = await _invite(client, org, "in@example.com", g["platform"])
    outside = await _invite(client, org, "out@example.com", g["sales"])
    for who, expected_in, expected_out in (("owner", 200, 200), ("admin", 200, 200), ("manager", 200, 404), ("member", 403, 403),
                                           ("viewer", 403, 403), ("stranger", 404, 404)):
        await sign_in(client, PEOPLE[who])
        for verb in ("get", "post"):
            path = {"get": "link", "post": "refresh"}[verb]
            a = await getattr(client, verb)(f"/v1/organisations/{org}/invites/{inside}/{path}")
            b = await getattr(client, verb)(f"/v1/organisations/{org}/invites/{outside}/{path}")
            assert (a.status_code, b.status_code) == (expected_in, expected_out), (who, verb, a.text, b.text)
    await client.post("/auth/logout")
    assert (await client.get(f"/v1/organisations/{org}/invites/{inside}/link")).status_code == 401
