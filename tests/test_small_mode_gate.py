"""Small company mode: who may ask, the floor of 3, the wait until everyone accepted the new notice, grace days, the audit trail, other
companies untouched, and no names in any answer. Real Postgres, made-up people."""

import json

import pytest
from sqlalchemy import text

from agent_memory.auth.privacy import NOTICE_VERSION

from ._portal_helpers import PEOPLE, sign_in, world

SMALL_VERSION = NOTICE_VERSION + "-small"


@pytest.fixture(autouse=True)
def _dev(monkeypatch):
    monkeypatch.setenv("DEV_LOGIN", "true")


EVERYONE = ["owner@example.com", *PEOPLE.values()]  # the five active members of the test company


async def put(client, w, **body):
    await sign_in(client, "owner@example.com")
    return await client.put(f"{w['base']}/privacy", json=body)


async def get(client, w, who="owner@example.com"):
    await sign_in(client, who)
    r = await client.get(f"{w['base']}/privacy")
    assert r.status_code == 200, r.text
    return r.json()


async def accept(client, w, who, version=SMALL_VERSION):
    await sign_in(client, who)
    return await client.post(f"{w['base']}/notice/ack", json={"version": version})


async def accept_all(client, w, whom=EVERYONE):
    for who in whom:
        assert (await accept(client, w, who)).status_code == 200


async def org_row(session, w):
    return (await session.execute(text("SELECT privacy_mode, min_group, small_mode_activated_at FROM organisations WHERE org_id = :o"), {"o": w["org"]})).one()


async def test_everyone_can_read_the_mode_but_only_admins_see_the_count_and_strangers_see_nothing(client, session):
    w = await world(client, session)
    owner = await get(client, w)
    assert owner["mode"] == "protected" and owner["min_group"] == 5 and owner["reaccept_needed"] is False
    assert "Protected groups" in owner["explanation"] and "5 or more people" in owner["explanation"]
    assert (await get(client, w, "member@example.com"))["mode"] == "protected"
    await sign_in(client, "stranger@example.com")
    assert (await client.get(f"{w['base']}/privacy")).status_code == 404
    assert (await client.put(f"{w['base']}/privacy", json={"mode": "small"})).status_code == 404


async def test_only_the_owner_may_change_the_mode(client, session):
    w = await world(client, session)
    for who in ("admin@example.com", "manager@example.com", "member@example.com", "viewer@example.com"):
        await sign_in(client, who)
        assert (await client.put(f"{w['base']}/privacy", json={"mode": "small"})).status_code == 403, who
    await sign_in(client, "stranger@example.com")
    assert (await client.put(f"{w['base']}/privacy", json={"mode": "small"})).status_code == 404
    assert (await org_row(session, w))[:2] == ("protected", 5)
    assert await session.scalar(text("SELECT count(*) FROM org_privacy_changes")) == 0


async def test_the_floor_of_three_cannot_be_crossed(client, session):
    w = await world(client, session)
    for k in (0, 1, 2, -3, 6):
        assert (await put(client, w, mode="small", min_group=k)).status_code == 422, k
    r = await put(client, w, mode="protected", min_group=3)
    assert r.status_code == 400 and "Small company mode" in r.json()["detail"]
    assert (await put(client, w, mode="small", grace_days=15)).status_code == 422
    assert await session.scalar(text("SELECT count(*) FROM org_privacy_changes")) == 0
    assert (await put(client, w, mode="small", min_group=3)).status_code == 200


async def test_the_change_waits_until_every_active_member_accepted_and_analytics_keep_the_stricter_mode(client, session):
    w = await world(client, session)
    r = await put(client, w, mode="small")
    assert r.status_code == 200
    out = r.json()
    assert out["mode"] == "protected" and out["min_group"] == 5 and out["reaccept_needed"] is True
    assert out["pending_mode"] == "small" and out["pending_min_group"] == 3 and out["still_to_accept"] == 5
    assert out["notice_version"] == SMALL_VERSION and "stricter Protected groups settings stay" in out["pending_note"]
    await accept_all(client, w, EVERYONE[:4])
    out = await get(client, w)
    assert out["still_to_accept"] == 1 and out["mode"] == "protected"
    assert (await org_row(session, w))[:2] == ("protected", 5)
    assert (await get(client, w, "member@example.com"))["still_to_accept"] is None  # counts are for admins only
    assert (await accept(client, w, EVERYONE[4])).status_code == 200
    out = await get(client, w)
    assert out["mode"] == "small" and out["min_group"] == 3 and out["reaccept_needed"] is False and out["activated_at"]
    assert out["pending_mode"] is None and "Small company mode is on" in out["explanation"]
    row = await org_row(session, w)
    assert row[:2] == ("small", 3) and row[2] is not None  # the mode and the minimum changed together
    assert await session.scalar(text("SELECT status FROM org_privacy_changes")) == "active"


