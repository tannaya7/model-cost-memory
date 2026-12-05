"""Plan-fee cost allocation: the monthly fee shared across tasks by list-price usage (embedded Postgres). An estimate, not a bill."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from agent_memory.models import CallGroup, Job, Project, Run
from agent_memory.security import generate_key, hash_key

NOTE = "An estimate: your monthly plan fee shared across your AI tasks by how much each one used at list price. It is not a bill."


@pytest.fixture
def dev_login(monkeypatch):
    monkeypatch.setenv("DEV_LOGIN", "true")

    async def sign_in(client, email):
        assert (await client.post("/auth/dev/login", json={"email": email})).status_code == 200

    return sign_in


async def make(session, pid="plan", mode="subscription", fee=20):
    key = generate_key()
    session.add(Project(project_id=pid, api_key_hash=hash_key(key), billing_mode=mode, plan_fee_usd_month=fee))
    await session.commit()
    return {"X-API-Key": key}


async def job(session, pid, name):
    j = Job(project_id=pid, name=name, description="d", check_kind="ANSWER_KEY", check_config={})
    session.add(j)
    await session.commit()
    return j


def add_run(session, pid, j, cost, age_days=1, group_id=None):
    session.add(Run(run_id=uuid.uuid4(), project_id=pid, job_id=j.job_id if j else None, group_id=group_id, prompt="p",
                    prompt_hash="h", model="m", model_version="v", run_kind="PRODUCTION", cost_usd=cost,
                    created_at=datetime.now(UTC) - timedelta(days=age_days)))


async def get(client, headers, days=30):
    r = await client.get(f"/v1/insights/plan-fee?days={days}", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


async def test_shares_sum_to_the_fee_within_a_cent(client, session):
    h = await make(session, fee=20)
    for name, costs in (("a", [1, 1, 1]), ("b", [1]), ("c", [1, 1, 1, 1, 1])):
        j = await job(session, "plan", name)
        for c in costs:
            add_run(session, "plan", j, c)
    await session.commit()
    body = await get(client, h)
    assert body["available"] and body["reason"] is None and body["basis"] == "api_equivalent_share" and body["note"] == NOTE
    assert body["fee_for_period_usd"] == 20.0 and body["total_api_equivalent_usd"] == 9
    assert abs(sum(i["allocated_usd"] for i in body["items"]) - 20.0) < 0.005
    assert abs(sum(i["share"] for i in body["items"]) - 1) < 1e-9
    assert {i["job"]: i["runs"] for i in body["items"]} == {"a": 3, "b": 1, "c": 5}
    assert set(body) == {"plan_fee_usd_month", "pay_mode", "period_days", "fee_for_period_usd", "basis", "total_api_equivalent_usd",
                         "unpriced_runs", "available", "reason", "items", "note"}


async def test_the_fee_is_pro_rated_by_days_on_a_30_day_month(client, session):
    h = await make(session, fee=200)
    add_run(session, "plan", await job(session, "plan", "a"), 1)
    await session.commit()
    assert (await get(client, h, days=7))["fee_for_period_usd"] == 46.67
    assert (await get(client, h, days=60))["fee_for_period_usd"] == 400.0


async def test_unpriced_runs_are_left_out_and_counted(client, session):
    h = await make(session)
    j = await job(session, "plan", "a")
    add_run(session, "plan", j, 2)
    add_run(session, "plan", j, None)
    await session.commit()
    body = await get(client, h)
    assert body["unpriced_runs"] == 1 and body["items"][0]["share"] == 1.0 and body["items"][0]["allocated_usd"] == 20.0


async def test_per_use_is_unavailable(client, session):
    h = await make(session, mode="per_use")
    add_run(session, "plan", await job(session, "plan", "a"), 1)
    await session.commit()
    body = await get(client, h)
    assert body["available"] is False and body["reason"] == "This view is for subscription plans." and body["items"] == []


async def test_no_fee_unavailable_and_no_usage_unavailable(client, session):
    h = await make(session, fee=None)
    add_run(session, "plan", await job(session, "plan", "a"), 1)
    await session.commit()
    body = await get(client, h)
    assert body["available"] is False and body["reason"] == "Enter what you pay each month to see this."
    assert body["fee_for_period_usd"] is None
    h2 = await make(session, pid="empty", fee=20)
    body = await get(client, h2)
    assert body["available"] is False and body["reason"] == "No priced calls in this period yet." and body["items"] == []


async def test_held_calls_are_a_row_called_unnamed_calls(client, session):
    h = await make(session)
    add_run(session, "plan", await job(session, "plan", "a"), 3)
    g = CallGroup(project_id="plan", group_key="k")
    session.add(g)
    await session.flush()
    add_run(session, "plan", None, 1, group_id=g.group_id)
    await session.commit()
    rows = {i["job"]: i for i in (await get(client, h))["items"]}
    assert rows["Unnamed calls"]["allocated_usd"] == 5.0 and rows["a"]["allocated_usd"] == 15.0


async def test_both_mode_says_so_in_the_note(client, session):
    h = await make(session, mode="both")
    add_run(session, "plan", await job(session, "plan", "a"), 1)
    await session.commit()
    body = await get(client, h)
    assert body["available"] and body["note"].startswith(NOTE) and "all recorded calls" in body["note"]


async def test_another_projects_usage_is_never_included(client, session):
    h = await make(session, pid="mine")
    await make(session, pid="theirs")
    add_run(session, "mine", await job(session, "mine", "a"), 1)
    add_run(session, "theirs", await job(session, "theirs", "secret"), 50)
    await session.commit()
    body = await get(client, h)
    assert [i["job"] for i in body["items"]] == ["a"] and body["total_api_equivalent_usd"] == 1


async def test_days_are_validated(client, session):
    h = await make(session)
    assert (await client.get("/v1/insights/plan-fee?days=0", headers=h)).status_code == 422
    assert (await client.get("/v1/insights/plan-fee?days=366", headers=h)).status_code == 422


async def test_the_fee_can_be_set_changed_and_cleared(client, dev_login):
    await dev_login(client, "ana@example.com")
    made = (await client.post("/v1/projects", json={"name": "Demo", "plan_fee_usd_month": 20})).json()["project"]
    pid = made["project_id"]
    assert made["plan_fee_usd_month"] == 20
    assert (await client.patch(f"/v1/projects/{pid}", json={"plan_fee_usd_month": 200.5})).json()["plan_fee_usd_month"] == 200.5
    assert (await client.patch(f"/v1/projects/{pid}", json={"name": "Renamed"})).json()["plan_fee_usd_month"] == 200.5
    assert (await client.patch(f"/v1/projects/{pid}", json={"plan_fee_usd_month": 0})).json()["plan_fee_usd_month"] == 0
    assert (await client.patch(f"/v1/projects/{pid}", json={"plan_fee_usd_month": None})).json()["plan_fee_usd_month"] is None
    plain = (await client.post("/v1/projects", json={"name": "Plain"})).json()["project"]
    assert plain["plan_fee_usd_month"] is None


@pytest.mark.parametrize("bad", [-1, -0.01, 100000.01, 1e9])
async def test_out_of_range_fees_are_refused(client, dev_login, bad):
    await dev_login(client, "bo@example.com")
    pid = (await client.post("/v1/projects", json={"name": "Demo"})).json()["project"]["project_id"]
    assert (await client.patch(f"/v1/projects/{pid}", json={"plan_fee_usd_month": bad})).status_code == 422
    assert (await client.post("/v1/projects", json={"name": "X", "plan_fee_usd_month": bad})).status_code == 422
    assert (await client.patch(f"/v1/projects/{pid}", json={"plan_fee_usd_month": 100000})).json()["plan_fee_usd_month"] == 100000
