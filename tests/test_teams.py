"""Teams: roles, company isolation, the five-member rule, bands, the 7-day quiet period, and what an admin never gets.

Real Postgres, made-up data, no external connection."""

import pytest

from ._teams_helpers import age_events, company, counting_member, invite, make_team, seed, sign_in


@pytest.fixture(autouse=True)
def _dev(monkeypatch):
    monkeypatch.setenv("DEV_LOGIN", "true")


async def _big_team(client, org, n=5, name="Engineering"):
    team = await make_team(client, org, name)
    people = [await counting_member(client, org, f"e{i}@example.com", team) for i in range(n)]
    return team, people


async def test_only_admins_manage_teams_and_see_totals(client):
    org = await company(client)
    await invite(client, org, "admin@example.com", "admin")
    await invite(client, org, "member@example.com")
    await invite(client, org, "viewer@example.com", "viewer")
    for who in ("member@example.com", "viewer@example.com"):
        await sign_in(client, who)
        assert (await client.post(f"/v1/organisations/{org}/teams", json={"name": "X"})).status_code == 403
        assert (await client.get(f"/v1/organisations/{org}/teams")).status_code == 403
        assert (await client.get(f"/v1/organisations/{org}/teams/usage")).status_code == 403
    await sign_in(client, "admin@example.com")
    made = await client.post(f"/v1/organisations/{org}/teams", json={"name": "Design", "plan_name": "Team plan"})
    assert made.status_code == 201 and made.json()["plan_name"] == "Team plan"
    assert (await client.post(f"/v1/organisations/{org}/teams", json={"name": "design"})).status_code == 409  # one name, any case
    tid = made.json()["team_id"]
    assert (await client.patch(f"/v1/organisations/{org}/teams/{tid}", json={"name": "Product design"})).json()["name"] == "Product design"
    assert [t["name"] for t in (await client.get(f"/v1/organisations/{org}/teams")).json()] == ["Product design"]
    assert (await client.get(f"/v1/organisations/{org}/teams/usage")).status_code == 200
    assert (await client.delete(f"/v1/organisations/{org}/teams/{tid}")).status_code == 204
    assert (await client.get(f"/v1/organisations/{org}/teams")).json() == []


async def test_another_companys_admin_gets_404_on_every_team_route(client):
    org = await company(client, "Acme")
    team = await make_team(client, org)
    await sign_in(client, "rival@example.com")
    rival = (await client.post("/v1/organisations", json={"name": "Rival"})).json()["org_id"]
    uid = "00000000-0000-0000-0000-000000000001"
    calls = [("POST", f"/v1/organisations/{org}/teams", {"name": "x"}), ("GET", f"/v1/organisations/{org}/teams", None),
             ("PATCH", f"/v1/organisations/{org}/teams/{team}", {"name": "y"}), ("DELETE", f"/v1/organisations/{org}/teams/{team}", None),
             ("PUT", f"/v1/organisations/{org}/teams/{team}/limits", {"plan_name": "p"}),
             ("GET", f"/v1/organisations/{org}/teams/usage", None), ("GET", f"/v1/organisations/{org}/teams/{team}/sizing", None),
             ("PUT", f"/v1/organisations/{org}/members/{uid}/team", {"team_id": team}),
             ("POST", f"/v1/organisations/{org}/members/{uid}/departure", {"space": "delete"}),
             ("PUT", f"/v1/organisations/{org}/projects/p-1/team", {"team_id": team}),
             ("GET", f"/v1/organisations/{org}/me/team", None),
             ("PUT", f"/v1/organisations/{org}/me/projects/p-1/team-count", {"count": True})]
    for method, url, body in calls:
        r = await client.request(method, url, json=body)
        assert r.status_code == 404, (method, url, r.status_code)
    # a team id from another company does not work through one's own company either
    for method, url, body in (("PATCH", f"/v1/organisations/{rival}/teams/{team}", {"name": "y"}),
                              ("DELETE", f"/v1/organisations/{rival}/teams/{team}", None),
                              ("GET", f"/v1/organisations/{rival}/teams/{team}/sizing", None),
                              ("PUT", f"/v1/organisations/{rival}/teams/{team}/limits", {"plan_name": "p"})):
        assert (await client.request(method, url, json=body)).status_code == 404, (method, url)


async def test_a_team_below_five_contributing_members_shows_only_its_name(client, session):
    org = await company(client)
    team, people = await _big_team(client, org, n=4)
    for _, pid in people:
        await seed(session, pid)
    await age_events(session)
    await sign_in(client, "owner@example.com")
    body = (await client.get(f"/v1/organisations/{org}/teams/usage")).json()
    assert body["min_group"] == 5 and body["teams"] == []
    [h] = body["hidden"]
    assert h["name"] == "Engineering" and h["reason"] == "fewer than 5 contributing members, totals hidden"
    assert set(h) == {"team_id", "name", "plan_name", "reason"}
    sizing = (await client.get(f"/v1/organisations/{org}/teams/{team}/sizing")).json()
    assert sizing["verdict"] == "unknown" and sizing["withheld"] and sizing["avg_share"] is None


