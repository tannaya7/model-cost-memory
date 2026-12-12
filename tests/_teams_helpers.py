"""Shared set-up for the team tests: a company, a team, members who count their personal projects toward it, and made-up usage."""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import text

from agent_memory.models import Job, Run


async def sign_in(client, email):
    await client.post("/auth/logout")
    assert (await client.post("/auth/dev/login", json={"email": email})).status_code == 200


async def invite(client, org, email, role="member", team_id=None):
    await sign_in(client, "owner@example.com")
    body = {"email": email, "role": role, **({"team_id": team_id} if team_id else {})}
    token = (await client.post(f"/v1/organisations/{org}/invites", json=body)).json()["token"]
    await sign_in(client, email)
    assert (await client.post("/v1/invites/accept", json={"token": token})).status_code == 200
    return (await client.get("/v1/me")).json()["user_id"]


async def company(client, name="Acme"):
    await sign_in(client, "owner@example.com")
    return (await client.post("/v1/organisations", json={"name": name})).json()["org_id"]


async def make_team(client, org, name="Engineering", **extra):
    await sign_in(client, "owner@example.com")
    r = await client.post(f"/v1/organisations/{org}/teams", json={"name": name, **extra})
    assert r.status_code == 201, r.text
    return r.json()["team_id"]


async def counting_member(client, org, email, team_id):
    """A member of the team with a personal project whose totals count toward it. Returns (user_id, project_id)."""
    uid = await invite(client, org, email, team_id=team_id)
    pid = (await client.post("/v1/projects", json={"name": f"mine {email}"})).json()["project"]["project_id"]
    r = await client.put(f"/v1/organisations/{org}/me/projects/{pid}/team-count", json={"count": True})
    assert r.status_code == 200 and r.json()["share_usage"] is True, r.text
    return uid, pid


async def seed(session, pid, n=3, *, tokens=1000, cost=0.5, days_ago=1.0, spread_minutes=10):
    job = (await session.execute(Job.__table__.select().where(Job.project_id == pid, Job.name == "t"))).first()
    if job is None:
        j = Job(project_id=pid, name="t", check_kind="ANSWER_KEY", check_config={"fields": ["t"]})
        session.add(j)
        await session.flush()
        job_id = j.job_id
    else:
        job_id = job.job_id
    for i in range(n):
        session.add(Run(
            run_id=uuid.uuid4(), job_id=job_id, project_id=pid, prompt="p", output="o", prompt_hash="h", model="mini",
            model_version="mini-1", tokens_in=tokens, tokens_out=0, cost_usd=cost, usage_shape="openai_chat", outcome="PASS",
            state="INDEXED", created_at=datetime.now(UTC) - timedelta(days=days_ago, minutes=i * spread_minutes)))
    await session.commit()


async def age_events(session, days=8):
    """Move every audit event back, so the 7-day quiet period after a membership change is over."""
    await session.execute(text("UPDATE org_events SET at = at - make_interval(days => :d)"), {"d": days})
    await session.commit()
