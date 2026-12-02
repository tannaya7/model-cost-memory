"""Tenant isolation, route by route: a key or a signed-in session of project A must get 404 (or the product's own 403)
for project B's ids, nothing of B may appear in anything A reads, and B's data must be unchanged after A's write attempts.

Alice owns project A. Bob owns project B (personal) and a company with a company project. Every B record carries a
BSECRET marker, so a leak is found by text as well as by status. Real Postgres, made-up emails, no external connection."""

import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import func, select, text

from agent_memory import api as api_module
from agent_memory.models import Alert, CallGroup, FlowEvent, Job, Membership, OrgInvite, Organisation, Project, Retest, Run, UsageLimit

MODES = ["key", "session", "foreign"]  # A's project key | A signed in on A's project | A signed in, naming B's project
MARKERS = ["BSECRET-PROMPT", "BSECRET-ANSWER", "BSECRET-ALERT", "BSECRET-LIMIT", "BSECRET-FLOW", "BSECRET-SAMPLE", "BSECRET-site",
           "bsecret-feature", "bsecret-agent", "bsecret-model", "zeta-billing", "bob@example.com"]


@pytest.fixture
async def w(client, session, monkeypatch):
    monkeypatch.setenv("DEV_LOGIN", "true")
    world = SimpleNamespace(cur=None)

    async def login(email):
        if world.cur != email:
            await client.post("/auth/logout")
            assert (await client.post("/auth/dev/login", json={"email": email})).status_code == 200
            world.cur = email

    async def logout():
        if world.cur is not None:
            await client.post("/auth/logout")
            world.cur = None

    world.login, world.logout = login, logout
    for who in ("alice", "bob"):
        await login(f"{who}@example.com")
        made = (await client.post("/v1/projects", json={"name": f"{who} app"})).json()
        setattr(world, f"{who}_pid", made["project"]["project_id"])
        setattr(world, f"{who}_key", made["api_key"])
    world.bob_uid = (await client.get("/v1/me")).json()["user_id"]
    world.org = (await client.post("/v1/organisations", json={"name": "Bob Company"})).json()["org_id"]
    world.pc = (await client.post("/v1/projects", json={"name": "bob team app", "organisation_id": world.org})).json()["project"]["project_id"]
    await session.execute(text("UPDATE projects SET plan = 'pro'"))  # new projects start free; trials need pro

    now = datetime.now(UTC)
    a_job = Job(project_id=world.alice_pid, name="a-task", check_kind="LATE_LABEL", check_config={})
    b_job = Job(project_id=world.bob_pid, name="zeta-billing", check_kind="LATE_LABEL", check_config={}, description="original")
    c_job = Job(project_id=world.pc, name="zeta-billing", check_kind="LATE_LABEL", check_config={})
    session.add_all([a_job, b_job, c_job])
    await session.flush()

    def run(job, pid, outcome="PASS", **kw):
        return Run(run_id=uuid.uuid4(), job_id=job.job_id if job else None, project_id=pid, prompt="BSECRET-PROMPT", output="BSECRET-ANSWER",
                   prompt_hash="h", model="bsecret-model", model_version="bsecret-model-1", tokens_in=100, tokens_out=50, cost_usd=0.5,
                   outcome=outcome, state="INDEXED" if outcome != "UNKNOWN" else "CAPTURED", feature="bsecret-feature", agent="bsecret-agent",
                   created_at=now - timedelta(hours=1), **kw)

    a_run = Run(run_id=uuid.uuid4(), job_id=a_job.job_id, project_id=world.alice_pid, prompt="alice prompt", output="alice answer",
                prompt_hash="ha", model="alice-model", model_version="alice-model-1", tokens_in=10, outcome="PASS", state="INDEXED", cost_usd=0.01)
    b_run, b_unk, c_run = run(b_job, world.bob_pid), run(b_job, world.bob_pid, "UNKNOWN"), run(c_job, world.pc)
    g1 = CallGroup(project_id=world.bob_pid, group_key="a" * 64, call_site="BSECRET-site.py:fn", sample="BSECRET-SAMPLE", run_count=1, model="bsecret-model")
    g2 = CallGroup(project_id=world.bob_pid, group_key="b" * 64, call_site="BSECRET-site.py:other", sample="BSECRET-SAMPLE", run_count=0)
    alert = Alert(job_id=b_job.job_id, kind="BUDGET", detail={"summary": "BSECRET-ALERT"}, dedupe_key="x")
    limit = UsageLimit(project_id=world.bob_pid, name="BSECRET-LIMIT", window_hours=168, resets_at=now + timedelta(days=3), measure="PERCENT",
                       reported_used=0.1, reported_at=now)
    retest = Retest(job_id=b_job.job_id, project_id=world.bob_pid, candidate_model="bsecret-model", trigger="MANUAL", status="DONE", budget_usd=1)
    session.add_all([a_run, b_run, b_unk, c_run, g1, g2, alert, limit, retest,
                     FlowEvent(project_id=world.bob_pid, stage="api", message="BSECRET-FLOW")])
    await session.flush()
    session.add(Run(run_id=uuid.uuid4(), job_id=None, group_id=g1.group_id, project_id=world.bob_pid, prompt="BSECRET-PROMPT", output="BSECRET-ANSWER",
                    prompt_hash="hg", model="bsecret-model", model_version="bsecret-model-1", outcome="UNKNOWN", state="CAPTURED"))
    await session.commit()
    world.ids = dict(run_id=str(b_run.run_id), unk=str(b_unk.run_id), c_run=str(c_run.run_id), job="zeta-billing", alert_id=str(alert.alert_id),
                     limit_id=str(limit.limit_id), retest_id=str(retest.retest_id), group_id=str(g1.group_id), group2=str(g2.group_id))
    world.secrets = MARKERS + [world.bob_pid, world.pc, world.bob_key, world.bob_uid, world.org, *world.ids.values()]
    world.a_run = str(a_run.run_id)

    async def call(mode, method, path, body=None):
        """One request as Alice, in the given mode. `path` may use the B ids by name, e.g. /v1/runs/{run_id}."""
        path = path.format(**world.ids, pid=world.bob_pid, pc=world.pc, org=world.org, bob_uid=world.bob_uid)
        if mode == "key":
            await logout()
            headers = {"X-API-Key": world.alice_key}
        else:
            await login("alice@example.com")
            headers = {"X-Project-Id": world.bob_pid if mode == "foreign" else world.alice_pid}
        kw = {"json": body} if body is not None else {}
        return await client.request(method, path, headers=headers, **kw)

    world.call = call

    def leaks(response, path):
        seen = response.text.lower()
        return [s for s in world.secrets if s.lower() in seen and s.lower() not in path.format(**world.ids, pid=world.bob_pid, pc=world.pc, org=world.org, bob_uid=world.bob_uid).lower()]

    world.leaks = leaks
    return world


