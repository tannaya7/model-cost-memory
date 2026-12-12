"""Claude Code health signals: flags on calls, never pass/fail, never evidence."""

import asyncio
import copy
import dataclasses
import json
import re
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import select, text

from agent_memory import otlp_health, ratelimit
from agent_memory.models import CatalogEntry, Job, Project, Run
from agent_memory.recommend.engine import recommend
from agent_memory.security import generate_key, hash_key

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = json.loads((ROOT / "tests" / "fixtures" / "otlp_claude_code.json").read_text(encoding="utf8"))
LOGS = "/v1/otlp/v1/logs"


@pytest.fixture(autouse=True)
def _limits():
    ratelimit.DAILY_RUNS.clear()
    ratelimit.OTLP_REQUESTS.clear()


async def make_project(session, pid):
    k = generate_key()
    session.add(Project(project_id=pid, api_key_hash=hash_key(k)))
    await session.commit()
    return {"X-API-Key": k}


@pytest.fixture
async def key(session):
    session.add(CatalogEntry(model="claude-sonnet-4-5", model_version="claude-sonnet-4-5", provider="anthropic",
                             price_in_per_mtok=Decimal("3"), price_out_per_mtok=Decimal("15")))
    return await make_project(session, "cc")


def api_request(rid):
    data = copy.deepcopy(FIXTURES["api_request"])
    for res in data["resourceLogs"]:
        for scope in res["scopeLogs"]:
            for rec in scope["logRecords"]:
                for a in rec["attributes"]:
                    if a["key"] == "request_id":
                        a["value"]["stringValue"] = rid
    return data


def event(name, **attrs):
    items = [{"key": "event.name", "value": {"stringValue": name}}]
    for k, v in attrs.items():
        items.append({"key": k, "value": {"stringValue": str(v)}})
    return {"resourceLogs": [{"resource": {"attributes": []}, "scopeLogs": [{"logRecords": [
        {"timeUnixNano": "1767225600000000000", "body": {"stringValue": "claude_code." + name}, "attributes": items}]}]}]}


async def post(client, headers, data):
    return await client.post(LOGS, content=json.dumps(data), headers={"content-type": "application/json", **headers})


async def flags(session, pid="cc"):
    session.expire_all()
    return {r.span_id: list(r.health_flags) for r in (await session.execute(select(Run).where(Run.project_id == pid))).scalars()}


async def daily(session, pid="cc"):
    rows = (await session.execute(text("SELECT flag, count FROM health_daily WHERE project_id = :p"), {"p": pid})).all()
    return {f: n for f, n in rows}


async def pending(session):
    return (await session.execute(text("SELECT count(*) FROM health_pending"))).scalar_one()


async def test_a_failed_tool_result_after_the_call_flags_it(client, key, session):
    await post(client, key, api_request("r1"))
    await post(client, key, event("tool_result", request_id="r1", success="false", tool_name="Bash", error_type="Timeout"))
    assert await flags(session) == {"r1": ["TOOL_FAILED"]}
    assert await pending(session) == 0


async def test_a_failed_tool_result_before_the_call_waits_and_is_applied(client, key, session):
    await post(client, key, event("tool_result", request_id="r2", success="false"))
    assert await pending(session) == 1
    await post(client, key, api_request("r2"))
    assert await flags(session) == {"r2": ["TOOL_FAILED"]}
    assert await pending(session) == 0


async def test_in_one_request_the_order_does_not_matter(client, key, session):
    data = event("tool_result", request_id="r3", success="false")
    data["resourceLogs"] += api_request("r3")["resourceLogs"]
    await post(client, key, data)
    assert await flags(session) == {"r3": ["TOOL_FAILED"]}


async def test_a_successful_tool_result_sets_nothing(client, key, session):
    await post(client, key, api_request("r4"))
    await post(client, key, event("tool_result", request_id="r4", success="true"))
    assert await flags(session) == {"r4": []} and await pending(session) == 0


async def test_api_error_and_refusal_with_a_run(client, key, session):
    await post(client, key, api_request("r5"))
    await post(client, key, event("api_error", request_id="r5", status_code="529", error="overloaded: private text"))
    await post(client, key, event("api_refusal", request_id="r5"))
    assert sorted((await flags(session))["r5"]) == ["API_ERROR", "REFUSED"]
    assert await daily(session) == {}


