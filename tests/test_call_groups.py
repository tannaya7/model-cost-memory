"""Calls that arrive without a task name are held in groups until a person names them (embedded Postgres)."""

import logging
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, text

from agent_memory import ingest
from agent_memory.ingest import group_key_for
from agent_memory.models import CallGroup, OutboxRow, Project, Run
from agent_memory.retention import delete_project, purge_group_keys
from agent_memory.security import generate_key, hash_key

KEY_A = "a" * 64
KEY_B = "b" * 64
KEY_C = "c" * 64


@pytest.fixture
async def project(session):
    key = generate_key()
    session.add(Project(project_id="demo", api_key_hash=hash_key(key)))
    await session.commit()
    return {"X-API-Key": key}


@pytest.fixture
async def other_project(session):
    key = generate_key()
    session.add(Project(project_id="rival", api_key_hash=hash_key(key)))
    await session.commit()
    return {"X-API-Key": key}


def call(key=KEY_A, **over):
    body = {"run_id": str(uuid.uuid4()), "group_key": key, "call_site": "app/summarise.py:summarise", "prompt": "[not sent]",
            "model": "mini", "model_version": "2026-09", "tokens_in": 800, "tokens_out": 100, "cost_usd": 0.01}
    return {**body, **over}


async def send(client, headers, **over):
    return await client.post("/v1/runs", json=call(**over), headers=headers)


async def groups(client, headers, status="candidate"):
    return (await client.get(f"/v1/groups?status={status}", headers=headers)).json()["items"]


async def test_a_call_with_no_job_is_held_in_a_candidate_group_and_is_no_task(client, project, session):
    assert (await send(client, project)).status_code == 202
    assert (await send(client, project)).status_code == 202
    [g] = await groups(client, project)
    assert g["run_count"] == 2 and g["status"] == "candidate" and g["job"] is None and g["model"] == "mini"
    assert g["call_site"] == "app/summarise.py:summarise" and g["sample_preview"] is None
    assert set(g) == {"group_id", "call_site", "model", "run_count", "first_seen", "last_seen", "status", "job", "sample_preview"}
    assert (await client.get("/v1/jobs", headers=project)).json() == []  # nothing is a task before it is named
    assert (await client.get("/v1/runs", headers=project)).json()["items"] == []
    spend = (await client.get("/v1/insights/spend", headers=project)).json()
    assert [(s["job"], s["runs"]) for s in spend] == [("Unnamed calls", 2)]
    runs = (await session.execute(select(Run))).scalars().all()
    assert all(r.job_id is None and r.group_id is not None and r.outcome == "UNKNOWN" for r in runs)
    assert (await session.execute(select(OutboxRow))).scalars().all() == []  # nothing is queued for indexing yet


async def test_the_stored_key_is_rekeyed_and_the_fingerprint_is_in_no_response_or_log(client, project, session, caplog):
    caplog.set_level(logging.DEBUG)
    bodies = [(await send(client, project)).text]
    group = (await session.execute(select(CallGroup))).scalar_one()
    assert group.group_key == group_key_for("demo", KEY_A) and group.group_key != KEY_A and group.key_id == "v1"
    [g] = await groups(client, project, "all")
    bodies += [(await client.get(p, headers=project)).text for p in ("/v1/groups?status=all", "/v1/jobs", "/v1/insights/spend",
                                                                    "/v1/flow", "/v1/runs", "/v1/insights/daily")]
    named = await client.post(f"/v1/groups/{g['group_id']}/name", json={"name": "summarise"}, headers=project)
    bodies.append(named.text)
    blob = " ".join(bodies) + caplog.text
    flow = (await session.execute(text("SELECT data::text FROM flow_events"))).scalars().all()
    outbox = (await session.execute(text("SELECT payload::text FROM outbox"))).scalars().all()
    blob += " ".join(flow + outbox)
    assert KEY_A not in blob and group.group_key not in blob


async def test_a_repeated_run_id_is_not_counted_twice(client, project):
    body = call()
    assert (await client.post("/v1/runs", json=body, headers=project)).json()["status"] == "accepted"
    assert (await client.post("/v1/runs", json=body, headers=project)).json()["status"] == "duplicate"
    [g] = await groups(client, project)
    assert g["run_count"] == 1


