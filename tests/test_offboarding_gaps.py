"""Offboarding gaps: account deletion keeps anonymous totals, open invites are withdrawn, old invites cannot bring a removed
person back, and company keys they could have seen are listed for review (names only, never a key)."""

import pytest
from sqlalchemy import text

from ._teams_helpers import company, counting_member, make_team, seed, sign_in

SECRET = "PRIVATE WORDS OF THE LEAVER"


@pytest.fixture(autouse=True)
def _dev(monkeypatch):
    monkeypatch.setenv("DEV_LOGIN", "true")


async def _archive(session, team):
    return tuple((await session.execute(text("SELECT coalesce(sum(requests),0), coalesce(sum(tokens),0) FROM team_usage_archive "
                                             "WHERE team_id = :t"), {"t": team})).one())


async def _open_invite(client, org, email):
    await sign_in(client, "owner@example.com")
    r = await client.post(f"/v1/organisations/{org}/invites", json={"email": email, "role": "member"})
    assert r.status_code == 201, r.text
    return r.json()["token"]


async def _invites(client, org):
    await sign_in(client, "owner@example.com")
    return {(i["email"], i["state"]) for i in (await client.get(f"/v1/organisations/{org}/invites")).json()}


async def _events(client, org):
    await sign_in(client, "owner@example.com")
    return (await client.get(f"/v1/organisations/{org}/events")).json()


async def _delete_me(client, email):
    await sign_in(client, email)
    return await client.delete("/v1/me", params={"confirm": email})


async def test_deleting_an_account_archives_anonymous_totals_and_withdraws_invites(client, session):
    org = await company(client)
    other = await company(client, "Other Co")
    team = await make_team(client, org)
    uid, pid = await counting_member(client, org, "leaver@example.com", team)
    await seed(session, pid, n=3, tokens=100, cost=0.5)
    await session.execute(text("UPDATE runs SET prompt = :s WHERE project_id = :p"), {"s": SECRET, "p": pid})
    await session.commit()
    # an open invite for the same address in the same company, one for someone else, and one in another company
    await _open_invite(client, org, "leaver@example.com")
    await _open_invite(client, org, "someone@example.com")
    await _open_invite(client, other, "leaver@example.com")
    assert (await _delete_me(client, "leaver@example.com")).status_code == 204
    assert await _archive(session, team) == (3, 300)
    cols = {r[0] for r in (await session.execute(text("SELECT column_name FROM information_schema.columns WHERE table_name = 'team_usage_archive'"))).all()}
    assert "email" not in cols and "user_id" not in cols
    states = await _invites(client, org)
    assert ("leaver@example.com", "withdrawn") in states and ("leaver@example.com", "pending") not in states
    assert ("someone@example.com", "pending") in states
    assert ("leaver@example.com", "pending") in await _invites(client, other)  # another company: untouched
    events = await _events(client, org)
    assert any(e["action"] == "invite_withdrawn" and e["detail"]["reason"] == "account_deleted" for e in events)
    assert SECRET not in str(events) and "leaver@example.com" not in str(
        [e["detail"] for e in events])  # labels and ids only


async def test_deleting_twice_does_not_double_count(client, session):
    org = await company(client)
    team = await make_team(client, org)
    uid, pid = await counting_member(client, org, "leaver@example.com", team)
    await seed(session, pid, n=2, tokens=50, cost=0.1)
    assert (await _delete_me(client, "leaver@example.com")).status_code == 204
    assert await _archive(session, team) == (2, 100)
    await sign_in(client, "owner@example.com")
    await client.post(f"/v1/organisations/{org}/members/{uid}/departure", json={"space": "anonymous_totals", "rotate_keys": True})
    assert await _archive(session, team) == (2, 100)


async def test_removal_withdraws_open_invites_for_that_address_only(client, session):
    org = await company(client)
    other = await company(client, "Other Co")
    team = await make_team(client, org)
    uid, _ = await counting_member(client, org, "gone@example.com", team)
    await _open_invite(client, org, "gone@example.com")
    await _open_invite(client, org, "stay@example.com")
    await _open_invite(client, other, "gone@example.com")
    await sign_in(client, "owner@example.com")
    assert (await client.delete(f"/v1/organisations/{org}/members/{uid}")).status_code == 204
    states = await _invites(client, org)
    assert ("gone@example.com", "withdrawn") in states and ("gone@example.com", "pending") not in states
    assert ("stay@example.com", "pending") in states
    assert ("gone@example.com", "pending") in await _invites(client, other)
    assert any(e["action"] == "invite_withdrawn" and e["detail"]["reason"] == "removed" for e in await _events(client, org))


