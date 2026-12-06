"""Plan-size advice: from a team's own totals against the weekly limit the admin stated. A suggestion, never a measurement.

Real Postgres, made-up data, no external connection."""

from datetime import UTC, datetime, timedelta

import pytest

from agent_memory.auth.sizing import CLOSING, sentence_for, verdict_for

from ._teams_helpers import age_events, company, counting_member, make_team, seed, sign_in


@pytest.fixture(autouse=True)
def _dev(monkeypatch):
    monkeypatch.setenv("DEV_LOGIN", "true")


def test_the_rule_on_plain_numbers():
    assert verdict_for([0.95, 0.92, 0.91, 0.99])["verdict"] == "upsize"
    assert verdict_for([0.95, 0.5, 0.91, 0.99])["verdict"] == "upsize"  # 3 of 4 at 90% or more
    assert verdict_for([1.2, 0.3, 1.0, 0.4])["verdict"] == "upsize"  # used up in 2 weeks
    assert verdict_for([0.95, 0.5, 0.91, 0.3])["verdict"] == "fits"
    assert verdict_for([0.08, 0.1, 0.05, 0.2])["verdict"] == "downsize"
    assert verdict_for([0.08, 0.1, 0.05, 0.3])["verdict"] == "fits"  # one week at 30% is not "barely used"
    assert verdict_for([0.9, 0.9, None, None])["verdict"] == "unknown"  # under 3 full weeks
    v = verdict_for([0.85, 0.5, 0.91, 0.99])
    assert v["weeks_over_80"] == 3 and v["weeks_observed"] == 4


def test_the_sentences_end_with_the_honest_line_and_name_no_plan_or_price():
    up = sentence_for("Engineering", verdict_for([0.92] * 4))
    assert up.startswith("Engineering used 92% of its weekly limit in 4 of the last 4 weeks: consider a bigger plan.")
    down = sentence_for("Design", verdict_for([0.08] * 4))
    assert down.startswith("Design used 8% of its weekly limit: a cheaper plan may fit.")
    for s in (up, down, sentence_for("A", verdict_for([0.5] * 4)), sentence_for("A", verdict_for([]))):
        assert s.endswith(CLOSING.strip()) or "not enough data" in s
        assert "$" not in s


async def _weekly_team(client, session, org, per_week, *, name="Engineering", older=True):
    """A team of five with a weekly limit of 1000 tokens; per_week[k-1] tokens used in the k-th last completed week."""
    team = await make_team(client, org, name)
    people = [await counting_member(client, org, f"{name[:3].lower()}{i}@example.com", team) for i in range(5)]
    await sign_in(client, "owner@example.com")
    resets = datetime.now(UTC) + timedelta(days=3)
    r = await client.put(f"/v1/organisations/{org}/teams/{team}/limits",
                         json={"plan_name": "Some plan", "week": {"measure": "TOKENS", "size": 1000, "resets_at": resets.isoformat()}})
    assert r.status_code == 200, r.text
    start = resets - timedelta(days=7)
    pid = people[0][1]
    # spread over the five people: one person making up the whole figure would (rightly) hide it as dominated
    for k, tokens in enumerate(per_week, start=1):
        if tokens:
            for _, person_pid in people:
                await seed(session, person_pid, n=1, tokens=tokens // 5, cost=0.02, days_ago=(datetime.now(UTC) - (start - timedelta(days=7 * (k - 1) + 3))).total_seconds() / 86400)
    if older:  # data from before the oldest window, so that window counts as fully observed
        await seed(session, pid, n=1, tokens=1, cost=0.0, days_ago=(datetime.now(UTC) - (start - timedelta(days=7 * len(per_week) + 3))).total_seconds() / 86400)
    await age_events(session)
    return team


async def _sizing(client, org, team):
    await sign_in(client, "owner@example.com")
    r = await client.get(f"/v1/organisations/{org}/teams/{team}/sizing")
    assert r.status_code == 200, r.text
    return r.json()


async def test_a_team_at_its_limit_most_weeks_is_told_to_consider_a_bigger_plan(client, session):
    org = await company(client)
    team = await _weekly_team(client, session, org, [920, 920, 920, 920])
    body = await _sizing(client, org, team)
    assert body["verdict"] == "upsize" and body["weeks_observed"] == 4 and body["weeks_over_80"] == 4
    assert body["label"] == "Suggestion, not a measurement"
    assert body["sentence"].startswith("Engineering used 92% of its weekly limit in 4 of the last 4 weeks: consider a bigger plan.")


async def test_a_team_that_barely_uses_it_may_fit_a_cheaper_plan(client, session):
    org = await company(client)
    team = await _weekly_team(client, session, org, [80, 80, 80, 80], name="Design")
    body = await _sizing(client, org, team)
    assert body["verdict"] == "downsize" and body["sentence"].startswith("Design used 8% of its weekly limit: a cheaper plan may fit.")


async def test_a_middling_team_fits_and_a_new_team_is_unknown(client, session):
    org = await company(client)
    mid = await _weekly_team(client, session, org, [500, 500, 500, 500], name="Support")
    assert (await _sizing(client, org, mid))["verdict"] == "fits"
    young = await _weekly_team(client, session, org, [900, 900], name="Newteam")
    body = await _sizing(client, org, young)
    assert body["verdict"] == "unknown" and body["weeks_observed"] < 3 and "not enough data" in body["sentence"]


async def test_exhausting_the_limit_in_two_weeks_is_enough(client, session):
    org = await company(client)
    team = await _weekly_team(client, session, org, [1500, 300, 1200, 300])
    assert (await _sizing(client, org, team))["verdict"] == "upsize"


async def test_a_team_with_no_stated_limit_or_under_five_gets_no_verdict(client, session):
    org = await company(client)
    team = await make_team(client, org, "Bare")
    people = [await counting_member(client, org, f"b{i}@example.com", team) for i in range(5)]
    for _, pid in people:
        await seed(session, pid)
    await age_events(session)
    body = await _sizing(client, org, team)
    assert body["verdict"] == "unknown" and "weekly limit" in body["sentence"]
    small = await make_team(client, org, "Tiny")
    body = await _sizing(client, org, small)
    assert body["verdict"] == "unknown" and body["withheld"] and body["avg_share"] is None


async def test_the_usage_screen_shows_the_week_state_and_trend(client, session):
    org = await company(client)
    await _weekly_team(client, session, org, [920, 920, 920, 920])
    await sign_in(client, "owner@example.com")
    row = (await client.get(f"/v1/organisations/{org}/teams/usage?weeks=4")).json()["teams"][0]
    assert [round(p["share_used"], 2) for p in row["weekly_trend"]] == [0.92] * 4
    assert row["week"]["state"] in ("OK", "AT_RISK", "EXHAUSTED") and row["week"]["hours_to_reset"] > 0
    assert row["session"]["state"] == "UNKNOWN"  # no session limit stated
