"""The call-by-call download (numbers only) and clearing one call's text now (embedded Postgres)."""

import csv
import io
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import update

from agent_memory.models import Run


@pytest.fixture
def dev_login(monkeypatch):
    monkeypatch.setenv("DEV_LOGIN", "true")

    async def sign_in(client, email):
        response = await client.post("/auth/dev/login", json={"email": email})
        assert response.status_code == 200, response.text
        return response.json()

    return sign_in


async def make_project(client, dev_login, email="ana@example.com"):
    await dev_login(client, email)
    made = (await client.post("/v1/projects", json={"name": "Demo"})).json()
    pid, key = made["project"]["project_id"], made["api_key"]
    keyed = {"X-API-Key": key}
    assert (await client.post("/v1/jobs", json={"name": "a", "check_kind": "LATE_LABEL"}, headers=keyed)).status_code == 201
    return pid, keyed


async def send(client, keyed, **over):
    body = {"run_id": str(uuid.uuid4()), "job": "a", "prompt": "secret prompt", "output": "secret answer", "model": "mini", "model_version": "v1",
            "tokens_in": 120, "tokens_out": 30, "cost_usd": 0.01, "latency_ms": 700, **over}
    assert (await client.post("/v1/runs", json=body, headers=keyed)).status_code == 202
    return body["run_id"]


async def test_the_download_has_one_row_per_call_and_no_text(client, dev_login):
    pid, keyed = await make_project(client, dev_login)
    first, second = await send(client, keyed), await send(client, keyed, tokens_in=999)
    r = await client.get("/v1/runs/export.csv?days=30", headers={"X-Project-Id": pid})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert r.headers["x-export-rows"] == "2"
    assert "secret prompt" not in r.text and "secret answer" not in r.text
    rows = list(csv.DictReader(io.StringIO(r.text.lstrip("﻿"))))
    assert {row["run_id"] for row in rows} == {first, second}
    assert {row["ai_task"] for row in rows} == {"a"} and {row["tokens_in"] for row in rows} == {"120", "999"}
    assert rows[0]["currency"] == "USD" and rows[0]["cost_basis"]


async def test_the_download_looks_back_the_days_asked_for(client, dev_login, session):
    pid, keyed = await make_project(client, dev_login)
    old, new = await send(client, keyed), await send(client, keyed)
    await session.execute(update(Run).where(Run.run_id == uuid.UUID(old)).values(created_at=datetime.now(UTC) - timedelta(days=40)))
    await session.commit()
    week = await client.get("/v1/runs/export.csv?days=30", headers={"X-Project-Id": pid})
    assert week.headers["x-export-rows"] == "1" and new in week.text and old not in week.text
    assert (await client.get("/v1/runs/export.csv?days=0", headers={"X-Project-Id": pid})).status_code == 422


async def test_clearing_one_calls_text_keeps_its_numbers_and_leaves_other_calls_alone(client, dev_login):
    pid, keyed = await make_project(client, dev_login)
    target, other = await send(client, keyed), await send(client, keyed)
    head = {"X-Project-Id": pid}
    assert (await client.get(f"/v1/runs/{target}", headers=head)).json()["prompt"] == "secret prompt"
    done = await client.post(f"/v1/projects/{pid}/runs/{target}/clear-text")
    assert done.status_code == 204
    gone = (await client.get(f"/v1/runs/{target}", headers=head)).json()
    assert gone["prompt"] is None and gone["output"] is None and gone["content_removed_at"] is not None
    assert gone["tokens_in"] == 120 and gone["tokens_out"] == 30 and gone["cost_usd"] is not None  # the figures stay
    assert (await client.get(f"/v1/runs/{other}", headers=head)).json()["prompt"] == "secret prompt"
    assert (await client.post(f"/v1/projects/{pid}/runs/{target}/clear-text")).status_code == 204  # asking again is harmless


async def test_only_the_owner_clears_text_and_only_within_their_own_project(client, dev_login):
    pid, keyed = await make_project(client, dev_login)
    mine = await send(client, keyed)
    pid2, keyed2 = await make_project(client, dev_login, "ana@example.com")
    assert (await client.post(f"/v1/projects/{pid2}/runs/{mine}/clear-text")).status_code == 404  # a call of another project
    assert (await client.post(f"/v1/projects/{pid}/runs/{uuid.uuid4()}/clear-text")).status_code == 404
    await client.post("/auth/logout")
    assert (await client.post(f"/v1/projects/{pid}/runs/{mine}/clear-text")).status_code == 401
    await dev_login(client, "ben@example.com")
    assert (await client.post(f"/v1/projects/{pid}/runs/{mine}/clear-text")).status_code in (403, 404)
