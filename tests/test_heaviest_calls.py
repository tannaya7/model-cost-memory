"""The heaviest-calls list (GET /v1/runs?sort=), time to answer (GET /v1/insights/latency) and call_site on a run (embedded Postgres)."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import update

from agent_memory.models import Project, Run
from agent_memory.security import generate_key, hash_key


@pytest.fixture
async def project(session):
    key = generate_key()
    session.add(Project(project_id="demo", api_key_hash=hash_key(key)))
    await session.commit()
    return {"X-API-Key": key}


async def make_job(client, headers, name):
    assert (await client.post("/v1/jobs", json={"name": name, "check_kind": "LATE_LABEL"}, headers=headers)).status_code == 201


async def send(client, headers, **over):
    body = {"run_id": str(uuid.uuid4()), "job": "a", "prompt": "secret prompt", "output": "secret answer", "model": "mini", "model_version": "v1",
            "tokens_in": 100, "tokens_out": 10, "cost_usd": 0.01, **over}
    assert (await client.post("/v1/runs", json=body, headers=headers)).status_code == 202
    return body["run_id"]


async def test_the_heaviest_calls_come_first_by_tokens_or_by_cost_across_tasks(client, project):
    await make_job(client, project, "a")
    await make_job(client, project, "b")
    small = await send(client, project, tokens_in=100, tokens_out=10, cost_usd=0.5)
    big = await send(client, project, job="b", tokens_in=9000, tokens_out=500, cost_usd=0.02)
    unpriced = await send(client, project, tokens_in=500, tokens_out=50, cost_usd=None)
    by_tokens = (await client.get("/v1/runs?sort=tokens", headers=project)).json()["items"]
    assert [r["run_id"] for r in by_tokens] == [big, unpriced, small]
    by_cost = (await client.get("/v1/runs?sort=cost", headers=project)).json()["items"]
    assert [r["run_id"] for r in by_cost][:2] == [small, big]  # a call with no price goes last
    assert {r["job"] for r in by_cost} == {"a", "b"}


async def test_the_heaviest_list_pages_by_offset_and_can_look_back_a_number_of_days(client, project, session):
    await make_job(client, project, "a")
    ids = [await send(client, project, tokens_in=1000 * (n + 1)) for n in range(3)]
    first = (await client.get("/v1/runs?sort=tokens&limit=2", headers=project)).json()
    assert [r["run_id"] for r in first["items"]] == [ids[2], ids[1]] and first["next_cursor"] == "2"
    second = (await client.get("/v1/runs?sort=tokens&limit=2&cursor=2", headers=project)).json()
    assert [r["run_id"] for r in second["items"]] == [ids[0]] and second["next_cursor"] is None
    assert (await client.get("/v1/runs?sort=tokens&cursor=abc", headers=project)).status_code == 422
    await session.execute(update(Run).where(Run.run_id == uuid.UUID(ids[2])).values(created_at=datetime.now(UTC) - timedelta(days=40)))
    await session.commit()
    week = (await client.get("/v1/runs?sort=tokens&days=30", headers=project)).json()["items"]
    assert [r["run_id"] for r in week] == [ids[1], ids[0]]
    assert (await client.get("/v1/runs?sort=weight", headers=project)).status_code == 422


async def test_calls_held_in_an_unnamed_group_do_not_break_the_list_and_keep_their_call_site_once_named(client, project):
    held = {"run_id": str(uuid.uuid4()), "group_key": "a" * 64, "call_site": "app/reply.py:reply", "prompt": "[x]", "model": "mini",
            "model_version": "v1", "tokens_in": 5000, "tokens_out": 1, "cost_usd": 0.1}
    assert (await client.post("/v1/runs", json=held, headers=project)).status_code == 202
    assert (await client.get("/v1/runs?sort=tokens", headers=project)).json()["items"] == []  # held, not yet a task's call
    [g] = (await client.get("/v1/groups", headers=project)).json()["items"]
    assert (await client.post(f"/v1/groups/{g['group_id']}/name", json={"name": "reply"}, headers=project)).status_code == 200
    [row] = (await client.get("/v1/runs?sort=tokens", headers=project)).json()["items"]
    assert row["call_site"] == "app/reply.py:reply" and row["job"] == "reply"
    detail = (await client.get(f"/v1/runs/{row['run_id']}", headers=project)).json()
    assert detail["call_site"] == "app/reply.py:reply"
    await make_job(client, project, "a")
    plain = await send(client, project)
    assert (await client.get(f"/v1/runs/{plain}", headers=project)).json()["call_site"] is None


async def test_time_to_answer_is_average_and_95th_percentile_per_task_and_model_ignoring_missing(client, project):
    await make_job(client, project, "a")
    await make_job(client, project, "b")
    for ms in range(100, 2100, 100):  # 100..2000, twenty calls
        await send(client, project, latency_ms=ms)
    await send(client, project, latency_ms=None)
    await send(client, project, job="b", model="large", latency_ms=300)
    out = (await client.get("/v1/insights/latency?days=7", headers=project)).json()
    assert out["days"] == 7
    task_a = next(r for r in out["by_task"] if r["name"] == "a")
    assert task_a["calls"] == 20 and task_a["avg_ms"] == 1050.0 and task_a["p95_ms"] == pytest.approx(1905.0)
    assert [r["name"] for r in out["by_task"]] == ["a", "b"]  # slowest first
    mini = next(r for r in out["by_model"] if r["name"] == "mini")
    assert mini["calls"] == 20 and next(r for r in out["by_model"] if r["name"] == "large")["avg_ms"] == 300.0
    assert (await client.get("/v1/insights/latency")).status_code == 401
