"""The alert for ONE very large call: many times the usual call of its AI task, even when the hour's total looks normal."""

import uuid
from datetime import UTC, datetime, timedelta

from agent_memory.alerts.watch import check_call_outliers
from agent_memory.models import Job, Project, Run
from agent_memory.security import generate_key, hash_key

NOW = datetime(2026, 11, 10, 12, 0, tzinfo=UTC)


async def world(session, *, last_hour, usual=2_000, history=30, project_id="outlier-co"):
    """A task with `history` ordinary calls of `usual` tokens over the last week, then the calls (token sizes) listed in `last_hour`."""
    session.add(Project(project_id=project_id, api_key_hash=hash_key(generate_key())))
    await session.flush()
    job = Job(project_id=project_id, name="summarize", check_kind="LATE_LABEL", check_config={})
    session.add(job)
    await session.flush()

    def run(tokens, when):
        return Run(run_id=uuid.uuid4(), job_id=job.job_id, project_id=project_id, prompt="p", prompt_hash=str(uuid.uuid4()), model="m",
                   model_version="m", run_kind="PRODUCTION", outcome="PASS", tokens_in=tokens, created_at=when)

    session.add_all([run(usual, NOW - timedelta(hours=3 + i * 5)) for i in range(history)])
    session.add_all([run(t, NOW - timedelta(minutes=5 + i)) for i, t in enumerate(last_hour)])
    await session.commit()
    return job


async def test_one_call_many_times_the_usual_raises_one_plain_alert_naming_how_many_times(session):
    await world(session, last_hour=[2_000, 60_000])
    [alert] = await check_call_outliers(session, now=NOW)
    d = alert.detail
    assert alert.kind == "CALL_OUTLIER" and d["tokens"] == 60_000 and d["usual_tokens"] == 2_000 and d["times_usual"] == 30
    assert "about 30 times a usual call" in d["summary"] and "a pointer to look, not a verdict" in d["summary"]
    assert await check_call_outliers(session, now=NOW + timedelta(minutes=20)) == []  # once per task per day


async def test_a_call_only_a_little_bigger_or_under_the_floor_is_not_reported(session):
    await world(session, last_hour=[9_000])            # 4.5x the usual: under 5x
    assert await check_call_outliers(session, now=NOW) == []


async def test_a_small_task_never_triggers_it_however_big_the_jump(session):
    await world(session, last_hour=[15_000], usual=100)  # 150x, but under the 20,000-token floor
    assert await check_call_outliers(session, now=NOW) == []


async def test_a_task_without_enough_history_has_no_usual_call_so_nothing_is_said(session):
    await world(session, last_hour=[90_000], history=5)
    assert await check_call_outliers(session, now=NOW) == []