# ---- B's ids, used by A -----------------------------------------------------------------------------------------

ID_ROUTES = [
    ("GET", "/v1/runs/{run_id}", None),
    ("GET", "/v1/runs/{unk}", None),
    ("POST", "/v1/runs/{unk}/label", {"outcome": "FAIL", "reason": "attack"}),
    ("POST", "/v1/runs/{run_id}/label", {"outcome": "FAIL"}),
    ("POST", "/v1/alerts/{alert_id}/resolve", None),
    ("PUT", "/v1/limits/{limit_id}/used", {"used_percent": 99}),
    ("DELETE", "/v1/limits/{limit_id}", None),
    ("POST", "/v1/groups/{group_id}/name", {"name": "stolen-task"}),
    ("POST", "/v1/groups/{group_id}/name", {"existing_job": "a-task"}),
    ("POST", "/v1/groups/{group_id}/ignore", None),
    ("POST", "/v1/groups/{group_id}/merge", {"into": "{group2}"}),
    ("PATCH", "/v1/jobs/{job}", {"description": "hacked"}),
    ("PATCH", "/v1/jobs/{job}", {"check_kind": "RULES", "check_config": {"rules": [{"type": "non_empty"}]}}),
    ("DELETE", "/v1/jobs/{job}/summary", None),
    ("GET", "/v1/jobs/{job}/recommendation", None),
    ("GET", "/v1/jobs/{job}/history", None),
    ("GET", "/v1/jobs/{job}/regressions", None),
    ("GET", "/v1/jobs/{job}/insights", None),
    ("GET", "/v1/jobs/{job}/health", None),
    ("GET", "/v1/jobs/{job}/profile", None),
    ("GET", "/v1/jobs/{job}/retests", None),
    ("GET", "/v1/jobs/{job}/retest/{retest_id}", None),
    ("POST", "/v1/jobs/{job}/retest/{retest_id}/stop", None),
    ("POST", "/v1/jobs/{job}/retest/preview", {"candidate_model": "bsecret-model", "budget_usd": 1}),
    ("POST", "/v1/jobs/{job}/retest", {"candidate_model": "bsecret-model", "budget_usd": 1, "confirmation": "x" * 30}),
    ("GET", "/v1/insights/prompt-versions?job={job}", None),
]


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("method,path,body", ID_ROUTES, ids=[f"{m} {p}" for m, p, _ in ID_ROUTES])
async def test_another_projects_ids_are_404_and_reveal_nothing(w, mode, method, path, body):
    body = {k: v.format(**w.ids) if isinstance(v, str) else v for k, v in body.items()} if body else body
    r = await w.call(mode, method, path, body)
    assert r.status_code == 404, (r.status_code, r.text[:200])
    assert not w.leaks(r, path), w.leaks(r, path)


