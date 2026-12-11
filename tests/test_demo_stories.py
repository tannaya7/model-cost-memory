"""The planted stories, run through the REAL engines on the loaded Northwind company (not on the generator's own arithmetic).

Engines used here: the weekly-limit code (auth/sizing.py), the disclosure engine (insights/disclosure.publish), the plan advisor
(insights/advisor), the daily-spend code (insights/service.daily). The units fed to them are read from the loaded database by a small
adapter at the top of this file; lane 2A's own adapter and the portal routes are tested by that lane.

PENDING on other lanes (skipped with a clear reason until their routes answer something other than 501): see the tests named
`..._route_*` at the bottom, and the savings stories (both cheaper-model savings), which need lane 2A/2B's model-mix and savings routes.
"""

import statistics
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import text

from agent_memory.auth import portal_demo, sizing
from agent_memory.insights import disclosure as dsc
from agent_memory.insights.advisor import GroupInput, Plan, advise_group
from agent_memory.insights.disclosure_params import PROTECTED_PARAMS
from agent_memory.insights.service import daily
from agent_memory.models import TeamLimit
from agent_memory.simulation.demo_loader import DEMO_ORG_ID
from tests.demo_support import SampleClient, company, live, team_ids_by_name  # noqa: F401

ORG = str(DEMO_ORG_ID)


def last_full_weeks(n: int) -> list[date]:
    today = date.today()
    monday = today - timedelta(days=today.weekday())
    return [monday - timedelta(days=7 * k) for k in range(n, 0, -1)]


async def weekly_cost(session, where: str = "true", params=None) -> dict:
    """{(team_id, owner, week): dollars} from the seat projects, by the group each person counts toward."""
    rows = (await session.execute(text(
        "SELECT p.contributes_to_team_id, p.owner_user_id, date_trunc('week', r.created_at)::date, sum(r.cost_usd) "
        "FROM runs r JOIN projects p ON p.project_id = r.project_id WHERE p.kind = 'seat' AND " + where + " GROUP BY 1, 2, 3"),
        params or {})).all()
    return {(r[0], r[1], r[2]): float(r[3]) for r in rows}


async def publish_all(session, week: date):
    teams = (await session.execute(text("SELECT team_id, parent_id, name FROM teams WHERE org_id = :o"), {"o": DEMO_ORG_ID})).all()
    nodes = [dsc.Node(t[0], t[1]) for t in teams]
    cost = await weekly_cost(session)
    units = [dsc.Unit(owner, team) for (team, owner, _w) in sorted({(k[0], k[1], 0) for k in cost})]
    usage = [dsc.Usage(owner, w, v) for (team, owner, w), v in cost.items()]
    view = dsc.publish(nodes, units, usage, PROTECTED_PARAMS, datetime.now(UTC), weeks=[week])
    return view, {t[2]: t[0] for t in teams}


async def test_story_the_support_team_is_far_over_its_weekly_limit(company, live):
    ids = await team_ids_by_name(live)
    team = ids["Email help"]
    limit = (await live.execute(text("SELECT limit_id FROM team_limits WHERE team_id = :t"), {"t": team})).first()
    assert limit is not None
    tl = await live.get(TeamLimit, limit[0])
    pids = (await live.execute(text(
        "SELECT p.project_id FROM projects p JOIN org_node_closure c ON c.descendant_id = p.contributes_to_team_id "
        "WHERE c.ancestor_id = :t AND p.kind = 'seat'"), {"t": team})).scalars().all()
    assert len(pids) == 6
    shares = await sizing.weekly_shares(live, tl, team, list(pids), datetime.now(UTC), 4)
    seen = [s["share_used"] for s in shares]
    # about 300 percent every week; the sample's 3-day surge in this team (for the spike heads-up) lifts whichever week holds those days
    assert all(s is not None and 2.0 < s < 6.0 for s in seen), seen
    # judge the end of the last full week: early in the current week the team has not had time to use much yet
    week_start, _ = sizing.current_window(tl, datetime.now(UTC))
    # current_window only counts forward from resets_at, so a past week needs a copy (never saved) that resets at its end
    last = TeamLimit(team_id=tl.team_id, window_hours=tl.window_hours, resets_at=week_start, measure=tl.measure, size=tl.size)
    state = await sizing.window_state(live, last, team, list(pids), week_start - timedelta(hours=1))
    assert state["state"] in ("EXHAUSTED", "AT_RISK")


