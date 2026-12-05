"""Rule checks: the shared cases, save-time validation, the trust matrix at ingest, the rules endpoint and the sample tester."""

import json
import uuid
from pathlib import Path

import pytest
from sqlalchemy import select

from agent_memory.checks import build_checker
from agent_memory.ingest import group_key_for
from agent_memory.models import CallGroup, Project, Run
from agent_memory.rules_eval import evaluate, validate_rules
from agent_memory.schemas import JobCreate
from agent_memory.security import generate_key, hash_key

CASES = json.loads((Path(__file__).resolve().parents[1] / "sdk" / "fixtures" / "rules_cases.json").read_text(encoding="utf8"))["cases"]
HASH_A, HASH_B = "a" * 64, "b" * 64
JSON_RULES = {"rules": [{"type": "json_valid"}, {"type": "required_keys", "keys": ["total"]}]}


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_the_shared_cases(case):
    got = evaluate(case["rules"], case["text"], truncated=case.get("truncated", False))
    if case["passed"] is None:
        assert got is None
    else:
        assert got == (case["passed"], case["reasons"])


def test_the_checker_class_returns_the_outcome_and_a_short_reason():
    checker = build_checker("RULES", JSON_RULES)
    ok = checker.check('{"total": 1}')
    bad = checker.check("prose")
    assert (ok.outcome.value, ok.reason) == ("PASS", "rules: passed")
    assert (bad.outcome.value, bad.reason) == ("FAIL", "rules: not_json")


@pytest.mark.parametrize("bad", [
    {"rules": []}, {"rules": [{"type": "sentiment"}]}, {"rules": [{"type": "regex", "pattern": "(?<=a)b"}]},
    {"rules": [{"type": "regex", "pattern": "(a)\\1"}]}, {"rules": [{"type": "regex", "pattern": "(?<n>a)"}]},
    {"rules": [{"type": "regex", "pattern": "x" * 201}]}, {"rules": [{"type": "regex", "pattern": "(a+)+$"}]},
    {"rules": [{"type": "regex", "pattern": "("}]}, {"rules": [{"type": "regex", "pattern": "a", "must": "maybe"}]},
    {"rules": [{"type": "json_schema", "schema": {"oneOf": []}}]}, {"rules": [{"type": "json_schema", "schema": {"type": "text"}}]},
    {"rules": [{"type": "length"}]}, {"rules": [{"type": "length", "min": 5, "max": 2}]},
    {"rules": [{"type": "forbidden", "strings": []}]}, {"rules": [{"type": "required_keys", "keys": [""]}]},
    {"rules": [{"type": "non_empty"}] * 21}, {"nope": 1},
])
def test_rules_that_could_differ_between_languages_or_run_forever_are_refused_at_save_time(bad):
    with pytest.raises(ValueError):
        validate_rules(bad)


def test_the_job_validator_cleans_a_rules_config():
    job = JobCreate(name="t", check_kind="RULES", check_config={"rules": [{"type": "non_empty", "junk": 1}]})
    assert job.check_config == {"rules": [{"type": "non_empty"}]}
    with pytest.raises(ValueError):
        JobCreate(name="t", check_kind="RULES", check_config={})


@pytest.fixture
async def project(session):
    key = generate_key()
    session.add(Project(project_id="rl", api_key_hash=hash_key(key)))
    await session.commit()
    return {"X-API-Key": key}


@pytest.fixture
async def other(session):
    key = generate_key()
    session.add(Project(project_id="rival", api_key_hash=hash_key(key)))
    await session.commit()
    return {"X-API-Key": key}