async def test_after_all_those_attempts_b_is_exactly_as_it_was(client, session, w):
    for mode in MODES:
        for method, path, body in ID_ROUTES:
            if method == "GET":
                continue
            body = {k: v.format(**w.ids) if isinstance(v, str) else v for k, v in body.items()} if body else body
            await w.call(mode, method, path, body)
    session.expire_all()
    ids = w.ids
    unk = await session.get(Run, uuid.UUID(ids["unk"]))
    assert (unk.outcome, unk.state, unk.outcome_reason) == ("UNKNOWN", "CAPTURED", None)
    done = await session.get(Run, uuid.UUID(ids["run_id"]))
    assert (done.outcome, done.prompt, done.output) == ("PASS", "BSECRET-PROMPT", "BSECRET-ANSWER")
    assert (await session.get(Alert, uuid.UUID(ids["alert_id"]))).resolved_at is None
    limit = await session.get(UsageLimit, uuid.UUID(ids["limit_id"]))
    assert limit is not None and float(limit.reported_used) == pytest.approx(0.1)
    for key, status in (("group_id", "candidate"), ("group2", "candidate")):
        group = await session.get(CallGroup, uuid.UUID(ids[key]))
        assert (group.status, group.job_id, group.merged_into) == (status, None, None)
    job = (await session.execute(select(Job).where(Job.project_id == w.bob_pid))).scalar_one()
    assert (job.description, job.check_kind, job.check_version) == ("original", "LATE_LABEL", 1)
    assert (await session.get(Retest, uuid.UUID(ids["retest_id"]))).status == "DONE"
    assert (await session.execute(select(func.count()).select_from(Retest))).scalar_one() == 1
    # and nothing was created in A or B by the attempts: no new job in A, no new group task
    assert [j for (j,) in (await session.execute(select(Job.name).where(Job.project_id == w.alice_pid)))] == ["a-task"]
    # B's own key still reads everything
    r = await client.get(f"/v1/runs/{ids['run_id']}", headers={"X-API-Key": w.bob_key})
    assert r.status_code == 200 and r.json()["prompt"] == "BSECRET-PROMPT"


async def test_positive_control_b_sees_its_own_data(client, w):
    """If this fails the markers prove nothing: B's own key must read its own marked data."""
    await w.logout()
    h = {"X-API-Key": w.bob_key}
    assert "BSECRET-ALERT" in (await client.get("/v1/alerts", headers=h)).text
    assert "BSECRET-LIMIT" in (await client.get("/v1/limits", headers=h)).text
    assert "zeta-billing" in (await client.get("/v1/jobs", headers=h)).text
    assert "BSECRET-FLOW" in (await client.get("/v1/flow", headers=h)).text
    assert "BSECRET-site" in (await client.get("/v1/groups?status=all", headers=h)).text


# ---- everything A can list, read or download holds none of B ---------------------------------------------------

