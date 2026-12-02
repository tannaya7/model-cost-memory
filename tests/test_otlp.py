"""Claude Code telemetry receiver (OTLP over JSON) on embedded Postgres, with payloads built from the documented schema."""

import asyncio
import copy
import json
import uuid
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import select, text

from agent_memory import ratelimit
from agent_memory import otlp
from agent_memory.models import CallGroup, CatalogEntry, Project, Run
from agent_memory.security import generate_key, hash_key

FIXTURES = json.loads((Path(__file__).parent / "fixtures" / "otlp_claude_code.json").read_text(encoding="utf8"))
LOGS = "/v1/otlp/v1/logs"


@pytest.fixture
async def key(session):
    k = generate_key()
    session.add(Project(project_id="cc", api_key_hash=hash_key(k)))
    session.add(CatalogEntry(model="claude-sonnet-4-5", model_version="claude-sonnet-4-5", provider="anthropic",
                             price_in_per_mtok=Decimal("3"), price_out_per_mtok=Decimal("15")))
    await session.commit()
    return {"X-API-Key": k}


def payload(name, rid=None):
    data = copy.deepcopy(FIXTURES[name])
    if rid:
        for resource in data["resourceLogs"]:
            for scope in resource["scopeLogs"]:
                for rec in scope["logRecords"]:
                    for a in rec["attributes"]:
                        if a["key"] == "request_id":
                            a["value"]["stringValue"] = rid
    return data


async def post(client, headers, data, path=LOGS, **kw):
    return await client.post(path, content=json.dumps(data), headers={"content-type": "application/json", **headers}, **kw)


async def runs(session):
    session.expire_all()
    return (await session.execute(select(Run).where(Run.project_id == "cc").order_by(Run.created_at))).scalars().all()


async def test_a_bad_key_is_401_and_nothing_is_stored(client, key, session):
    r = await post(client, {"X-API-Key": "nope"}, payload("api_request"))
    assert r.status_code == 401 and await runs(session) == []
    assert (await client.post(LOGS, json=payload("api_request"))).status_code in (401, 403)


async def test_an_event_becomes_one_run_with_tokens_cache_and_list_price(client, key, session):
    r = await post(client, key, payload("api_request"))
    assert r.status_code == 200 and r.json() == {"partialSuccess": {}}
    [run] = await runs(session)
    assert (run.tokens_in, run.tokens_out, run.cache_read_tokens, run.cache_write_tokens) == (1200, 340, 50000, 8000)
    assert run.cache_write_1h_tokens == 5000 and run.latency_ms == 2300 and run.effort == "high"
    assert run.provider == "anthropic" and run.model == run.model_version == "claude-sonnet-4-5"
    assert run.trace_id == "prompt-1" and run.span_id == "req_001" and run.agent == "repl_main_thread"
    assert run.prompt == "[not sent]" and run.output == "[withheld]"
    assert run.price_status == "PRICED" and run.cost_usd is not None and run.cost_usd != Decimal("0.0123")  # list price, not the tool's figure
    assert run.cost_usd > 0


async def test_an_unknown_model_is_stored_without_a_price(client, key, session):
    assert (await post(client, key, payload("unknown_model"))).status_code == 200
    [run] = await runs(session)
    assert run.price_status != "PRICED" and run.cost_usd is None and run.tokens_in == 1200


async def test_the_same_request_id_twice_is_one_run(client, key, session):
    await post(client, key, payload("api_request"))
    await post(client, key, payload("api_request"))
    assert len(await runs(session)) == 1
    assert [g.run_count for g in (await session.execute(select(CallGroup))).scalars()] == [1]


async def test_run_ids_are_per_project(client, key, session):
    a = otlp.run_from_event({"request_id": "r", "model": "m"}, keep_text=False)
    b = otlp.run_from_event({"request_id": "r", "model": "m"}, keep_text=False)
    assert a.run_id == b.run_id and a.run_id == uuid.uuid5(otlp.NAMESPACE, "req:r")
    c = otlp.run_from_event({"session.id": "s", "event.sequence": 7, "model": "m"}, keep_text=False)
    assert c.run_id == uuid.uuid5(otlp.NAMESPACE, "seq:s:7")
    assert otlp.run_from_event({"model": "m"}, keep_text=False) is None


async def test_text_is_dropped_unless_the_sender_opts_in_and_is_then_redacted(client, key, session):
    await post(client, key, payload("with_text"))
    [run] = await runs(session)
    assert run.prompt == "[not sent]" and run.output == "[withheld]"
    await post(client, {**key, "x-mcm-send-text": "true"}, payload("with_text", rid="req_text2"))
    session.expire_all()
    opted = [r for r in await runs(session) if r.span_id == "req_text2"][0]
    assert "bob@example.com" not in opted.prompt and "please" in opted.prompt and opted.output == "done"