async def make_job(client, headers, name="extract", kind="RULES"):
    config = {"RULES": JSON_RULES, "ANSWER_KEY": {"fields": ["total"]}, "SCHEMA": {"schema": {"type": "object", "required": ["total"]}},
              "LATE_LABEL": {}}[kind]
    r = await client.post("/v1/jobs", json={"name": name, "check_kind": kind, "check_config": config}, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()


def run_body(job=None, group=None, output="[withheld]", result=None, **over):
    body = {"run_id": str(uuid.uuid4()), "prompt": "[not sent]", "model": "m", "model_version": "v1", "tokens_in": 10, "tokens_out": 5,
            "cost_usd": 0.001, "output": output}
    if job:
        body["job"] = job
    if group:
        body["group_key"] = group
    if result is not None:
        body["check_result"] = result
    return {**body, **over}


async def send(client, headers, **kw):
    body = run_body(**kw)
    r = await client.post("/v1/runs", json=body, headers=headers)
    return r, body["run_id"]


async def stored(session, run_id):
    await session.rollback()
    return (await session.execute(select(Run).where(Run.run_id == uuid.UUID(run_id)))).scalar_one()


async def test_a_rules_task_trusts_the_package_verdict_and_records_where_it_came_from(client, project, session):
    await make_job(client, project)
    r, rid = await send(client, project, job="extract", result={"passed": True, "reasons": [], "rules_version": "1"})
    assert r.status_code == 202
    run = await stored(session, rid)
    assert (run.outcome, run.state, run.check_source, run.outcome_reason) == ("PASS", "CHECKED", "CLIENT_RULES", "rules: passed")
    r, rid = await send(client, project, job="extract",
                        result={"passed": False, "reasons": ["not_json", "missing_key:total"], "rules_version": "1"})
    run = await stored(session, rid)
    assert (run.outcome, run.check_source, run.outcome_reason) == ("FAIL", "CLIENT_RULES", "rules: not_json,missing_key:total")


async def test_a_verdict_from_older_rules_is_not_trusted_and_the_run_stays_unknown(client, project, session):
    await make_job(client, project)
    edit = await client.patch("/v1/jobs/extract", json={"check_kind": "RULES", "check_config": {"rules": [{"type": "non_empty"}]}},
                              headers=project)
    assert edit.status_code == 200
    r, rid = await send(client, project, job="extract", result={"passed": True, "reasons": [], "rules_version": "1"})
    assert r.status_code == 202
    run = await stored(session, rid)
    assert (run.outcome, run.check_source) == ("UNKNOWN", None)
    r, rid = await send(client, project, job="extract", result={"passed": False, "reasons": ["empty"], "rules_version": "2"})
    assert (await stored(session, rid)).outcome == "FAIL"


async def test_the_same_run_id_cannot_be_judged_twice(client, project, session):
    await make_job(client, project)
    body = run_body(job="extract", result={"passed": False, "reasons": ["not_json"], "rules_version": "1"})
    assert (await client.post("/v1/runs", json=body, headers=project)).status_code == 202
    body["check_result"] = {"passed": True, "reasons": [], "rules_version": "1"}
    await client.post("/v1/runs", json=body, headers=project)
    assert (await stored(session, body["run_id"])).outcome == "FAIL"


@pytest.mark.parametrize("kind,output,expected", [("ANSWER_KEY", '{"total": 1}', "UNKNOWN"), ("SCHEMA", '{"nope": 1}', "FAIL"),
                                                  ("LATE_LABEL", "x", "UNKNOWN")])
async def test_other_kinds_ignore_a_client_verdict(client, project, session, kind, output, expected):
    await make_job(client, project, name="other", kind=kind)
    r, rid = await send(client, project, job="other", output=output, result={"passed": True, "reasons": [], "rules_version": "1"})
    assert r.status_code == 202
    run = await stored(session, rid)
    assert run.outcome == expected and run.check_source is None and "rules" not in (run.outcome_reason or "")


async def test_a_call_held_in_an_unnamed_group_ignores_a_verdict(client, project, session):
    r, rid = await send(client, project, group=HASH_A, result={"passed": True, "reasons": [], "rules_version": "1"})
    assert r.status_code == 202
    assert (await stored(session, rid)).outcome == "UNKNOWN"


@pytest.mark.parametrize("result", [
    {"passed": True, "reasons": ["x"] * 9, "rules_version": "1"}, {"passed": True, "reasons": ["a" * 65], "rules_version": "1"},
    {"passed": True, "reasons": ["Has Space"], "rules_version": "1"}, {"passed": "yes", "reasons": [], "rules_version": "1"},
    {"passed": True, "reasons": [], "rules_version": "one"}, {"passed": True, "reasons": [], "rules_version": ""},
    {"passed": True, "reasons": [], "rules_version": "1", "text": "secret answer"},
])
async def test_an_oversized_or_malformed_verdict_is_refused(client, project, result):
    await make_job(client, project)
    r, _ = await send(client, project, job="extract", result=result)
    assert r.status_code == 422


async def test_without_a_verdict_the_server_rules_apply_to_stored_text_and_say_so(client, project, session):
    await make_job(client, project)
    r, rid = await send(client, project, job="extract", output='{"total": 4}')
    run = await stored(session, rid)
    assert (run.outcome, run.check_source) == ("PASS", "SERVER_RULES")
    r, rid = await send(client, project, job="extract", output="not json")
    assert (await stored(session, rid)).outcome == "FAIL"
    r, rid = await send(client, project, job="extract", output="[withheld]")
    run = await stored(session, rid)
    assert (run.outcome, run.check_source) == ("UNKNOWN", None)


async def name_group(client, session, headers, project_id, client_hash, job):
    row = (await session.execute(select(CallGroup).where(CallGroup.group_key == group_key_for(project_id, client_hash)))).scalar_one()
    named = await client.post(f"/v1/groups/{row.group_id}/name", json={"existing_job": job}, headers=headers)
    assert named.status_code == 200, named.text
    return row


async def test_check_rules_needs_a_key_and_returns_only_rules_tasks_under_the_hash_the_package_sent(client, project, other, session):
    assert (await client.get("/v1/check-rules")).status_code == 401
    assert (await client.get("/v1/check-rules", headers={"X-API-Key": "wrong"})).status_code == 401
    await make_job(client, project)
    await make_job(client, project, name="keyedtask", kind="ANSWER_KEY")
    await make_job(client, project, name="schematask", kind="SCHEMA")
    await send(client, project, group=HASH_A)
    await send(client, project, group=HASH_B)
    await name_group(client, session, project, "rl", HASH_A, "extract")
    r = await client.get(f"/v1/check-rules?groups={HASH_A},{HASH_B},{'c' * 64},not-a-hash", headers=project)
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"version", "by_group", "by_job"}
    assert set(body["by_group"]) == {HASH_A}  # B is unnamed, C was never recorded, the bad one is ignored
    assert body["by_group"][HASH_A] == {"job": "extract", "kind": "RULES", "check_version": 1, "rules": JSON_RULES["rules"]}
    assert set(body["by_job"]) == {"extract"}  # the answer-key and schema tasks do not appear
    for hidden in ("keyedtask", "schematask", "fields", group_key_for("rl", HASH_A), "api_key", "prompt"):
        assert hidden not in r.text, hidden
    rival = await client.get(f"/v1/check-rules?groups={HASH_A}", headers=other)
    assert rival.json()["by_group"] == {} and rival.json()["by_job"] == {}


