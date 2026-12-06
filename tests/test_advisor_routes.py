"""The plan advisor through the routes: the worked example, hidden groups, the pure what-if, apply, readings, snapshots, wording."""

import json

import pytest
from sqlalchemy import text

from ._advisor_helpers import fill_group, plan_ids, three_teams, world
from ._teams_helpers import sign_in
from .test_advisor_wording import SEED, vendor_names_in

CATALOG_NAMES = {r["name"] for r in SEED}
TABLES = ("org_accounts", "org_account_nodes", "advisor_scenarios", "plan_advice_snapshots", "org_events", "plan_catalog", "team_limits")


@pytest.fixture(autouse=True)
def _dev(monkeypatch):
    monkeypatch.setenv("DEV_LOGIN", "true")


async def counts(session):
    return {t: (await session.execute(text(f"SELECT count(*) FROM {t}"))).scalar_one() for t in TABLES}


def rows_by_name(advice):
    return {r["group_name"]: r for r in advice["rows"]}


async def test_the_three_team_worked_example_through_the_routes(client, session):
    w = await world(client, session)
    await three_teams(client, session, w)
    r = await client.get(w["base"] + "/advisor")
    assert r.status_code == 200
    out = r.json()
    rows = rows_by_name(out)
    assert out["label"] == "Estimate" and out["period"] == "30d"
    assert rows["Product"]["saving_base_usd"] == pytest.approx(960, abs=3) and rows["Product"]["cost_now_usd"] == 1200 and rows["Product"]["cost_then_usd"] == 240
    assert rows["Design"]["saving_base_usd"] == pytest.approx(480, abs=3) and rows["Design"]["cost_then_usd"] == 120
    assert rows["Engineering"]["saving_base_usd"] == pytest.approx(836, abs=3) and rows["Engineering"]["cost_then_usd"] == 2000
    assert rows["Engineering"]["cost_now_usd"] == pytest.approx(2836, abs=3)
    assert all(x["confidence"] == "medium" and x["status"] == "shown" for x in rows.values())
    total = sum(x["saving_base_usd"] for x in rows.values())
    assert total == pytest.approx(2276, abs=6)
    assert out["saving_low_usd"] <= total <= out["saving_high_usd"]
    assert out["depends_on_unseen_use_usd"] == pytest.approx(1440, abs=3)  # the two downgrades rest on use we cannot see
    assert "Moving from Claude Max to Claude Pro would save about $960 a month" in rows["Product"]["advice"]
    assert "Estimate" in rows["Product"]["advice"] and "not counted" in rows["Product"]["advice"]
    assert "A bigger plan (Claude Max)" in rows["Engineering"]["advice"]
    assert rows["Product"]["why"]


async def test_a_hidden_group_gets_no_advice_and_no_numbers(client, session):
    w = await world(client, session)
    await three_teams(client, session, w)
    base, org, g = w["base"], w["org"], w["groups"]
    small = (await client.post(base + "/tree/nodes", json={"name": "Tiny", "kind": "Team"})).json()["group_id"]
    pid = await plan_ids(client, org)
    acct = (await client.post(base + "/accounts", json={"name": "Tiny seats", "provider": "anthropic", "kind": "seat_group", "plan_id": pid["claude_max_5x"], "seats": 4})).json()["account_id"]
    await client.put(f"{base}/tree/nodes/{small}/plan", json={"account_id": acct, "seats": 4})
    await fill_group(session, org, small, 4, [500, 500, 500, 500], "tiny")
    # a group that someone joined recently is held too
    await session.execute(text("INSERT INTO org_events (event_id, org_id, action, detail) VALUES (gen_random_uuid(), :o, 'team_membership_changed', jsonb_build_object('team_id', cast(:t AS text)))"),
                          {"o": org, "t": g["Design"]})
    await session.commit()
    out = (await client.get(base + "/advisor")).json()
    rows = rows_by_name(out)
    for name, status in (("Tiny", "hidden_few"), ("Design", "hidden_hold")):
        row = rows[name]
        assert row["status"] == status and row["advice"] and "$" not in row["advice"] and row["why"] == []
        assert all(row[k] is None for k in ("cost_now_usd", "cost_then_usd", "saving_low_usd", "saving_base_usd", "saving_high_usd", "confidence"))
    assert "Fewer than 5" in rows["Tiny"]["advice"] and "last 7 days" in rows["Design"]["advice"]
    assert rows["Product"]["status"] == "shown" and rows["Product"]["saving_base_usd"] == pytest.approx(960, abs=3)
    assert "500" not in json.dumps({k: v for k, v in rows["Tiny"].items() if k != "group_id"})  # the random id may contain those digits
    # the what-if for a hidden group compares fees only and says so
    plan = pid["claude_pro"]
    wi = (await client.post(base + "/advisor/whatif", json={"choices": [{"group_id": small, "plan_id": plan}]})).json()
    assert wi["cost_now_usd"] == 400 and wi["cost_then_usd"] == 80 and any("only the fees are compared" in n for n in wi["notes"])


