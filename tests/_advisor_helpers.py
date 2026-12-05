"""Set-up for the accounts and advisor tests: a company with every kind of caller, groups with people who count toward them, and
made-up weekly use. Direct inserts for the many people (fast); the routes are what the tests exercise."""

import uuid
from datetime import UTC, datetime, time, timedelta

from agent_memory.insights.advisor_data import completed_weeks
from agent_memory.models import Job, Membership, OrgNodeRole, Project, Run, User

from ._teams_helpers import company, invite, sign_in

PEOPLE = {"admin": "admin@example.com", "manager": "manager@example.com", "member": "member@example.com", "viewer": "viewer@example.com"}


async def world(client, session):
    """Company with owner, admin, manager (of group Product), member, viewer; a second company with its own owner."""
    org = await company(client)
    ids = {}
    for role, who in (("admin", "admin"), ("member", "manager"), ("member", "member"), ("viewer", "viewer")):
        ids[who] = await invite(client, org, PEOPLE[who], role)
    await sign_in(client, "owner@example.com")
    base = f"/v1/organisations/{org}"
    groups = {}
    for name in ("Product", "Design", "Engineering"):
        groups[name] = (await client.post(base + "/tree/nodes", json={"name": name, "kind": "Team"})).json()["group_id"]
    session.add(OrgNodeRole(org_id=uuid.UUID(org), user_id=uuid.UUID(ids["manager"]), node_id=uuid.UUID(groups["Product"]), role="manager"))
    await session.commit()
    await sign_in(client, "owner2@example.com")
    org2 = (await client.post("/v1/organisations", json={"name": "Other Co"})).json()["org_id"]
    await sign_in(client, "owner@example.com")
    return {"org": org, "org2": org2, "base": base, "groups": groups}


async def fill_group(session, org, group_id, people, weekly_total, tag):
    """`people` members who count toward the group, each using an equal share of the group's weekly list-price dollars."""
    weeks = completed_weeks(datetime.now(UTC))
    for i in range(people):
        user = User(google_sub=f"{tag}-{i}-{uuid.uuid4()}", email=f"{tag}{i}@people.example")
        session.add(user)
        await session.flush()
        session.add(Membership(org_id=uuid.UUID(org), user_id=user.user_id, role="member", status="active",
                               team_id=uuid.UUID(group_id), share_usage=True))
        pid = f"{tag}-{i}-{uuid.uuid4().hex[:8]}"
        session.add(Project(project_id=pid, api_key_hash=uuid.uuid4().hex, owner_user_id=user.user_id, contributes_to_team_id=uuid.UUID(group_id)))
        await session.flush()
        job = Job(project_id=pid, name="t", check_kind="ANSWER_KEY", check_config={"fields": ["t"]})
        session.add(job)
        await session.flush()
        for w, total in zip(weeks, weekly_total):
            session.add(Run(run_id=uuid.uuid4(), job_id=job.job_id, project_id=pid, prompt="p", output="o", prompt_hash="h", model="mini",
                            model_version="mini-1", tokens_in=1000, tokens_out=0, cost_usd=total / people, usage_shape="openai_chat", outcome="PASS",
                            state="INDEXED", created_at=datetime.combine(w + timedelta(days=2), time(12), tzinfo=UTC)))
    await session.commit()


async def plan_ids(client, org):
    rows = (await client.get(f"/v1/plans/catalog?org_id={org}")).json()["plans"]
    return {r["plan_key"]: r["plan_id"] for r in rows}


async def three_teams(client, session, w, typed=True):
    """The worked example of 02_plan_advisor.md section 4.7 through the routes."""
    org, base, g = w["org"], w["base"], w["groups"]
    await sign_in(client, "owner@example.com")
    pid = await plan_ids(client, org)
    if typed:
        r = await client.put(f"/v1/plans/catalog?org_id={org}", json={"plan_key": "claude_pro", "provider": "anthropic", "name": "Claude Pro",
                                                                      "seat_kind": "individual", "allowance_usd_week": 30})
        assert r.status_code == 200, r.text
        pid = await plan_ids(client, org)
    accts = {}
    for name, plan, seats in (("Product", "claude_max_5x", 12), ("Design", "claude_max_5x", 6), ("Engineering", "claude_pro", 20)):
        a = await client.post(base + "/accounts", json={"name": f"{name} seats", "provider": "anthropic", "kind": "seat_group", "plan_id": pid[plan], "seats": seats})
        assert a.status_code == 201, a.text
        accts[name] = a.json()["account_id"]
        r = await client.put(f"{base}/tree/nodes/{g[name]}/plan", json={"account_id": accts[name], "seats": seats})
        assert r.status_code == 200, r.text
    await fill_group(session, org, g["Product"], 12, [84, 90, 96, 108], "prod")
    await fill_group(session, org, g["Design"], 6, [30, 36, 42, 36], "des")
    await fill_group(session, org, g["Engineering"], 20, [900, 1100, 1250, 1400], "eng")
    return pid, accts
