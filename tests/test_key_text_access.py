"""A company project's key reads stored text only when the project allows it; keys that existed before the rule keep working until replaced (0052)."""

import asyncio
import uuid
from pathlib import Path

import pytest
from sqlalchemy import text

from agent_memory.models import Job, Run

PROMPT, ANSWER = "SECRET PROMPT TEXT", "SECRET ANSWER TEXT"


@pytest.fixture
def dev_login(monkeypatch):
    monkeypatch.setenv("DEV_LOGIN", "true")

    async def sign_in(client, email):
        await client.post("/auth/logout")
        assert (await client.post("/auth/dev/login", json={"email": email})).status_code == 200

    return sign_in


async def add_run(session, pid):
    job = Job(project_id=pid, name="invoice", check_kind="ANSWER_KEY", check_config={"fields": ["t"]})
    session.add(job)
    await session.flush()
    run = Run(run_id=uuid.uuid4(), job_id=job.job_id, project_id=pid, prompt=PROMPT, output=ANSWER, prompt_hash="h", model="mini",
              model_version="mini-2026-09", tokens_in=10, outcome="PASS", cost_usd=0.001, state="INDEXED", tool_calls=[{"name": "t", "id": "c1"}])
    session.add(run)
    await session.commit()
    return str(run.run_id)


@pytest.fixture
async def world(client, dev_login, session):
    await dev_login(client, "owner@example.com")
    org = (await client.post("/v1/organisations", json={"name": "Acme"})).json()["org_id"]
    created = (await client.post("/v1/projects", json={"name": "Shared", "organisation_id": org})).json()
    pid, key = created["project"]["project_id"], created["api_key"]
    run = await add_run(session, pid)
    for role in ("admin", "member"):
        await dev_login(client, "owner@example.com")
        token = (await client.post(f"/v1/organisations/{org}/invites", json={"email": f"{role}@example.com", "role": role})).json()["token"]
        await dev_login(client, f"{role}@example.com")
        assert (await client.post("/v1/invites/accept", json={"token": token})).status_code == 200
    await client.post("/auth/logout")
    return {"org": org, "pid": pid, "key": key, "run": run}


async def read_with(client, key, run):
    await client.post("/auth/logout")
    detail = await client.get(f"/v1/runs/{run}", headers={"X-API-Key": key})
    listing = await client.get("/v1/runs", headers={"X-API-Key": key})
    assert detail.status_code == 200 and listing.status_code == 200
    return detail.json(), listing.json()


def sees_text(detail, listing):
    blob = str(detail) + str(listing)
    seen = (PROMPT in blob, ANSWER in blob)
    assert seen[0] == seen[1], "prompt and answer are shown or hidden together"
    if not seen[0]:
        assert detail["prompt"] is None and detail["output"] is None and detail["tool_calls"] is None
        assert detail["cost_usd"] == 0.001  # the numbers stay
    return seen[0]


async def test_a_key_on_a_default_company_project_cannot_read_the_text_but_still_sees_the_numbers_and_can_write(client, world):
    detail, listing = await read_with(client, world["key"], world["run"])
    assert sees_text(detail, listing) is False
    made = await client.post("/v1/jobs", json={"name": "writes", "check_kind": "LATE_LABEL"}, headers={"X-API-Key": world["key"]})
    assert made.status_code == 201  # a key can still record data


async def test_turning_the_setting_on_lets_the_key_read_text_and_is_recorded_in_the_audit_trail(client, dev_login, world):
    pid, org = world["pid"], world["org"]
    await dev_login(client, "admin@example.com")
    shown = (await client.get(f"/v1/projects/{pid}")).json()
    assert shown["text_readable_by_key"] is False and shown["key_text_grandfathered"] is False
    on = await client.patch(f"/v1/projects/{pid}", json={"text_readable_by_key": True})
    assert on.status_code == 200 and on.json()["text_readable_by_key"] is True
    await client.patch(f"/v1/projects/{pid}", json={"text_readable_by_key": True})  # the same again: no second entry
    detail, listing = await read_with(client, world["key"], world["run"])
    assert sees_text(detail, listing) is True
    await dev_login(client, "owner@example.com")
    events = [e for e in (await client.get(f"/v1/organisations/{org}/events")).json() if e["action"] == "key_text_access_changed"]
    assert len(events) == 1 and events[0]["actor"] == "admin@example.com" and events[0]["detail"]["enabled"] is True
    assert events[0]["detail"]["project_id"] == pid
    await dev_login(client, "admin@example.com")
    await client.patch(f"/v1/projects/{pid}", json={"text_readable_by_key": False})
    detail, listing = await read_with(client, world["key"], world["run"])
    assert sees_text(detail, listing) is False