async def test_an_acknowledgement_of_the_old_notice_does_not_count_and_a_wrong_version_is_refused(client, session):
    w = await world(client, session)
    for who in EVERYONE:  # everyone accepted the ordinary notice before
        assert (await accept(client, w, who, NOTICE_VERSION)).status_code == 200
    assert (await put(client, w, mode="small")).status_code == 200
    assert (await get(client, w))["still_to_accept"] == 5 and (await get(client, w))["mode"] == "protected"
    assert (await accept(client, w, "member@example.com", NOTICE_VERSION)).status_code == 409
    assert (await accept(client, w, "member@example.com", "company-notice-9")).status_code == 409


async def test_the_member_sees_a_clear_flag_until_they_accept(client, session):
    w = await world(client, session)
    await sign_in(client, "member@example.com")
    s = (await client.get(f"{w['base']}/privacy/acknowledgement-status")).json()
    assert s["must_accept"] is False and s["change_pending"] is False
    await put(client, w, mode="small")
    await sign_in(client, "member@example.com")
    s = (await client.get(f"{w['base']}/privacy/acknowledgement-status")).json()
    assert s["must_accept"] is True and s["change_pending"] is True and s["notice_version"] == SMALL_VERSION
    assert "Small company mode" in s["message"] and "accept it" in s["message"]
    me = (await client.get(f"{w['base']}/me")).json()
    assert me["notice_version"] == SMALL_VERSION and me["notice_acknowledged"] is False
    notice = (await client.get(f"{w['base']}/notice")).json()
    assert notice["required_for_access"] is False and notice["version"] == SMALL_VERSION  # nobody is locked out
    await client.post(f"{w['base']}/notice/ack", json={"version": SMALL_VERSION})
    s = (await client.get(f"{w['base']}/privacy/acknowledgement-status")).json()
    assert s["must_accept"] is False and s["change_pending"] is True
    await sign_in(client, "stranger@example.com")
    assert (await client.get(f"{w['base']}/privacy/acknowledgement-status")).status_code == 404


async def test_grace_days_start_it_without_the_last_people_and_zero_grace_never_does(client, session):
    w = await world(client, session)
    assert (await put(client, w, mode="small", grace_days=3)).json()["starts_by"] is not None
    await accept(client, w, "owner@example.com")
    assert (await get(client, w))["mode"] == "protected"  # not yet: 4 people have not accepted and the days have not passed
    await session.execute(text("UPDATE org_privacy_changes SET created_at = now() - interval '2 days'"))
    await session.commit()
    assert (await get(client, w))["mode"] == "protected"
    await session.execute(text("UPDATE org_privacy_changes SET created_at = now() - interval '4 days'"))
    await session.commit()
    out = await get(client, w)
    assert out["mode"] == "small" and out["min_group"] == 3 and out["grace_days"] == 3
    events = (await session.execute(text("SELECT detail FROM org_events WHERE action = 'privacy_mode_activated'"))).scalars().all()
    assert len(events) == 1 and events[0]["by_grace"] is True


async def test_strict_by_default_even_after_a_long_time(client, session):
    w = await world(client, session)
    await put(client, w, mode="small")
    await session.execute(text("UPDATE org_privacy_changes SET created_at = now() - interval '60 days'"))
    await session.commit()
    assert (await get(client, w))["mode"] == "protected"


async def test_a_member_who_leaves_no_longer_holds_the_change_up(client, session):
    w = await world(client, session)
    await put(client, w, mode="small")
    await accept_all(client, w, EVERYONE[:4])
    await session.execute(text("UPDATE memberships SET status = 'ended', ended_at = now(), ended_reason = 'left' WHERE user_id = :u"),
                          {"u": w["ids"]["viewer"]})
    await session.commit()
    assert (await get(client, w))["mode"] == "small"


async def test_switching_back_is_immediate_and_a_request_can_be_withdrawn(client, session):
    w = await world(client, session)
    await put(client, w, mode="small")
    out = (await put(client, w, mode="protected")).json()  # withdraw while waiting
    assert out["mode"] == "protected" and out["reaccept_needed"] is False and out["pending_mode"] is None
    assert await session.scalar(text("SELECT status FROM org_privacy_changes")) == "cancelled"
    await put(client, w, mode="small")
    await accept_all(client, w)
    assert (await get(client, w))["mode"] == "small"
    back = (await put(client, w, mode="protected")).json()  # stricter: no wait
    assert back["mode"] == "protected" and back["min_group"] == 5 and back["reaccept_needed"] is False
    assert (await org_row(session, w))[:2] == ("protected", 5)
    assert (await get(client, w, "member@example.com"))["notice_version"] == NOTICE_VERSION


