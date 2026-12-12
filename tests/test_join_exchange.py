"""The join code: made by a member or an admin, checked without using it, and swapped once for a private seat project and a key.

Real Postgres, made-up data. The seat project counts toward the person's group ONLY and no company screen can see it."""

import json
import re
import uuid

import pytest
from sqlalchemy import select, text

from agent_memory.models import Membership, OrgEvent, Project
from agent_memory.security import hash_key

from ._join_helpers import GOOD_CODE_WORDS, PEOPLE, mint, world
from ._teams_helpers import age_events, seed, sign_in


@pytest.fixture(autouse=True)
def _dev(monkeypatch):
    monkeypatch.setenv("DEV_LOGIN", "true")


async def seat_of(session, org, uid):
    return (await session.execute(text("SELECT project_id FROM projects WHERE owner_user_id = :u AND kind = 'seat' AND seat_org_id = :o"),
                                  {"u": uid, "o": org})).scalars().all()


async def test_the_exchange_makes_a_seat_project_that_counts_toward_the_group_only(client, session):
    org, ids, g = await world(client, session)
    code = await mint(client, org, "member")
    assert re.fullmatch(r"[A-HJ-NP-Z2-9]{4}(-[A-HJ-NP-Z2-9]{4}){2}", code)

    checked = await client.post("/v1/join/check", json={"code": code})
    assert checked.status_code == 200
    assert checked.json() == {"company_name": "Acme", "made_by_name": "you", "for_name": None, "min_group": 5}
    assert PEOPLE["member"] not in checked.text and ids["member"] not in checked.text  # never an email or a user id

    r = await client.post("/v1/join/exchange", json={"code": code, "device": {"platform": "win32", "tools": ["claude-code"]}})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["key"] == out["project_key"] and out["project_key"].startswith("th_live_")
    assert out["company_name"] == "Acme" and out["email"] == PEOPLE["member"] and out["notice_version"] == "company-notice-4"
    assert out["group_name"] == "Platform" and out["privacy_url"].endswith("/privacy")
    assert "Nobody sees them as yours" in out["consent_text"] and "Never what you type" in out["consent_text"]

    [pid] = await seat_of(session, org, uuid.UUID(ids["member"]))
    seat = await session.get(Project, pid)
    await session.refresh(seat)
    assert seat.kind == "seat" and seat.organisation_id is None and seat.owner_user_id == uuid.UUID(ids["member"])
    assert str(seat.contributes_to_team_id) == g["platform"]  # the member's group, and no other
    assert seat.api_key_hash == hash_key(out["project_key"])
    m = await session.get(Membership, (uuid.UUID(org), uuid.UUID(ids["member"])))
    await session.refresh(m)
    assert m.share_usage is True and m.counted_via_join_at is not None

    # its usage counts toward Platform and nowhere else, and the company's own project figures do not include it
    await seed(session, pid, n=4, tokens=100, cost=0.25)
    per_team = {str(t): int(n) for t, n in (await session.execute(text(
        "SELECT p.contributes_to_team_id, count(r.run_id) FROM projects p JOIN runs r ON r.project_id = p.project_id "
        "WHERE p.contributes_to_team_id IS NOT NULL GROUP BY 1"))).all()}
    assert per_team == {g["platform"]: 4}
    await sign_in(client, PEOPLE["owner"])
    overview = (await client.get(f"/v1/organisations/{org}/overview")).json()
    assert overview["totals"]["calls"] == 0 and overview["projects_shown"] == 0


async def test_the_exchange_records_the_consent_and_holds_the_group_for_seven_days(client, session):
    org, ids, g = await world(client, session)
    code = await mint(client, org, "member")
    key = (await client.post("/v1/join/exchange", json={"code": code})).json()["project_key"]
    [pid] = await seat_of(session, org, uuid.UUID(ids["member"]))
    events = (await session.execute(text("SELECT action, actor_user_id, detail FROM org_events WHERE org_id = :o ORDER BY at"), {"o": org})).all()
    consent = [e for e in events if e.action == "usage_counted_via_join"]
    assert len(consent) == 1 and consent[0].detail == {"notice_version": "company-notice-4", "group_id": g["platform"]}
    holds = [e for e in events if e.action == "team_membership_changed" and e.detail.get("team_id") == g["platform"]]
    assert holds and holds[-1].actor_user_id is None  # the hold event names the group and nobody who joined
    dump = json.dumps([[e.action, str(e.actor_user_id), e.detail] for e in events])
    assert pid not in dump and key not in dump and code not in dump  # audit holds labels and ids only: no seat id, no key, no code
    await sign_in(client, PEOPLE["owner"])
    trail = (await client.get(f"/v1/organisations/{org}/events")).text
    assert pid not in trail and key not in trail and code not in trail