READS = [
    "/v1/jobs", "/v1/runs", "/v1/runs?days=365", "/v1/runs?job=zeta-billing", "/v1/alerts", "/v1/limits", "/v1/limits/fit",
    "/v1/groups?status=all", "/v1/flow", "/v1/models", "/v1/notices", "/v1/news",
    "/v1/insights/spend", "/v1/insights/latency", "/v1/insights/plan-fee", "/v1/insights/features", "/v1/insights/planner?job=a-task",
    "/v1/insights/coverage", "/v1/insights/cost-receipt", "/v1/insights/projection", "/v1/insights/changes", "/v1/insights/savings",
    "/v1/insights/tool-servers", "/v1/insights/agent-tasks", "/v1/insights/daily", "/v1/insights/agents", "/v1/insights/prompts?show_text=true",
    "/v1/retest/limits",
]
EXPORTS = ["/v1/runs/export.csv", "/v1/insights/export.csv", "/v1/insights/features/export.csv", "/v1/insights/planner/export.csv?job=a-task"]


@pytest.mark.parametrize("mode", ["key", "session"])
@pytest.mark.parametrize("path", READS)
async def test_a_reads_nothing_of_b(w, mode, path):
    r = await w.call(mode, "GET", path)
    assert r.status_code == 200, (r.status_code, r.text[:200])
    assert not w.leaks(r, path), w.leaks(r, path)


@pytest.mark.parametrize("path", EXPORTS)
async def test_a_csv_downloads_hold_none_of_b(w, path):
    key = await w.call("key", "GET", path)
    assert key.status_code == 403 and not w.leaks(key, path)  # a project key never exports (export.run is for people)
    own = await w.call("session", "GET", path)
    assert own.status_code == 200 and own.headers["content-type"].startswith("text/csv")
    assert not w.leaks(own, path), w.leaks(own, path)
    assert "alice-model" in own.text or "a-task" in own.text or "planner" in path or "features" in path  # A's own rows are there


@pytest.mark.parametrize("target", ["bob_pid", "pc"])
@pytest.mark.parametrize("path", READS + EXPORTS)
async def test_a_foreign_project_header_is_404_on_every_read(client, w, target, path):
    await w.login("alice@example.com")
    r = await client.get(path, headers={"X-Project-Id": getattr(w, target)})
    assert r.status_code == 404 and not w.leaks(r, path), (r.status_code, r.text[:200])


async def test_the_company_project_ids_are_404_too(client, w):
    await w.login("alice@example.com")
    h = {"X-Project-Id": w.pc}
    for method, path, body in (("GET", f"/v1/runs/{w.ids['c_run']}", None), ("POST", f"/v1/runs/{w.ids['c_run']}/label", {"outcome": "PASS"}),
                               ("GET", "/v1/jobs/zeta-billing/recommendation", None), ("POST", "/v1/limits", {
                                   "name": "x", "window_hours": 5, "measure": "REQUESTS", "size": 5, "resets_at": "2030-01-01T00:00:00Z"})):
        r = await client.request(method, path, headers=h, **({"json": body} if body else {}))
        assert r.status_code == 404, (path, r.status_code)
    # and Alice's own project with the company project's run id
    assert (await w.call("session", "GET", f"/v1/runs/{w.ids['c_run']}")).status_code == 404


# ---- setup routes named by project id (signed-in people only) --------------------------------------------------

PROJECT_ROUTES = [
    ("GET", "/v1/projects/{pid}", None), ("PATCH", "/v1/projects/{pid}", {"billing_mode": "subscription"}),
    ("PATCH", "/v1/projects/{pid}/plan", {"plan": "free"}), ("POST", "/v1/projects/{pid}/key", None),
    ("DELETE", "/v1/projects/{pid}?confirm={pid}", None), ("DELETE", "/v1/projects/{pid}/tool-inputs", None),
    ("POST", "/v1/projects/{pid}/runs/{run_id}/clear-text", None),
    ("DELETE", "/v1/projects/{pid}/jobs/zeta-billing?confirm=zeta-billing", None),
    ("GET", "/v1/projects/{pid}/plan-request", None), ("DELETE", "/v1/projects/{pid}/plan-notice", None),
    ("GET", "/v1/projects/{pc}", None), ("PATCH", "/v1/projects/{pc}", {"billing_mode": "subscription"}), ("POST", "/v1/projects/{pc}/key", None),
    ("POST", "/v1/projects/{pc}/runs/{c_run}/clear-text", None),
    ("DELETE", "/v1/projects/{pc}?confirm={pc}", None),
]