async def test_five_contributing_members_show_totals_in_a_band_never_per_person(client, session):
    org = await company(client)
    team, people = await _big_team(client, org, n=5)
    for i, (_, pid) in enumerate(people):
        await seed(session, pid, n=2, tokens=100 * (i + 1), cost=0.25)
    await age_events(session)
    await sign_in(client, "owner@example.com")
    body = (await client.get(f"/v1/organisations/{org}/teams/usage?weeks=4")).json()
    assert body["hidden"] == [] and len(body["teams"]) == 1
    row = body["teams"][0]
    assert row["members_band"] == "5+" and row["shown"] is True
    assert row["requests"] == 10 and row["tokens"] == 2 * 1500 and row["cost_usd"] == 2.5
    assert "members" not in row and "member_count" not in row
    for who, pid in people:
        assert pid not in str(body) and who not in str(body)  # nobody's project or id is in the answer


async def test_a_membership_change_hides_totals_for_seven_days_and_is_recorded(client, session):
    org = await company(client)
    team, people = await _big_team(client, org, n=5)
    await age_events(session)
    await sign_in(client, "owner@example.com")
    assert len((await client.get(f"/v1/organisations/{org}/teams/usage")).json()["teams"]) == 1
    uid = await invite(client, org, "late@example.com")
    await sign_in(client, "owner@example.com")
    assert (await client.put(f"/v1/organisations/{org}/members/{uid}/team", json={"team_id": team})).status_code == 200
    body = (await client.get(f"/v1/organisations/{org}/teams/usage")).json()
    assert body["teams"] == [] and "7 days" in body["hidden"][0]["reason"]
    events = (await client.get(f"/v1/organisations/{org}/events")).json()
    assert any(e["action"] == "team_membership_changed" and e["detail"]["team_id"] == team for e in events)
    await age_events(session)
    assert len((await client.get(f"/v1/organisations/{org}/teams/usage")).json()["teams"]) == 1


async def test_company_project_use_counts_toward_its_team_and_the_counting_switch_leaves_no_name(client, session):
    org = await company(client)
    team, people = await _big_team(client, org, n=5)
    await sign_in(client, "owner@example.com")
    shared = (await client.post("/v1/projects", json={"name": "Shared", "organisation_id": org})).json()["project"]["project_id"]
    assert (await client.put(f"/v1/organisations/{org}/projects/{shared}/team", json={"team_id": team})).status_code == 200
    await seed(session, shared, n=4, tokens=10, cost=1.0)
    for _, pid in people:  # one source making up the whole figure would be hidden as dominating, so everyone has some use
        await seed(session, pid, n=1, tokens=10, cost=1.0)
    await age_events(session)
    row = (await client.get(f"/v1/organisations/{org}/teams/usage")).json()["teams"][0]
    assert row["requests"] == 9 and row["cost_usd"] == 9.0
    # an employee switches counting off: the audit trail never names who did it
    await sign_in(client, "e0@example.com")
    pid = people[0][1]
    r = await client.put(f"/v1/organisations/{org}/me/projects/{pid}/team-count", json={"count": False})
    assert r.json()["share_usage"] is False and r.json()["projects"][0]["counted"] is False
    await sign_in(client, "owner@example.com")
    events = (await client.get(f"/v1/organisations/{org}/events")).json()
    toggles = [e for e in events if e["action"] == "team_membership_changed"]
    assert toggles and all(e["actor"] != "e0@example.com" for e in toggles)
    assert (await client.get(f"/v1/organisations/{org}/teams/usage")).json()["teams"] == []  # now 4 contributing, and just changed


async def test_counting_needs_a_team_and_a_personal_project_of_your_own(client):
    org = await company(client)
    await invite(client, org, "solo@example.com")
    pid = (await client.post("/v1/projects", json={"name": "mine"})).json()["project"]["project_id"]
    r = await client.put(f"/v1/organisations/{org}/me/projects/{pid}/team-count", json={"count": True})
    assert r.status_code == 409
    await sign_in(client, "owner@example.com")
    r = await client.put(f"/v1/organisations/{org}/me/projects/{pid}/team-count", json={"count": True})
    assert r.status_code == 404  # someone else's project


async def test_an_invite_can_carry_a_team_and_limits_are_checked(client):
    org = await company(client)
    team = await make_team(client, org)
    await invite(client, org, "new@example.com", team_id=team)
    await sign_in(client, "owner@example.com")
    members = (await client.get(f"/v1/organisations/{org}/members")).json()
    assert [m["team_name"] for m in members if m["email"] == "new@example.com"] == ["Engineering"]
    assert (await client.post(f"/v1/organisations/{org}/invites",
                              json={"email": "x@example.com", "team_id": "00000000-0000-0000-0000-000000000009"})).status_code == 404
    url = f"/v1/organisations/{org}/teams/{team}/limits"
    assert (await client.put(url, json={"week": {"measure": "TOKENS"}})).status_code == 422
    assert (await client.put(url, json={"week": {"measure": "PERCENT"}})).status_code == 422
    ok = await client.put(url, json={"plan_name": "Big plan", "session": {"measure": "REQUESTS", "size": 50},
                                     "week": {"measure": "PERCENT", "percent": 40}})
    assert ok.status_code == 200 and ok.json()["plan_name"] == "Big plan"
    assert ok.json()["week"]["percent"] == 40.0 and ok.json()["session"]["size"] == 50
    await sign_in(client, "new@example.com")
    assert (await client.get(f"/v1/organisations/{org}/members")).status_code == 403  # the list of people is for admins (and managers of a group)
