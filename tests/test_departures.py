"""Departures: what happens to a leaving person's counted totals, and the company keys they could have seen.

Real Postgres, made-up data, no external connection."""

import uuid

import pytest
from sqlalchemy import text

from agent_memory.models import CallGroup, Project, Run
from agent_memory.retention import remaining_rows

from ._teams_helpers import age_events, company, counting_member, invite, make_team, seed, sign_in

SECRET = "PRIVATE WORDS OF THE LEAVER"


@pytest.fixture(autouse=True)
def _dev(monkeypatch):
    monkeypatch.setenv("DEV_LOGIN", "true")


async def _leaver(client, session, org):
    """A team of one member with a personal project that counts toward it, holding numbers and text."""
    team = await make_team(client, org)
    uid, pid = await counting_member(client, org, "leaver@example.com", team)
    await seed(session, pid, n=3, tokens=100, cost=0.5)
    await session.execute(text("UPDATE runs SET prompt = :s, output = :s, tool_calls = CAST(:t AS jsonb) WHERE project_id = :p"),
                          {"s": SECRET, "t": f'[{{"args": "{SECRET}"}}]', "p": pid})
    session.add(CallGroup(project_id=pid, group_key="k", sample=SECRET, status="candidate", run_count=1))
    await session.commit()
    return team, uid, pid


async def _depart(client, org, uid, **body):
    await sign_in(client, "owner@example.com")
    return await client.post(f"/v1/organisations/{org}/members/{uid}/departure", json=body)


async def _archive(session, team):
    return (await session.execute(text("SELECT coalesce(sum(requests),0), coalesce(sum(tokens),0) FROM team_usage_archive "
                                       "WHERE team_id = :t"), {"t": team})).one()


async def test_anonymous_totals_is_the_default_and_keeps_numbers_without_a_person(client, session):
    org = await company(client)
    team, uid, pid = await _leaver(client, session, org)
    r = await _depart(client, org, uid, space="anonymous_totals", rotate_keys=True)
    assert r.status_code == 200 and r.json()["space"] == "anonymous_totals"
    assert tuple(await _archive(session, team)) == (3, 300)
    project = await session.get(Project, pid)
    await session.refresh(project)
    assert project.contributes_to_team_id is None and project.owner_user_id == uuid.UUID(uid)  # still the person's own space
    await sign_in(client, "owner@example.com")
    members = (await client.get(f"/v1/organisations/{org}/members")).json()
    assert uid not in {m["user_id"] for m in members}
    cols = {r[0] for r in (await session.execute(text("SELECT column_name FROM information_schema.columns WHERE table_name = 'team_usage_archive'"))).all()}
    assert cols == {"team_id", "week_start", "requests", "tokens", "cost_usd"}  # no person, no text, in the archive
    events = (await client.get(f"/v1/organisations/{org}/events")).json()
    [dep] = [e for e in events if e["action"] == "member_departed"]
    assert dep["detail"]["space"] == "anonymous_totals" and SECRET not in str(events)


async def test_a_plain_removal_also_keeps_anonymous_totals_and_stops_counting(client, session):
    org = await company(client)
    team, uid, pid = await _leaver(client, session, org)
    await sign_in(client, "owner@example.com")
    assert (await client.delete(f"/v1/organisations/{org}/members/{uid}")).status_code == 204
    assert tuple(await _archive(session, team)) == (3, 300)
    project = await session.get(Project, pid)
    await session.refresh(project)
    assert project.contributes_to_team_id is None


async def test_delete_removes_the_counted_personal_project_for_good(client, session):
    org = await company(client)
    team, uid, pid = await _leaver(client, session, org)
    r = await _depart(client, org, uid, space="delete")
    assert r.status_code == 200
    assert set((await remaining_rows(session, pid)).values()) == {0}
    assert tuple(await _archive(session, team)) == (0, 0)  # nothing kept
    left = (await session.execute(text("SELECT count(*) FROM runs WHERE prompt LIKE :s OR output LIKE :s"), {"s": f"%{SECRET}%"})).scalar_one()
    assert left == 0


