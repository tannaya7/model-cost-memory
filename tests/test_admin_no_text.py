"""An admin or owner can never read what people wrote. Company data is poisoned with one unique marker (prompt, answer, tool
arguments, group sample), then every route an admin or owner can call is walked: the marker must be in no response body.

Real Postgres, made-up data, no external connection."""

import re
import uuid
from datetime import UTC, datetime, timedelta

import pytest

from agent_memory.auth.access import role_can
from agent_memory.models import CallGroup, Job, Run

from .test_workspace_route_matrix import MANAGE_ROUTES, PROJECT_ROUTES

MARKER = "ZQ-MARKER-7f3a9c-secret-words"


@pytest.fixture
def dev_login(monkeypatch):
    monkeypatch.setenv("DEV_LOGIN", "true")

    async def sign_in(client, email):
        await client.post("/auth/logout")
        assert (await client.post("/auth/dev/login", json={"email": email})).status_code == 200

    return sign_in


async def _poisoned(client, dev_login, session):
    await dev_login(client, "owner@example.com")
    org = (await client.post("/v1/organisations", json={"name": "Acme"})).json()["org_id"]
    pid = (await client.post("/v1/projects", json={"name": "Shared", "organisation_id": org})).json()["project"]["project_id"]
    for email, role in (("admin@example.com", "admin"), ("member@example.com", "member")):
        await dev_login(client, "owner@example.com")
        token = (await client.post(f"/v1/organisations/{org}/invites", json={"email": email, "role": role})).json()["token"]
        await dev_login(client, email)
        assert (await client.post("/v1/invites/accept", json={"token": token})).status_code == 200
    job = Job(project_id=pid, name="summarise", check_kind="ANSWER_KEY", check_config={"fields": ["t"]})
    session.add(job)
    await session.flush()
    group = CallGroup(project_id=pid, group_key="k", sample=MARKER, status="candidate", run_count=1)
    session.add(group)
    run_ids = []
    for i in range(3):
        rid = uuid.uuid4()
        run_ids.append(rid)
        session.add(Run(
            run_id=rid, job_id=job.job_id, project_id=pid, prompt=f"{MARKER} prompt {i}", output=f"{MARKER} answer",
            tool_calls=[{"name": "search", "args": {"q": MARKER}}], prompt_hash="h", model="mini", model_version="mini-1",
            tokens_in=100, tokens_out=10, cost_usd=0.01, usage_shape="openai_chat", outcome="PASS", state="INDEXED",
            created_at=datetime.now(UTC) - timedelta(hours=i + 1)))
    await session.commit()
    return org, pid, "summarise", str(run_ids[0]), str(group.group_id)


def _fill(path, org, pid, job, run_id, group_id):
    values = {"org_id": org, "project_id": pid, "job": job, "run_id": run_id, "group_id": group_id}
    return re.sub(r"\{([^}]+)\}", lambda m: values.get(m.group(1), "x1"), path)


def test_admin_and_owner_do_not_hold_the_text_permission_in_a_company():
    assert not role_can("admin", "content.view") and not role_can("owner", "content.view")
    assert role_can("member", "content.view") and not role_can("viewer", "content.view")


@pytest.mark.parametrize("who", ["admin@example.com", "owner@example.com"])
async def test_no_route_an_admin_or_owner_can_call_returns_the_text(client, dev_login, session, who):
    org, pid, job, run_id, group_id = await _poisoned(client, dev_login, session)
    # control: a plain member does see the text, so the marker really is reachable and this test can fail
    await dev_login(client, "member@example.com")
    seen = await client.get(f"/v1/runs/{run_id}", headers={"X-Project-Id": pid})
    assert seen.status_code == 200 and MARKER in seen.text
    await dev_login(client, who)
    leaks, walked = [], 0
    routes = [(m, p) for m, p in PROJECT_ROUTES + MANAGE_ROUTES if m in ("GET", "POST", "PUT", "PATCH")]
    routes += [("GET", f"/v1/organisations/{{org_id}}/{tail}") for tail in
               ("members", "invites", "events", "overview", "overview/export.csv", "notice", "me", "rollups")]
    for method, path in routes:
        url = _fill(path, org, pid, job, run_id, group_id)
        if url.endswith("/stream") or "/flow/stream" in url:
            continue  # an endless stream: its events carry labels only and are checked in the flow tests
        r = await client.request(method, url, headers={"X-Project-Id": pid}, json={})
        walked += 1
        if MARKER in r.text:
            leaks.append((method, path, r.status_code))
    assert walked > 30
    assert not leaks, leaks
    # the text endpoints answer, but without the text
    r = await client.get(f"/v1/runs/{run_id}", headers={"X-Project-Id": pid})
    assert MARKER not in r.text
    r = await client.get("/v1/runs", headers={"X-Project-Id": pid})
    assert MARKER not in r.text
    r = await client.get("/v1/groups?status=all", headers={"X-Project-Id": pid})
    assert r.status_code == 200 and MARKER not in r.text
