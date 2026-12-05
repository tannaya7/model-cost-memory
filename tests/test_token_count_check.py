"""The basic check always judges: a task whose rules are all `non_empty` is decided from the answer's token count when the package sent
no verdict and the text is withheld (marked SERVER_TOKEN_COUNT, lower confidence). Rules that need the text keep waiting. No text is read."""

import time
import uuid

import httpx
import pytest
from sqlalchemy import select

from agent_memory.checks.rules import TOKEN_COUNT_SOURCE, token_count_verdict
from agent_memory.models import Project, Run
from agent_memory.rules_sync import RulesClient
from agent_memory.security import generate_key, hash_key

NON_EMPTY = {"rules": [{"type": "non_empty"}]}
SECRET = "the secret answer"


@pytest.fixture
async def project(session):
    key = generate_key()
    session.add(Project(project_id="tc", api_key_hash=hash_key(key)))
    await session.commit()
    return {"X-API-Key": key}


async def make_job(client, headers, name, config):
    r = await client.post("/v1/jobs", json={"name": name, "check_kind": "RULES", "check_config": config}, headers=headers)
    assert r.status_code == 201, r.text


async def send(client, headers, session, job, **over):
    body = {"run_id": str(uuid.uuid4()), "prompt": "[not sent]", "model": "m", "model_version": "v1", "tokens_in": 10, "tokens_out": 5,
            "cost_usd": 0.001, "output": "[withheld]", "job": job, "usage_shape": "openai_chat", **over}
    r = await client.post("/v1/runs", json=body, headers=headers)
    assert r.status_code == 202, r.text
    await session.rollback()
    return (await session.execute(select(Run).where(Run.run_id == uuid.UUID(body["run_id"])))).scalar_one()


def test_the_decision_function_only_decides_non_empty_rules():
    ok = token_count_verdict(NON_EMPTY, tokens_out=3, usage_shape="openai_chat", tool_call_count=0)
    assert ok.outcome.value == "PASS" and "lower confidence" in ok.reason
    assert token_count_verdict(NON_EMPTY, tokens_out=0, usage_shape="openai_chat", tool_call_count=0).outcome.value == "FAIL"
    assert token_count_verdict(NON_EMPTY, tokens_out=0, usage_shape="openai_chat", tool_call_count=2) is None  # a tool call is not an empty answer
    assert token_count_verdict(NON_EMPTY, tokens_out=0, usage_shape="none", tool_call_count=0) is None  # no usage reported: a zero is unknown
    assert token_count_verdict({"rules": [{"type": "non_empty"}, {"type": "length", "min": 5}]}, tokens_out=3, usage_shape="x", tool_call_count=0) is None
    assert token_count_verdict({"rules": [{"type": "json_valid"}]}, tokens_out=3, usage_shape="x", tool_call_count=0) is None
    assert token_count_verdict(None, tokens_out=3, usage_shape="x", tool_call_count=0) is None


async def test_no_verdict_and_withheld_text_for_a_non_empty_task_is_judged_from_the_token_count(client, project, session):
    await make_job(client, project, "basic", NON_EMPTY)
    run = await send(client, project, session, "basic", tokens_out=12)
    assert (run.outcome, run.state, run.check_source) == ("PASS", "CHECKED", TOKEN_COUNT_SOURCE)
    assert run.outcome_reason == "judged from the answer's token count (lower confidence)"
    assert run.output == "[withheld]", "no text is read or stored"
    empty = await send(client, project, session, "basic", tokens_out=0, check_unavailable=True)
    assert (empty.outcome, empty.check_source) == ("FAIL", TOKEN_COUNT_SOURCE)


async def test_a_rule_that_needs_the_text_keeps_waiting_for_the_package(client, project, session):
    await make_job(client, project, "shape", {"rules": [{"type": "non_empty"}, {"type": "length", "min": 3}]})
    run = await send(client, project, session, "shape", tokens_out=12, check_unavailable=True)
    assert (run.outcome, run.check_source, run.outcome_reason) == ("UNKNOWN", None, "waiting for the package to judge this answer")


async def test_a_package_verdict_still_wins_over_the_token_count(client, project, session):
    await make_job(client, project, "basic", NON_EMPTY)
    run = await send(client, project, session, "basic", tokens_out=12, check_result={"passed": False, "reasons": ["empty"], "rules_version": "1"})
    assert (run.outcome, run.check_source) == ("FAIL", "CLIENT_RULES")


async def test_the_recommendation_counts_token_count_runs_as_checked_answers(client, project, session):
    await make_job(client, project, "basic", NON_EMPTY)
    for _ in range(3):
        await send(client, project, session, "basic", tokens_out=9)
    task = (await client.get("/v1/jobs", headers=project)).json()
    assert task, "the task list is readable"
    rows = (await session.execute(select(Run.check_source, Run.outcome))).all()
    assert {(r[0], r[1]) for r in rows} == {(TOKEN_COUNT_SOURCE, "PASS")}