@pytest.mark.parametrize("method,path,body", PROJECT_ROUTES, ids=[f"{m} {p}" for m, p, _ in PROJECT_ROUTES])
async def test_project_setup_routes_are_404_for_someone_elses_project(w, method, path, body):
    r = await w.call("session", method, path, body)
    # the plan switch is for the server owner only: everyone else gets the same 403 whether the project exists or not (no oracle)
    expected = 403 if path.endswith("/plan") else 404
    assert r.status_code == expected, (r.status_code, r.text[:200])
    assert not w.leaks(r, path), w.leaks(r, path)


async def test_clear_text_on_own_project_with_b_run_id_is_404_and_b_text_survives(client, session, w):
    assert (await w.call("session", "POST", "/v1/projects/" + w.alice_pid + "/runs/{run_id}/clear-text")).status_code == 404
    for method, path, body in PROJECT_ROUTES:
        if method != "GET":
            await w.call("session", method, path, body)
    session.expire_all()
    run = await session.get(Run, uuid.UUID(w.ids["run_id"]))
    assert run.prompt == "BSECRET-PROMPT" and run.content_removed_at is None
    assert (await session.get(Run, uuid.UUID(w.ids["c_run"]))).prompt == "BSECRET-PROMPT"
    for pid in (w.bob_pid, w.pc):
        assert (await session.get(Project, pid)) is not None
    assert (await client.get("/v1/jobs", headers={"X-API-Key": w.bob_key})).status_code == 200  # B's key was not rotated
    assert (await session.execute(select(func.count()).select_from(Job).where(Job.project_id == w.bob_pid))).scalar_one() == 1
    assert (await session.get(Project, w.bob_pid)).billing_mode == "per_use" and (await session.get(Project, w.bob_pid)).plan == "pro"


async def test_alice_never_sees_bobs_projects_or_company_in_her_lists(client, w):
    await w.login("alice@example.com")
    for path in ("/v1/projects", "/v1/workspaces", "/v1/me"):
        r = await client.get(path)
        assert r.status_code == 200 and not w.leaks(r, path), (path, w.leaks(r, path))


# ---- the live stream -------------------------------------------------------------------------------------------

async def test_the_live_stream_of_another_project_is_404_and_a_stream_holds_only_its_own_events(client, engine, w):
    await w.login("alice@example.com")
    assert (await client.get("/v1/flow/stream", headers={"X-Project-Id": w.bob_pid})).status_code == 404
    from sqlalchemy.ext.asyncio import async_sessionmaker

    class Req:
        client = SimpleNamespace(host="203.0.113.7")

        async def is_disconnected(self):
            return True

    async def drain(pid, last=None):
        async with async_sessionmaker(engine, expire_on_commit=False)() as s:
            project = await s.get(Project, pid)
            resp = await api_module.stream_flow(Req(), last, project, s)
            return "".join([chunk async for chunk in resp.body_iterator])

    assert "BSECRET-FLOW" in await drain(w.bob_pid)  # control: Bob's own stream carries his event
    for last in (None, "0", "1"):
        body = await asyncio.wait_for(drain(w.alice_pid, last), 20)
        assert "BSECRET" not in body and "bsecret" not in body.lower(), body
    assert "BSECRET-FLOW" not in (await w.call("session", "GET", "/v1/flow?after=0")).text


# ---- company routes for someone who is not a member ------------------------------------------------------------

COMPANY_ROUTES = [
    ("GET", "/v1/organisations/{org}/members", None), ("GET", "/v1/organisations/{org}/invites", None),
    ("GET", "/v1/organisations/{org}/overview", None), ("GET", "/v1/organisations/{org}/overview/export.csv", None),
    ("GET", "/v1/organisations/{org}/savings", None), ("GET", "/v1/organisations/{org}/events", None),
    ("GET", "/v1/organisations/{org}/teams", None), ("GET", "/v1/organisations/{org}/teams/usage", None),
    ("GET", "/v1/organisations/{org}/notice", None), ("GET", "/v1/organisations/{org}/me", None),
    ("GET", "/v1/organisations/{org}/rollups", None), ("GET", "/v1/organisations/{org}/me/team", None),
    ("POST", "/v1/organisations/{org}/invites", {"email": "mallory@example.com", "role": "admin"}),
    ("POST", "/v1/organisations/{org}/teams", {"name": "intruders"}),
    ("PATCH", "/v1/organisations/{org}/members/{bob_uid}", {"role": "viewer"}),
    ("DELETE", "/v1/organisations/{org}/members/{bob_uid}", None),
    ("PUT", "/v1/organisations/{org}/projects/{pc}/team", {"team_id": None}),
    ("POST", "/v1/organisations/{org}/notice/ack", {"version": "x"}),
    ("POST", "/v1/organisations/{org}/leave", None),
    ("DELETE", "/v1/organisations/{org}?confirm=Bob Company", None),
]


