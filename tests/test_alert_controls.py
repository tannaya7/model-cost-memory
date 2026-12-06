"""Heads-up settings, snooze and mute: the routes, who may use them, and what the open list and count leave out. In-app only."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, update

from agent_memory.insights import portal_story
from agent_memory.models import Alert, Job, OrgAlertMute, Project

from ._portal_helpers import add_people
from ._scope_world import EMAILS, scope_world
from ._teams_helpers import sign_in


@pytest.fixture(autouse=True)
def _dev(monkeypatch):
    monkeypatch.setenv("DEV_LOGIN", "true")
    portal_story.clear_cache()


async def as_(client, who):
    await sign_in(client, EMAILS[who])


async def with_budget_alert(w, session):
    """Five counting people in Platform (so it shows) and one open BUDGET alert on a company project in Platform."""
    await add_people(w, session, "Platform", 5, "pl")
    pid = "bud-" + uuid.uuid4().hex[:8]
    session.add(Project(project_id=pid, api_key_hash=uuid.uuid4().hex, organisation_id=uuid.UUID(w["org"]), name=pid, team_id=uuid.UUID(w["g"]["Platform"])))
    await session.flush()
    job = Job(project_id=pid, name="t", check_kind="ANSWER_KEY", check_config={"fields": ["t"]})
    session.add(job)
    await session.flush()
    session.add(Alert(job_id=job.job_id, kind="BUDGET", detail={}, dedupe_key="x"))
    await session.commit()
    portal_story.clear_cache()


async def test_settings_default_on_and_admin_changes_them(client, session):
    w = await scope_world(client, session)
    base = w["base"]
    await as_(client, "admin")
    got = (await client.get(base + "/notifications")).json()
    assert got["digest"] == "off" and got["can_edit"] and all(k["on"] for k in got["kinds"]) and "email" in got["where"].lower()
    r = await client.put(base + "/notifications", json={"kinds": {"spend_spike": False}, "digest": "weekly"})
    assert r.status_code == 200
    out = r.json()
    assert out["digest"] == "weekly" and {k["kind"]: k["on"] for k in out["kinds"]}["spend_spike"] is False
    r = await client.put(base + "/notifications", json={"kinds": {"plan_too_big": False}})  # others stay as they were
    assert {k["kind"]: k["on"] for k in r.json()["kinds"]}["spend_spike"] is False and r.json()["digest"] == "weekly"
    r = await client.put(base + "/notifications", json={"kinds": {"spend_spike": True}})
    assert {k["kind"]: k["on"] for k in r.json()["kinds"]}["spend_spike"] is True
    assert (await client.put(base + "/notifications", json={"kinds": {"nonsense": False}})).status_code == 422
    assert (await client.put(base + "/notifications", json={"digest": "hourly"})).status_code == 422


async def test_others_read_the_settings_but_cannot_change_them(client, session):
    w = await scope_world(client, session)
    base = w["base"]
    for who in ("manager", "viewer"):
        await as_(client, who)
        got = await client.get(base + "/notifications")
        assert got.status_code == 200 and got.json()["can_edit"] is False, who
        assert (await client.put(base + "/notifications", json={"digest": "daily"})).status_code == 403, who
        for path, body in (("snooze", {"kind": "budget", "days": 1}), ("mute", {"kind": "budget"}), ("unmute", {"kind": "budget"})):
            assert (await client.post(f"{base}/alerts/{path}", json=body)).status_code == 403, (who, path)
    await as_(client, "member")
    assert (await client.get(base + "/notifications")).status_code == 403


async def test_snooze_hides_the_alert_and_the_count_then_it_comes_back(client, session):
    w = await scope_world(client, session)
    base = w["base"]
    await with_budget_alert(w, session)
    await as_(client, "admin")
    first = (await client.get(base + "/alerts")).json()
    assert any(a["kind"] == "budget" for a in first["alerts"]), first
    n = first["open_count"]
    assert n == len(first["alerts"]) and first["can_manage"] is True
    gid = next(a["group_id"] for a in first["alerts"] if a["kind"] == "budget")
    r = await client.post(base + "/alerts/snooze", json={"kind": "budget", "group_id": gid, "days": 7})
    assert r.status_code == 200 and r.json()["snoozed"][0]["kind"] == "budget" and r.json()["snoozed"][0]["group_name"] == "Platform"
    after = (await client.get(base + "/alerts")).json()
    assert not any(a["kind"] == "budget" for a in after["alerts"]) and after["open_count"] == n - 1 and len(after["snoozed"]) == 1
    assert (await client.get(base + "/home")).json()["alert_count"] == n - 1
    # the manager sees it gone too, and cannot see snooze controls
    await as_(client, "manager")
    assert (await client.get(base + "/alerts")).json()["can_manage"] is False
    # an elapsed snooze comes back by itself
    await session.execute(update(OrgAlertMute).values(until=datetime.now(UTC) - timedelta(minutes=1)))
    await session.commit()
    await as_(client, "admin")
    back = (await client.get(base + "/alerts")).json()
    assert any(a["kind"] == "budget" for a in back["alerts"]) and back["snoozed"] == []
    # waking a live snooze by hand
    await client.post(base + "/alerts/snooze", json={"kind": "budget", "group_id": gid, "days": 1})
    assert (await client.post(base + "/alerts/unmute", json={"kind": "budget", "group_id": gid})).json()["snoozed"] == []
    assert any(a["kind"] == "budget" for a in (await client.get(base + "/alerts")).json()["alerts"])


async def test_mute_a_kind_and_unmute_it(client, session):
    w = await scope_world(client, session)
    base = w["base"]
    await with_budget_alert(w, session)
    await as_(client, "owner")
    r = await client.post(base + "/alerts/mute", json={"kind": "budget"})
    assert r.json()["muted_kinds"] == [{"kind": "budget", "kind_label": "Spending limit warning"}]
    assert (await client.post(base + "/alerts/mute", json={"kind": "budget"})).json()["muted_kinds"].__len__() == 1  # twice is fine
    got = (await client.get(base + "/alerts")).json()
    assert not any(a["kind"] == "budget" for a in got["alerts"]) and got["muted_kinds"][0]["kind"] == "budget"
    r = await client.post(base + "/alerts/unmute", json={"kind": "budget"})
    assert r.json()["muted_kinds"] == []
    assert any(a["kind"] == "budget" for a in (await client.get(base + "/alerts")).json()["alerts"])


async def test_switching_a_kind_off_in_settings_hides_it(client, session):
    w = await scope_world(client, session)
    base = w["base"]
    await with_budget_alert(w, session)
    await as_(client, "admin")
    assert any(a["kind"] == "budget" for a in (await client.get(base + "/alerts")).json()["alerts"])
    await client.put(base + "/notifications", json={"kinds": {"budget": False}})
    assert not any(a["kind"] == "budget" for a in (await client.get(base + "/alerts")).json()["alerts"])


async def test_snooze_checks_the_group_and_the_days(client, session):
    w = await scope_world(client, session)
    base = w["base"]
    await as_(client, "admin")
    assert (await client.post(base + "/alerts/snooze", json={"kind": "budget", "group_id": str(uuid.uuid4()), "days": 1})).status_code == 404
    assert (await client.post(base + "/alerts/snooze", json={"kind": "budget", "days": 3})).status_code == 422
    assert (await client.post(base + "/alerts/snooze", json={"kind": "Bad Kind", "days": 1})).status_code == 422
    r = await client.post(base + "/alerts/snooze", json={"kind": "budget", "days": 1})  # company-wide, no group
    assert r.status_code == 200
    await client.post(base + "/alerts/snooze", json={"kind": "budget", "days": 7})  # replaces, not doubles
    rows = (await session.execute(select(OrgAlertMute))).scalars().all()
    assert len(rows) == 1
