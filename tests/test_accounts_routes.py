"""Accounts and the plan catalog through the routes: add, change, seat groups, archive, dated catalog rows, audit trail."""

import pytest
from sqlalchemy import text

from agent_memory.auth import accounts as acc
from agent_memory.models import OrgAccount

from ._advisor_helpers import plan_ids, world
from ._teams_helpers import sign_in


@pytest.fixture(autouse=True)
def _dev(monkeypatch):
    monkeypatch.setenv("DEV_LOGIN", "true")


async def test_the_plan_list_loads_our_dated_defaults_on_first_use_and_asks_for_missing_prices(client, session):
    w = await world(client, session)
    rows = (await client.get(f"/v1/plans/catalog?org_id={w['org']}")).json()
    assert len(rows["plans"]) == 13 and "Check the provider's page" in rows["note"]
    by = {r["plan_key"]: r for r in rows["plans"]}
    assert by["claude_pro"]["fee_usd_month"] == 20 and by["claude_pro"]["as_of"] == "2026-12-02" and by["claude_pro"]["is_default"] is True
    assert by["claude_pro"]["source_label"] == "list 2026-12-02" and by["claude_pro"]["source_url"].startswith("https://")
    assert by["chatgpt_plus"]["fee_usd_month"] is None and by["chatgpt_plus"]["label"] == "type the price"
    await sign_in(client, "viewer@example.com")  # anyone in the company reads it; the person's only company is used when none is named
    assert len((await client.get("/v1/plans/catalog")).json()["plans"]) == 13


async def test_typing_a_price_makes_the_companys_own_row_and_leaves_the_default_alone(client, session):
    w = await world(client, session)
    r = await client.put(f"/v1/plans/catalog?org_id={w['org']}", json={"plan_key": "chatgpt_plus", "provider": "openai", "name": "ChatGPT Plus",
                                                                       "seat_kind": "individual", "fee_usd_month": 22})
    assert r.status_code == 200 and r.json()["fee_usd_month"] == 22 and r.json()["is_default"] is False
    assert r.json()["source_label"] == "typed by you" and r.json()["label"] is None
    mine = {p["plan_key"]: p for p in (await client.get(f"/v1/plans/catalog?org_id={w['org']}")).json()["plans"]}
    assert len(mine) == 13 and mine["chatgpt_plus"]["fee_usd_month"] == 22  # replaces the default of the same key, not a second row
    dup = await client.post(f"/v1/plans/catalog?org_id={w['org']}", json={"plan_key": "chatgpt_plus", "provider": "openai", "name": "x", "seat_kind": "individual"})
    assert dup.status_code == 409
    new = await client.post(f"/v1/plans/catalog?org_id={w['org']}", json={"plan_key": "our_tool", "provider": "acme", "name": "Our tool", "seat_kind": "api"})
    assert new.status_code == 201 and new.json()["fee_usd_month"] is None and new.json()["label"] == "type the price"
    await sign_in(client, "owner2@example.com")  # the other company still sees our default, not this company's typed price
    other = {p["plan_key"]: p for p in (await client.get(f"/v1/plans/catalog?org_id={w['org2']}")).json()["plans"]}
    assert other["chatgpt_plus"]["fee_usd_month"] is None and "our_tool" not in other
    assert (await client.get(f"/v1/plans/catalog?org_id={w['org']}")).status_code == 404
    default = (await session.execute(text("SELECT fee_usd_month FROM plan_catalog WHERE org_id IS NULL AND plan_key = 'chatgpt_plus'"))).scalar_one()
    assert default is None