async def test_api_error_without_a_run_is_counted_and_taken_back_if_the_run_comes(client, key, session):
    await post(client, key, event("api_error", request_id="r6", status_code="500"))
    await post(client, key, event("api_error", request_id="r6", status_code="500"))  # a repeat is not a second error
    await post(client, key, event("api_refusal", request_id="r7"))
    await post(client, key, event("api_error", status_code="500"))  # no id at all: counted, nothing to attach to
    assert await daily(session) == {"API_ERROR": 2, "REFUSED": 1}
    await post(client, key, api_request("r6"))
    assert (await flags(session))["r6"] == ["API_ERROR"]
    assert await daily(session) == {"API_ERROR": 1, "REFUSED": 1}


async def test_repeated_events_never_duplicate_a_flag(client, key, session):
    await post(client, key, api_request("r8"))
    for _ in range(3):
        await post(client, key, event("tool_result", request_id="r8", success="false"))
    await post(client, key, api_request("r8"))  # the call itself resent
    assert await flags(session) == {"r8": ["TOOL_FAILED"]}


async def test_unknown_events_and_flags_are_ignored(client, key, session):
    await post(client, key, api_request("r9"))
    r = await post(client, key, event("user_prompt", request_id="r9"))
    assert r.status_code == 200
    assert await otlp_health.record_health_event(session, Project(project_id="cc"), "mystery", {"request_id": "r9"}) is False
    assert otlp_health.flag_for("tool_result", {"success": "true"}) is None
    await session.commit()
    assert await flags(session) == {"r9": []} and await pending(session) == 0


def test_error_codes_are_sanitised():
    assert otlp_health.safe_code("Rate Limit!") == "ratelimit"
    assert otlp_health.safe_code("529") == "529"
    assert otlp_health.safe_code("a" * 100) == "a" * 64
    assert otlp_health.safe_code("<script>/x") == "scriptx"
    assert otlp_health.safe_code("\n ") is None and otlp_health.safe_code(None) is None


async def test_nothing_typed_by_the_user_is_stored(client, key, session):
    await post(client, key, event("tool_result", request_id="r10", success="false", tool_name="Bash",
                                  tool_parameters="rm -rf secret-password", error="secret-password failed"))
    await post(client, key, api_request("r10"))
    dump = (await session.execute(text("SELECT row_to_json(r)::text FROM runs r"))).scalars().all()
    dump += (await session.execute(text("SELECT row_to_json(d)::text FROM health_daily d"))).scalars().all()
    assert not any("secret-password" in d for d in dump)


async def test_tenant_isolation(client, key, session):
    other = await make_project(session, "other")
    await post(client, other, api_request("shared"))
    await post(client, key, event("tool_result", request_id="shared", success="false"))
    assert await flags(session, "other") == {"shared": []}  # the event of project cc never touches project other's call
    assert await pending(session) == 1


async def test_old_pending_rows_are_purged(client, key, session):
    await post(client, key, event("tool_result", request_id="old", success="false"))
    await post(client, key, event("tool_result", request_id="new", success="false"))
    await session.execute(text("UPDATE health_pending SET received_at = :t WHERE request_id = 'old'"),
                          {"t": datetime.now(UTC) - timedelta(minutes=11)})
    await session.commit()
    assert await otlp_health.purge_pending(session) == 1
    assert (await session.execute(text("SELECT request_id FROM health_pending"))).scalars().all() == ["new"]


async def test_the_health_endpoint(client, key, session):
    session.add(Job(project_id="cc", name="task", check_kind="ANSWER_KEY", check_config={}))
    await session.commit()
    job_id = (await session.execute(select(Job.job_id).where(Job.name == "task"))).scalar_one()
    empty = await client.get("/v1/jobs/task/health", headers=key)
    assert empty.status_code == 200
    assert empty.json() == {"days": 30, "calls": 0, "flagged": 0, "by_flag": {"TOOL_FAILED": 0, "API_ERROR": 0, "REFUSED": 0},
                            "api_errors_without_run": 0, "label": "Health signal, not a correctness check"}
    for i, fl in enumerate([["TOOL_FAILED"], ["TOOL_FAILED", "API_ERROR"], [], []]):
        session.add(Run(run_id=uuid.uuid4(), job_id=job_id, project_id="cc", prompt="p", prompt_hash="h", model="m",
                        model_version="m", state="CHECKED", health_flags=fl, span_id=f"s{i}"))
    session.add(Run(run_id=uuid.uuid4(), job_id=job_id, project_id="cc", prompt="p", prompt_hash="h", model="m", model_version="m",
                    state="CHECKED", health_flags=["REFUSED"], created_at=datetime.now(UTC) - timedelta(days=60)))
    await session.commit()
    await post(client, key, event("api_error", request_id="none", status_code="500"))
    body = (await client.get("/v1/jobs/task/health?days=30", headers=key)).json()
    assert (body["calls"], body["flagged"]) == (4, 2)
    assert body["by_flag"] == {"TOOL_FAILED": 2, "API_ERROR": 1, "REFUSED": 0}
    assert body["api_errors_without_run"] == 1
    assert (await client.get("/v1/jobs/task/health?days=0", headers=key)).status_code == 422
    assert (await client.get("/v1/jobs/nope/health", headers=key)).status_code == 404
    other = await make_project(session, "other")
    assert (await client.get("/v1/jobs/task/health", headers=other)).status_code == 404