async def test_unknown_and_other_events_are_skipped_without_error(client, key, session):
    r = await post(client, key, payload("mixed"))
    assert r.status_code == 200 and r.json() == {"partialSuccess": {}}
    assert len(await runs(session)) == 1


async def test_wrong_content_type_is_415_and_garbage_json_is_400(client, key):
    r = await client.post(LOGS, content=b"hello", headers={"content-type": "text/plain", **key})
    assert r.status_code == 415 and "application/x-protobuf" in r.json()["detail"]
    r = await client.post(LOGS, content=b"{not json", headers={"content-type": "application/json", **key})
    assert r.status_code == 400


async def test_size_and_record_caps(client, key, session, monkeypatch):
    big = payload("api_request")
    big["pad"] = "x" * (otlp.MAX_BODY + 10)
    assert (await post(client, key, big)).status_code == 413
    many = payload("api_request")
    many["resourceLogs"][0]["scopeLogs"][0]["logRecords"] *= otlp.MAX_RECORDS + 1
    assert (await post(client, key, many)).status_code == 413
    assert await runs(session) == []
    data = payload("api_request")
    data["resourceLogs"][0]["scopeLogs"][0]["logRecords"][0]["attributes"].append(
        {"key": "agent.name", "value": {"stringValue": "y" * (otlp.MAX_TEXT + 500)}})
    assert (await post(client, key, data)).status_code == 200
    [run] = await runs(session)
    assert len(run.agent) <= 100


async def test_the_per_key_request_rate_is_limited(client, key, monkeypatch):
    monkeypatch.setattr(ratelimit, "OTLP_REQUESTS_PER_MINUTE", 2)
    ratelimit.OTLP_REQUESTS.clear()
    assert (await post(client, key, payload("metrics"), path="/v1/otlp/v1/metrics")).status_code == 200
    assert (await post(client, key, payload("metrics"), path="/v1/otlp/v1/metrics")).status_code == 200
    r = await post(client, key, payload("metrics"), path="/v1/otlp/v1/metrics")
    assert r.status_code == 429 and "Retry-After" in r.headers


async def test_the_daily_run_limit_applies(client, key, session, monkeypatch):
    monkeypatch.setenv("RUNS_PER_DAY_PER_PROJECT", "1")
    ratelimit.DAILY_RUNS.clear()
    assert (await post(client, key, payload("api_request", rid="a1"))).status_code == 200
    assert (await post(client, key, payload("api_request", rid="a2"))).status_code == 429
    assert len(await runs(session)) == 1


async def test_calls_land_in_an_unnamed_group_and_naming_it_routes_later_calls(client, key, session):
    await post(client, key, payload("api_request", rid="g1"))
    [g] = (await client.get("/v1/groups", headers=key)).json()["items"]
    assert g["status"] == "candidate" and g["call_site"] == "claude-code/abcdef12" and g["run_count"] == 1
    named = await client.post(f"/v1/groups/{g['group_id']}/name", json={"name": "claude-code-work"}, headers=key)
    assert named.status_code == 200
    await post(client, key, payload("api_request", rid="g2"))
    session.expire_all()
    later = [r for r in await runs(session) if r.span_id == "g2"][0]
    assert later.job_id is not None and later.group_id is not None


async def test_status_is_empty_then_set_by_logs_or_metrics(client, key):
    assert (await client.get("/v1/otlp/status", headers=key)).json() == {"first_event_at": None, "last_event_at": None}
    assert (await post(client, key, payload("metrics"), path="/v1/otlp/v1/metrics")).status_code == 200
    first = (await client.get("/v1/otlp/status", headers=key)).json()
    assert first["first_event_at"] and first["last_event_at"]
    await asyncio.sleep(0.01)
    await post(client, key, payload("api_request"))
    second = (await client.get("/v1/otlp/status", headers=key)).json()
    assert second["first_event_at"] == first["first_event_at"] and second["last_event_at"] > first["last_event_at"]
    assert (await client.get("/v1/otlp/status", headers={"X-API-Key": "bad"})).status_code == 401


async def test_0045_adds_and_drops_the_status_columns(engine, migrated_url, monkeypatch):
    from alembic import command
    from alembic.config import Config

    root = Path(__file__).resolve().parents[1]
    monkeypatch.setenv("DATABASE_URL", migrated_url)
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "migrations"))

    async def cols():
        async with engine.connect() as conn:
            rows = await conn.execute(text("SELECT column_name FROM information_schema.columns WHERE table_name = 'projects'"))
            return {r[0] for r in rows}

    assert {"otlp_first_event_at", "otlp_last_event_at"} <= await cols()
    try:
        await asyncio.to_thread(command.downgrade, cfg, "0044")
        assert not ({"otlp_first_event_at", "otlp_last_event_at"} & await cols())
    finally:
        await asyncio.to_thread(command.upgrade, cfg, "head")
    assert {"otlp_first_event_at", "otlp_last_event_at"} <= await cols()