async def test_only_an_admin_or_owner_can_change_it_and_a_key_cannot(client, dev_login, world):
    pid = world["pid"]
    await dev_login(client, "member@example.com")
    assert (await client.patch(f"/v1/projects/{pid}", json={"text_readable_by_key": True})).status_code == 403
    await client.post("/auth/logout")
    refused = await client.patch(f"/v1/projects/{pid}", json={"text_readable_by_key": True}, headers={"X-API-Key": world["key"]})
    assert refused.status_code in (401, 403, 404)
    await dev_login(client, "member@example.com")
    [shown] = (await client.get(f"/v1/projects?workspace={world['org']}")).json()
    assert shown["text_readable_by_key"] is False and shown["key_text_grandfathered"] is False  # members are not shown the setting


async def test_an_admin_replacing_the_key_can_then_no_longer_read_text(client, dev_login, world):
    pid = world["pid"]
    await dev_login(client, "admin@example.com")
    new_key = (await client.post(f"/v1/projects/{pid}/key")).json()["api_key"]
    detail, listing = await read_with(client, new_key, world["run"])
    assert sees_text(detail, listing) is False


async def test_a_key_that_existed_before_the_rule_keeps_reading_until_it_is_replaced_and_the_flag_shows_it(client, dev_login, session, world):
    pid = world["pid"]
    await session.execute(text("UPDATE projects SET key_text_grandfathered = true WHERE project_id = :p"), {"p": pid})  # what 0052 did to old projects
    await session.commit()
    detail, listing = await read_with(client, world["key"], world["run"])
    assert sees_text(detail, listing) is True
    await dev_login(client, "admin@example.com")
    shown = (await client.get(f"/v1/projects/{pid}")).json()
    assert shown["text_readable_by_key"] is True and shown["key_text_grandfathered"] is True
    new_key = (await client.post(f"/v1/projects/{pid}/key")).json()["api_key"]
    assert (await client.get(f"/v1/projects/{pid}")).json()["key_text_grandfathered"] is False
    detail, listing = await read_with(client, new_key, world["run"])
    assert sees_text(detail, listing) is False  # the admin who replaced it cannot read text with the new key


async def test_switching_the_setting_off_ends_the_grandfathering(client, dev_login, session, world):
    pid = world["pid"]
    await session.execute(text("UPDATE projects SET key_text_grandfathered = true WHERE project_id = :p"), {"p": pid})
    await session.commit()
    await dev_login(client, "admin@example.com")
    off = (await client.patch(f"/v1/projects/{pid}", json={"text_readable_by_key": False})).json()
    assert off["text_readable_by_key"] is False and off["key_text_grandfathered"] is False
    detail, listing = await read_with(client, world["key"], world["run"])
    assert sees_text(detail, listing) is False


async def test_a_personal_project_key_still_reads_the_text_of_its_own_owner(client, dev_login, session):
    await dev_login(client, "solo@example.com")
    created = (await client.post("/v1/projects", json={"name": "Mine"})).json()
    run = await add_run(session, created["project"]["project_id"])
    detail, listing = await read_with(client, created["api_key"], run)
    assert sees_text(detail, listing) is True


async def test_0052_flags_existing_company_projects_and_not_personal_or_new_ones_and_goes_down_and_up(engine, migrated_url, monkeypatch):
    from alembic import command
    from alembic.config import Config

    root = Path(__file__).resolve().parents[1]
    monkeypatch.setenv("DATABASE_URL", migrated_url)
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "migrations"))
    org = uuid.uuid4()
    try:
        await asyncio.to_thread(command.downgrade, cfg, "0051")
        async with engine.begin() as conn:
            cols = {r[0] for r in (await conn.execute(text("SELECT column_name FROM information_schema.columns WHERE table_name='projects'"))).all()}
            assert "text_readable_by_key" not in cols
            await conn.execute(text("INSERT INTO organisations (org_id, name) VALUES (:o, 'Old Co')"), {"o": org})
            await conn.execute(text("INSERT INTO projects (project_id, slug, api_key_hash, organisation_id) VALUES ('old-co','old-co','h',:o)"), {"o": org})
            await conn.execute(text("INSERT INTO projects (project_id, slug, api_key_hash) VALUES ('old-solo','old-solo','h')"))
        await asyncio.to_thread(command.upgrade, cfg, "head")
        async with engine.begin() as conn:
            rows = {r[0]: (r[1], r[2]) for r in (await conn.execute(text(
                "SELECT project_id, text_readable_by_key, key_text_grandfathered FROM projects WHERE project_id IN ('old-co','old-solo')"))).all()}
            assert rows == {"old-co": (False, True), "old-solo": (False, False)}
            await conn.execute(text("INSERT INTO projects (project_id, slug, api_key_hash, organisation_id) VALUES ('new-co','new-co','h',:o)"), {"o": org})
            assert (await conn.execute(text("SELECT key_text_grandfathered FROM projects WHERE project_id='new-co'"))).scalar_one() is False
    finally:
        await asyncio.to_thread(command.upgrade, cfg, "head")
        async with engine.begin() as conn:
            await conn.execute(text("DELETE FROM projects WHERE project_id IN ('old-co','old-solo','new-co')"))
            await conn.execute(text("DELETE FROM organisations WHERE org_id = :o"), {"o": org})