async def test_story_one_heavy_user_makes_their_group_hidden_and_small_groups_stay_hidden(company, live):
    week = last_full_weeks(1)[0]
    view, ids = await publish_all(live, week)
    assert view.cell(ids["Reports"], week).status == dsc.HIDDEN_DOMINANT  # one person is most of it
    for small in ("Reliability", "User research", "Setup help crew", "Outbound south", "Models"):
        assert view.cell(ids[small], week).status == dsc.HIDDEN_FEW, small
    assert view.cell(ids["Web core crew"], week).status == dsc.SHOWN
    assert view.cell(ids["Checkout crew"], week).value is not None


async def test_story_a_hidden_squad_inside_a_shown_team_cannot_be_dug_out(company, live):
    week = last_full_weeks(1)[0]
    view, ids = await publish_all(live, week)
    sibling, hidden, parent = (view.cell(ids[n], week) for n in ("Servers and tools", "Reliability", "Platform"))
    assert hidden.status == dsc.HIDDEN_FEW and hidden.value is None
    assert sibling.status == dsc.SHOWN
    # the team above must not let "team total minus the shown squad" point at the 4 people of the hidden one
    assert parent.status != dsc.SHOWN or (parent.includes_small_groups and parent.other is not None and
                                          parent.other.label == "Other small groups")


async def test_story_the_support_manager_sees_two_shown_teams_and_one_hidden(company, live):
    week = last_full_weeks(1)[0]
    view, ids = await publish_all(live, week)
    assert view.cell(ids["Email help"], week).status == dsc.SHOWN
    assert view.cell(ids["Chat help"], week).status == dsc.SHOWN
    assert view.cell(ids["Setup help"], week).status == dsc.HIDDEN_FEW
    assert view.cell(ids["Setup help"], week).value is None


async def _plan_input(live, department: str, account_name: str, accounts_where: str) -> tuple[GroupInput, list[Plan]]:
    ids = await team_ids_by_name(live)
    dept = ids[department]
    plans = (await live.execute(text("SELECT catalog_id, name, fee_usd_month, allowance_usd_week FROM plan_catalog WHERE org_id = :o"),
                                {"o": DEMO_ORG_ID})).all()
    catalog = {p[1]: Plan(str(p[0]), p[1], float(p[2]), None, float(p[3])) for p in plans}
    seats = (await live.execute(text(
        "SELECT coalesce(sum(n.seats), 0) FROM org_account_nodes n JOIN org_accounts a ON a.account_id = n.account_id "
        "JOIN org_node_closure c ON c.descendant_id = n.node_id WHERE c.ancestor_id = :d AND a.name = :a"),
        {"d": dept, "a": account_name})).scalar_one()
    weeks = last_full_weeks(4)
    cost = await weekly_cost(live, "p.contributes_to_team_id IN (SELECT descendant_id FROM org_node_closure WHERE ancestor_id = :d)",
                             {"d": dept})
    per_week = [sum(v for (t, o, w), v in cost.items() if w == wk) for wk in weeks]
    plan_name = (await live.execute(text("SELECT p.name FROM org_accounts a JOIN plan_catalog p ON p.catalog_id = a.plan_id "
                                         "WHERE a.org_id = :o AND a.name = :a"), {"o": DEMO_ORG_ID, "a": account_name})).scalar_one()
    group = GroupInput(name=department, visible=True, contributors=int(seats), seats=int(seats), current_plan=catalog[plan_name],
                       weekly_usd=per_week, all_use_tracked_confirmed=True)
    return group, list(catalog.values())