async def test_whatif_calculates_and_writes_nothing(client, session):
    w = await world(client, session)
    pid, _ = await three_teams(client, session, w)
    g = w["groups"]
    before = await counts(session)
    r = await client.post(w["base"] + "/advisor/whatif", json={"choices": [
        {"group_id": g["Product"], "plan_id": pid["claude_pro"]}, {"group_id": g["Engineering"], "plan_id": pid["claude_max_5x"]}]})
    assert r.status_code == 200
    out = r.json()
    assert out["label"] == "Estimate" and out["confidence"] == "medium"
    assert out["cost_now_usd"] == pytest.approx(1200 + 2836, abs=3) and out["cost_then_usd"] == pytest.approx(240 + 2000, abs=3)
    assert out["saving_low_usd"] <= 960 + 836 + 3 and out["saving_high_usd"] >= 960 + 836 - 3
    assert any("fits Product" in n for n in out["notes"]) and any("Estimate" in n for n in out["notes"])
    # a plan with no price is "type the price", never a made-up number
    bad = (await client.post(w["base"] + "/advisor/whatif", json={"choices": [{"group_id": g["Product"], "plan_id": pid["chatgpt_plus"]}]})).json()
    assert bad["cost_then_usd"] is None and any("no price" in n for n in bad["notes"])
    assert (await client.post(w["base"] + "/advisor/whatif", json={"choices": [{"group_id": g["Product"], "plan_id": pid["claude_pro"]},
                                                                               {"group_id": g["Product"], "plan_id": pid["claude_pro"]}]})).status_code == 422
    assert (await client.post(w["base"] + "/advisor/whatif", json={"choices": [{"group_id": g["Product"], "plan_id": "00000000-0000-0000-0000-000000000003"}]})).status_code == 404
    assert await counts(session) == before  # not one row written, not even an audit line


