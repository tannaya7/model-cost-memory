"""The loader is a shortcut around the web path. This keeps it honest: the same events, sent through the real ingest code and written by the
loader, must leave the same numbers stored."""

import uuid

from sqlalchemy import select

from agent_memory.ingest import record_run
from agent_memory.models import Job, Run
from agent_memory.projects import create_project
from agent_memory.schemas import RunCreate
from agent_memory.simulation.demo_loader import DEMO_ORG_ID
from tests.demo_support import company, live  # noqa: F401

SAME = ("model", "model_version", "tokens_in", "tokens_out", "cache_read_tokens", "cache_write_tokens", "cost_usd", "price_status",
        "price_version_id", "outcome", "outcome_reason", "state", "run_kind", "feature", "usage_raw", "usage_shape", "effort", "provider",
        "tool_call_count", "check_source")


async def test_a_small_slice_is_stored_the_same_by_ingest_and_by_the_loader(company, live):
    dc = company["dc"]
    picks = [(i, e) for i, e in enumerate(dc.events) if e["tool_calls"] == 0 and e["person_id"] != "x001" and max(e["tokens_in"], e["tokens_out"], e["cache_read_tokens"], e["cache_write_tokens"]) <= 10_000_000][::700][:20]
    assert len(picks) >= 15
    project, _key = await create_project(live, f"contract-{uuid.uuid4().hex[:8]}", name="Contract slice")
    names = {p["id"]: p["name"] for p in dc.projects}
    for name in {names[e["project_id"]] for _, e in picks}:
        live.add(Job(project_id=project.project_id, name=name, check_kind="LATE_LABEL", check_config={}))
    await live.commit()
    sent = {}
    for i, e in picks:
        body = RunCreate(
            run_id=uuid.uuid4(), job=names[e["project_id"]], prompt="[not sent]", model=e["model"], model_version=e["model"],
            tokens_in=e["tokens_in"], tokens_out=e["tokens_out"], cache_read_tokens=e["cache_read_tokens"],
            cache_write_tokens=e["cache_write_tokens"], feature=names[e["project_id"]], usage_raw={"calls_in_row": e["calls"]})
        assert await record_run(live, project, body)
        sent[i] = body.run_id
    await live.commit()
    for i, e in picks:
        via_web = (await live.execute(select(Run).where(Run.run_id == sent[i]))).scalar_one()
        via_loader = (await live.execute(select(Run).where(Run.run_id == uuid.uuid5(DEMO_ORG_ID, f"run:{dc.seed}:{i}")))).scalar_one()
        for column in SAME:
            assert getattr(via_web, column) == getattr(via_loader, column), column
        assert via_web.project_id != via_loader.project_id
    # the loader leaves no text behind even though the web path stored the placeholder
    assert via_loader.prompt is None and via_loader.output is None and via_loader.content_removed_at is not None

# ruff: noqa: F811  (pytest fixtures are imported, then used by name)
