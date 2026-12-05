"""Is the plan the right size? From the last finished periods of a usage limit: mostly used, barely used, or about right."""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import insert

from agent_memory.ingest import prompt_hash
from agent_memory.limits import fit
from agent_memory.models import Job, Project, Run, UsageLimit
from agent_memory.security import generate_key, hash_key

NOW = datetime(2026, 11, 20, 12, 0, tzinfo=UTC)


async def world(session, *, weekly_spend, project_id="fit-co", key=None):
    """A weekly limit of $10 that resets in 24 hours. `weekly_spend` lists the dollars used in each finished week, most recent first."""
    session.add(Project(project_id=project_id, api_key_hash=hash_key(key or generate_key())))
    await session.flush()
    job = Job(project_id=project_id, name="work", check_kind="LATE_LABEL", check_config={})
    session.add(job)
    await session.flush()
    window_start = NOW + timedelta(hours=24) - timedelta(hours=168)
    rows = []
    for k, dollars in enumerate(weekly_spend, start=1):
        mid = window_start - timedelta(hours=168 * (k - 1)) - timedelta(hours=84)
        rows.append(dict(run_id=uuid.uuid4(), job_id=job.job_id, project_id=project_id, prompt="p", prompt_hash=prompt_hash(f"p{k}", project_id), model="m",
                         model_version="m", tokens_in=1000, tokens_out=100, cost_usd=Decimal(str(dollars)), run_kind="PRODUCTION", state="INDEXED",
                         outcome="PASS", created_at=mid))
    if rows:
        await session.execute(insert(Run), rows)
    limit = UsageLimit(limit_id=uuid.uuid4(), project_id=project_id, name="Weekly", window_hours=168, resets_at=NOW + timedelta(hours=24),
                       measure="USD", size=Decimal("10"))
    session.add(limit)
    await session.commit()
    return limit


async def test_a_plan_that_is_barely_used_may_be_bigger_than_needed_and_the_answer_says_what_it_cannot_see(session):
    f = await fit(session, await world(session, weekly_spend=[2, 3, 2.5, 1.5]), now=NOW)
    assert f.state == "UNDER_USED" and len(f.windows) == 4 and round(f.peak_share, 2) == 0.3
    assert "used at most 30% of Weekly" in f.message and "A smaller plan might be enough" in f.message
    assert "chat websites" in f.message and "check them before you change" in f.message  # never names another company's plan
    assert "Pro" not in f.message and "Max" not in f.message


async def test_a_plan_that_was_used_up_is_tight_and_the_first_advice_is_a_lower_model(session):
    f = await fit(session, await world(session, weekly_spend=[9.8, 4, 6]), now=NOW)
    assert f.state == "TIGHT" and "used up Weekly or came within 5% of it" in f.message and "lower model" in f.message


async def test_a_plan_used_in_between_is_about_right(session):
    f = await fit(session, await world(session, weekly_spend=[6, 7, 5]), now=NOW)
    assert f.state == "ABOUT_RIGHT" and "looks like a fit" in f.message


async def test_with_fewer_than_two_finished_periods_nothing_is_judged(session):
    f = await fit(session, await world(session, weekly_spend=[2]), now=NOW)
    assert f.state == "UNKNOWN" and "at least 2 finished periods" in f.message and "there is 1" in f.message
    assert f.average_share is None


async def test_the_route_returns_the_same_judgement(client, session):
    key = generate_key()
    await world(session, weekly_spend=[2, 3, 2.5], key=key)
    r = await client.get("/v1/limits/fit", headers={"X-API-Key": key})
    assert r.status_code == 200, r.text
    assert [(x["name"], x["state"]) for x in r.json()] in ([("Weekly", "UNDER_USED")], [("Weekly", "UNKNOWN")])  # the route uses the real clock
