"""Judge the old, still-unjudged calls of 'basic check' tasks (rules that are only `non_empty`) from their token counts.

  python scripts/backfill_basic_checks.py             # dry run: prints what WOULD change, writes nothing
  python scripts/backfill_basic_checks.py --apply     # writes it (one transaction; safe to run again: nothing is left to change)

A call to a RULES task whose only rule is `non_empty`, that is still UNKNOWN with a 'waiting for ...' reason, gets the same decision the
server now makes at ingest (checks/rules.py token_count_verdict): tokens_out > 0 passes, 0 with no tool calls fails. They are marked
check_source SERVER_TOKEN_COUNT with the reason "judged from the answer's token count (lower confidence)", and a CAPTURED run moves to
CHECKED, as when a label arrives. No answer text is read or written. The recommendation cache is keyed on the number of checked runs, so
it notices by itself on the next page load (nothing to clear). Reads DATABASE_URL from the environment or .env; never prints it.
"""

from __future__ import annotations

import argparse
import asyncio
import sys

from sqlalchemy import select, text

from agent_memory.checks.rules import TOKEN_COUNT_REASON, TOKEN_COUNT_SOURCE, token_count_verdict
from agent_memory.config import load_dotenv_file
from agent_memory.db import dispose_engine, session_factory
from agent_memory.models import Job, Run

COUNTS = text("""
SELECT j.project_id, j.name, count(*) AS total,
       count(*) FILTER (WHERE r.outcome <> 'UNKNOWN' AND r.check_source IS NOT NULL) AS checked,
       count(*) FILTER (WHERE r.outcome = 'UNKNOWN') AS unknown
FROM runs r JOIN jobs j ON j.job_id = r.job_id
WHERE j.check_kind = 'RULES' AND r.state NOT IN ('ARCHIVED', 'INGESTION_FAILED') AND r.invalid_at IS NULL
GROUP BY 1, 2 ORDER BY 1, 2
""")


async def counts(session) -> dict[tuple[str, str], tuple[int, int, int]]:
    return {(p, n): (int(t), int(c), int(u)) for p, n, t, c, u in (await session.execute(COUNTS)).all()}


async def plan(session):
    """[(run_id, outcome)] for every run to change, and the per-task tally."""
    jobs = (await session.execute(select(Job).where(Job.check_kind == "RULES"))).scalars().all()
    todo: list[tuple[object, str]] = []
    tally: dict[tuple[str, str], list[int]] = {}
    for job in jobs:
        probe = token_count_verdict(job.check_config, tokens_out=1, usage_shape="x", tool_call_count=0)
        if probe is None:  # a rule that needs the text: leave the task alone
            continue
        rows = (await session.execute(
            select(Run.run_id, Run.tokens_out, Run.usage_shape, Run.tool_call_count).where(
                Run.job_id == job.job_id, Run.outcome == "UNKNOWN", Run.check_source.is_(None), Run.invalid_at.is_(None),
                Run.state.not_in(("ARCHIVED", "INGESTION_FAILED")), Run.outcome_reason.like("waiting for%")))).all()
        for run_id, tokens_out, shape, tools in rows:
            verdict = token_count_verdict(job.check_config, tokens_out=tokens_out, usage_shape=shape, tool_call_count=tools)
            if verdict is not None:
                todo.append((run_id, verdict.outcome.value))
                tally.setdefault((job.project_id, job.name), [0, 0])[0 if verdict.outcome.value == "PASS" else 1] += 1
    return todo, tally


async def write(session, todo) -> None:
    """Write the decisions (the caller passes the plan). Only runs still UNKNOWN with no check_source are touched, so a rerun changes nothing."""
    for outcome in ("PASS", "FAIL"):
        ids = [rid for rid, o in todo if o == outcome]
        for i in range(0, len(ids), 500):
            await session.execute(
                text("UPDATE runs SET outcome = :o, outcome_reason = :reason, check_source = :src, "
                     "state = CASE WHEN state = 'CAPTURED' THEN 'CHECKED' ELSE state END "
                     "WHERE run_id = ANY(CAST(:ids AS uuid[])) AND outcome = 'UNKNOWN' AND check_source IS NULL"),
                {"o": outcome, "reason": TOKEN_COUNT_REASON, "src": TOKEN_COUNT_SOURCE, "ids": ids[i:i + 500]})
    await session.commit()


async def main(apply: bool) -> int:
    try:
        async with session_factory()() as session:
            before = await counts(session)
            todo, tally = await plan(session)
            print(("APPLY" if apply else "DRY RUN") + f": {len(todo)} call(s) to judge from token counts")
            for (project, task), (passed, failed) in sorted(tally.items()):
                print(f"  {project} / {task}: {passed} pass, {failed} fail")
            if apply and todo:
                await write(session, todo)
            after = await counts(session) if apply else before
            print("tasks with rules (calls total / checked / still unknown), before -> after:")
            for key in sorted(before):
                print(f"  {key[0]} / {key[1]}: {before[key]} -> {after.get(key, before[key])}")
            if not apply:
                print("Nothing was written. Run again with --apply to write it.")
    finally:
        await dispose_engine()
    return 0


if __name__ == "__main__":
    load_dotenv_file()
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--apply", action="store_true", help="write the changes (default: dry run)")
    sys.exit(asyncio.run(main(parser.parse_args().apply)))