async def test_check_rules_answers_304_when_nothing_changed_and_a_new_version_after_an_edit(client, project):
    await make_job(client, project)
    first = await client.get("/v1/check-rules", headers=project)
    tag = first.headers["etag"]
    assert (await client.get("/v1/check-rules", headers={**project, "If-None-Match": tag})).status_code == 304
    await client.patch("/v1/jobs/extract", json={"check_kind": "RULES", "check_config": {"rules": [{"type": "non_empty"}]}}, headers=project)
    after = await client.get("/v1/check-rules", headers={**project, "If-None-Match": tag})
    assert after.status_code == 200 and after.headers["etag"] != tag
    assert after.json()["by_job"]["extract"]["check_version"] == 2


async def test_a_merged_group_answers_for_the_task_it_merged_into(client, project, session):
    await make_job(client, project)
    await send(client, project, group=HASH_A)
    await send(client, project, group=HASH_B)
    a = await name_group(client, session, project, "rl", HASH_A, "extract")
    b = (await session.execute(select(CallGroup).where(CallGroup.group_key == group_key_for("rl", HASH_B)))).scalar_one()
    merged = await client.post(f"/v1/groups/{b.group_id}/merge", json={"into": str(a.group_id)}, headers=project)
    assert merged.status_code in (200, 204), merged.text
    body = (await client.get(f"/v1/check-rules?groups={HASH_A},{HASH_B}", headers=project)).json()
    assert set(body["by_group"]) == {HASH_A, HASH_B}