async def test_a_code_works_once_and_the_second_use_says_so_in_plain_words(client, session):
    org, ids, _ = await world(client, session)
    code = await mint(client, org, "member")
    assert (await client.post("/v1/join/exchange", json={"code": code})).status_code == 200
    again = await client.post("/v1/join/exchange", json={"code": code})
    assert again.status_code == 409 and again.json() == {"error": "used", "detail": GOOD_CODE_WORDS}
    assert (await client.post("/v1/join/check", json={"code": code})).json()["error"] == "used"
    assert len(await seat_of(session, org, uuid.UUID(ids["member"]))) == 1


async def test_an_expired_withdrawn_or_unknown_code_is_refused_with_the_same_words(client, session):
    org, ids, _ = await world(client, session)
    old = await mint(client, org, "member")
    new = await mint(client, org, "member")  # the newer code replaces the older one
    r = await client.post("/v1/join/exchange", json={"code": old})
    assert r.status_code == 404 and r.json() == {"error": "invalid", "detail": GOOD_CODE_WORDS}
    await session.execute(text("UPDATE join_codes SET expires_at = now() - interval '1 minute' WHERE withdrawn_at IS NULL"))
    await session.commit()
    r = await client.post("/v1/join/exchange", json={"code": new})
    assert r.status_code == 410 and r.json() == {"error": "expired", "detail": GOOD_CODE_WORDS}
    r = await client.post("/v1/join/exchange", json={"code": "ZZZZ-ZZZZ-ZZZZ"})
    assert r.status_code == 404 and r.json()["detail"] == GOOD_CODE_WORDS
    assert not await seat_of(session, org, uuid.UUID(ids["member"]))


async def test_check_changes_nothing_and_the_code_still_works_after_it(client, session):
    org, ids, _ = await world(client, session)
    code = await mint(client, org, "member")
    before = (await session.execute(text("SELECT count(*) FROM org_events"))).scalar_one()
    await session.rollback()
    for _ in range(3):
        assert (await client.post("/v1/join/check", json={"code": code.lower().replace("-", " ")})).status_code == 200  # case and dashes do not matter
    assert (await session.execute(text("SELECT count(*) FROM org_events"))).scalar_one() == before
    assert (await session.execute(text("SELECT used_at IS NULL FROM join_codes"))).scalar_one() is True
    assert not await seat_of(session, org, uuid.UUID(ids["member"]))
    assert (await client.post("/v1/join/exchange", json={"code": code})).status_code == 200


async def test_only_the_hash_of_a_code_is_stored(client, session):
    org, ids, _ = await world(client, session)
    code = await mint(client, org, "member")
    row = (await session.execute(text("SELECT * FROM join_codes"))).mappings().one()
    assert code not in json.dumps({k: str(v) for k, v in row.items()}) and len(row["code_hash"]) == 64


async def test_a_person_who_left_or_was_removed_cannot_use_their_code(client, session):
    org, ids, _ = await world(client, session)
    code = await mint(client, org, "member")
    await sign_in(client, PEOPLE["owner"])
    assert (await client.delete(f"/v1/organisations/{org}/members/{ids['member']}")).status_code == 204
    r = await client.post("/v1/join/exchange", json={"code": code})
    assert r.status_code == 404 and r.json()["detail"] == GOOD_CODE_WORDS
    assert not await seat_of(session, org, uuid.UUID(ids["member"]))
    left = await mint(client, org, "sales")
    await sign_in(client, PEOPLE["sales"])
    assert (await client.post(f"/v1/organisations/{org}/leave")).status_code == 204
    assert (await client.post("/v1/join/exchange", json={"code": left})).status_code == 404