async def test_account_crud_seat_groups_and_archive(client, session):
    w = await world(client, session)
    base, g = w["base"], w["groups"]
    pid = await plan_ids(client, w["org"])
    assert (await client.post(base + "/accounts", json={"name": "API", "provider": "anthropic", "kind": "api_key", "plan_id": pid["claude_pro"]})).status_code == 422
    assert (await client.post(base + "/accounts", json={"name": "Seats", "provider": "anthropic", "kind": "seat_group"})).status_code == 422
    assert (await client.post(base + "/accounts", json={"name": "Seats", "provider": "anthropic", "kind": "seat_group",
                                                         "plan_id": "00000000-0000-0000-0000-000000000001"})).status_code == 404
    api = (await client.post(base + "/accounts", json={"name": "Company API key", "provider": "anthropic", "kind": "api_key"})).json()
    seat = (await client.post(base + "/accounts", json={"name": "Product seats", "provider": "anthropic", "kind": "seat_group", "plan_id": pid["claude_max_5x"],
                                                         "seats": 12, "billing_cadence": "annual", "renewal_date": "2027-03-01", "home_group_id": g["Product"]})).json()
    assert seat["seats"] == 12 and seat["renewal_date"] == "2027-03-01" and seat["home_group_id"] == g["Product"] and seat["archived"] is False
    assert len((await client.get(base + "/accounts")).json()) == 2
    changed = await client.patch(f"{base}/accounts/{seat['account_id']}", json={"seats": 14, "fee_usd_month_override": 90, "name": "Product seats 2"})
    assert changed.json()["seats"] == 14 and changed.json()["fee_usd_month_override"] == 90 and changed.json()["name"] == "Product seats 2"
    assert (await client.patch(f"{base}/accounts/{api['account_id']}", json={"plan_id": pid["claude_pro"]})).status_code == 422
    placed = (await client.put(f"{base}/tree/nodes/{g['Product']}/plan", json={"account_id": seat["account_id"], "seats": 12})).json()
    assert [(s["group_id"], s["seats"]) for s in placed["seat_groups"]] == [(g["Product"], 12)] and placed["seat_groups"][0]["effective_to"] is None
    again = (await client.put(f"{base}/tree/nodes/{g['Product']}/plan", json={"account_id": seat["account_id"], "seats": 10})).json()
    assert len(again["seat_groups"]) == 1 and again["seat_groups"][0]["seats"] == 10  # the open row is changed, not duplicated
    sg = again["seat_groups"][0]["seat_group_id"]
    assert (await client.put(f"{base}/tree/nodes/{g['Design']}/plan", json={"account_id": api["account_id"], "seats": 3})).status_code == 422  # not a seat account
    assert (await client.put(f"{base}/tree/nodes/00000000-0000-0000-0000-000000000009/plan", json={"account_id": seat["account_id"], "seats": 3})).status_code == 404
    nodes = (await client.put(f"{base}/accounts/{seat['account_id']}/nodes", json={"seat_groups": [{"seat_group_id": sg, "account_id": seat["account_id"], "seats": 11}]})).json()
    assert nodes["seat_groups"][0]["seats"] == 11
    ended = (await client.put(f"{base}/accounts/{seat['account_id']}/nodes", json={"seat_groups": [{"seat_group_id": sg, "account_id": seat["account_id"], "seats": 0}]})).json()
    assert ended["seat_groups"] == []
    assert (await client.delete(f"{base}/accounts/{seat['account_id']}")).status_code == 204
    assert [a["name"] for a in (await client.get(base + "/accounts")).json()] == ["Company API key"]
    assert (await client.delete(f"{base}/accounts/{seat['account_id']}")).status_code == 404
    row = (await session.execute(text("SELECT archived_at FROM org_accounts WHERE account_id = :a"), {"a": seat["account_id"]})).scalar_one()
    assert row is not None  # archived, never deleted


async def test_the_audit_trail_has_labels_and_ids_only(client, session):
    w = await world(client, session)
    base = w["base"]
    pid = await plan_ids(client, w["org"])
    a = (await client.post(base + "/accounts", json={"name": "Seats", "provider": "anthropic", "kind": "seat_group", "plan_id": pid["claude_pro"], "seats": 3})).json()
    await client.patch(f"{base}/accounts/{a['account_id']}", json={"seats": 4})
    await client.put(f"{base}/tree/nodes/{w['groups']['Design']}/plan", json={"account_id": a["account_id"], "seats": 4})
    await client.put(f"/v1/plans/catalog?org_id={w['org']}", json={"plan_key": "claude_pro", "provider": "anthropic", "name": "Claude Pro", "seat_kind": "individual", "fee_usd_month": 19})
    await client.delete(f"{base}/accounts/{a['account_id']}")
    events = (await client.get(base + "/events")).json()
    actions = {e["action"] for e in events}
    assert {"account_created", "account_changed", "group_plan_set", "plan_catalog_changed", "account_archived"} <= actions
    rows = (await session.execute(text("SELECT detail::text, target_user_id FROM org_events WHERE action LIKE 'account%' OR action LIKE 'plan_%' OR action = 'group_plan_set'"))).all()
    assert rows
    for detail, target in rows:
        assert target is None and "email" not in detail and "user" not in detail and "prompt" not in detail


async def test_a_subscription_account_with_too_few_contributors_is_a_small_group(client, session):
    a = OrgAccount(name="Seats", provider="x", kind="seat_group")
    assert acc.is_small_account(a, 4, 5) and not acc.is_small_account(a, 5, 5)
    api = OrgAccount(name="Key", provider="x", kind="api_key")
    assert not acc.is_small_account(api, 1, 5)  # shared company spend, not people
