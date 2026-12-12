"""Prompt and answer text is never handed to an admin, an owner or a manager (plan 8.2): not by the permission table, not in any body.

Real text is stored in a company project's runs. Every route is read as each caller with the project selected, and the marker words must not appear
in any answer, while the numbers around them (the run is counted) still do."""

import uuid
from datetime import UTC, datetime

import pytest

from agent_memory.auth.permissions import MANAGER_PERMISSIONS, ORG_PERMISSIONS, PROJECT_PERMISSIONS, role_can
from agent_memory.auth.scope import scoped_can
from agent_memory.models import Job, Run, User

from ._scope_world import EMAILS, scope_world
from ._teams_helpers import sign_in
from ._walk_engine import call, routes

PROMPT, ANSWER = "ZQ-PROMPT-TEXT-7731", "ZQ-ANSWER-TEXT-7731"


@pytest.fixture(autouse=True)
def _dev(monkeypatch):
    monkeypatch.setenv("DEV_LOGIN", "true")


def test_content_view_is_never_in_the_table_for_an_admin_an_owner_or_a_manager():
    for role in ("admin", "owner"):
        assert not role_can(role, "content.view")
    assert "content.view" not in MANAGER_PERMISSIONS
    assert "content.view" in PROJECT_PERMISSIONS and "content.view" not in ORG_PERMISSIONS
    assert role_can("member", "content.view")  # the people who wrote it may read it


async def test_a_manager_is_refused_content_by_the_scope_check_in_every_group(client, session):
    w = await scope_world(client, session)
    me = await session.get(User, uuid.UUID(w["ids"]["manager"]))
    for name in ("Tech", "Platform", "Sales"):
        assert not await scoped_can(session, me, uuid.UUID(w["org"]), "content.view", uuid.UUID(w["g"][name]))
    assert not await scoped_can(session, me, uuid.UUID(w["org"]), "content.view")
    for who in ("owner", "admin"):
        u = await session.get(User, uuid.UUID(w["ids"][who]))
        assert not await scoped_can(session, u, uuid.UUID(w["org"]), "content.view")


async def test_no_answer_to_an_admin_owner_or_manager_holds_prompt_or_answer_text(client, session):
    w = await scope_world(client, session)
    pid = w["pids"]["Platform"]
    job = Job(project_id=pid, name="secret-task", check_kind="ANSWER_KEY", check_config={"fields": ["t"]})
    session.add(job)
    await session.flush()
    run_id = uuid.uuid4()
    session.add(Run(run_id=run_id, job_id=job.job_id, project_id=pid, prompt=PROMPT, output=ANSWER, prompt_hash="h", model="mini", model_version="mini-1",
                    tokens_in=10, tokens_out=5, cost_usd=0.01, outcome="PASS", state="INDEXED", run_kind="PRODUCTION", created_at=datetime.now(UTC)))
    await session.commit()
    await sign_in(client, EMAILS["employee"] if "employee" in EMAILS else "member@example.com")
    seen = await client.get(f"/v1/runs/{run_id}", headers={"X-Project-Id": pid})
    assert PROMPT in seen.text, "the marker must be readable by someone, or this test proves nothing"
    counted = 0
    for identity in ("owner", "admin", "manager"):
        await sign_in(client, EMAILS[identity])
        for method, path in routes():
            if method != "GET" or path.startswith(("/auth", "/v1/demo")) or path == "/v1/flow/stream":
                continue
            r = await call(client, session, w, identity, method, path)
            assert PROMPT not in r.text and ANSWER not in r.text, (identity, path)
            counted += 1
        one = await client.get(f"/v1/runs/{run_id}", headers={"X-Project-Id": pid})  # the one run, by id
        assert PROMPT not in one.text and ANSWER not in one.text, identity
        listed = await client.get("/v1/runs", headers={"X-Project-Id": pid})
        assert listed.status_code == 200 and str(run_id) in listed.text, identity  # the run is counted and listed, only without its text
    assert counted > 100
    # the project key, which a company project keeps from reading text by default, gets none either
    await client.post("/auth/logout")
    r = await client.get("/v1/runs", headers={"X-API-Key": w["keys"]["Platform"]})
    assert PROMPT not in r.text and ANSWER not in r.text