async def test_editing_rules_bumps_the_version_and_other_kinds_cannot_be_edited(client, project):
    await make_job(client, project)
    await make_job(client, project, name="keyed", kind="ANSWER_KEY")
    await make_job(client, project, name="plain", kind="LATE_LABEL")
    same = await client.patch("/v1/jobs/extract", json={"check_kind": "RULES", "check_config": JSON_RULES}, headers=project)
    assert same.status_code == 200
    assert (await client.get("/v1/check-rules", headers=project)).json()["by_job"]["extract"]["check_version"] == 1  # unchanged: no bump
    bad = await client.patch("/v1/jobs/extract", json={"check_kind": "RULES",
                                                       "check_config": {"rules": [{"type": "regex", "pattern": "(?<=a)b"}]}}, headers=project)
    assert bad.status_code == 422
    assert (await client.patch("/v1/jobs/keyed", json={"check_kind": "RULES", "check_config": JSON_RULES}, headers=project)).status_code == 409
    up = await client.patch("/v1/jobs/plain", json={"check_kind": "RULES", "check_config": JSON_RULES}, headers=project)
    assert up.status_code == 200 and up.json()["check_kind"] == "RULES"
    off = await client.patch("/v1/jobs/plain", json={"check_kind": "LATE_LABEL", "check_config": {}}, headers=project)
    assert off.json()["check_kind"] == "LATE_LABEL" and off.json()["check_config"] == {}
    only_text = await client.patch("/v1/jobs/extract", json={"description": "hello"}, headers=project)
    assert only_text.json()["description"] == "hello" and only_text.json()["check_kind"] == "RULES"
    assert (await client.patch("/v1/jobs/extract", json={"check_config": {}}, headers=project)).status_code == 422


async def test_the_sample_tester_judges_and_stores_nothing(client, project, session):
    await make_job(client, project)
    await make_job(client, project, name="plain", kind="LATE_LABEL")
    ok = await client.post("/v1/jobs/extract/check-preview", json={"sample_output": '{"total": 3, "private": "SAMPLE_SECRET"}'}, headers=project)
    assert ok.json() == {"passed": True, "reasons": []}
    bad = await client.post("/v1/jobs/extract/check-preview", json={"sample_output": "SAMPLE_SECRET"}, headers=project)
    assert bad.json() == {"passed": False, "reasons": ["not_json"]}
    assert "SAMPLE_SECRET" not in bad.text
    trial = await client.post("/v1/jobs/plain/check-preview",
                              json={"sample_output": "hi", "check_config": {"rules": [{"type": "length", "max": 1}]}}, headers=project)
    assert trial.json() == {"passed": False, "reasons": ["too_long"]}
    assert (await client.post("/v1/jobs/plain/check-preview", json={"sample_output": "hi"}, headers=project)).status_code == 409
    assert (await client.post("/v1/jobs/extract/check-preview", json={"sample_output": "x", "check_config": {"rules": []}},
                              headers=project)).status_code == 422
    assert (await client.post("/v1/jobs/extract/check-preview", json={"sample_output": "x" * 70000}, headers=project)).status_code == 422
    assert (await client.post("/v1/jobs/nope/check-preview", json={"sample_output": "x"}, headers=project)).status_code == 404
    assert (await session.execute(select(Run))).scalars().all() == []
