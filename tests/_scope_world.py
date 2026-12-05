"""One company for the manager-scope tests: every kind of caller, groups with enough people to be shown, and a company project (with a key) in each branch.

Groups: Tech (Department) > Platform, Data; Sales; Design. People: owner, admin, `manager` (looks after Tech), `manager2` (looks after Sales), member
(an employee), viewer, and `stranger` (signed up, in no company). Five counting people in each of Platform, Data, Sales and Design, so figures are shown."""

import uuid

from sqlalchemy import text

from agent_memory.models import OrgNodeRole

from ._portal_helpers import PEOPLE, add_people, world
from ._teams_helpers import invite, sign_in

EMAILS = {**PEOPLE, "owner": "owner@example.com", "manager2": "manager2@example.com", "stranger": "stranger@example.com"}


async def scope_world(client, session, *, people=True):
    w = await world(client, session)
    w["ids"]["manager2"] = await invite(client, w["org"], EMAILS["manager2"], "member")
    session.add(OrgNodeRole(org_id=uuid.UUID(w["org"]), user_id=uuid.UUID(w["ids"]["manager2"]), node_id=uuid.UUID(w["g"]["Sales"]), role="manager"))
    await session.commit()
    await sign_in(client, EMAILS["owner"])
    w["ids"]["owner"] = (await client.get("/v1/me")).json()["user_id"]
    await sign_in(client, EMAILS["stranger"])
    w["ids"]["stranger"] = (await client.get("/v1/me")).json()["user_id"]
    # one company project (with a real key) in Platform (inside Tech) and one in Sales
    await sign_in(client, EMAILS["owner"])
    w["keys"], w["pids"] = {}, {}
    for group in ("Platform", "Sales"):
        made = (await client.post("/v1/projects", json={"name": f"{group} app", "organisation_id": w["org"]})).json()
        pid = made["project"]["project_id"]
        await session.execute(text("UPDATE projects SET team_id = :t, plan = 'pro' WHERE project_id = :p"), {"t": w["g"][group], "p": pid})
        w["keys"][group], w["pids"][group] = made["api_key"], pid
    await session.commit()
    if people:
        for group, tag in (("Platform", "pf"), ("Data", "da"), ("Sales", "sa"), ("Design", "de")):
            await add_people(w, session, group, 5, tag, calls=2, cost=1.0, job_role="engineering")
    return w
