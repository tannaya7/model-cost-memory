"""Set-up for the portal analytics tests: a company with every kind of caller, groups, and people with made-up use.
Direct inserts for the many people (fast); the routes are what the tests exercise."""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import text

from agent_memory.models import Job, Membership, OrgNodeRole, Project, Run, User

from ._teams_helpers import company, invite, sign_in

PEOPLE = {"admin": "admin@example.com", "manager": "manager@example.com", "member": "member@example.com", "viewer": "viewer@example.com"}


async def world(client, session):
    """A company: owner, admin, manager of Tech, member (employee), viewer. Groups: Tech (Department) > Platform, Data; Sales; Design."""
    org = await company(client)
    ids = {}
    for role, who in (("admin", "admin"), ("member", "manager"), ("member", "member"), ("viewer", "viewer")):
        ids[who] = await invite(client, org, PEOPLE[who], role)
    await sign_in(client, "owner@example.com")
    base = f"/v1/organisations/{org}"
    g = {}
    g["Tech"] = (await client.post(base + "/tree/nodes", json={"name": "Tech", "kind": "Department"})).json()["group_id"]
    g["Platform"] = (await client.post(base + "/tree/nodes", json={"name": "Platform", "kind": "Team", "parent_id": g["Tech"]})).json()["group_id"]
    g["Data"] = (await client.post(base + "/tree/nodes", json={"name": "Data", "kind": "Team", "parent_id": g["Tech"]})).json()["group_id"]
    g["Sales"] = (await client.post(base + "/tree/nodes", json={"name": "Sales", "kind": "Department"})).json()["group_id"]
    g["Design"] = (await client.post(base + "/tree/nodes", json={"name": "Design", "kind": "Department"})).json()["group_id"]
    session.add(OrgNodeRole(org_id=uuid.UUID(org), user_id=uuid.UUID(ids["manager"]), node_id=uuid.UUID(g["Tech"]), role="manager"))
    await session.commit()
    return {"org": org, "base": base, "g": g, "ids": ids, "people": [], "projects": []}


async def _runs(session, pid, calls, cost, model, days_ago):
    job = Job(project_id=pid, name="t", check_kind="ANSWER_KEY", check_config={"fields": ["t"]})
    session.add(job)
    await session.flush()
    for i in range(calls):
        session.add(Run(run_id=uuid.uuid4(), job_id=job.job_id, project_id=pid, prompt="p", output="o", prompt_hash="h", model=model,
                        model_version=f"{model}-1", tokens_in=1000, tokens_out=0, cost_usd=cost, usage_shape="openai_chat", outcome="PASS",
                        state="INDEXED", run_kind="PRODUCTION", created_at=datetime.now(UTC) - timedelta(days=days_ago, minutes=i)))


async def add_people(w, session, group, n, tag, *, counting=True, calls=2, cost=1.0, model="mini", days_ago=2.0, weights=None, job_role=None):
    """n active members in the group. When counting, each has a private project counted toward it with `calls` calls of `cost` each."""
    gid = None if group is None else uuid.UUID(w["g"][group])
    out = []
    for i in range(n):
        user = User(google_sub=f"{tag}-{i}-{uuid.uuid4()}", email=f"{tag}{i}@people.example")
        session.add(user)
        await session.flush()
        session.add(Membership(org_id=uuid.UUID(w["org"]), user_id=user.user_id, role="member", status="active", team_id=gid,
                               share_usage=counting, job_role=job_role))
        pid = f"{tag}-{i}-{uuid.uuid4().hex[:8]}"
        if counting and gid is not None:
            session.add(Project(project_id=pid, api_key_hash=uuid.uuid4().hex, owner_user_id=user.user_id, contributes_to_team_id=gid))
            await session.flush()
            weight = 1 if weights is None else weights[i]
            await _runs(session, pid, calls, cost * weight, model, days_ago)
            w["projects"].append(pid)
        w["people"].append((str(user.user_id), user.email))
        out.append(str(user.user_id))
    await session.commit()
    return out


async def add_company_project(w, session, group, calls, cost, *, model="mini", days_ago=2.0, name=None, account_id=None):
    pid = f"co-{uuid.uuid4().hex[:8]}"
    session.add(Project(project_id=pid, api_key_hash=uuid.uuid4().hex, organisation_id=uuid.UUID(w["org"]), name=name or pid,
                        team_id=uuid.UUID(w["g"][group]) if group else None, account_id=account_id))
    await session.flush()
    await _runs(session, pid, calls, cost, model, days_ago)
    await session.commit()
    w["projects"].append(pid)
    return pid


async def hold(session, org, group_id, *, age_days=0.0):
    """A recorded join, leave or move in this group (the audit event the hold rule reads)."""
    await session.execute(text(
        "INSERT INTO org_events (event_id, org_id, action, detail, at) VALUES (gen_random_uuid(), :o, 'team_membership_changed', "
        "jsonb_build_object('team_id', CAST(:g AS text)), now() - make_interval(secs => :s))"),
        {"o": org, "g": str(group_id), "s": age_days * 86400})
    await session.commit()


async def age_events(session, days=8):
    await session.execute(text("UPDATE org_events SET at = at - make_interval(days => :d)"), {"d": days})
    await session.commit()