async def test_leaving_withdraws_open_invites(client, session):
    org = await company(client)
    team = await make_team(client, org)
    uid, _ = await counting_member(client, org, "leaver@example.com", team)
    await _open_invite(client, org, "leaver@example.com")
    await sign_in(client, "leaver@example.com")
    assert (await client.post(f"/v1/organisations/{org}/leave")).status_code == 204
    states = await _invites(client, org)
    assert ("leaver@example.com", "withdrawn") in states and ("leaver@example.com", "pending") not in states


async def test_a_removed_person_cannot_come_back_with_an_old_invite(client, session):
    org = await company(client)
    team = await make_team(client, org)
    uid, _ = await counting_member(client, org, "gone@example.com", team)
    token = await _open_invite(client, org, "gone@example.com")
    await sign_in(client, "owner@example.com")
    await client.delete(f"/v1/organisations/{org}/members/{uid}")
    # even if the old invite were still open (as before this fix), the acceptance path refuses it
    await session.execute(text("UPDATE org_invites SET revoked_at = NULL WHERE org_id = :o"), {"o": org})
    await session.commit()
    await sign_in(client, "gone@example.com")
    assert (await client.post("/v1/invites/accept", json={"token": token})).status_code == 404
    # a brand-new invite made after the removal works
    new = await _open_invite(client, org, "gone@example.com")
    await sign_in(client, "gone@example.com")
    assert (await client.post("/v1/invites/accept", json={"token": new})).status_code == 200


async def test_someone_who_left_can_still_use_a_new_invite(client, session):
    org = await company(client)
    team = await make_team(client, org)
    await counting_member(client, org, "leaver@example.com", team)
    await sign_in(client, "leaver@example.com")
    await client.post(f"/v1/organisations/{org}/leave")
    new = await _open_invite(client, org, "leaver@example.com")
    await sign_in(client, "leaver@example.com")
    assert (await client.post("/v1/invites/accept", json={"token": new})).status_code == 200


async def test_keys_to_review_lists_names_and_ids_never_keys(client, session):
    org = await company(client)
    other = await company(client, "Other Co")
    await sign_in(client, "owner@example.com")
    made = (await client.post("/v1/projects", json={"name": "Support bot", "organisation_id": org})).json()
    key = made["api_key"]
    pid = made["project"]["project_id"]
    other_made = (await client.post("/v1/projects", json={"name": "Elsewhere", "organisation_id": other})).json()
    await sign_in(client, "owner@example.com")
    token = (await client.post(f"/v1/organisations/{org}/invites", json={"email": "gone@example.com", "role": "admin"})).json()["token"]
    await sign_in(client, "gone@example.com")
    await client.post("/v1/invites/accept", json={"token": token})
    uid = (await client.get("/v1/me")).json()["user_id"]
    await sign_in(client, "owner@example.com")
    assert (await client.get(f"/v1/organisations/{org}/keys-to-review")).json() == []
    await client.delete(f"/v1/organisations/{org}/members/{uid}")
    r = await client.get(f"/v1/organisations/{org}/keys-to-review")
    assert r.status_code == 200
    [item] = r.json()
    assert item["reason"] == "removed" and item["projects"] == [{"project_id": pid, "name": "Support bot"}]
    assert key not in r.text and other_made["project"]["project_id"] not in r.text
    assert key not in str(await _events(client, org))
    # the other company sees nothing
    assert (await client.get(f"/v1/organisations/{other}/keys-to-review")).json() == []
    # nothing was replaced silently, and replacing the key clears the item
    assert (await client.post(f"/v1/projects/{pid}/key")).status_code == 200
    assert (await client.get(f"/v1/organisations/{org}/keys-to-review")).json() == []


async def test_keys_to_review_is_for_admins_only(client, session):
    org = await company(client)
    team = await make_team(client, org)
    await counting_member(client, org, "plain@example.com", team)
    await sign_in(client, "plain@example.com")
    assert (await client.get(f"/v1/organisations/{org}/keys-to-review")).status_code == 403