@pytest.mark.parametrize("method,path,body", COMPANY_ROUTES, ids=[f"{m} {p.split('{org}')[1] or '/'}" for m, p, _ in COMPANY_ROUTES])
async def test_a_company_route_is_404_for_a_non_member(w, method, path, body):
    r = await w.call("session", method, path, body)
    assert r.status_code == 404, (r.status_code, r.text[:200])
    assert not w.leaks(r, path), w.leaks(r, path)


async def test_the_company_is_unchanged_after_a_non_members_attempts(client, session, w):
    for method, path, body in COMPANY_ROUTES:
        if method != "GET":
            await w.call("session", method, path, body)
    session.expire_all()
    org = await session.get(Organisation, uuid.UUID(w.org))
    assert org is not None and org.deleted_at is None if hasattr(org, "deleted_at") else org is not None
    members = (await session.execute(select(Membership).where(Membership.org_id == uuid.UUID(w.org)))).scalars().all()
    assert [(str(m.user_id), m.role, m.status) for m in members] == [(w.bob_uid, "owner", "active")]
    assert (await session.execute(select(func.count()).select_from(OrgInvite).where(OrgInvite.org_id == uuid.UUID(w.org)))).scalar_one() == 0
    await w.login("bob@example.com")
    assert (await client.get(f"/v1/organisations/{w.org}/members")).status_code == 200


# ---- the same run_id sent to two projects ----------------------------------------------------------------------

async def test_each_project_keeps_its_own_call_when_two_send_the_same_run_id(client, session, w):
    """run_id is the table's one global key. A second project sending an id another project already holds is stored under its own
    id, never dropped and never mixed; a resend of either is still recognised as a duplicate."""
    shared = str(uuid.uuid4())
    body = {"run_id": shared, "prompt": "p", "model": "m", "model_version": "m-1", "outcome": "UNKNOWN"}
    a_h, b_h = {"X-API-Key": w.alice_key}, {"X-API-Key": w.bob_key}
    first = await client.post("/v1/runs", json={**body, "job": "a-task", "prompt": "ALICE-FIRST"}, headers=a_h)
    second = await client.post("/v1/runs", json={**body, "job": "zeta-billing", "prompt": "BOB-SECOND"}, headers=b_h)
    assert [(r.status_code, r.json()["status"]) for r in (first, second)] == [(202, "accepted"), (202, "accepted")]
    again_b = await client.post("/v1/runs", json={**body, "job": "zeta-billing", "prompt": "BOB-SECOND"}, headers=b_h)
    again_a = await client.post("/v1/runs", json={**body, "job": "a-task", "prompt": "ALICE-FIRST"}, headers=a_h)
    assert [r.json()["status"] for r in (again_a, again_b)] == ["duplicate", "duplicate"]
    session.expire_all()
    rows = (await session.execute(select(Run).where(Run.prompt.in_(["ALICE-FIRST", "BOB-SECOND"])))).scalars().all()
    assert sorted((r.project_id, r.prompt) for r in rows) == sorted([(w.alice_pid, "ALICE-FIRST"), (w.bob_pid, "BOB-SECOND")])
    got_b = await client.get(f"/v1/runs/{shared}", headers=b_h)
    got_a = await client.get(f"/v1/runs/{shared}", headers=a_h)
    assert (got_b.status_code, got_b.json()["prompt"]) == (200, "BOB-SECOND")
    assert (got_a.status_code, got_a.json()["prompt"]) == (200, "ALICE-FIRST")
    # a label from one project changes only that project's call
    assert (await client.post(f"/v1/runs/{shared}/label", json={"outcome": "PASS"}, headers=b_h)).status_code == 200
    session.expire_all()
    done = {r.project_id: r.outcome for r in (await session.execute(select(Run).where(Run.prompt.in_(["ALICE-FIRST", "BOB-SECOND"])))).scalars()}
    assert done == {w.alice_pid: "UNKNOWN", w.bob_pid: "PASS"}
