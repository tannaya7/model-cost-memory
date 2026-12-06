"""Deleting one AI task from its own page: its calls go with it, other tasks stay, and groups sorted into it become unnamed again."""

import uuid

import pytest


@pytest.fixture
def dev_login(monkeypatch):
    monkeypatch.setenv("DEV_LOGIN", "true")

    async def sign_in(client, email):
        response = await client.post("/auth/dev/login", json={"email": email})
        assert response.status_code == 200, response.text
        return response.json()

    return sign_in


async def setup(client, dev_login, email="ana@example.com"):
    await dev_login(client, email)
    made = (await client.post("/v1/projects", json={"name": "Mine"})).json()
    pid, keyed = made["project"]["project_id"], {"X-API-Key": made["api_key"]}
    for name in ("a", "b"):
        assert (await client.post("/v1/jobs", json={"name": name, "check_kind": "LATE_LABEL"}, headers=keyed)).status_code == 201
    return pid, keyed


async def send(client, keyed, **over):
    body = {"run_id": str(uuid.uuid4()), "job": "a", "prompt": "p", "output": "o", "model": "m", "model_version": "m",
            "tokens_in": 10, "tokens_out": 5, **over}
    return await client.post("/v1/runs", json=body, headers=keyed)


async def test_deleting_a_task_removes_it_and_its_calls_and_leaves_other_tasks_alone(client, dev_login):
    pid, keyed = await setup(client, dev_login)
    for _ in range(3):
        assert (await send(client, keyed)).status_code == 202
    assert (await send(client, keyed, job="b")).status_code == 202
    head = {"X-Project-Id": pid}
    done = await client.delete(f"/v1/projects/{pid}/jobs/a", params={"confirm": "a"})
    assert done.status_code == 200 and done.json() == {"calls_deleted": 3, "groups_released": 0}
    names = {j["name"]: j["run_count"] for j in (await client.get("/v1/jobs", headers=head)).json()}
    assert names == {"b": 1}  # a is gone with its calls; b is untouched
    assert (await client.get("/v1/runs?job=a", headers=head)).json()["items"] == []
    assert (await send(client, keyed)).status_code == 404  # code that still names it is refused until it is added again


async def test_it_needs_the_name_typed_and_an_existing_task(client, dev_login):
    pid, keyed = await setup(client, dev_login)
    assert (await client.delete(f"/v1/projects/{pid}/jobs/a", params={"confirm": "wrong"})).status_code == 422
    assert (await client.delete(f"/v1/projects/{pid}/jobs/a")).status_code == 422  # no confirmation at all
    assert (await client.delete(f"/v1/projects/{pid}/jobs/nope", params={"confirm": "nope"})).status_code == 404
    assert {j["name"] for j in (await client.get("/v1/jobs", headers={"X-Project-Id": pid})).json()} == {"a", "b"}


async def test_calls_that_a_group_was_sorting_into_the_task_are_held_again_not_lost(client, dev_login):
    pid, keyed = await setup(client, dev_login)
    key = "ab" * 32
    assert (await send(client, keyed, job=None, group_key=key, call_site="app.py:1")).status_code == 202
    groups = (await client.get("/v1/groups?status=candidate", headers=keyed)).json()["items"]
    assert len(groups) == 1
    named = await client.post(f"/v1/groups/{groups[0]['group_id']}/name", json={"existing_job": "a"}, headers=keyed)
    assert named.status_code == 200
    assert (await send(client, keyed, job=None, group_key=key, call_site="app.py:1")).status_code == 202  # now routed to a
    done = await client.delete(f"/v1/projects/{pid}/jobs/a", params={"confirm": "a"})
    assert done.json()["groups_released"] == 1
    back = (await client.get("/v1/groups?status=candidate", headers=keyed)).json()["items"]
    assert len(back) == 1  # unnamed again, so its next calls are held for the person to name
    assert (await send(client, keyed, job=None, group_key=key, call_site="app.py:1")).status_code == 202


async def test_only_the_owner_can_delete_a_task(client, dev_login):
    pid, keyed = await setup(client, dev_login)
    await client.post("/auth/logout")
    assert (await client.delete(f"/v1/projects/{pid}/jobs/a", params={"confirm": "a"})).status_code == 401
    await dev_login(client, "ben@example.com")
    assert (await client.delete(f"/v1/projects/{pid}/jobs/a", params={"confirm": "a"})).status_code in (403, 404)
    assert (await client.delete(f"/v1/projects/{pid}/jobs/a", params={"confirm": "a"}, headers=keyed)).status_code in (401, 403, 404)  # a project key cannot do it either
