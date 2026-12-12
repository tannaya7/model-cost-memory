"""Bulk invites (a dry run first, plain per-row answers), the 200-invite limit, the lost-link fix and the look-only invite check."""

import re

import pytest
from sqlalchemy import text

from agent_memory.auth.orgs import GENERIC_INVITE, MAX_PENDING_INVITES

from ._join_helpers import PEOPLE, world
from ._teams_helpers import sign_in


@pytest.fixture(autouse=True)
def _dev(monkeypatch):
    monkeypatch.setenv("DEV_LOGIN", "true")


def bulk(org, dry=True):
    return f"/v1/organisations/{org}/invites/bulk" + ("?dry_run=true" if dry else "")


async def counts(session):
    await session.rollback()
    return ((await session.execute(text("SELECT count(*) FROM org_invites"))).scalar_one(),
            (await session.execute(text("SELECT count(*) FROM org_events WHERE action = 'invite_created'"))).scalar_one())


async def test_the_limit_is_200(client, session):
    assert MAX_PENDING_INVITES == 200


async def test_a_dry_run_reports_every_row_in_plain_words_and_saves_nothing(client, session):
    org, ids, g = await world(client, session)
    await sign_in(client, PEOPLE["owner"])
    await client.post(f"/v1/organisations/{org}/invites", json={"email": "waiting@example.com", "role": "member"})
    before = await counts(session)
    rows = [{"email": "fresh@example.com", "group_id": g["sales"]},               # 1 fine
            {"email": "not an email"},                                            # 2 typo
            {"email": PEOPLE["member"]},                                          # 3 already in the company
            {"email": "Waiting@Example.com"},                                     # 4 already has an invite (case does not matter)
            {"email": "fresh@example.com"},                                       # 5 twice in the list
            {"email": "elsewhere@example.com", "group_id": "00000000-0000-0000-0000-000000000009"},  # 6 no such group
            {"email": "viewer2@example.com", "role": "viewer", "group_id": g["platform"]}]            # 7 fine
    r = await client.post(bulk(org), json={"rows": rows})
    assert r.status_code == 200 and r.json()["dry_run"] is True
    res = r.json()["results"]
    assert [x["row"] for x in res] == [1, 2, 3, 4, 5, 6, 7]
    assert [x["result"] for x in res] == ["invited", "bad_email", "already_member", "already_invited", "already_invited", "no_such_group", "invited"]
    assert all(x["invite_id"] is None for x in res)
    assert "would be invited" in res[0]["message"] and "typos" in res[1]["message"] and "already in the company" in res[2]["message"]
    assert "more than once" in res[4]["message"]
    for x in res:
        assert not re.search(r"\b(dry|token|hash|null|uuid|exception|traceback)\b", x["message"], re.I)
    assert await counts(session) == before  # nothing was saved, no audit event written


async def test_an_admin_cannot_invite_an_admin_and_nobody_goes_above_their_own_role(client, session):
    org, ids, g = await world(client, session)
    await sign_in(client, PEOPLE["admin"])
    r = await client.post(bulk(org), json={"rows": [{"email": "a1@example.com", "role": "admin"}, {"email": "m1@example.com"}]})
    assert [x["result"] for x in r.json()["results"]] == ["not_allowed", "invited"]
    assert "Only an owner" in r.json()["results"][0]["message"]
    await sign_in(client, PEOPLE["owner"])
    ok = await client.post(bulk(org), json={"rows": [{"email": "a1@example.com", "role": "admin"}]})
    assert ok.json()["results"][0]["result"] == "invited"


async def test_a_manager_invites_only_into_their_own_part_as_member_or_viewer(client, session):
    org, ids, g = await world(client, session)
    await sign_in(client, PEOPLE["manager"])
    r = await client.post(bulk(org), json={"rows": [
        {"email": "x1@example.com", "group_id": g["platform"]},   # inside
        {"email": "x2@example.com"},                              # no group given: their own group
        {"email": "x3@example.com", "group_id": g["sales"]},      # outside: looks like it does not exist
        {"email": "x4@example.com", "role": "admin", "group_id": g["platform"]}]})
    assert [x["result"] for x in r.json()["results"]] == ["invited", "invited", "no_such_group", "not_allowed"]
    made = await client.post(bulk(org, dry=False), json={"rows": [{"email": "x2@example.com"}]})
    [row] = made.json()["results"]
    await sign_in(client, PEOPLE["owner"])
    listed = {i["invite_id"]: i for i in (await client.get(f"/v1/organisations/{org}/invites")).json()}
    assert row["invite_id"] in listed
    team = (await session.execute(text("SELECT team_id::text FROM org_invites WHERE invite_id = :i"), {"i": row["invite_id"]})).scalar_one()
    assert team == g["tech"]  # no group given: it went to the manager's own group