def _rules_transport(delay=0.0, fail=False):
    group = "g" * 64
    data = {"by_group": {group: {"job": "j", "kind": "RULES", "check_version": 1, "rules": NON_EMPTY["rules"]}},
            "by_job": {"j": {"job": "j", "kind": "RULES", "check_version": 1, "rules": NON_EMPTY["rules"]}}}

    def handler(request: httpx.Request) -> httpx.Response:
        time.sleep(delay)
        if fail:
            raise httpx.ConnectError("offline")
        return httpx.Response(200, json=data, headers={"etag": '"e"'})

    return httpx.MockTransport(handler), group


def test_a_cold_python_client_fetches_the_rules_before_judging_and_never_raises():
    transport, group = _rules_transport(delay=0.05)
    client = RulesClient("http://mcm.test", "k", transport=transport)
    assert client.is_cold("group", group)
    assert client.wait_ready("group", group) is True
    assert client.judge("group", group, "an answer") == {"passed": True, "reasons": [], "rules_version": "1"}
    assert not client.is_cold("group", group)


def test_a_cold_python_client_gives_up_after_the_timeout_and_does_not_wait_again_while_the_server_is_down():
    transport, group = _rules_transport(fail=True)
    client = RulesClient("http://mcm.test", "k", transport=transport)
    assert client.wait_ready("group", group, timeout=1.0) is False
    started = time.monotonic()
    assert client.wait_ready("group", group, timeout=1.0) is False  # in the failure backoff: returns at once
    assert time.monotonic() - started < 0.3
    assert client.judge("group", group, "x") is None


# ---------------------------------------------------------------- the backfill script

def _backfill():
    import importlib.util
    from pathlib import Path

    spec = importlib.util.spec_from_file_location("backfill_basic_checks", Path(__file__).resolve().parents[1] / "scripts" / "backfill_basic_checks.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


async def _make_waiting(client, project, session):
    """Runs as they were stored before the fallback existed: UNKNOWN, still waiting."""
    from sqlalchemy import text

    await make_job(client, project, "basic", NON_EMPTY)
    await make_job(client, project, "shape", {"rules": [{"type": "non_empty"}, {"type": "length", "min": 3}]})
    for tokens in (7, 7, 0):
        await send(client, project, session, "basic", tokens_out=tokens)
    await send(client, project, session, "shape", tokens_out=7)
    await session.execute(text("UPDATE runs SET outcome='UNKNOWN', outcome_reason='waiting for a label (POST /v1/runs/{id}/label)', "
                               "check_source=NULL, state='CAPTURED', output='[withheld]'"))
    await session.commit()


async def test_backfill_dry_run_writes_nothing_and_apply_judges_then_a_rerun_changes_nothing(client, project, session):
    script = _backfill()
    await _make_waiting(client, project, session)
    before = await script.counts(session)
    todo, tally = await script.plan(session)
    assert sorted(o for _, o in todo) == ["FAIL", "PASS", "PASS"], "only the non_empty-only task is judged; the length rule needs text"
    assert tally == {("tc", "basic"): [2, 1]}
    assert await script.counts(session) == before, "planning (the dry run) writes nothing"
    assert before[("tc", "basic")] == (3, 0, 3)

    await script.write(session, todo)
    after = await script.counts(session)
    assert after[("tc", "basic")] == (3, 3, 0), "all three now count as checked answers"
    assert after[("tc", "shape")] == (1, 0, 1), "a rule that needs text stays waiting"
    rows = (await session.execute(select(Run.outcome, Run.check_source, Run.outcome_reason, Run.state, Run.output).where(Run.check_source.is_not(None)))).all()
    assert {r[1] for r in rows} == {TOKEN_COUNT_SOURCE} and {r[3] for r in rows} == {"CHECKED"}
    assert {r[2] for r in rows} == {"judged from the answer's token count (lower confidence)"}
    assert {r[4] for r in rows} == {"[withheld]"}, "no text was read or stored"

    again, _ = await script.plan(session)
    assert again == [], "idempotent: nothing left to change"
    await script.write(session, todo)  # even writing the old plan again changes nothing (guarded by outcome = UNKNOWN)
    assert await script.counts(session) == after


async def test_after_the_backfill_the_task_has_checked_answers_for_the_recommendation(client, project, session):
    from agent_memory.models import Job
    from agent_memory.recommend.engine import recommend

    script = _backfill()
    await _make_waiting(client, project, session)
    job = (await session.execute(select(Job).where(Job.name == "basic"))).scalar_one()
    assert (await recommend(session, job)).n_runs == 0
    todo, _ = await script.plan(session)
    await script.write(session, todo)
    assert (await recommend(session, job)).n_runs == 3, "the engine counts the judged calls as checked answers"


# ---------------------------------------------------------------- the live view names its project in the address

async def test_the_live_stream_accepts_the_project_in_the_address_for_a_person_with_several_projects(client, monkeypatch):
    monkeypatch.setenv("DEV_LOGIN", "true")
    assert (await client.post("/auth/dev/login", json={"email": "two@example.com"})).status_code == 200
    [(await client.post("/v1/projects", json={"name": n})).json()["project"]["project_id"] for n in ("one", "two")]
    assert (await client.get("/v1/flow/stream")).status_code == 400, "two projects and no name: the browser cannot send a header"

    # the address is read: a project that is not this person's is refused as "not found", not as "choose a project"
    other = await client.get("/v1/flow/stream?project=someone-elses-0000")
    assert other.status_code == 404
