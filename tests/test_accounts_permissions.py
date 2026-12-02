"""Who may read and change accounts and the advisor: owner, admin, manager, member, viewer, a stranger, and a second company."""

import pytest

from ._advisor_helpers import plan_ids, world
from ._teams_helpers import sign_in

CALLERS = ["owner@example.com", "admin@example.com", "manager@example.com", "member@example.com", "viewer@example.com", "owner2@example.com"]


@pytest.fixture(autouse=True)
def _dev(monkeypatch):
    monkeypatch.setenv("DEV_LOGIN", "true")


async def test_who_can_read_and_who_can_write(client, session):
    w = await world(client, session)
    base = w["base"]
    pid = await plan_ids(client, w["org"])
    body = {"name": "Seats", "provider": "anthropic", "kind": "seat_group", "plan_id": pid["claude_pro"], "seats": 2}
    # (read accounts, add an account, save a scenario). A manager may READ accounts and advice of their own branch (owner decision 2026-12-02), never write, and never the what-if (company-wide totals).
    expect = {
        "owner@example.com": (200, 201, 201), "admin@example.com": (200, 201, 201),
        "manager@example.com": (200, 403, 403), "member@example.com": (200, 403, 403),
        "viewer@example.com": (200, 403, 403), "owner2@example.com": (404, 404, 404),
    }
    for who in CALLERS:
        await sign_in(client, who)
        got = (
            (await client.get(base + "/accounts")).status_code,
            (await client.post(base + "/accounts", json=body)).status_code,
            (await client.post(base + "/advisor/scenarios", json={"name": "s", "choices": []})).status_code,
        )
        assert got == expect[who], who
        assert (await client.get(base + "/advisor")).status_code == expect[who][0], who
        assert (await client.post(base + "/advisor/whatif", json={"choices": []})).status_code == (403 if who.startswith("manager") else expect[who][0]), who


async def test_changing_and_archiving_need_accounts_manage_and_the_plan_catalog_follows_the_same_rule(client, session):
    w = await world(client, session)
    base = w["base"]
    pid = await plan_ids(client, w["org"])
    acct = (await client.post(base + "/accounts", json={"name": "Seats", "provider": "anthropic", "kind": "seat_group", "plan_id": pid["claude_pro"], "seats": 2})).json()["account_id"]
    for who, expected in (("admin@example.com", 200), ("manager@example.com", 403), ("member@example.com", 403), ("viewer@example.com", 403), ("owner2@example.com", 404)):
        await sign_in(client, who)
        assert (await client.patch(f"{base}/accounts/{acct}", json={"seats": 3})).status_code == expected, who
        put = await client.put(f"/v1/plans/catalog?org_id={w['org']}", json={"plan_key": "x", "provider": "p", "name": "X", "seat_kind": "api"})
        assert put.status_code == (200 if who == "admin@example.com" else 404 if who == "owner2@example.com" else 403), who
    await sign_in(client, "viewer@example.com")
    assert (await client.get("/v1/plans/catalog")).status_code == 200  # reading the plan list is open to anyone in the company
    assert (await client.put(f"{base}/tree/nodes/{w['groups']['Design']}/plan", json={"account_id": acct, "seats": 1})).status_code == 403
    await sign_in(client, "manager@example.com")  # tree.edit is not a manager permission, in scope or out of it
    for name in ("Product", "Design"):
        assert (await client.put(f"{base}/tree/nodes/{w['groups'][name]}/plan", json={"account_id": acct, "seats": 1})).status_code in (403, 404)
    await client.post("/auth/logout")
    assert (await client.get(base + "/accounts")).status_code == 401


async def test_a_second_company_cannot_see_or_change_these_accounts(client, session):
    w = await world(client, session)
    pid = await plan_ids(client, w["org"])
    acct = (await client.post(w["base"] + "/accounts", json={"name": "Seats", "provider": "anthropic", "kind": "seat_group", "plan_id": pid["claude_pro"], "seats": 2})).json()["account_id"]
    await sign_in(client, "owner2@example.com")
    base2 = f"/v1/organisations/{w['org2']}"
    assert (await client.get(base2 + "/accounts")).json() == []
    assert (await client.patch(f"{base2}/accounts/{acct}", json={"seats": 9})).status_code == 404
    assert (await client.delete(f"{base2}/accounts/{acct}")).status_code == 404
    assert (await client.put(f"{base2}/accounts/{acct}/nodes", json={"seat_groups": []})).status_code == 404
    await sign_in(client, "owner@example.com")
    mine = (await client.put(f"/v1/plans/catalog?org_id={w['org']}", json={"plan_key": "ours", "provider": "p", "name": "Ours", "seat_kind": "api", "fee_usd_month": 5})).json()
    await sign_in(client, "owner2@example.com")  # a plan row of the first company is "no such plan" for the second
    r = await client.post(base2 + "/accounts", json={"name": "Seats", "provider": "p", "kind": "seat_group", "plan_id": mine["plan_id"], "seats": 1})
    assert r.status_code == 404
    await sign_in(client, "owner@example.com")
    assert [a["seats"] for a in (await client.get(w["base"] + "/accounts")).json()] == [2]