async def test_naming_creates_the_task_moves_the_stored_runs_and_routes_later_calls(client, project, session):
    for _ in range(3):
        await send(client, project)
    [g] = await groups(client, project)
    named = await client.post(f"/v1/groups/{g['group_id']}/name", json={"name": "summarise", "description": "Summaries"}, headers=project)
    assert named.status_code == 200
    out = named.json()
    assert out["routed_runs"] == 3 and out["job"]["name"] == "summarise" and out["job"]["run_count"] == 3
    # a new task starts with the basic automatic check, so the counter toward the evidence floor moves with no setup
    assert out["job"]["check_kind"] == "RULES" and out["job"]["check_config"] == {"rules": [{"type": "non_empty"}]}
    assert out["job"]["description"] == "Summaries"
    assert out["group"]["status"] == "named" and out["group"]["job"] == "summarise"
    assert (await groups(client, project)) == []  # no longer waiting
    assert [j["name"] for j in (await client.get("/v1/jobs", headers=project)).json()] == ["summarise"]
    assert len((await client.get("/v1/runs?job=summarise", headers=project)).json()["items"]) == 3
    assert (await send(client, project)).status_code == 202  # the same group keeps arriving: it goes to the task by itself
    assert len((await client.get("/v1/runs?job=summarise", headers=project)).json()["items"]) == 4
    [named_group] = await groups(client, project, "named")
    assert named_group["run_count"] == 4
    assert (await session.execute(select(Run).where(Run.job_id.is_(None)))).scalars().all() == []
    again = await client.post(f"/v1/groups/{g['group_id']}/name", json={"name": "other"}, headers=project)
    assert again.status_code == 409


async def test_naming_can_add_the_calls_to_an_existing_task(client, project):
    job = {"name": "invoice-extract", "check_kind": "ANSWER_KEY", "check_config": {"fields": ["total"]}}
    assert (await client.post("/v1/jobs", json=job, headers=project)).status_code == 201
    await send(client, project)
    [g] = await groups(client, project)
    out = (await client.post(f"/v1/groups/{g['group_id']}/name", json={"existing_job": "invoice-extract"}, headers=project)).json()
    assert out["routed_runs"] == 1 and out["job"]["name"] == "invoice-extract" and out["job"]["check_kind"] == "ANSWER_KEY"
    missing = await client.post(f"/v1/groups/{uuid.uuid4()}/name", json={"existing_job": "invoice-extract"}, headers=project)
    assert missing.status_code == 404
    await send(client, project, key=KEY_B)
    [g2] = await groups(client, project)
    assert (await client.post(f"/v1/groups/{g2['group_id']}/name", json={"existing_job": "nope"}, headers=project)).status_code == 404


async def test_naming_follows_the_job_rules(client, project):
    await send(client, project)
    [g] = await groups(client, project)
    url = f"/v1/groups/{g['group_id']}/name"
    for bad in ({}, {"name": "has space"}, {"name": "x", "existing_job": "y"}, {"existing_job": "y", "description": "d"}):
        assert (await client.post(url, json=bad, headers=project)).status_code == 422
    assert (await client.post("/v1/jobs", json={"name": "taken", "check_kind": "LATE_LABEL"}, headers=project)).status_code == 201
    assert (await client.post(url, json={"name": "taken"}, headers=project)).status_code == 409
    assert (await client.post(url, json={"name": "fresh"}, headers=project)).status_code == 200


