"""Rule checks are weaker evidence than an answer key: said so in words, and never mixed with another kind's outcomes."""

import uuid
from datetime import UTC, datetime, timedelta

from agent_memory.config import Settings
from agent_memory.models import Job, Project, Run
from agent_memory.recommend import evidence as ev
from agent_memory.recommend.engine import recommend

NOW = datetime(2026, 11, 18, 12, 0, tzinfo=UTC)
STRONGEST = ("requirements are met", "proven", "safe to switch", "guaranteed")


def test_the_basis_for_rules_names_the_limits_in_plain_words():
    basis = ev.basis_for("RULES")
    assert basis.kind == "rule_check" and basis.label == "Rule check (format and basic quality, not correctness)"
    assert "not that it is right" in basis.text
    assert any("Format-checked only" in line for line in ev.limitations(unpaired=False, effective_n=None, n_runs=10, window_days=30, basis=basis))


def test_a_move_resting_on_rules_is_never_worded_as_proven_or_safe():
    for verdict in ("DOWNGRADE", "SWITCH"):
        state, note = ev.classify(verdict, current_known=True, app_chosen=False, reference_passes_none=False, open_questions=False,
                                  not_comparable_reason=None, rule_check=True)
        assert state == "enough" and "Format-checked only" in note
        assert not any(word in note.lower() for word in STRONGEST)
    _, hold = ev.classify("HOLD", current_known=True, app_chosen=False, reference_passes_none=False, open_questions=False,
                          not_comparable_reason=None, rule_check=True)
    assert "format-checked only" in hold.lower() and "proven" not in hold
    _, other = ev.classify("SWITCH", current_known=True, app_chosen=False, reference_passes_none=False, open_questions=False,
                           not_comparable_reason=None)
    assert "evidence requirements are met" in other  # the answer-key wording is unchanged


def make_runs(job, model, n, *, source, cost, first_day):
    return [Run(run_id=uuid.uuid4(), job_id=job.job_id, project_id="p", prompt="p", prompt_hash=f"{model}{i}", model=model,
                model_version=f"{model}-2026-09", run_kind="PRODUCTION", outcome="PASS", cost_usd=cost, state="INDEXED",
                check_source=source, created_at=NOW - timedelta(days=first_day + i * 0.001)) for i in range(n)]


async def test_a_rules_task_counts_only_rule_judged_runs_and_says_format_checked_only(session):
    session.add(Project(project_id="p", api_key_hash="x"))
    await session.flush()
    job = Job(project_id="p", name="extract", check_kind="RULES", check_config={"rules": [{"type": "non_empty"}]})
    session.add(job)
    await session.flush()
    session.add_all(make_runs(job, "big", 1500, source="CLIENT_RULES", cost=0.01, first_day=0.01)
                    + make_runs(job, "mini", 1500, source="CLIENT_RULES", cost=0.001, first_day=5)
                    + make_runs(job, "labelled-before", 400, source=None, cost=0.0001, first_day=7))  # an earlier check kind's outcomes
    await session.commit()
    r = await recommend(session, job, now=NOW, settings=Settings())
    assert r.check_kind == "RULES" and r.n_runs == 3000  # the 400 outcomes from another kind of check are not in the comparison
    assert not any(m.model == "labelled-before" for m in r.decision.models)
    assert any("Format-checked only" in line for line in r.limitations)
    assert not any(word in r.state_note.lower() for word in STRONGEST)
