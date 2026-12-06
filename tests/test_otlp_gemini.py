"""Gemini CLI events through the OTLP receiver. Payloads are built from the documented attribute names (int64 as strings)."""

import hashlib
import json
from decimal import Decimal

import pytest
from sqlalchemy import select

from agent_memory import otlp
from agent_memory.models import CallGroup, CatalogEntry, Project, Run
from agent_memory.security import generate_key, hash_key

LOGS = "/v1/otlp/v1/logs"


def attr(k, v):
    if isinstance(v, bool):
        return {"key": k, "value": {"boolValue": v}}
    if isinstance(v, int):
        return {"key": k, "value": {"intValue": str(v)}}
    return {"key": k, "value": {"stringValue": v}}


def event(name="gemini_cli.api_response", stamp="1767225600000000000", **over):
    base = {"model": "gemini-2.5-pro", "status_code": 200, "duration_ms": 1800, "input_token_count": 1000, "output_token_count": 200,
            "cached_content_token_count": 400, "thoughts_token_count": 50, "tool_token_count": 0, "total_token_count": 1250,
            "prompt_id": "p-1", "auth_type": "oauth-personal", "finish_reasons": "STOP", "session.id": "sess1234-aaaa",
            "installation.id": "inst-1", "user.email": "dev@example.com", "event.name": name}
    base.update(over)
    attrs = [attr(k, v) for k, v in base.items() if v is not None]
    return {"timeUnixNano": stamp, "body": {"stringValue": "Gemini API response"}, "attributes": attrs}


def body(*records):
    return {"resourceLogs": [{"resource": {"attributes": [attr("service.name", "gemini-cli")]},
                              "scopeLogs": [{"logRecords": list(records)}]}]}


@pytest.fixture
async def key(session):
    k = generate_key()
    session.add(Project(project_id="cc", api_key_hash=hash_key(k)))
    session.add(CatalogEntry(model="gemini-2.5-pro", model_version="gemini-2.5-pro", provider="gemini",
                             price_in_per_mtok=Decimal("1.25"), price_out_per_mtok=Decimal("10")))
    await session.commit()
    return {"X-API-Key": k}


async def post(client, headers, data):
    return await client.post(LOGS, content=json.dumps(data), headers={"content-type": "application/json", **headers})


async def runs(session):
    session.expire_all()
    return (await session.execute(select(Run).where(Run.project_id == "cc").order_by(Run.created_at))).scalars().all()


async def test_an_api_response_is_one_run_with_the_gemini_token_split_and_list_price(client, key, session):
    assert (await post(client, key, body(event()))).status_code == 200
    [run] = await runs(session)
    assert (run.tokens_in, run.tokens_out, run.cache_read_tokens, run.cache_write_tokens) == (600, 250, 400, 0)
    assert run.provider == "gemini" and run.model == run.model_version == "gemini-2.5-pro" and run.latency_ms == 1800
    assert run.trace_id == "p-1" and run.prompt == "[not sent]" and run.output == "[withheld]"
    assert run.price_status == "PRICED" and run.cost_usd is not None and run.cost_usd > 0


def test_cached_tokens_above_the_input_count_never_go_negative():
    run = otlp.run_from_gemini({"model": "m", "session.id": "s", "input_token_count": 10, "cached_content_token_count": 30}, "p", "1", keep_text=False)
    assert run.tokens_in == 0 and run.cache_read_tokens == 30


async def test_the_email_is_dropped_and_never_reaches_the_database_or_the_logs(client, key, session, caplog):
    caplog.set_level("DEBUG")
    await post(client, key, body(event()))
    [run] = await runs(session)
    dump = json.dumps({c.name: str(getattr(run, c.name)) for c in Run.__table__.columns})
    assert "dev@example.com" not in dump and "inst-1" not in dump and "dev@example.com" not in caplog.text
    mapped = otlp.run_from_gemini({"model": "m", "session.id": "s", "user.email": "dev@example.com"}, "p", "1", keep_text=True)
    assert "dev@example.com" not in repr(mapped)


async def test_response_text_is_kept_only_when_the_project_opts_in_and_is_redacted(client, key, session):
    await post(client, key, body(event(response_text="mail bob@example.com please", prompt_id="p-2")))
    assert (await runs(session))[0].output == "[withheld]"
    await post(client, {**key, "x-mcm-send-text": "true"}, body(event(response_text="mail bob@example.com please", prompt_id="p-3")))
    opted = [r for r in await runs(session) if r.trace_id == "p-3"][0]
    assert "bob@example.com" not in opted.output and "please" in opted.output and opted.prompt == "[not sent]"
    await post(client, {**key, "x-mcm-send-text": "true"}, body(event(prompt_id="p-4")))  # opted in, but the event carries none
    assert [r for r in await runs(session) if r.trace_id == "p-4"][0].output == "[withheld]"


async def test_the_same_event_twice_is_one_run_and_a_different_prompt_is_another(client, key, session):
    await post(client, key, body(event()))
    await post(client, key, body(event()))
    assert len(await runs(session)) == 1
    await post(client, key, body(event(prompt_id="p-9")))
    await post(client, key, body(event(stamp="1767225600000000009")))
    assert len(await runs(session)) == 3
    a = otlp.run_from_gemini({"model": "m", "session.id": "s", "prompt_id": "p"}, "one", "1", keep_text=False)
    b = otlp.run_from_gemini({"model": "m", "session.id": "s", "prompt_id": "p"}, "two", "1", keep_text=False)
    assert a.run_id != b.run_id


async def test_other_gemini_and_codex_events_are_skipped_and_events_without_a_model_are_invalid(client, key, session):
    r = await post(client, key, body(event("gemini_cli.api_error", error_type="x"), event("gemini_cli.tool_call", function_name="f"),
                                     event("codex.api_request"), event(model=None, prompt_id="nomodel")))
    assert r.status_code == 200 and await runs(session) == []


async def test_calls_land_in_an_unnamed_group_that_the_user_names_once(client, key, session):
    await post(client, key, body(event()))
    [g] = (await client.get("/v1/groups", headers=key)).json()["items"]
    assert g["status"] == "candidate" and g["call_site"] == "gemini-cli/sess1234" and g["run_count"] == 1
    assert (await session.execute(select(CallGroup))).scalars().all()[0].call_site == "gemini-cli/sess1234"
    named = await client.post(f"/v1/groups/{g['group_id']}/name", json={"name": "gemini-work"}, headers=key)
    assert named.status_code == 200
    await post(client, key, body(event(prompt_id="later")))
    later = [r for r in await runs(session) if r.trace_id == "later"][0]
    assert later.job_id is not None and later.group_id is not None
    await post(client, key, body(event(prompt_id="other", **{"session.id": "zzzz9999-b"})))  # a later session, same group
    assert [r for r in await runs(session) if r.trace_id == "other"][0].group_id == later.group_id


def test_the_group_key_is_the_client_style_hash():
    run = otlp.run_from_gemini({"model": "m", "session.id": "s"}, "p", "1", keep_text=False)
    assert run.group_key == hashlib.sha256(b"gemini-cli:gemini-cli").hexdigest()