async def test_merging_joins_the_runs_and_later_calls_of_both_keys(client, project):
    await send(client, project, key=KEY_A)
    await send(client, project, key=KEY_A)
    await send(client, project, key=KEY_B)
    by_site = {g["run_count"]: g["group_id"] for g in await groups(client, project)}
    merged = await client.post(f"/v1/groups/{by_site[2]}/merge", json={"into": by_site[1]}, headers=project)
    assert merged.status_code == 200 and merged.json()["run_count"] == 3 and merged.json()["group_id"] == by_site[1]
    assert [g["group_id"] for g in await groups(client, project)] == [by_site[1]]
    assert [g["status"] for g in await groups(client, project, "merged")] == ["merged"]
    await send(client, project, key=KEY_A)  # the merged key now feeds the group it joined
    [g] = await groups(client, project)
    assert g["run_count"] == 4
    named = (await client.post(f"/v1/groups/{g['group_id']}/name", json={"name": "both"}, headers=project)).json()
    assert named["routed_runs"] == 4
    await send(client, project, key=KEY_A)
    assert len((await client.get("/v1/runs?job=both", headers=project)).json()["items"]) == 5
    [m] = await groups(client, project, "merged")
    assert m["job"] == "both"
    assert (await client.post(f"/v1/groups/{by_site[1]}/merge", json={"into": by_site[1]}, headers=project)).status_code == 422
    assert (await client.post(f"/v1/groups/{m['group_id']}/merge", json={"into": by_site[1]}, headers=project)).status_code == 409


async def test_ignoring_keeps_stored_runs_and_drops_later_calls_but_they_still_count_for_the_limit(client, project, session, monkeypatch):
    await send(client, project)
    [g] = await groups(client, project)
    assert (await client.post(f"/v1/groups/{g['group_id']}/ignore", headers=project)).status_code == 204
    assert (await groups(client, project)) == []
    assert (await send(client, project)).json()["status"] == "accepted"  # accepted, but not stored
    assert len((await session.execute(select(Run))).scalars().all()) == 1  # the earlier one stays until normal retention
    [ignored] = await groups(client, project, "ignored")
    assert ignored["run_count"] == 1
    from agent_memory.ratelimit import DAILY_RUNS
    assert DAILY_RUNS._counts["demo"] == 2  # both calls were admitted by the daily counter
    assert (await client.post(f"/v1/groups/{g['group_id']}/name", json={"name": "revived"}, headers=project)).status_code == 200


async def test_past_the_cap_new_groups_share_one_overflow_group(client, project, monkeypatch):
    monkeypatch.setattr(ingest, "MAX_GROUPS_PER_PROJECT", 2)
    for key in (KEY_A, KEY_B, KEY_C, "d" * 64, "e" * 64):
        assert (await send(client, project, key=key)).status_code == 202
    items = await groups(client, project)
    assert sorted(g["run_count"] for g in items) == [1, 1, 3]
    [overflow] = [g for g in items if g["call_site"] == "(overflow)"]
    assert overflow["run_count"] == 3 and overflow["sample_preview"] is None
    assert (await send(client, project, key=KEY_A)).status_code == 202  # a group that already exists is unaffected


async def test_an_explicit_job_beats_the_group_and_an_unknown_job_is_still_a_404(client, project):
    await send(client, project)
    [g] = await groups(client, project)
    await client.post(f"/v1/groups/{g['group_id']}/name", json={"name": "from-group"}, headers=project)
    await client.post("/v1/jobs", json={"name": "labelled", "check_kind": "LATE_LABEL"}, headers=project)
    assert (await send(client, project, job="labelled")).status_code == 202
    assert len((await client.get("/v1/runs?job=labelled", headers=project)).json()["items"]) == 1
    assert len((await client.get("/v1/runs?job=from-group", headers=project)).json()["items"]) == 1
    missing = await send(client, project, job="does-not-exist")
    assert missing.status_code == 404
    [named] = await groups(client, project, "named")
    assert named["run_count"] == 1  # the labelled call never touched the group


async def test_a_run_needs_a_job_or_a_group_key(client, project):
    plain = {"run_id": str(uuid.uuid4()), "prompt": "p", "model": "m", "model_version": "v"}
    assert (await client.post("/v1/runs", json=plain, headers=project)).status_code == 422
    assert (await send(client, project, key="NOT-HEX")).status_code == 422
    assert (await send(client, project, key=KEY_A.upper())).status_code == 422
    assert (await send(client, project, call_site="x" * 201)).status_code == 422
    assert (await send(client, project, prompt="")).status_code == 202  # a placeholder may be empty when a group key is sent
    assert (await client.post("/v1/runs", json={**plain, "job": "x", "prompt": ""}, headers=project)).status_code == 422


