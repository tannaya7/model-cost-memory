"""No person in any admin or manager answer (plan 8.2): no field named user_id, email (unless members.view_emails) or seat_project_id, none of the
company's people's ids, addresses or seat-project ids anywhere in a body, and no exact figure for a group too small to show.

Every GET route of the company family is read as owner, admin and manager (and the figures routes as viewer), using the same OpenAPI walk
as the permission walk. Routes whose whole job is to list or manage named people are listed in PEOPLE_ROUTES with the reason."""

import json

import pytest

from ._scope_world import EMAILS, scope_world
from ._teams_helpers import sign_in
from ._walk_engine import call, routes
from ._portal_helpers import add_people

# By design these name people, for the people who run the company: the member list, managers, invites, the audit trail, the departure list.
PEOPLE_ROUTES = {
    "/v1/organisations/{org_id}/members": "the member list (admin sees emails, everyone else names and roles)",
    "/v1/organisations/{org_id}/managers": "who manages which group (admin only)",
    "/v1/organisations/{org_id}/invites": "pending invites (admin only)",
    "/v1/organisations/{org_id}/events": "the audit trail (admin only)",
    "/v1/organisations/{org_id}/keys-to-review": "company keys a leaver could have seen (admin only)",
    "/v1/organisations/{org_id}/me": "the caller's own record",
    "/v1/organisations/{org_id}/me/team": "the caller's own team",
    "/v1/organisations/{org_id}/me/usage": "the caller's own usage",
    "/v1/me": "the caller's own record",
}
FORBIDDEN_KEYS = {"user_id", "email", "seat_project_id", "owner_user_id", "contributes_to_team_id"}


@pytest.fixture(autouse=True)
def _dev(monkeypatch):
    monkeypatch.setenv("DEV_LOGIN", "true")


def keys_in(node, found=None):
    found = set() if found is None else found
    if isinstance(node, dict):
        for k, v in node.items():
            found.add(k)
            keys_in(v, found)
    elif isinstance(node, list):
        for v in node:
            keys_in(v, found)
    return found


def org_gets():
    return [(m, p) for m, p in routes() if m == "GET" and p.startswith("/v1/organisations/{org_id}") and p not in PEOPLE_ROUTES
            and "export.csv" not in p]


async def test_no_figures_route_names_a_person(client, session):
    w = await scope_world(client, session)
    seat = [p for p in w["projects"]]
    people_ids = [uid for uid, _ in w["people"]] + list(w["ids"].values())
    people_mail = [e for _, e in w["people"]] + list(EMAILS.values())
    read = 0
    for identity in ("owner", "admin", "manager", "viewer"):
        await sign_in(client, EMAILS[{"owner": "owner", "admin": "admin", "manager": "manager", "viewer": "viewer"}[identity]])
        for method, path in org_gets():
            r = await call(client, session, w, identity, method, path)
            if r.status_code != 200:
                continue
            read += 1
            body = r.json()
            blob = json.dumps(body)
            assert not (keys_in(body) & FORBIDDEN_KEYS), (identity, path, keys_in(body) & FORBIDDEN_KEYS)
            for needle in people_ids + people_mail + seat:
                assert needle not in blob, (identity, path, needle)
    assert read > 25


async def test_the_member_list_gives_emails_only_to_those_who_may_see_them(client, session):
    w = await scope_world(client, session)
    everyone = None
    for who, emails in (("owner", True), ("admin", True), ("manager", False)):
        await sign_in(client, EMAILS[who])
        rows = (await client.get(f"{w['base']}/members")).json()
        assert rows and all((r["email"] is not None) == emails for r in rows), who
        if who == "admin":
            everyone = rows
        if who == "manager":  # their own part only, and a row key that is not anyone's real id
            assert len(rows) < len(everyone)
            assert not ({r["user_id"] for r in rows} & {r["user_id"] for r in everyone})
    for who in ("viewer", "member"):  # a viewer and an employee do not get the list of names at all
        await sign_in(client, EMAILS[who])
        assert (await client.get(f"{w['base']}/members")).status_code == 403, who


async def test_manager_and_employee_answers_carry_no_person_fields(client, session):
    """Every company read as a manager (the people routes included) and as an employee: no real user id, email, seat project id, and an employee gets
    nothing outside their own pages (so no other person at all)."""
    w = await scope_world(client, session)
    people_ids = [uid for uid, _ in w["people"]] + list(w["ids"].values())
    people_mail = [e for _, e in w["people"]] + [e for k, e in EMAILS.items() if k not in ("manager", "member")]
    seat = [p for p in w["projects"]]
    own = {"manager": EMAILS["manager"], "member": EMAILS["member"]}
    reads = {"manager": 0, "member": 0}
    for who in ("manager", "member"):
        await sign_in(client, EMAILS[who])
        gets = [(m, p) for m, p in routes() if m == "GET" and p.startswith("/v1/organisations/{org_id}") and "export.csv" not in p]
        for method, path in gets:
            r = await call(client, session, w, "manager" if who == "manager" else "employee", method, path)
            if r.status_code != 200:
                continue
            reads[who] += 1
            body = r.json()
            blob = json.dumps(body)
            if path != "/v1/organisations/{org_id}/me":  # a person's own record may name them
                for needle in people_ids + seat:
                    assert needle not in blob or needle == w["ids"].get(who), (who, path, needle)
                for needle in people_mail:
                    assert needle not in blob, (who, path, needle)
            if who == "member":
                assert path in ALLOWED_FOR_EMPLOYEE, (path, "an employee got a 200 outside their own pages")
            elif path in ("/v1/organisations/{org_id}/members", "/v1/organisations/{org_id}/invites"):
                assert "email" not in keys_in(body) or all(i.get("email") in (None, "An invited person") for i in body), (who, path)
    assert reads["manager"] > 8 and reads["member"] >= 4
    assert own  # (silences "unused" while documenting whose address may appear: only their own, in /me)


ALLOWED_FOR_EMPLOYEE = {
    "/v1/organisations/{org_id}/me", "/v1/organisations/{org_id}/me/usage", "/v1/organisations/{org_id}/me/team",
    "/v1/organisations/{org_id}/privacy", "/v1/organisations/{org_id}/privacy/acknowledgement-status", "/v1/organisations/{org_id}/notice",
    "/v1/organisations/{org_id}/connect-line",
}


async def test_a_group_too_small_to_show_gives_no_figures_to_anyone(client, session):
    w = await scope_world(client, session)
    # a new small group under Tech with two counting people: below the minimum
    await sign_in(client, EMAILS["owner"])
    tiny = (await client.post(f"{w['base']}/tree/nodes", json={"name": "Tiny", "kind": "Team", "parent_id": w["g"]["Tech"]})).json()["group_id"]
    w["g"]["Tiny"] = tiny
    await add_people(w, session, "Tiny", 2, "ti", calls=3, cost=7.0)
    for who in ("owner", "admin", "manager"):
        await sign_in(client, EMAILS[who])
        r = await client.get(f"{w['base']}/tree/nodes/{tiny}/analytics")
        assert r.status_code == 200, who
        body = r.json()
        assert body["published"]["status"] != "shown" and not body["published"].get("figures"), who
        blob = json.dumps((await client.get(f"{w['base']}/home")).json()) + json.dumps(body)
        assert "42.0" not in blob and "ti0@" not in blob and "ti1@" not in blob, who  # 2 people x 3 calls x 7.0 = 42.0 must not appear
        for path in ("/breakdown?by=team", "/models/mix"):
            text = json.dumps((await client.get(w["base"] + path)).json())
            assert "42.0" not in text, (who, path)