async def test_a_real_run_makes_the_invites_and_their_links_work(client, session):
    org, ids, g = await world(client, session)
    await sign_in(client, PEOPLE["owner"])
    r = await client.post(bulk(org, dry=False), json={"rows": [{"email": "new1@example.com", "group_id": g["sales"]}, {"email": "bad"}]})
    assert r.status_code == 200 and r.json()["dry_run"] is False
    a, b = r.json()["results"]
    assert a["result"] == "invited" and a["invite_id"] and b["result"] == "bad_email" and b["invite_id"] is None
    link = (await client.get(f"/v1/organisations/{org}/invites/{a['invite_id']}/link")).json()["link"]
    token = link.rsplit("/", 1)[1]
    assert link.startswith("/join/") and (await client.post("/v1/invites/accept", json={"token": token})).status_code == 403  # wrong person
    await sign_in(client, "new1@example.com")
    assert (await client.post("/v1/invites/accept", json={"token": token})).status_code == 200
    me = (await client.get("/v1/me")).json()["user_id"]
    team = (await session.execute(text("SELECT team_id::text FROM memberships WHERE user_id = :u"), {"u": me})).scalar_one()
    assert team == g["sales"]
    audit = (await session.execute(text("SELECT detail FROM org_events WHERE action = 'invite_created' AND detail ? 'bulk'"))).scalars().all()
    assert len(audit) == 1 and "new1@example.com" not in str(audit)  # labels and ids only


async def test_over_the_limit_rows_say_so_and_the_rest_are_still_made(client, session):
    org, ids, g = await world(client, session)
    await session.execute(text(
        "INSERT INTO org_invites (org_id, email, role, token_hash, expires_at) "
        "SELECT :o, 'old' || n || '@example.com', 'member', 'hash' || n, now() + interval '3 days' FROM generate_series(1, :n) n"),
        {"o": org, "n": MAX_PENDING_INVITES - 2})
    await session.commit()
    await sign_in(client, PEOPLE["owner"])
    rows = [{"email": f"n{i}@example.com"} for i in range(4)]
    res = (await client.post(bulk(org), json={"rows": rows})).json()["results"]
    assert [x["result"] for x in res] == ["invited", "invited", "limit_reached", "limit_reached"]
    assert "200 open invites" in res[2]["message"]
    real = (await client.post(bulk(org, dry=False), json={"rows": rows})).json()["results"]
    assert [x["result"] for x in real] == ["invited", "invited", "limit_reached", "limit_reached"]
    again = await client.post(f"/v1/organisations/{org}/invites", json={"email": "one-more@example.com", "role": "member"})
    assert again.status_code == 409 and "200 open invites" in again.json()["detail"]  # the single invite route obeys the same limit
    # expired and withdrawn invites do not count
    await session.execute(text("UPDATE org_invites SET revoked_at = now() WHERE email LIKE 'old1%'"))
    await session.commit()
    assert (await client.post(f"/v1/organisations/{org}/invites", json={"email": "one-more@example.com", "role": "member"})).status_code == 201


async def test_more_than_200_rows_or_none_is_refused(client, session):
    org, ids, g = await world(client, session)
    await sign_in(client, PEOPLE["owner"])
    assert (await client.post(bulk(org), json={"rows": [{"email": f"r{i}@example.com"} for i in range(201)]})).status_code == 422
    assert (await client.post(bulk(org), json={"rows": []})).status_code == 422


async def test_an_old_invite_link_can_be_replaced_and_the_old_one_stops_working(client, session):
    org, ids, g = await world(client, session)
    await sign_in(client, PEOPLE["owner"])
    created = (await client.post(f"/v1/organisations/{org}/invites", json={"email": "lost@example.com", "role": "member", "team_id": g["sales"]})).json()
    iid, first = created["invite"]["invite_id"], created["link"]
    shown = (await client.get(f"/v1/organisations/{org}/invites/{iid}/link")).json()
    assert shown["link"] == first  # "Copy link" always works for an invite made now
    fresh = (await client.post(f"/v1/organisations/{org}/invites/{iid}/refresh")).json()
    assert fresh["link"] != first and fresh["link"].startswith("/join/") and fresh["expires_at"]
    assert (await client.get(f"/v1/organisations/{org}/invites/{iid}/link")).json()["link"] == fresh["link"]
    old_token, new_token = first.rsplit("/", 1)[1], fresh["link"].rsplit("/", 1)[1]
    assert (await client.get(f"/v1/invites/{old_token}/check")).json() == {"ok": False, "company_name": None, "group_name": None, "message": GENERIC_INVITE}
    await sign_in(client, "lost@example.com")
    assert (await client.post("/v1/invites/accept", json={"token": old_token})).status_code == 404
    assert (await client.post("/v1/invites/accept", json={"token": new_token})).status_code == 200
    await sign_in(client, PEOPLE["owner"])
    actions = [e["action"] for e in (await client.get(f"/v1/organisations/{org}/events")).json()]
    assert "invite_link_refreshed" in actions and "invite_link_viewed" in actions
    assert new_token not in (await client.get(f"/v1/organisations/{org}/events")).text
    # a used invite has no link to show or replace
    assert (await client.get(f"/v1/organisations/{org}/invites/{iid}/link")).status_code == 404
    assert (await client.post(f"/v1/organisations/{org}/invites/{iid}/refresh")).status_code == 409