async def test_the_sample_is_kept_only_when_text_was_sent_and_is_cut_at_500_characters(client, project):
    await send(client, project, key=KEY_A, prompt="You are a careful\nsummariser. " + "x" * 800)
    await send(client, project, key=KEY_B, prompt="[not sent]")
    items = {g["group_id"]: g for g in await groups(client, project)}
    previews = sorted((g["sample_preview"] or "") for g in items.values())
    assert previews[0] == "" and len(previews[1]) == 500 and previews[1].startswith("You are a careful summariser. ")


async def test_groups_of_another_project_are_never_visible_or_changeable(client, project, other_project):
    await send(client, project)
    [g] = await groups(client, project)
    assert await groups(client, other_project) == [] and await groups(client, other_project, "all") == []
    other_job = await client.post("/v1/jobs", json={"name": "theirs", "check_kind": "LATE_LABEL"}, headers=other_project)
    assert other_job.status_code == 201
    gid = g["group_id"]
    assert (await client.post(f"/v1/groups/{gid}/name", json={"name": "mine"}, headers=other_project)).status_code == 404
    assert (await client.post(f"/v1/groups/{gid}/ignore", headers=other_project)).status_code == 404
    await send(client, other_project, key=KEY_B)
    [theirs] = await groups(client, other_project)
    assert (await client.post(f"/v1/groups/{gid}/merge", json={"into": theirs["group_id"]}, headers=other_project)).status_code == 404
    assert (await client.post(f"/v1/groups/{theirs['group_id']}/merge", json={"into": gid}, headers=other_project)).status_code == 404
    assert [x["status"] for x in await groups(client, project)] == ["candidate"]  # untouched
    # the same fingerprint in two projects is two groups, with different stored keys
    await send(client, other_project, key=KEY_A)
    assert group_key_for("demo", KEY_A) != group_key_for("rival", KEY_A)


async def test_old_unnamed_fingerprints_are_purged_but_named_ones_and_the_runs_stay(client, project, session):
    for key in (KEY_A, KEY_B):
        await send(client, project, key=key)
    [first, second] = (await session.execute(select(CallGroup).order_by(CallGroup.group_key))).scalars().all()
    await client.post(f"/v1/groups/{second.group_id}/name", json={"name": "kept"}, headers=project)
    old = datetime.now(UTC) - timedelta(days=91)
    await session.execute(text("UPDATE call_groups SET last_seen = :t"), {"t": old})
    await session.commit()
    assert await purge_group_keys(session) == 1
    session.expire_all()
    rows = {g.status: g for g in (await session.execute(select(CallGroup))).scalars().all()}
    assert rows["candidate"].group_key is None and rows["named"].group_key is not None
    assert len((await session.execute(select(Run))).scalars().all()) == 2
    await send(client, project, key=KEY_A)  # a purged key simply starts a new group
    assert len(await groups(client, project)) == 2


async def test_deleting_a_project_removes_its_groups(client, project, session):
    await send(client, project)
    assert await delete_project(session, "demo")
    await session.commit()
    assert (await session.execute(select(CallGroup))).scalars().all() == []


async def test_a_call_held_in_a_group_cannot_be_opened_or_labelled_as_a_task_run(client, project, session):
    await send(client, project)
    run_id = (await session.execute(select(Run.run_id))).scalar_one()
    assert (await client.get(f"/v1/runs/{run_id}", headers=project)).status_code == 404
    assert (await client.post(f"/v1/runs/{run_id}/label", json={"outcome": "PASS"}, headers=project)).status_code == 404


async def test_candidate_calls_stay_out_of_alerts_and_recommendations(client, project, session):
    from agent_memory.alerts.watch import check_budgets, check_retirements, check_token_bursts
    await send(client, project, tokens_in=9_000_000)
    assert await check_token_bursts(session) == []
    assert await check_retirements(session) == []
    assert await check_budgets(session) == []
    daily = (await client.get("/v1/insights/daily", headers=project)).json()
    assert [d["job"] for d in daily] == ["Unnamed calls"]