async def test_the_run_list_carries_the_flags(client, key, session):
    session.add(Job(project_id="cc", name="task", check_kind="ANSWER_KEY", check_config={}))
    await session.commit()
    job_id = (await session.execute(select(Job.job_id).where(Job.name == "task"))).scalar_one()
    session.add(Run(run_id=uuid.uuid4(), job_id=job_id, project_id="cc", prompt="p", prompt_hash="h", model="m",
                    model_version="m", state="CHECKED", health_flags=["REFUSED"]))
    await session.commit()
    items = (await client.get("/v1/runs?job=task", headers=key)).json()["items"]
    assert items[0]["health_flags"] == ["REFUSED"]


async def test_flags_never_change_the_engine_result(session):
    session.add(Project(project_id="p", api_key_hash="x"))
    await session.flush()
    jobs = []
    for name in ("plain", "flagged"):
        job = Job(project_id="p", name=name, check_kind="ANSWER_KEY", check_config={"fields": ["a"]})
        session.add(job)
        await session.flush()
        for i in range(60):
            model = "big" if i % 2 else "mini"
            session.add(Run(run_id=uuid.uuid4(), job_id=job.job_id, project_id="p", prompt="p", prompt_hash=f"h{i}", model=model,
                            model_version=model, outcome="PASS" if i % 7 else "FAIL", state="CHECKED",
                            cost_usd=Decimal("0.01") if model == "big" else Decimal("0.001"),
                            health_flags=["TOOL_FAILED", "API_ERROR"] if name == "flagged" and i % 2 else []))
        jobs.append(job)
    await session.commit()
    now = datetime.now(UTC)

    def shape(rec):
        d = json.loads(json.dumps(dataclasses.asdict(rec), default=str))
        text_ = json.dumps(d, sort_keys=True)
        text_ = text_.replace('"plain"', '"JOB"').replace('"flagged"', '"JOB"')
        return re.sub(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", "ID", text_)

    a, b = [shape(await recommend(session, j, now=now)) for j in jobs]
    assert a == b
    assert "TOOL_FAILED" not in a


def test_evidence_code_never_reads_health_flags():
    src = ROOT / "src" / "agent_memory"
    offenders = []
    for pkg in ("recommend", "checks"):
        for path in (src / pkg).rglob("*.py"):
            body = path.read_text(encoding="utf8")
            if re.search(r"health_flags|otlp_health|health_pending|health_daily|HealthDaily|HealthPending", body):
                offenders.append(str(path.relative_to(src)))
    for path in (src / "ingest.py", src / "outcomes.py", src / "pipeline" / "consolidator.py"):
        if path.exists() and "health_flags" in path.read_text(encoding="utf8"):
            offenders.append(path.name)
    assert offenders == []


async def test_migration_0046_up_and_down(engine, migrated_url, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", migrated_url)
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))

    async def state():
        async with engine.connect() as conn:
            tables = {r[0] for r in (await conn.execute(text("SELECT table_name FROM information_schema.tables WHERE table_schema='public'"))).all()}
            col = (await conn.execute(text("SELECT 1 FROM information_schema.columns WHERE table_name='runs' AND column_name='health_flags'"))).first()
        return tables, col

    try:
        await asyncio.to_thread(command.downgrade, cfg, "0045")
        tables, col = await state()
        assert not ({"health_pending", "health_daily"} & tables) and col is None
    finally:
        await asyncio.to_thread(command.upgrade, cfg, "head")
    tables, col = await state()
    assert {"health_pending", "health_daily"} <= tables and col is not None
