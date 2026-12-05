"""Totals add up: shown groups + Other small groups = the company total; the old Teams and overview answers keep their numbers
for a flat company; and the Teams-versus-plan-size labels say which period each number covers."""

from datetime import UTC, datetime, timedelta

import pytest

from agent_memory.auth.sizing import team_project_ids, totals
from agent_memory.models import Team

from ._portal_helpers import add_company_project, add_people, age_events, sign_in, world
from ._teams_helpers import company, counting_member, make_team, seed


@pytest.fixture(autouse=True)
def _dev(monkeypatch):
    monkeypatch.setenv("DEV_LOGIN", "true")


async def project_world(client, session):
    """Company projects only (members put in groups but not counting), so the company overview and the group figures describe the same use."""
    w = await world(client, session)
    for group, tag, members, projects in (("Platform", "pf", 5, 3), ("Data", "da", 5, 3), ("Sales", "sa", 5, 4), ("Design", "de", 2, 3)):
        await add_people(w, session, group, members, tag, counting=False)
        for i in range(projects):
            await add_company_project(w, session, group, calls=3 + i, cost=0.5 + i)
    await add_people(w, session, None, 3, "ng", counting=False)  # people in no group: with Design's two they make a safe "other" row
    for i in range(3):  # use that is in no group at all
        await add_company_project(w, session, None, calls=2 + i, cost=0.25)
    return w


async def test_shown_groups_plus_other_small_groups_equal_the_company_overview_total(client, session):
    w = await project_world(client, session)
    await sign_in(client, "owner@example.com")
    overview = (await client.get(f"{w['base']}/overview?days=30")).json()
    total_calls = overview["totals"]["calls"]
    r = (await client.get(f"{w['base']}/breakdown?by=department&period=30d")).json()
    shown = {row["label"]: row["published"] for row in r["rows"]}
    assert shown["Tech"]["status"] == "shown" and shown["Sales"]["status"] == "shown" and shown["Design"]["status"] == "hidden_few"
    parts = sum(p["figures"]["calls"] for p in shown.values() if p["status"] == "shown") + r["other_small_groups"]["figures"]["calls"]
    assert parts == total_calls
    assert "add up to the total" in r["note"] and "Other small groups" in r["note"]
    assert "Other small groups" in " ".join(overview["notes"]) and "Not in a group" in " ".join(overview["notes"])  # the reconcile note


async def test_the_home_total_and_the_groups_below_it_reconcile_with_use_that_people_count(client, session):
    w = await world(client, session)
    await add_people(w, session, "Platform", 5, "pf", calls=2, cost=1.0)
    await add_people(w, session, "Sales", 5, "sa", calls=3, cost=1.0)
    await add_people(w, session, "Design", 5, "de", calls=2, cost=1.0)
    await sign_in(client, "owner@example.com")
    home = (await client.get(f"{w['base']}/home")).json()
    calls = next(t for t in home["tiles"] if t["key"] == "calls")["value"]
    assert calls == 10 + 15 + 10
    listed = sum(c["published"]["figures"]["calls"] for c in home["by_group"] if c["published"]["status"] == "shown")
    assert listed == calls  # Tech has nobody counting, so it lists as hidden or empty; shown groups plus Other small groups are the whole


async def test_accounts_split_the_total_and_unlinked_use_is_its_own_row(client, session):
    from agent_memory.models import OrgAccount
    import uuid
    w = await world(client, session)
    account = OrgAccount(org_id=uuid.UUID(w["org"]), name="Team seats", provider="Anthropic", kind="api_key")
    session.add(account)
    await session.commit()
    for group, tag in (("Platform", "pf"), ("Sales", "sa")):
        await add_people(w, session, group, 5, tag, counting=False)
        for _ in range(3):
            await add_company_project(w, session, group, calls=3, cost=1.0, account_id=account.account_id if group == "Platform" else None)
    await sign_in(client, "owner@example.com")
    r = (await client.get(f"{w['base']}/breakdown?by=account")).json()
    rows = {row["label"]: row["published"] for row in r["rows"]}
    assert rows["Team seats"]["figures"]["calls"] == 9
    assert r["not_linked_to_an_account"]["figures"]["calls"] == 9
    assert "Not linked to an account" in r["note"]


