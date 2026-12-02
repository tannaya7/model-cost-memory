"""The company's "where could we save" roll-up: each AI task whose own checked answers say a cheaper model passes, added up. Names and numbers only."""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import insert, select

from agent_memory.ingest import prompt_hash
from agent_memory.models import Job, Run


@pytest.fixture
def dev_login(monkeypatch):
    monkeypatch.setenv("DEV_LOGIN", "true")

    async def sign_in(client, email):
        response = await client.post("/auth/dev/login", json={"email": email})
        assert response.status_code == 200, response.text
        return response.json()

    return sign_in


def runs(job, model, n, *, cost, passed=0.99, kind="PRODUCTION"):
    now = datetime.now(UTC)
    return [dict(
        run_id=uuid.uuid4(), job_id=job.job_id, project_id=job.project_id, prompt=f"{model} {i}", prompt_hash=prompt_hash(f"{model} {i}", job.project_id),
        model=model, model_version=model, tokens_in=1000, tokens_out=100, cost_usd=Decimal(str(cost)), run_kind=kind, state="INDEXED",
        outcome="PASS" if i < round(n * passed) else "FAIL", created_at=now - timedelta(hours=1 + (i * 20) / n * 24)) for i in range(n)]


async def company_with_a_task(client, session, dev_login, email="boss@example.com"):
    await dev_login(client, email)
    org = (await client.post("/v1/organisations", json={"name": "Acme"})).json()
    made = (await client.post("/v1/projects", json={"name": "Support bot", "organisation_id": org["org_id"]})).json()
    pid, keyed = made["project"]["project_id"], {"X-API-Key": made["api_key"]}
    assert (await client.post("/v1/jobs", json={"name": "invoice", "check_kind": "ANSWER_KEY", "check_config": {"fields": ["total"]}}, headers=keyed)).status_code == 201
    job = (await session.execute(select(Job).where(Job.project_id == pid))).scalar_one()
    rows = runs(job, "big", 1200, cost=0.03) + runs(job, "mini", 1200, cost=0.001, kind="RETEST")
    await session.execute(insert(Run), rows)
    await session.commit()
    return org["org_id"], pid


async def test_a_task_whose_checked_answers_say_a_cheaper_model_passes_is_listed_with_the_saving_and_no_text(client, session, dev_login):
    org_id, pid = await company_with_a_task(client, session, dev_login)
    r = await client.get(f"/v1/organisations/{org_id}/savings")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["projects_checked"] == 1 and body["tasks_checked"] == 1
    [item] = body["items"]
    assert (item["project_name"], item["task"], item["current_model"], item["recommended_model"]) == ("Support bot", "invoice", "big", "mini")
    assert item["monthly_saving_usd"] > 0 and body["total_monthly_saving_usd"] == item["monthly_saving_usd"]
    assert "estimates at list prices" in body["note"] and "not money saved" in body["note"]
    assert "prompt" not in r.text.lower().replace("no prompt or answer text", "")  # nothing of anyone's text is in it


async def test_a_company_with_nothing_to_save_says_so_with_zero(client, session, dev_login):
    await dev_login(client, "boss@example.com")
    org = (await client.post("/v1/organisations", json={"name": "Quiet Co"})).json()
    r = await client.get(f"/v1/organisations/{org['org_id']}/savings")
    assert r.status_code == 200 and r.json()["items"] == [] and r.json()["total_monthly_saving_usd"] == 0


async def test_someone_outside_the_company_cannot_read_it(client, session, dev_login):
    org_id, _ = await company_with_a_task(client, session, dev_login)
    await client.post("/auth/logout")
    assert (await client.get(f"/v1/organisations/{org_id}/savings")).status_code == 401
    await dev_login(client, "stranger@example.com")
    assert (await client.get(f"/v1/organisations/{org_id}/savings")).status_code in (403, 404)