async def test_handover_moves_the_shell_and_numbers_but_never_text(client, session):
    org = await company(client)
    team, uid, pid = await _leaver(client, session, org)
    r = await _depart(client, org, uid, space="handover_no_text")
    assert r.status_code == 200, r.text
    keys = {k["project_id"]: k["key"] for k in r.json()["new_keys"]}
    assert pid in keys and keys[pid]
    project = await session.get(Project, pid)
    await session.refresh(project)
    assert project.organisation_id == uuid.UUID(org) and project.team_id == uuid.UUID(team) and project.contributes_to_team_id is None
    assert project.owner_user_id != uuid.UUID(uid)
    runs = (await session.execute(Run.__table__.select().where(Run.project_id == pid))).all()
    assert len(runs) == 3 and all(x.prompt is None and x.output is None and x.tool_calls is None for x in runs)
    assert sum(x.tokens_in for x in runs) == 300  # the numbers stay
    assert (await session.execute(text("SELECT count(*) FROM call_groups WHERE sample IS NOT NULL"))).scalar_one() == 0
    # the new owner of the shell can use the new key; the person's old one is dead
    await sign_in(client, "owner@example.com")
    assert (await client.get("/v1/jobs", headers={"X-API-Key": keys[pid]})).status_code == 200
    assert (await client.get(f"/v1/organisations/{org}/overview")).json()["projects_shown"] >= 1


async def test_company_keys_the_person_could_have_seen_are_replaced_and_shown_once(client, session):
    org = await company(client)
    team = await make_team(client, org, "Engineering")
    other_team = await make_team(client, org, "Design")
    await sign_in(client, "owner@example.com")
    made = {}
    for name, t in (("eng", team), ("design", other_team)):
        body = (await client.post("/v1/projects", json={"name": name, "organisation_id": org})).json()
        made[name] = (body["project"]["project_id"], body["api_key"])
        await client.put(f"/v1/organisations/{org}/projects/{made[name][0]}/team", json={"team_id": t})
    member = await invite(client, org, "m@example.com", team_id=team)
    admin = await invite(client, org, "a@example.com", "admin")
    # an ordinary member: the keys of their own team's projects
    r = await _depart(client, org, member, space="anonymous_totals")
    assert {k["project_id"] for k in r.json()["new_keys"]} == {made["eng"][0]}
    assert (await client.get("/v1/jobs", headers={"X-API-Key": made["eng"][1]})).status_code == 401  # the old key is dead
    assert (await client.get("/v1/jobs", headers={"X-API-Key": made["design"][1]})).status_code == 200  # the other team's is not
    new = r.json()["new_keys"][0]["key"]
    assert (await client.get("/v1/jobs", headers={"X-API-Key": new})).status_code == 200
    # an admin could see every key
    r = await _depart(client, org, admin, space="anonymous_totals")
    assert {k["project_id"] for k in r.json()["new_keys"]} == {made["eng"][0], made["design"][0]}
    # keys are never written to the audit trail
    events = (await client.get(f"/v1/organisations/{org}/events")).json()
    assert new not in str(events) and all(k["key"] not in str(events) for k in r.json()["new_keys"])


async def test_who_may_hand_over_and_who_may_not_depart_anyone(client, session):
    org = await company(client)
    await invite(client, org, "admin@example.com", "admin")
    member = await invite(client, org, "member@example.com")
    await sign_in(client, "member@example.com")
    assert (await client.post(f"/v1/organisations/{org}/members/{member}/departure", json={"space": "delete"})).status_code == 403
    r = await _depart(client, org, member, space="handover_no_text", handover_to=member)
    assert r.status_code == 422  # a member cannot take the shells
    assert (await _depart(client, org, member, space="delete", rotate_keys=False)).status_code == 422
    assert (await _depart(client, org, member, space="shred")).status_code == 422


async def test_the_last_owner_and_yourself_cannot_be_departed_and_admins_cannot_depart_owners(client, session):
    org = await company(client)
    admin = await invite(client, org, "admin@example.com", "admin")
    await sign_in(client, "owner@example.com")
    owner = (await client.get("/v1/me")).json()["user_id"]
    assert (await client.post(f"/v1/organisations/{org}/members/{owner}/departure", json={"space": "delete"})).status_code == 409
    await sign_in(client, "admin@example.com")
    assert (await client.post(f"/v1/organisations/{org}/members/{owner}/departure", json={"space": "delete"})).status_code == 403
    await sign_in(client, "owner@example.com")
    assert (await client.post(f"/v1/organisations/{org}/members/{admin}/departure", json={"space": "delete"})).status_code == 200
    members = (await client.get(f"/v1/organisations/{org}/members")).json()
    assert [m["role"] for m in members] == ["owner"]


async def test_a_departure_hides_the_team_totals_for_a_week(client, session):
    org = await company(client)
    team = await make_team(client, org)
    people = [await counting_member(client, org, f"p{i}@example.com", team) for i in range(6)]
    await age_events(session)
    await sign_in(client, "owner@example.com")
    assert len((await client.get(f"/v1/organisations/{org}/teams/usage")).json()["teams"]) == 1
    assert (await _depart(client, org, people[0][0], space="anonymous_totals")).status_code == 200
    body = (await client.get(f"/v1/organisations/{org}/teams/usage")).json()
    assert body["teams"] == [] and "7 days" in body["hidden"][0]["reason"]
