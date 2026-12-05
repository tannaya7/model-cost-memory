"""The plan-limit alert: a plan's allowance is on course to run out before it resets, or is used up. Raised once per limit window and state."""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import insert

from agent_memory.alerts.watch import check_limit_alerts
from agent_memory.ingest import prompt_hash
from agent_memory.models import Job, Project, Run, UsageLimit
from agent_memory.security import generate_key, hash_key

NOW = datetime(2026, 11, 1, 12, 0, tzinfo=UTC)


async def world(session, *, spend, project_id="lim-alert", key=None):
    """A weekly limit of $10 that resets in 24 hours, and `spend` dollars used over the last 20 hours by one task."""
    session.add(Project(project_id=project_id, api_key_hash=hash_key(key or generate_key())))
    await session.flush()
    job = Job(project_id=project_id, name="draft", check_kind="LATE_LABEL", check_config={})
    session.add(job)
    await session.flush()
    n = 20
    rows = [dict(run_id=uuid.uuid4(), job_id=job.job_id, project_id=project_id, prompt="p", prompt_hash=prompt_hash(f"p{i}", project_id),
                 model="big", model_version="big", tokens_in=1000, tokens_out=100, cost_usd=Decimal(str(spend / n)), run_kind="PRODUCTION",
                 state="INDEXED", outcome="PASS", created_at=NOW - timedelta(hours=20) + timedelta(hours=i))
            for i in range(n)]
    await session.execute(insert(Run), rows)
    session.add(UsageLimit(limit_id=uuid.uuid4(), project_id=project_id, name="Weekly", window_hours=168,
                           resets_at=NOW + timedelta(hours=24), measure="USD", size=Decimal("10")))
    await session.commit()
    return job


async def test_a_limit_on_course_to_run_out_raises_one_plain_alert_and_not_a_second_one_in_the_same_window(session):
    await world(session, spend=9)
    [alert] = await check_limit_alerts(session, now=NOW)
    d = alert.detail
    assert alert.kind == "LIMIT_RISK" and d["state"] == "AT_RISK" and d["limit_name"] == "Weekly"
    assert d["summary"].startswith("Plan limit heads-up:") and "runs out in" in d["summary"] and "before it resets" in d["summary"]
    assert "estimate from your own recorded use" in d["summary"]
    assert d["hours_to_reset"] == 24.0 and d["hours_to_full"] is not None and d["hours_to_full"] < 24
    assert await check_limit_alerts(session, now=NOW + timedelta(minutes=30)) == []  # the same finding is already open


async def test_a_limit_that_is_used_up_says_so(session):
    await world(session, spend=12)
    [alert] = await check_limit_alerts(session, now=NOW)
    assert alert.detail["state"] == "EXHAUSTED" and "used up" in alert.detail["summary"]


async def test_a_limit_that_will_last_until_it_resets_raises_nothing(session):
    await world(session, spend=1)
    assert await check_limit_alerts(session, now=NOW) == []


async def test_the_alert_is_readable_through_the_alerts_endpoint_and_says_what_the_person_needs(client, session):
    key = generate_key()
    await world(session, spend=9, key=key)
    [alert] = await check_limit_alerts(session, now=NOW)
    shown = await client.get("/v1/alerts", headers={"X-API-Key": key})
    assert shown.status_code == 200, shown.text  # an alert kind the response did not know used to break this page
    kinds = [a["kind"] for a in (shown.json() if isinstance(shown.json(), list) else shown.json()["items"])]
    assert kinds == ["LIMIT_RISK"] and alert.kind == "LIMIT_RISK"
