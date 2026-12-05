"""Package to server, end to end and without a network: the Python auto-capture patches a fake provider client, and its
sender posts each payload to the FastAPI app in-process with the project key (embedded Postgres)."""

import asyncio
import json
import sys

import pytest
from sqlalchemy import select, text

from agent_memory import autocapture as ac
from agent_memory.fingerprint import fingerprint
from agent_memory.ingest import group_key_for
from agent_memory.models import CallGroup, Project, Run
from agent_memory.security import generate_key, hash_key
from tests.test_autocapture import SYSTEM, fake_openai

USER_TEXT = "secret user words from bob@example.com"


class Bridge:
    """The auto-capture sender: submit() runs on the app's worker thread and posts to the app on the test's loop."""

    def __init__(self, client, loop, headers):
        self.client, self.loop, self.headers = client, loop, headers
        self.sent = []  # (payload, response)

    def submit(self, payload):
        fut = asyncio.run_coroutine_threadsafe(self.client.post("/v1/runs", json=payload, headers=self.headers), self.loop)
        resp = fut.result(30)
        self.sent.append((payload, resp))
        return resp.status_code < 300


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    for name in ("TOKENHERON_API_URL", "TOKENHERON_API_KEY", "TOKENHERON_SEND_TEXT", "TOKENHERON_NORMALISE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    saved = (ac._S.sender, ac._S.config)
    yield
    ac._S.sender, ac._S.config = saved
    ac._uninstall_http()
    for name in [n for n in sys.modules if n.split(".")[0] in ("openai", "anthropic", "google") and n in ac.TARGETS]:
        sys.modules.pop(name, None)


async def make_project(session, project_id):
    key = generate_key()
    session.add(Project(project_id=project_id, api_key_hash=hash_key(key)))
    await session.commit()
    return key, {"X-API-Key": key}


@pytest.fixture
async def world(client, session):
    key, headers = await make_project(session, "demo")
    bridge = Bridge(client, asyncio.get_running_loop(), headers)
    assert ac.instrument(api_key=key, sender=bridge)
    return {"bridge": bridge, "headers": headers, "key": key, "module": fake_openai(), "client": client, "session": session}


def _create(module, system=SYSTEM, user=USER_TEXT, task=None):
    messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    client = module.Completions()
    if task is None:
        return client.create(model="gpt-test", messages=messages)
    with ac.task(task):
        return client.create(model="gpt-test", messages=messages)


async def drive(world, **kw):
    """One provider call through the patched fake, then the status the server gave to what the package sent."""
    before = len(world["bridge"].sent)
    await asyncio.to_thread(_create, world["module"], **kw)
    assert len(world["bridge"].sent) == before + 1
    payload, resp = world["bridge"].sent[-1]
    return payload, resp


async def groups(world, status="candidate"):
    r = await world["client"].get(f"/v1/groups?status={status}", headers=world["headers"])
    return r.json()["items"]


async def test_a_first_call_makes_a_candidate_group_and_a_repeat_joins_it_while_new_text_makes_another(world):
    payload, resp = await drive(world)
    assert resp.status_code == 202 and "job" not in payload
    [g] = await groups(world)
    assert g["run_count"] == 1 and g["model"] == "gpt-test" and g["status"] == "candidate" and g["job"] is None
    assert g["call_site"].endswith(":_create"), g["call_site"]
    blob = json.dumps([g]) + (await world["client"].get("/v1/groups?status=all", headers=world["headers"])).text
    assert "group_key" not in blob and "key_id" not in blob and payload["group_key"] not in blob
    assert (await world["client"].get("/v1/jobs", headers=world["headers"])).json() == []
    await drive(world)
    [g] = await groups(world)
    assert g["run_count"] == 2  # same instruction text: the same group
    await drive(world, system="You write haiku about autumn.")
    items = await groups(world)
    assert sorted(x["run_count"] for x in items) == [1, 2]  # different instruction text: a second group


async def test_naming_makes_the_task_with_its_runs_and_the_next_call_goes_straight_to_it(world):
    client, headers = world["client"], world["headers"]
    await drive(world)
    await drive(world)
    [g] = await groups(world)
    named = await client.post(f"/v1/groups/{g['group_id']}/name", json={"name": "read-invoices"}, headers=headers)
    assert named.status_code == 200
    stored = len((await world["session"].execute(select(Run))).scalars().all())
    assert named.json()["routed_runs"] == stored == 2
    [job] = (await client.get("/v1/jobs", headers=headers)).json()
    assert job["name"] == "read-invoices" and job["run_count"] == 2
    assert await groups(world) == []
    payload, resp = await drive(world)  # a third call with the same instruction text
    assert resp.status_code == 202 and "job" not in payload  # the package still sends no task name: the server routes it
    assert len((await client.get("/v1/runs?job=read-invoices", headers=headers)).json()["items"]) == 3
    [done] = await groups(world, "named")
    assert done["job"] == "read-invoices" and done["run_count"] == 3
    assert await groups(world) == []


async def test_the_key_the_package_sends_is_a_sha256_the_server_rekeys_per_project(world, session):
    payload, _ = await drive(world)
    client_key = payload["group_key"]
    assert client_key == fingerprint(SYSTEM) and len(client_key) == 64
    stored = (await session.execute(select(CallGroup))).scalar_one()
    assert stored.group_key != client_key and stored.group_key == group_key_for("demo", client_key)
    key2, headers2 = await make_project(session, "rival")
    world["bridge"].headers = headers2
    payload2, resp2 = await drive(world)
    assert resp2.status_code == 202 and payload2["group_key"] == client_key  # the package sends the same fingerprint
    rows = (await session.execute(select(CallGroup))).scalars().all()
    assert len(rows) == 2 and len({r.group_key for r in rows}) == 2 and {r.project_id for r in rows} == {"demo", "rival"}
    assert len(await groups({**world, "headers": headers2})) == 1
    [mine] = await groups(world)  # the first project's own list holds only its own group, with its own single run
    assert mine["run_count"] == 1


async def test_by_default_the_end_user_text_never_reaches_the_database_or_a_response(world, session):
    client, headers = world["client"], world["headers"]
    payload, _ = await drive(world)
    assert payload["prompt"] == "[instruction fingerprint only]" and payload["output"] == "[withheld]"
    [g] = await groups(world)
    assert g["sample_preview"] is None
    [g2] = await groups(world, "all")
    named = await client.post(f"/v1/groups/{g2['group_id']}/name", json={"name": "read-invoices"}, headers=headers)
    bodies = [named.text]
    for url in ("/v1/groups?status=all", "/v1/jobs", "/v1/runs?job=read-invoices", "/v1/insights/spend", "/v1/insights/daily", "/v1/flow"):
        bodies.append((await client.get(url, headers=headers)).text)
    rows = (await session.execute(text("SELECT row_to_json(r)::text FROM runs r"))).scalars().all()
    groups_rows = (await session.execute(text("SELECT row_to_json(c)::text FROM call_groups c"))).scalars().all()
    outbox = (await session.execute(text("SELECT payload::text FROM outbox"))).scalars().all()
    blob = " ".join(bodies + rows + groups_rows + outbox) + json.dumps(payload)
    for secret in ("secret user words", "bob@example.com", "invoice reader", "answer for jane"):
        assert secret not in blob, secret
    run = (await session.execute(select(Run))).scalar_one()
    assert run.prompt == "[instruction fingerprint only]" and run.output == "[withheld]"


async def test_with_send_text_the_redacted_text_is_stored_and_shown_as_a_sample(client, session):
    key, headers = await make_project(session, "demo")
    bridge = Bridge(client, asyncio.get_running_loop(), headers)
    assert ac.instrument(api_key=key, sender=bridge, send_text=True)
    module = fake_openai()
    await asyncio.to_thread(_create, module)
    payload, resp = bridge.sent[-1]
    assert resp.status_code == 202 and payload["prompt"] == "secret user words from [email]"
    [g] = (await client.get("/v1/groups", headers=headers)).json()["items"]
    assert g["sample_preview"] == "secret user words from [email]"
    run = (await session.execute(select(Run))).scalar_one()
    assert run.prompt == "secret user words from [email]" and run.output == "answer for [email]"
    everything = " ".join((await session.execute(text("SELECT row_to_json(r)::text FROM runs r"))).scalars().all()) + g["sample_preview"]
    assert "bob@example.com" not in everything and "invoice reader" not in everything  # redacted, and the system text is never sent


async def test_an_explicit_task_label_goes_to_that_job_and_an_unknown_one_is_rejected_not_grouped(world):
    client, headers = world["client"], world["headers"]
    assert (await client.post("/v1/jobs", json={"name": "read-invoices", "check_kind": "LATE_LABEL"}, headers=headers)).status_code == 201
    payload, resp = await drive(world, task="read-invoices")
    assert resp.status_code == 202 and payload["job"] == "read-invoices" and "group_key" not in payload
    assert len((await client.get("/v1/runs?job=read-invoices", headers=headers)).json()["items"]) == 1
    assert await groups(world, "all") == []  # an explicit label never touches a group
    payload, resp = await drive(world, task="no-such-job")
    assert resp.status_code == 404 and payload["job"] == "no-such-job"
    assert await groups(world, "all") == []  # rejected, not silently held
    assert len((await client.get("/v1/runs", headers=headers)).json()["items"]) == 1