async def test_scenarios_save_list_delete_and_apply_changes_our_records_only(client, session):
    w = await world(client, session)
    pid, accts = await three_teams(client, session, w)
    base, g = w["base"], w["groups"]
    s = (await client.post(base + "/advisor/scenarios", json={"name": "Right-size", "choices": [
        {"group_id": g["Product"], "plan_id": pid["claude_pro"]}, {"group_id": g["Engineering"], "plan_id": pid["claude_max_5x"], "seats": 20}]})).json()
    assert s["name"] == "Right-size" and s["applied"] is False and len(s["choices"]) == 2
    assert [x["scenario_id"] for x in (await client.get(base + "/advisor/scenarios")).json()] == [s["scenario_id"]]
    before_runs = (await session.execute(text("SELECT count(*) FROM runs"))).scalar_one()
    applied = await client.post(f"{base}/advisor/scenarios/{s['scenario_id']}/apply")
    assert applied.status_code == 200 and applied.json()["applied_to"] == 2
    msg = applied.json()["message"]
    assert "real plan at the provider has not changed" in msg and "our own records" in msg
    assert vendor_names_in(msg, CATALOG_NAMES) == []
    by = {a["account_id"]: a for a in (await client.get(base + "/accounts")).json()}
    assert by[accts["Product"]]["plan_id"] == pid["claude_pro"] and by[accts["Engineering"]]["plan_id"] == pid["claude_max_5x"]
    assert by[accts["Design"]]["plan_id"] == pid["claude_max_5x"]  # untouched
    assert (await client.get(base + "/advisor/scenarios")).json()[0]["applied"] is True
    assert (await session.execute(text("SELECT count(*) FROM runs"))).scalar_one() == before_runs
    assert (await session.execute(text("SELECT count(*) FROM org_events WHERE action = 'scenario_applied'"))).scalar_one() == 1
    # Product is now on Pro, so the advice for it becomes "stay"
    rows = rows_by_name((await client.get(base + "/advisor")).json())
    assert rows["Product"]["saving_base_usd"] == 0 and rows["Product"]["cost_now_usd"] == 240
    again = (await client.post(f"{base}/advisor/scenarios/{s['scenario_id']}/apply")).json()
    assert again["applied_to"] == 0 and "nothing to change" in again["message"]
    assert (await client.delete(f"{base}/advisor/scenarios/{s['scenario_id']}")).status_code == 204
    assert (await client.delete(f"{base}/advisor/scenarios/{s['scenario_id']}")).status_code == 404
    assert (await client.get(base + "/advisor/scenarios")).json() == []
    await sign_in(client, "owner2@example.com")
    assert (await client.post(f"/v1/organisations/{w['org2']}/advisor/scenarios/{s['scenario_id']}/apply")).status_code == 404


async def test_apply_on_an_account_shared_by_two_groups_gives_that_group_its_own_account(client, session):
    w = await world(client, session)
    base, g = w["base"], w["groups"]
    pid = await plan_ids(client, w["org"])
    shared = (await client.post(base + "/accounts", json={"name": "Shared Max", "provider": "anthropic", "kind": "seat_group", "plan_id": pid["claude_max_5x"], "seats": 10})).json()["account_id"]
    for name in ("Product", "Design"):
        await client.put(f"{base}/tree/nodes/{g[name]}/plan", json={"account_id": shared, "seats": 5})
    s = (await client.post(base + "/advisor/scenarios", json={"name": "split", "choices": [{"group_id": g["Product"], "plan_id": pid["claude_pro"]}]})).json()
    assert (await client.post(f"{base}/advisor/scenarios/{s['scenario_id']}/apply")).json()["applied_to"] == 1
    accounts = {a["name"]: a for a in (await client.get(base + "/accounts")).json()}
    assert accounts["Shared Max"]["plan_id"] == pid["claude_max_5x"] and [x["group_id"] for x in accounts["Shared Max"]["seat_groups"]] == [g["Design"]]
    new = accounts["Shared Max (Claude Pro)"]
    assert new["plan_id"] == pid["claude_pro"] and [(x["group_id"], x["seats"]) for x in new["seat_groups"]] == [(g["Product"], 5)]