async def test_flat_company_totals_are_the_same_as_before(client, session):
    """The golden check: a flat company of 14 people. /teams/usage totals equal what the old per-team sums give."""
    org = await company(client, "Acme")
    eng = await make_team(client, org, "Engineering")
    people = [await counting_member(client, org, f"e{i}@example.com", eng) for i in range(5)]
    design = await make_team(client, org, "Design")
    small = [await counting_member(client, org, f"d{i}@example.com", design) for i in range(4)]
    await sign_in(client, "owner@example.com")
    shared = (await client.post("/v1/projects", json={"name": "Shared", "organisation_id": org})).json()["project"]["project_id"]
    assert (await client.put(f"/v1/organisations/{org}/projects/{shared}/team", json={"team_id": eng})).status_code == 200
    for i, (_, pid) in enumerate(people):
        await seed(session, pid, n=2 + i % 2, tokens=100 * (i + 1), cost=0.25 * (i + 1))
    await seed(session, shared, n=4, tokens=10, cost=1.0)
    for _, pid in small:
        await seed(session, pid, n=2)
    await age_events(session)
    await sign_in(client, "owner@example.com")
    body = (await client.get(f"/v1/organisations/{org}/teams/usage?weeks=4")).json()
    [row] = body["teams"]
    assert row["name"] == "Engineering" and [h["name"] for h in body["hidden"]] == ["Design"]
    team = await session.get(Team, __import__("uuid").UUID(eng))
    now = datetime.now(UTC)
    old = await totals(session, team.team_id, await team_project_ids(session, team), now - timedelta(weeks=4), now)
    assert (row["requests"], row["tokens"], row["cost_usd"]) == (old["requests"], old["tokens"], old["cost_usd"])
    assert row["requests"] == sum(2 + i % 2 for i in range(5)) + 4 and row["tokens"] == sum(100 * (i + 1) * (2 + i % 2) for i in range(5)) + 40


async def test_teams_and_plan_sizes_say_which_period_each_number_covers(client, session):
    org = await company(client, "Acme")
    team = await make_team(client, org, "Engineering")
    people = [await counting_member(client, org, f"e{i}@example.com", team) for i in range(5)]
    for _, pid in people:
        await seed(session, pid, n=2)
    await age_events(session)
    await sign_in(client, "owner@example.com")
    usage = (await client.get(f"/v1/organisations/{org}/teams/usage?weeks=4")).json()
    assert "this week so far" in usage["cost_basis"] and "average of the last 4 full weeks" in usage["cost_basis"]
    assert "list price" in usage["cost_basis"]
    resets = datetime.now(UTC) + timedelta(days=3)
    await client.put(f"/v1/organisations/{org}/teams/{team}/limits", json={"week": {"measure": "TOKENS", "size": 1000, "resets_at": resets.isoformat()}})
    sizing = (await client.get(f"/v1/organisations/{org}/teams/{team}/sizing")).json()
    assert "average of the last 4 full weeks" in sizing["sentence"] or sizing["verdict"] == "unknown"


async def test_a_team_deleted_through_the_old_route_moves_the_groups_inside_it_up(client, session):
    w = await world(client, session)
    await sign_in(client, "owner@example.com")
    r = await client.delete(f"{w['base']}/teams/{w['g']['Tech']}")
    assert r.status_code == 204
    tree = (await client.get(f"{w['base']}/tree")).json()["groups"]
    by = {n["name"]: n for n in tree}
    assert "Tech" not in by and by["Platform"]["parent_id"] is None and by["Data"]["parent_id"] is None and by["Platform"]["depth"] == 1