async def test_an_invite_made_before_this_step_cannot_show_its_link_but_can_get_a_new_one(client, session):
    org, ids, g = await world(client, session)
    await sign_in(client, PEOPLE["owner"])
    iid = (await client.post(f"/v1/organisations/{org}/invites", json={"email": "older@example.com", "role": "member"})).json()["invite"]["invite_id"]
    await session.execute(text("UPDATE org_invites SET token_enc = NULL WHERE invite_id = :i"), {"i": iid})
    await session.commit()
    assert (await client.get(f"/v1/organisations/{org}/invites/{iid}/link")).json()["link"] is None
    assert (await client.post(f"/v1/organisations/{org}/invites/{iid}/refresh")).json()["link"].startswith("/join/")


async def test_a_withdrawn_invite_cannot_be_refreshed_and_an_expired_one_can(client, session):
    org, ids, g = await world(client, session)
    await sign_in(client, PEOPLE["owner"])
    a = (await client.post(f"/v1/organisations/{org}/invites", json={"email": "gone@example.com", "role": "member"})).json()["invite"]["invite_id"]
    b = (await client.post(f"/v1/organisations/{org}/invites", json={"email": "late@example.com", "role": "member"})).json()["invite"]["invite_id"]
    assert (await client.delete(f"/v1/organisations/{org}/invites/{a}")).status_code == 204
    assert (await client.post(f"/v1/organisations/{org}/invites/{a}/refresh")).status_code == 409
    await session.execute(text("UPDATE org_invites SET expires_at = now() - interval '1 day' WHERE invite_id = :i"), {"i": b})
    await session.commit()
    assert (await client.get(f"/v1/organisations/{org}/invites/{b}/link")).json()["link"] is None  # an expired link is not shown
    assert (await client.post(f"/v1/organisations/{org}/invites/{b}/refresh")).status_code == 200


async def test_the_invite_check_looks_only_and_gives_plain_answers(client, session):
    org, ids, g = await world(client, session)
    await sign_in(client, PEOPLE["owner"])
    made = (await client.post(f"/v1/organisations/{org}/invites", json={"email": "ana@example.com", "role": "member", "team_id": g["sales"]})).json()
    token = made["token"]
    await client.post("/auth/logout")
    before = await counts(session)
    good = (await client.get(f"/v1/invites/{token}/check")).json()  # nobody signed in is fine
    assert good == {"ok": True, "company_name": "Acme", "group_name": "Sales", "message": "You are invited to join Acme in Sales."}
    assert await counts(session) == before
    assert (await session.execute(text("SELECT used_at IS NULL AND revoked_at IS NULL FROM org_invites WHERE email = 'ana@example.com'"))).scalar_one()
    unknown = (await client.get("/v1/invites/not-a-real-token/check")).json()
    assert unknown == {"ok": False, "company_name": None, "group_name": None, "message": GENERIC_INVITE}
    await sign_in(client, "bo@example.com")
    wrong = (await client.get(f"/v1/invites/{token}/check")).json()
    assert wrong["ok"] is False and "ana@example.com" in wrong["message"] and "bo@example.com" in wrong["message"]
    await sign_in(client, "ana@example.com")
    assert (await client.get(f"/v1/invites/{token}/check")).json()["ok"] is True
    assert (await client.post("/v1/invites/accept", json={"token": token})).status_code == 200
    assert (await client.get(f"/v1/invites/{token}/check")).json()["message"] == "This link has already been used."
    await sign_in(client, PEOPLE["owner"])
    old = (await client.post(f"/v1/organisations/{org}/invites", json={"email": "slow@example.com", "role": "member"})).json()["token"]
    await session.execute(text("UPDATE org_invites SET expires_at = now() - interval '1 day' WHERE email = 'slow@example.com'"))
    await session.commit()
    assert (await client.get(f"/v1/invites/{old}/check")).json()["message"] == "This link has expired. Ask your admin for a new one."


async def test_a_link_made_before_the_person_was_removed_stays_refused(client, session):
    """Wave 0: an old invite cannot bring a removed person back; the look-only check says the same plain thing as accepting."""
    org, ids, g = await world(client, session)
    await sign_in(client, PEOPLE["owner"])
    stale = (await client.post(f"/v1/organisations/{org}/invites", json={"email": PEOPLE["sales"], "role": "member"})).json()["token"]
    assert (await client.delete(f"/v1/organisations/{org}/members/{ids['sales']}")).status_code == 204
    await sign_in(client, PEOPLE["sales"])
    assert (await client.get(f"/v1/invites/{stale}/check")).json()["message"] == GENERIC_INVITE
    assert (await client.post("/v1/invites/accept", json={"token": stale})).status_code == 404