async def test_a_stricter_small_number_is_immediate_and_a_looser_one_waits_for_anyone_who_has_not_accepted(client, session):
    w = await world(client, session)
    await put(client, w, mode="small", min_group=3)
    await accept_all(client, w)
    assert (await get(client, w))["min_group"] == 3
    assert (await put(client, w, mode="small", min_group=4)).json()["min_group"] == 4  # more private: at once
    # less private again: everyone already accepted this very notice, so there is nothing left to wait for
    r = (await put(client, w, mode="small", min_group=3)).json()
    assert r["min_group"] == 3 and r["reaccept_needed"] is False
    assert await session.scalar(text("SELECT count(*) FROM org_privacy_changes WHERE status = 'pending'")) == 0
    # a person who joins later has not accepted yet, so the next looser step waits for them
    await put(client, w, mode="small", min_group=4)
    from ._teams_helpers import invite
    await invite(client, w["org"], "newbie@example.com", "member")
    r = (await put(client, w, mode="small", min_group=3)).json()
    assert r["min_group"] == 4 and r["pending_min_group"] == 3 and r["still_to_accept"] == 1
    assert (await put(client, w, mode="small", min_group=3)).json()["pending_min_group"] == 3  # asking again does not pile up requests
    assert await session.scalar(text("SELECT count(*) FROM org_privacy_changes WHERE status = 'pending'")) == 1


async def test_every_step_is_in_the_audit_trail_with_labels_and_ids_only(client, session):
    w = await world(client, session)
    await put(client, w, mode="small", grace_days=2)
    await put(client, w, mode="protected")
    await put(client, w, mode="small")
    await accept_all(client, w)
    await get(client, w)
    await put(client, w, mode="protected")
    rows = (await session.execute(text("SELECT action, detail, actor_user_id FROM org_events WHERE action LIKE 'privacy%' ORDER BY at"))).all()
    assert [r[0] for r in rows] == ["privacy_mode_requested", "privacy_change_cancelled", "privacy_mode_requested", "privacy_mode_activated",
                                    "privacy_mode_changed"]
    blob = json.dumps([r[1] for r in rows])
    assert "@" not in blob and "example.com" not in blob
    assert rows[0][2] is not None and rows[3][2] is None  # the switch itself was done by the rule, not a person
    changes = (await session.execute(text("SELECT from_mode, to_mode, status FROM org_privacy_changes ORDER BY created_at"))).all()
    assert [tuple(c) for c in changes] == [("protected", "small", "cancelled"), ("protected", "small", "active"), ("small", "protected", "active")]


async def test_another_company_is_untouched_and_cannot_be_reached(client, session):
    w = await world(client, session)
    await sign_in(client, "other-owner@example.com")
    other = (await client.post("/v1/organisations", json={"name": "Other"})).json()["org_id"]
    await put(client, w, mode="small")
    await accept_all(client, w)
    assert (await get(client, w))["mode"] == "small"
    await sign_in(client, "other-owner@example.com")
    o = (await client.get(f"/v1/organisations/{other}/privacy")).json()
    assert o["mode"] == "protected" and o["min_group"] == 5 and o["reaccept_needed"] is False
    assert (await client.put(f"/v1/organisations/{w['org']}/privacy", json={"mode": "protected"})).status_code == 404
    rows = (await session.execute(text("SELECT privacy_mode, min_group FROM organisations WHERE org_id = :o"), {"o": other})).one()
    assert tuple(rows) == ("protected", 5)
    assert await session.scalar(text("SELECT count(*) FROM org_privacy_changes WHERE org_id = :o"), {"o": other}) == 0


async def test_no_answer_names_a_person(client, session):
    w = await world(client, session)
    await put(client, w, mode="small")
    await accept_all(client, w, EVERYONE[:3])
    seen = []
    for who in ("owner@example.com", "admin@example.com", "member@example.com"):
        await sign_in(client, who)
        for path in ("/privacy", "/privacy/acknowledgement-status"):
            seen.append((await client.get(w["base"] + path)).text)
    await sign_in(client, "owner@example.com")
    seen.append((await client.put(f"{w['base']}/privacy", json={"mode": "small"})).text)
    blob = " ".join(seen)
    assert "@" not in blob
    for uid in w["ids"].values():
        assert uid not in blob
