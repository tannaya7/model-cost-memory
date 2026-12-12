"""Asking for Pro (option B: paid outside the app, switched by the server owner) and the one-time notice (embedded Postgres)."""

import pytest
from sqlalchemy import update

from agent_memory.models import Project


@pytest.fixture
def dev_login(monkeypatch):
    monkeypatch.setenv("DEV_LOGIN", "true")
    monkeypatch.setenv("ADMIN_EMAILS", "boss@example.com")

    async def sign_in(client, email):
        response = await client.post("/auth/dev/login", json={"email": email})
        assert response.status_code == 200, response.text
        return response.json()

    return sign_in


async def new_project(client, dev_login, email="ana@example.com"):
    await dev_login(client, email)
    return (await client.post("/v1/projects", json={"name": "Mine"})).json()["project"]["project_id"]


async def test_asking_for_pro_is_remembered_asking_twice_changes_nothing_and_it_can_be_taken_back(client, dev_login):
    pid = await new_project(client, dev_login)
    start = (await client.get(f"/v1/projects/{pid}/plan-request")).json()
    assert start["status"] == "none" and "ask the person who runs this service" in start["instructions"]
    first = (await client.post(f"/v1/projects/{pid}/plan-request")).json()
    again = (await client.post(f"/v1/projects/{pid}/plan-request")).json()
    assert first["status"] == "pending" and again["requested_at"] == first["requested_at"]  # still the one request
    assert (await client.delete(f"/v1/projects/{pid}/plan-request")).status_code == 204
    assert (await client.get(f"/v1/projects/{pid}/plan-request")).json()["status"] == "none"
    assert (await client.post(f"/v1/projects/{pid}/plan-request")).json()["status"] == "pending"  # and it can be asked for again


async def test_the_owners_own_words_on_how_to_pay_are_what_the_person_sees(client, dev_login, monkeypatch):
    monkeypatch.setenv("PRO_PAYMENT_INSTRUCTIONS", "Pay by UPI to the address we sent you, then reply to that email.")
    pid = await new_project(client, dev_login)
    assert (await client.get(f"/v1/projects/{pid}/plan-request")).json()["instructions"] == "Pay by UPI to the address we sent you, then reply to that email."


async def test_a_project_already_on_pro_cannot_ask(client, dev_login, session):
    pid = await new_project(client, dev_login)
    await session.execute(update(Project).where(Project.project_id == pid).values(plan="pro"))
    await session.commit()
    assert (await client.post(f"/v1/projects/{pid}/plan-request")).status_code == 409


async def test_only_the_server_owner_sees_the_waiting_list_and_switching_closes_the_request_and_leaves_one_notice(client, dev_login):
    pid = await new_project(client, dev_login, "ana@example.com")
    await client.post(f"/v1/projects/{pid}/plan-request")
    assert (await client.get("/v1/admin/plan-requests")).status_code == 403  # the person who asked cannot read the list
    await dev_login(client, "boss@example.com")
    waiting = (await client.get("/v1/admin/plan-requests")).json()
    assert [(w["project_id"], w["requester_email"]) for w in waiting] == [(pid, "ana@example.com")]
    switched = await client.patch(f"/v1/projects/{pid}/plan", json={"plan": "pro"})
    assert switched.status_code == 200 and (await client.get("/v1/admin/plan-requests")).json() == []
    await dev_login(client, "ana@example.com")
    mine = (await client.get(f"/v1/projects/{pid}")).json()
    assert mine["plan"] == "pro" and mine["plan_notice"] == "pro"  # she is told once
    assert (await client.get(f"/v1/projects/{pid}/plan-request")).json()["status"] == "none"
    assert (await client.delete(f"/v1/projects/{pid}/plan-notice")).status_code == 204
    assert (await client.get(f"/v1/projects/{pid}")).json()["plan_notice"] is None


async def test_nobody_else_can_ask_for_or_dismiss_on_someone_elses_project(client, dev_login):
    pid = await new_project(client, dev_login, "ana@example.com")
    await dev_login(client, "ben@example.com")
    assert (await client.post(f"/v1/projects/{pid}/plan-request")).status_code in (403, 404)
    assert (await client.delete(f"/v1/projects/{pid}/plan-notice")).status_code in (403, 404)
    await client.post("/auth/logout")
    assert (await client.post(f"/v1/projects/{pid}/plan-request")).status_code == 401