@pytest.fixture
def dev_login(monkeypatch):
    monkeypatch.setenv("DEV_LOGIN", "true")

    async def sign_in(client, email):
        await client.post("/auth/logout")
        assert (await client.post("/auth/dev/login", json={"email": email})).status_code == 200

    return sign_in


async def test_a_viewer_gets_no_sample_text_from_the_groups_list_while_only_a_member_does(client, dev_login):
    await dev_login(client, "owner@example.com")
    org = (await client.post("/v1/organisations", json={"name": "Acme"})).json()["org_id"]
    created = (await client.post("/v1/projects", json={"name": "Shared", "organisation_id": org})).json()
    pid, key = created["project"]["project_id"], created["api_key"]
    for email, role in (("viewer@example.com", "viewer"), ("member@example.com", "member")):
        await dev_login(client, "owner@example.com")
        token = (await client.post(f"/v1/organisations/{org}/invites", json={"email": email, "role": role})).json()["token"]
        await dev_login(client, email)
        assert (await client.post("/v1/invites/accept", json={"token": token})).status_code == 200
    posted = await client.post("/v1/runs", json=call(prompt="Summarise the SECRET-SAMPLE thread"), headers={"X-API-Key": key})
    assert posted.status_code == 202
    seen = {}
    for who in ("owner", "member", "viewer"):
        await dev_login(client, f"{who}@example.com")
        resp = await client.get("/v1/groups?status=all", headers={"X-Project-Id": pid})
        assert resp.status_code == 200, (who, resp.text)
        [g] = resp.json()["items"]
        seen[who] = g
        assert g["run_count"] == 1  # the numbers stay for everyone
    assert seen["viewer"]["sample_preview"] is None and "SECRET-SAMPLE" not in str(seen["viewer"])
    assert "SECRET-SAMPLE" in seen["member"]["sample_preview"]
    # An owner or admin never reads prompt text in a company project (they see numbers only), like the viewer.
    assert seen["owner"]["sample_preview"] is None and "SECRET-SAMPLE" not in str(seen["owner"])


async def test_held_calls_stay_out_of_tasks_recommendations_alerts_and_retests_but_count_in_project_spend(client, project):
    await client.post("/v1/jobs", json={"name": "invoice", "check_kind": "LATE_LABEL"}, headers=project)
    assert (await send(client, project, job="invoice", group_key=None)).status_code == 202
    for _ in range(3):
        await send(client, project, tokens_in=9_000_000)
    [job] = (await client.get("/v1/jobs", headers=project)).json()
    assert job["name"] == "invoice" and job["run_count"] == 1  # the held calls are no task and add to none
    rec = await client.get("/v1/jobs/invoice/recommendation", headers=project)
    assert rec.status_code == 200 and "9000000" not in rec.text
    assert (await client.get("/v1/jobs/invoice/retests", headers=project)).json() == []
    assert (await client.get("/v1/alerts", headers=project)).json() == []
    assert (await client.get("/v1/jobs/Unnamed calls/recommendation", headers=project)).status_code == 404
    spend = {s["job"]: s for s in (await client.get("/v1/insights/spend", headers=project)).json()}
    assert spend["Unnamed calls"]["runs"] == 3 and spend["invoice"]["runs"] == 1
    assert spend["Unnamed calls"]["spend_usd"] > 0
    # naming the group moves the runs to the task, and the bucket empties
    [g] = await groups(client, project)
    named = await client.post(f"/v1/groups/{g['group_id']}/name", json={"name": "summarise"}, headers=project)
    assert named.json()["routed_runs"] == 3
    spend = {s["job"]: s for s in (await client.get("/v1/insights/spend", headers=project)).json()}
    assert "Unnamed calls" not in spend and spend["summarise"]["runs"] == 3 and spend["invoice"]["runs"] == 1
    daily = (await client.get("/v1/insights/daily", headers=project)).json()
    assert "Unnamed calls" not in [d["job"] for d in daily] and "summarise" in [d["job"] for d in daily]
    jobs = {j["name"]: j["run_count"] for j in (await client.get("/v1/jobs", headers=project)).json()}
    assert jobs == {"invoice": 1, "summarise": 3}