async def test_a_code_belongs_to_one_company_and_another_company_cannot_use_or_make_it(client, session):
    org, ids, _ = await world(client, session)
    code = await mint(client, org, "member")
    # a second company with its own owner: it cannot make a code for our member, or read our connect line
    await sign_in(client, "otherowner@example.com")
    other = (await client.post("/v1/organisations", json={"name": "Other Co"})).json()["org_id"]
    r = await client.post(f"/v1/organisations/{other}/join/code", json={"user_id": ids["member"]})
    assert r.status_code == 404
    assert (await client.post(f"/v1/organisations/{org}/join/code", json={})).status_code == 404  # not a member of Acme
    assert (await client.get(f"/v1/organisations/{org}/connect-line")).status_code == 404
    assert (await client.get(f"/v1/organisations/{org}/onboarding/status")).status_code == 404
    # the code itself carries its company: using it joins Acme only
    out = (await client.post("/v1/join/exchange", json={"code": code})).json()
    assert out["company_name"] == "Acme"
    assert len(await seat_of(session, org, uuid.UUID(ids["member"]))) == 1
    assert not await seat_of(session, other, uuid.UUID(ids["member"]))


async def test_joining_again_reuses_the_seat_project_and_replaces_its_key(client, session):
    org, ids, _ = await world(client, session)
    first = (await client.post("/v1/join/exchange", json={"code": await mint(client, org, "member")})).json()["project_key"]
    second = (await client.post("/v1/join/exchange", json={"code": await mint(client, org, "member")})).json()["project_key"]
    assert first != second
    [pid] = await seat_of(session, org, uuid.UUID(ids["member"]))
    seat = await session.get(Project, pid)
    await session.refresh(seat)
    assert seat.api_key_hash == hash_key(second) != hash_key(first)  # the old key stops working


async def test_an_admin_makes_a_code_for_a_person_and_names_the_group_it_counts_toward(client, session):
    org, ids, g = await world(client, session)
    code = await mint(client, org, "admin", user_id=ids["member"], group_id=g["sales"])
    checked = (await client.post("/v1/join/check", json={"code": code})).json()
    assert checked["company_name"] == "Acme" and checked["made_by_name"] != "you"
    out = (await client.post("/v1/join/exchange", json={"code": code})).json()
    assert out["group_name"] == "Sales"
    [pid] = await seat_of(session, org, uuid.UUID(ids["member"]))
    seat = await session.get(Project, pid)
    await session.refresh(seat)
    assert str(seat.contributes_to_team_id) == g["sales"]
    m = await session.get(Membership, (uuid.UUID(org), uuid.UUID(ids["member"])))
    await session.refresh(m)
    assert str(m.team_id) == g["sales"]
    held = {d["team_id"] for d in (await session.execute(text("SELECT detail FROM org_events WHERE action = 'team_membership_changed'"))).scalars().all()}
    assert {g["platform"], g["sales"]} <= held  # the group left and the group joined both enter the hold
    made = (await session.execute(select(OrgEvent).where(OrgEvent.action == "join_code_created"))).scalars().all()
    assert len(made) == 1 and code not in json.dumps(made[0].detail)


async def test_a_member_cannot_choose_their_own_group(client, session):
    org, ids, g = await world(client, session)
    await sign_in(client, PEOPLE["member"])
    r = await client.post(f"/v1/organisations/{org}/join/code", json={"group_id": g["sales"]})
    assert r.status_code == 403


async def test_no_company_screen_returns_the_seat_project_or_its_numbers(client, session):
    org, ids, g = await world(client, session)
    code = await mint(client, org, "member")
    out = (await client.post("/v1/join/exchange", json={"code": code})).json()
    [pid] = await seat_of(session, org, uuid.UUID(ids["member"]))
    await seed(session, pid, n=2)
    await age_events(session)
    base = f"/v1/organisations/{org}"
    paths = ["/members", "/invites", "/events", "/overview", "/savings", "/teams", "/teams/usage", "/tree", "/onboarding/status", "/connect-line",
             "/keys-to-review", "/privacy", f"/teams/{g['platform']}/sizing"]
    for who in ("owner", "admin", "manager", "viewer"):
        await sign_in(client, PEOPLE[who])
        for p in paths:
            r = await client.get(base + p)
            assert pid not in r.text and out["project_key"] not in r.text and "seat-" not in r.text and "seat_org" not in r.text, (who, p)
        assert pid not in (await client.get("/v1/projects")).text  # another person's seat is in nobody else's project list
        assert (await client.get(f"/v1/projects/{pid}")).status_code in (403, 404)
