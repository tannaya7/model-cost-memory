"""Shared set-up for the join and invite tests: a company with every kind of person, and small helpers."""

import uuid

from agent_memory.models import OrgNodeRole

from ._teams_helpers import company, invite, sign_in

PEOPLE = {"owner": "owner@example.com", "admin": "admin@example.com", "manager": "manager@example.com", "member": "member@example.com",
          "sales": "sales@example.com", "viewer": "viewer@example.com", "stranger": "stranger@example.com"}
GOOD_CODE_WORDS = "This setup code is not valid, has expired or was already used. Ask your company admin for a new one."


async def world(client, session):
    """Company Acme: groups Tech > Platform and Sales; an owner, an admin, a manager of Tech (a member in Platform), a member in Platform,
    a member in Sales and a viewer in Platform. `stranger` is signed up but in no company. Returns (org, ids, groups)."""
    org = await company(client)
    await sign_in(client, PEOPLE["owner"])
    base = f"/v1/organisations/{org}/tree"
    tech = (await client.post(base + "/nodes", json={"name": "Tech", "kind": "Department"})).json()["group_id"]
    platform = (await client.post(base + "/nodes", json={"name": "Platform", "kind": "Team", "parent_id": tech})).json()["group_id"]
    sales = (await client.post(base + "/nodes", json={"name": "Sales", "kind": "Department"})).json()["group_id"]
    ids = {"owner": (await client.get("/v1/me")).json()["user_id"]}
    for who, role, team in (("admin", "admin", None), ("manager", "member", platform), ("member", "member", platform),
                            ("sales", "member", sales), ("viewer", "viewer", platform)):
        ids[who] = await invite(client, org, PEOPLE[who], role, team_id=team)
    await sign_in(client, PEOPLE["stranger"])
    ids["stranger"] = (await client.get("/v1/me")).json()["user_id"]
    session.add(OrgNodeRole(org_id=uuid.UUID(org), user_id=uuid.UUID(ids["manager"]), node_id=uuid.UUID(tech), role="manager"))
    await session.commit()
    return org, ids, {"tech": tech, "platform": platform, "sales": sales}


async def mint(client, org, who="member", **body):
    """Sign in as `who` and make a join code. Returns the code."""
    await sign_in(client, PEOPLE[who])
    r = await client.post(f"/v1/organisations/{org}/join/code", json=body or None)
    assert r.status_code == 201, r.text
    return r.json()["code"]
