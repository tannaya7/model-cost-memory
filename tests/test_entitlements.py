"""Plans: the feature table, the not_on_plan guard on re-test routes, the plan-fee view, defaults and the owner-only switch."""

import uuid

import pytest
from sqlalchemy import select

from agent_memory.entitlements import FEATURES, entitlements, has
from agent_memory.models import Job, Project
from agent_memory.security import generate_key, hash_key

RETEST_ROUTES = (("POST", "/v1/jobs/inv/retest", {"candidate_model": "m", "budget_usd": 1, "confirmation": "x"}),
                 ("POST", "/v1/jobs/inv/retest/preview", {"candidate_model": "m", "budget_usd": 1}),
                 ("POST", f"/v1/jobs/inv/retest/{uuid.uuid4()}/stop", None))


@pytest.fixture
def dev_login(monkeypatch):
    monkeypatch.setenv("DEV_LOGIN", "true")

    async def sign_in(client, email):
        await client.post("/auth/logout")
        assert (await client.post("/auth/dev/login", json={"email": email})).status_code == 200

    return sign_in


async def keyed(session, plan, pid="ent"):
    key = generate_key()
    session.add(Project(project_id=pid, api_key_hash=hash_key(key), billing_mode="subscription", plan_fee_usd_month=20, plan=plan))
    await session.flush()
    session.add(Job(project_id=pid, name="inv", description="d", check_kind="ANSWER_KEY", check_config={}))
    await session.commit()
    return {"X-API-Key": key}


def test_the_table_decides_and_unknown_things_are_safe():
    assert not has("free", "retest") and has("pro", "retest")
    assert not has("free", "plan_fee") and has("pro", "plan_fee")
    assert has("free", "anything_not_listed") and not has(None, "retest") and not has("bogus", "retest")
    assert entitlements("free") == {k: False for k in FEATURES} and entitlements("pro") == {k: True for k in FEATURES}
    assert all(f["label"] and f["missing_text"] and f["plans"] for f in FEATURES.values())


@pytest.mark.parametrize("method,url,body", RETEST_ROUTES)
async def test_a_free_project_gets_not_on_plan_on_every_retest_write_route(client, session, method, url, body):
    h = await keyed(session, "free")
    r = await client.request(method, url, json=body, headers=h)
    assert r.status_code == 403, r.text
    d = r.json()["detail"]
    assert d["error"] == "not_on_plan" and d["feature"] == "retest" and d["plan"] == "free" and d["required_plan"] == "pro"
    assert d["missing"] == [FEATURES["retest"]["missing_text"]] and d["message"] == d["missing"][0]


@pytest.mark.parametrize("method,url,body", RETEST_ROUTES)
async def test_a_pro_project_is_not_stopped_by_the_plan_guard(client, session, method, url, body):
    h = await keyed(session, "pro")
    r = await client.request(method, url, json=body, headers=h)
    assert r.status_code != 403 or "not_on_plan" not in r.text


async def test_reading_retests_stays_open_on_free(client, session):
    h = await keyed(session, "free")
    assert (await client.get("/v1/jobs/inv/retests", headers=h)).status_code == 200


async def test_plan_fee_on_free_is_200_unavailable_with_the_reason(client, session):
    h = await keyed(session, "free")
    r = await client.get("/v1/insights/plan-fee", headers=h)
    assert r.status_code == 200
    b = r.json()
    assert b["available"] is False and b["items"] == [] and b["reason"] == FEATURES["plan_fee"]["missing_text"]
    h2 = await keyed(session, "pro", pid="ent2")
    assert (await client.get("/v1/insights/plan-fee", headers=h2)).json()["reason"] != b["reason"]


async def test_existing_rows_are_pro_and_a_new_project_is_free(client, session, dev_login):
    session.add(Project(project_id="old-one", api_key_hash="h"))
    await session.commit()
    assert (await session.get(Project, "old-one")).plan == "pro"
    await dev_login(client, "new@example.com")
    made = (await client.post("/v1/projects", json={"name": "Fresh"})).json()["project"]
    assert made["plan"] == "free" and made["entitlements"] == {k: False for k in FEATURES} and made["can_switch_plan"] is False
    listed = (await client.get("/v1/projects")).json()
    assert listed[0]["plan"] == "free" and listed[0]["entitlements"]["retest"] is False


async def test_only_an_admin_email_may_switch_and_the_normal_patch_ignores_plan(client, session, dev_login, monkeypatch):
    monkeypatch.setenv("ADMIN_EMAILS", " Boss@Example.com , other@example.com")
    await dev_login(client, "owner@example.com")
    pid = (await client.post("/v1/projects", json={"name": "Mine"})).json()["project"]["project_id"]
    assert (await client.patch(f"/v1/projects/{pid}/plan", json={"plan": "pro"})).status_code == 403  # the project's own owner
    await client.patch(f"/v1/projects/{pid}", json={"plan": "pro", "name": "Renamed"})
    await session.rollback()
    assert (await session.get(Project, pid)).plan == "free"
    await dev_login(client, "boss@example.com")
    assert (await client.get("/v1/projects")).json() == []  # not theirs, yet they may switch it
    r = await client.patch(f"/v1/projects/{pid}/plan", json={"plan": "pro"})
    assert r.status_code == 200 and r.json()["plan"] == "pro" and r.json()["entitlements"]["retest"] is True
    assert r.json()["can_switch_plan"] is True
    assert (await client.patch(f"/v1/projects/{pid}/plan", json={"plan": "gold"})).status_code == 422
    await session.rollback()
    assert (await session.scalar(select(Project.plan).where(Project.project_id == pid))) == "pro"


async def test_nobody_may_switch_when_no_admin_email_is_set(client, dev_login, monkeypatch):
    monkeypatch.delenv("ADMIN_EMAILS", raising=False)
    await dev_login(client, "a@example.com")
    pid = (await client.post("/v1/projects", json={"name": "A"})).json()["project"]["project_id"]
    assert (await client.patch(f"/v1/projects/{pid}/plan", json={"plan": "pro"})).status_code == 403


async def test_a_project_key_cannot_switch_the_plan(client, session):
    h = await keyed(session, "free")
    assert (await client.patch("/v1/projects/ent/plan", json={"plan": "pro"}, headers=h)).status_code in (401, 403)


async def test_a_viewer_is_refused_by_the_role_check_before_the_plan_check(client, dev_login):
    await dev_login(client, "owner@example.com")
    org = (await client.post("/v1/organisations", json={"name": "Acme"})).json()["org_id"]
    pid = (await client.post("/v1/projects", json={"name": "Shared", "organisation_id": org})).json()["project"]["project_id"]
    token = (await client.post(f"/v1/organisations/{org}/invites", json={"email": "v@example.com", "role": "viewer"})).json()["token"]
    await dev_login(client, "v@example.com")
    assert (await client.post("/v1/invites/accept", json={"token": token})).status_code == 200
    r = await client.post("/v1/jobs/inv/retest/preview", json={"candidate_model": "m", "budget_usd": 1}, headers={"X-Project-Id": pid})
    assert r.status_code == 403 and "not_on_plan" not in r.text