async def test_readings_turn_a_missing_limit_into_advice_and_are_kept(client, session):
    w = await world(client, session)
    pid, _ = await three_teams(client, session, w, typed=False)
    base, g = w["base"], w["groups"]
    rows = rows_by_name((await client.get(base + "/advisor")).json())
    assert "we need the size of the limit" in rows["Product"]["advice"] and rows["Product"]["cost_now_usd"] is None
    await sign_in(client, "member@example.com")
    assert (await client.post(base + "/advisor/readings", json={"group_id": g["Product"], "percent_used": 40})).status_code == 403
    await sign_in(client, "owner@example.com")
    assert (await client.post(base + "/advisor/readings", json={"group_id": g["Product"], "percent_used": 0})).status_code == 422
    from datetime import UTC, datetime, timedelta
    start = (datetime.now(UTC) - timedelta(days=28)).date().isoformat()
    for pct in (90, 85):
        r = await client.post(base + "/advisor/readings", json={"group_id": g["Product"], "percent_used": pct, "week_started": start})
        assert r.status_code == 201 and r.json()["percent_used"] == pct
    assert len((await client.get(f"{base}/advisor/readings?group_id={g['Product']}")).json()) == 2
    rows = rows_by_name((await client.get(base + "/advisor")).json())
    assert "we need the size of the limit" not in rows["Product"]["advice"]
    tomorrow = (datetime.now(UTC) + timedelta(days=2)).date().isoformat()
    assert (await client.post(base + "/advisor/readings", json={"group_id": g["Product"], "percent_used": 10, "week_started": tomorrow})).status_code == 422


async def test_snapshots_keep_advice_only_for_groups_that_may_be_shown(client, session):
    w = await world(client, session)
    await three_teams(client, session, w)
    base, org, g = w["base"], w["org"], w["groups"]
    saved = (await client.post(base + "/advisor/snapshots")).json()
    assert saved["saved"] == 3 and "Estimate" in saved["message"]
    snaps = (await client.get(base + "/advisor/snapshots")).json()
    by = {s["group_name"]: s for s in snaps}
    assert set(by) == {"Product", "Design", "Engineering"} and by["Product"]["recommended_plan"] == "Claude Pro" and by["Product"]["rule_version"] == "advisor-1"
    assert by["Product"]["saving_base_usd"] == pytest.approx(960, abs=3)
    await session.execute(text("INSERT INTO org_events (event_id, org_id, action, detail) VALUES (gen_random_uuid(), :o, 'team_membership_changed', jsonb_build_object('team_id', cast(:t AS text)))"),
                          {"o": org, "t": g["Design"]})
    await session.commit()
    assert "Design" not in {s["group_name"] for s in (await client.get(base + "/advisor/snapshots")).json()}  # held now: older numbers are not returned either
    await sign_in(client, "viewer@example.com")
    assert (await client.post(base + "/advisor/snapshots")).status_code == 403
    assert (await client.get(base + "/advisor/snapshots")).status_code == 200


async def test_a_plan_paid_up_for_a_year_says_wait_for_the_renewal(client, session):
    w = await world(client, session)
    _, accts = await three_teams(client, session, w)
    await client.patch(f"{w['base']}/accounts/{accts['Product']}", json={"billing_cadence": "annual", "renewal_date": "2999-01-01"})
    row = rows_by_name((await client.get(w["base"] + "/advisor")).json())["Product"]
    assert "paid up until 2999-01-01" in row["advice"] and row["why"][0].startswith("Your plan is paid up")


async def test_plan_names_pass_the_wording_guard_only_inside_advisor_text(client, session):
    w = await world(client, session)
    pid, _ = await three_teams(client, session, w)
    out = (await client.get(w["base"] + "/advisor")).json()
    texts = [r["advice"] for r in out["rows"]] + [x for r in out["rows"] for x in r["why"]]
    assert any("Claude Pro" in t for t in texts)
    for t in texts:
        assert vendor_names_in(t, CATALOG_NAMES) == []  # every name is one from the company's catalog
        assert "calibrat" not in t.lower() and "skew" not in t.lower() and "percentile" not in t.lower()
    assert vendor_names_in("You could move to Claude Max.", set()) == ["Claude Max"]  # the guard still rejects names outside advisor text
    errors = [(await client.post(w["base"] + "/accounts", json={"name": "S", "provider": "p", "kind": "seat_group"})).text,
              (await client.post(w["base"] + "/advisor/readings", json={"group_id": w["groups"]["Product"], "percent_used": 0})).text]
    assert all(vendor_names_in(e, set()) == [] for e in errors)  # route errors never name a plan
