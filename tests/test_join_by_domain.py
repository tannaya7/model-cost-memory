"""Join by company address: the DNS proof, free-mail refusal, auto-join only for a verified address and an enabled proven domain."""

import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from agent_memory.auth import portal_domains
from agent_memory.models import Membership, OrgEvent, User

from ._teams_helpers import company, make_team, sign_in

DOMAIN = "acme-corp.com"


@pytest.fixture(autouse=True)
def _dev(monkeypatch):
    monkeypatch.setenv("DEV_LOGIN", "true")


def published(monkeypatch, answers: dict[str, list[str]]):
    async def fake(name):
        return answers.get(name, [])
    monkeypatch.setattr(portal_domains, "lookup_txt", fake)


async def add(client, org, domain=DOMAIN):
    r = await client.post(f"/v1/organisations/{org}/domains", json={"domain": domain})
    assert r.status_code == 201, r.text
    return r.json()


async def proven(client, monkeypatch, org, domain=DOMAIN):
    d = await add(client, org, domain)
    published(monkeypatch, {d["txt_name"]: [d["txt_value"]]})
    r = await client.post(f"/v1/organisations/{org}/domains/{d['domain_id']}/verify")
    assert r.json()["verified"] is True, r.text
    return d


async def new_user(session, email):
    u = User(google_sub="sub-" + uuid.uuid4().hex, email=email, name="Pat")
    session.add(u)
    await session.commit()
    return u


async def test_domain_must_be_proven_by_dns_before_the_switch(client, monkeypatch):
    org = await company(client)
    d = await add(client, org)
    assert d["txt_line"].startswith("_tokenheron.acme-corp.com") and d["verified"] is False
    published(monkeypatch, {})
    r = await client.post(f"/v1/organisations/{org}/domains/{d['domain_id']}/verify")
    assert r.status_code == 200 and r.json()["verified"] is False and "could not find" in r.json()["note"]
    on = await client.put(f"/v1/organisations/{org}/domains/{d['domain_id']}/auto-join", json={"enabled": True})
    assert on.status_code == 409
    published(monkeypatch, {d["txt_name"]: ["something else", d["txt_value"]]})
    assert (await client.post(f"/v1/organisations/{org}/domains/{d['domain_id']}/verify")).json()["verified"] is True
    assert (await client.put(f"/v1/organisations/{org}/domains/{d['domain_id']}/auto-join", json={"enabled": True})).json()["auto_join_enabled"] is True


@pytest.mark.parametrize("bad", ["gmail.com", "Outlook.com", "bob@yahoo.com", "https://www.icloud.com/x", "nodot", "a b.com", "-x.com"])
async def test_free_mail_and_nonsense_are_refused(client, bad):
    org = await company(client)
    assert (await client.post(f"/v1/organisations/{org}/domains", json={"domain": bad})).status_code == 422


async def test_only_one_company_can_hold_a_proven_domain(client, monkeypatch):
    org = await company(client, "First")
    await proven(client, monkeypatch, org)
    await sign_in(client, "rival@example.com")
    other = (await client.post("/v1/organisations", json={"name": "Rival"})).json()["org_id"]
    d = await add(client, other)  # a claim alone proves nothing
    published(monkeypatch, {d["txt_name"]: [d["txt_value"]]})
    r = await client.post(f"/v1/organisations/{other}/domains/{d['domain_id']}/verify")
    assert r.status_code == 409


async def test_auto_join_needs_verified_email_and_enabled_domain(client, session, monkeypatch):
    org = await company(client)
    d = await proven(client, monkeypatch, org)
    pat = await new_user(session, f"pat@{DOMAIN}")
    assert await portal_domains.join_by_domain(session, pat, True) == []  # proven but switched off
    team = await make_team(client, org)
    r = await client.put(f"/v1/organisations/{org}/domains/{d['domain_id']}/auto-join", json={"enabled": True, "landing_group_id": team})
    assert r.status_code == 200 and r.json()["landing_group_name"] == "Engineering"
    assert await portal_domains.join_by_domain(session, pat, False) == []  # the provider did not verify the address
    assert (await session.get(Membership, (uuid.UUID(org), pat.user_id))) is None
    assert await portal_domains.join_by_domain(session, pat, True) == [uuid.UUID(org)]
    m = await session.get(Membership, (uuid.UUID(org), pat.user_id))
    assert m.role == "member" and m.status == "active" and str(m.team_id) == team
    ev = (await session.execute(select(OrgEvent).where(OrgEvent.org_id == uuid.UUID(org), OrgEvent.action == "joined_by_domain"))).scalars().all()
    assert len(ev) == 1 and ev[0].detail == {"role": "member", "domain": DOMAIN} and ev[0].target_user_id == pat.user_id
    assert await portal_domains.join_by_domain(session, pat, True) == []  # not twice
    for email in (f"x@sub.{DOMAIN}", "x@gmail.com", f"x@not{DOMAIN}"):
        assert await portal_domains.join_by_domain(session, await new_user(session, email), True) == []


async def test_default_landing_is_unassigned_and_off_switch_stops_it(client, session, monkeypatch):
    org = await company(client)
    d = await proven(client, monkeypatch, org)
    url = f"/v1/organisations/{org}/domains/{d['domain_id']}/auto-join"
    await client.put(url, json={"enabled": True})
    a = await new_user(session, f"a@{DOMAIN}")
    await portal_domains.join_by_domain(session, a, True)
    assert (await session.get(Membership, (uuid.UUID(org), a.user_id))).team_id is None
    await client.put(url, json={"enabled": False})
    b = await new_user(session, f"b@{DOMAIN}")
    assert await portal_domains.join_by_domain(session, b, True) == []
    await client.put(url, json={"enabled": True})
    assert (await client.delete(f"/v1/organisations/{org}/domains/{d['domain_id']}")).status_code == 204
    assert await portal_domains.join_by_domain(session, b, True) == []


async def test_removed_or_departed_people_are_not_re_added(client, session, monkeypatch):
    org = await company(client)
    d = await proven(client, monkeypatch, org)
    await client.put(f"/v1/organisations/{org}/domains/{d['domain_id']}/auto-join", json={"enabled": True})
    u = await new_user(session, f"gone@{DOMAIN}")
    await portal_domains.join_by_domain(session, u, True)
    m = await session.get(Membership, (uuid.UUID(org), u.user_id))
    m.status, m.ended_reason, m.ended_at = "ended", "removed", datetime.now(UTC)
    await session.commit()
    assert await portal_domains.join_by_domain(session, u, True) == []


async def test_only_owners_and_admins_and_only_their_own_company(client, session, monkeypatch):
    org = await company(client)
    d = await proven(client, monkeypatch, org)
    await sign_in(client, "stranger@example.com")
    assert (await client.get(f"/v1/organisations/{org}/domains")).status_code == 404
    assert (await client.put(f"/v1/organisations/{org}/domains/{d['domain_id']}/auto-join", json={"enabled": True})).status_code == 404
    other = (await client.post("/v1/organisations", json={"name": "Other"})).json()["org_id"]
    # a domain id from another company is not found through this one
    assert (await client.post(f"/v1/organisations/{other}/domains/{d['domain_id']}/verify")).status_code == 404
    assert (await client.delete(f"/v1/organisations/{other}/domains/{d['domain_id']}")).status_code == 404
    assert (await client.get(f"/v1/organisations/{other}/domains")).json()["domains"] == []
    await sign_in(client, "owner@example.com")
    assert len((await client.get(f"/v1/organisations/{org}/domains")).json()["domains"]) == 1