async def test_story_the_product_plan_is_far_too_big(company, live):
    group, catalog = await _plan_input(live, "Product", "Product Max seats", "")
    advice = advise_group(group, catalog)
    assert advice.direction == "downgrade", (advice.state, advice.sentence)
    assert advice.saving_base and advice.saving_base > 0


async def test_story_the_engineering_plan_is_too_small(company, live):
    group, catalog = await _plan_input(live, "Engineering", "Engineering Pro seats", "")
    advice = advise_group(group, catalog)
    assert advice.direction == "upgrade", (advice.state, advice.sentence)


async def test_story_the_runaway_agent_spike_is_the_biggest_day_by_far(company, live):
    spike = company["dc"].stories["spike"]
    person = company["dc"].stories["_spike_person"]
    points = await daily(live, f"northwind-seat-{person}", days=100)
    per_day = defaultdict(float)
    for p in points:
        per_day[p.day.isoformat()] += p.spend_usd
    top_day, top = max(per_day.items(), key=lambda kv: kv[1])
    assert top_day == spike["day"]
    assert top > 8 * statistics.median(per_day.values())
    on_day = [p for p in points if p.day.isoformat() == spike["day"] and p.model == "claude-opus-5-5"]
    assert on_day and any(p.job == "Release helper" for p in on_day)


# ---- PENDING on lanes 2A (analytics) and 2B (accounts and advisor): they need routes that answer 501 today ----------------------

async def _route_or_skip(web, path: str, lane: str):
    r = await web.get(path)
    if r.status_code == 501:
        pytest.skip(f"PENDING {lane}: {path} is not built yet")
    return r


@pytest.fixture
async def admin_web(company, monkeypatch):  # noqa: F811
    monkeypatch.setenv("DEMO_ORG_ID", ORG)
    monkeypatch.setenv("DEMO_ORG_IS_SYNTHETIC", "true")
    portal_demo.reset_demo_state()
    async with SampleClient(company["url"]) as web:
        assert (await web.post("/v1/demo/session", json={"persona": "admin"})).status_code == 200
        yield web


async def test_route_the_home_screen_shows_the_company_and_hides_small_groups(admin_web):
    r = await _route_or_skip(admin_web, f"/v1/organisations/{ORG}/home", "2A")
    assert r.status_code == 200 and "Hidden" in r.text or "hidden" in r.text


async def test_route_the_advisor_finds_the_two_plan_stories(admin_web):
    r = await _route_or_skip(admin_web, f"/v1/organisations/{ORG}/advisor", "2B")
    assert r.status_code == 200
    text_ = r.text.lower()
    assert "a bigger plan" in text_  # Engineering pays for overflow: upsize
    assert "paying per token would cost" in text_  # Sales: pay-per-token is cheaper than team seats
    assert "plenty of room" in text_ or "smaller" in text_  # Product: the plan has room to spare


async def test_route_both_cheaper_model_savings_are_found(admin_web):
    r = await _route_or_skip(admin_web, f"/v1/organisations/{ORG}/models/mix", "2A")
    assert r.status_code == 200
    body = r.text
    assert "Ticket sorter" in body or "claude-opus-5-5" in body  # the sorter on a premium model
    assert "claude-sonnet-4-6" in body  # the report helper on the older mid-tier model


async def test_route_the_manager_sees_only_the_support_department(company, monkeypatch):
    monkeypatch.setenv("DEMO_ORG_ID", ORG)
    monkeypatch.setenv("DEMO_ORG_IS_SYNTHETIC", "true")
    portal_demo.reset_demo_state()
    async with SampleClient(company["url"]) as web:
        await web.post("/v1/demo/session", json={"persona": "manager"})
        r = await web.get(f"/v1/organisations/{ORG}/tree")
        if r.status_code == 501:
            pytest.skip("PENDING 2A/1A: the tree route answers 501")
        assert r.status_code == 200 and "Engineering" not in r.text and "Support" in r.text

# ruff: noqa: F811  (pytest fixtures are imported, then used by name)
