"""The sample company tells its story on the company Home and Alerts pages, and the server (not the screens) decides who may read what.

Runs on the loaded sample company (Northwind Labs) through the three read-only sample sessions."""


import pytest

from agent_memory.auth import portal_demo
from agent_memory.insights import portal_story
from agent_memory.simulation.demo_loader import DEMO_ORG_ID
from tests.demo_support import SampleClient, company  # noqa: F401

ORG = str(DEMO_ORG_ID)
BASE = f"/v1/organisations/{ORG}"


@pytest.fixture(autouse=True)
def sample_on(monkeypatch):
    monkeypatch.setenv("DEMO_ORG_ID", ORG)
    monkeypatch.setenv("DEMO_ORG_IS_SYNTHETIC", "true")
    monkeypatch.setenv("DEV_LOGIN", "true")
    portal_demo.reset_demo_state()
    portal_story.clear_cache()
    yield
    portal_demo.reset_demo_state()
    portal_story.clear_cache()


@pytest.fixture
async def web(company):  # noqa: F811
    async with SampleClient(company["url"]) as client:
        yield client


async def as_persona(web, persona):
    portal_demo.REQUESTS.clear()
    web.cookies.clear()
    r = await web.post("/v1/demo/session", json={"persona": persona})
    assert r.status_code == 200, r.text


async def hidden_groups(web) -> dict[str, str]:
    """id -> name of every group the privacy engine does not show."""
    rows = (await web.get(f"{BASE}/advisor")).json()["rows"]
    out = {r["group_id"]: r["group_name"] for r in rows if r["status"] != "shown"}
    for g in (await web.get(f"{BASE}/tree")).json()["groups"]:
        if g.get("status") not in (None, "shown", "unknown"):
            out[g["group_id"]] = g["name"]
    return out


async def test_the_home_save_tile_has_a_figure_with_a_range_and_the_estimate_label(web):
    await as_persona(web, "admin")
    home = (await web.get(f"{BASE}/home")).json()
    tile = next(t for t in home["tiles"] if t["key"] == "save")
    assert tile["value"] is not None and tile["value"] > 0
    assert tile["low"] is not None and tile["high"] is not None and tile["low"] <= tile["value"] <= tile["high"]
    assert tile["tag"] == "Estimate" and tile["text"] is None
    assert "depends on use we cannot see" in (tile["note"] or "")
    adv = (await web.get(f"{BASE}/advisor")).json()  # the SAME roll-up the advisor page shows
    assert (adv["saving_low_usd"], adv["saving_high_usd"]) == (tile["low"], tile["high"])


async def test_alerts_are_built_from_real_aggregates_and_match_the_home_count(web):
    await as_persona(web, "admin")
    alerts = (await web.get(f"{BASE}/alerts")).json()["alerts"]
    kinds = {a["kind"] for a in alerts}
    assert len(alerts) >= 3
    assert {"over_weekly_limit", "plan_too_big", "spend_spike"} <= kinds
    for a in alerts:
        assert a["title"] and a["why"] and a["group_id"] and a["group_name"] and a["severity"] in ("act", "look")
    home = (await web.get(f"{BASE}/home")).json()
    assert home["alert_count"] == len(alerts)


async def test_no_alert_names_a_hidden_group(web):
    await as_persona(web, "admin")
    hidden = await hidden_groups(web)
    assert hidden, "the sample company has hidden groups"
    alerts = (await web.get(f"{BASE}/alerts")).json()["alerts"]
    assert alerts
    for a in alerts:
        assert a["group_id"] not in hidden, a
        assert a["group_name"] not in hidden.values(), a
        assert all(name not in " ".join([a["title"], a["why"], a["message"]]) for name in hidden.values() if name != "Outbound"), a


async def test_a_manager_sees_alerts_only_for_their_own_branch(web):
    await as_persona(web, "manager")
    mine = {g["group_id"] for g in (await web.get(f"{BASE}/tree")).json()["groups"]}
    alerts = (await web.get(f"{BASE}/alerts")).json()["alerts"]
    assert alerts and all(a["group_id"] in mine for a in alerts)
    await as_persona(web, "admin")
    everything = (await web.get(f"{BASE}/alerts")).json()["alerts"]
    assert len(everything) > len(alerts)
    await as_persona(web, "manager")
    tile = next(t for t in (await web.get(f"{BASE}/home")).json()["tiles"] if t["key"] == "save")
    assert tile["value"] is None and tile["text"]  # nothing visible to advise on in this branch: plain words, not null


async def test_an_employee_is_refused_the_alerts_and_the_home_page(web):
    await as_persona(web, "employee")
    for path in ("/alerts", "/home"):
        r = await web.get(BASE + path)
        assert r.status_code == 403 and r.json()["detail"], path


# ------------------------------------------------------------------ the server enforces what the screens hide (the sample lane)

EMPLOYEE_OPEN = ("/me", "/me/usage", "/me/team", "/privacy", "/notice", "/connect-line")
EMPLOYEE_REFUSED = ("/tree", "/advisor", "/accounts", "/members", "/overview", "/savings", "/breakdown", "/models/mix", "/alerts", "/home",
                    "/invites", "/advisor/scenarios", "/advisor/snapshots", "/managers", "/events", "/teams")
MANAGER_OPEN = ("/overview", "/savings", "/home", "/tree", "/breakdown", "/models/mix", "/alerts", "/members", "/invites", "/advisor", "/accounts", "/me", "/privacy", "/notifications")
MANAGER_REFUSED = ("/advisor/scenarios", "/managers", "/events", "/teams", "/rollups", "/breakdown/export.csv")
ADMIN_OPEN = ("/home", "/tree", "/breakdown", "/models/mix", "/alerts", "/members", "/invites", "/advisor", "/accounts", "/overview", "/managers", "/teams")


async def test_the_sample_persona_table(web):
    for persona, opened, refused in (("employee", EMPLOYEE_OPEN, EMPLOYEE_REFUSED), ("manager", MANAGER_OPEN, MANAGER_REFUSED), ("admin", ADMIN_OPEN, ())):
        await as_persona(web, persona)
        for path in opened:
            r = await web.get(BASE + path)
            assert r.status_code == 200, (persona, path, r.status_code, r.text[:120])
        for path in refused:
            r = await web.get(BASE + path)
            assert r.status_code in (403, 501), (persona, path, r.status_code)
            if r.status_code == 403:
                assert r.json()["detail"], (persona, path)


async def test_the_member_list_is_scoped_and_hides_addresses_below_admin(web):
    await as_persona(web, "admin")
    everyone = (await web.get(f"{BASE}/members")).json()
    assert len(everyone) > 20 and all(m["email"] for m in everyone)
    await as_persona(web, "manager")
    scoped = (await web.get(f"{BASE}/members")).json()
    assert 0 < len(scoped) < len(everyone)
    assert all(m["email"] is None for m in scoped)
    real_ids = {m["user_id"] for m in everyone}
    assert not ({m["user_id"] for m in scoped} & real_ids)  # a row key, never the person's own id
    mine = {g["group_id"] for g in (await web.get(f"{BASE}/tree")).json()["groups"]}
    assert all(m["team_id"] in mine for m in scoped)
    invites = (await web.get(f"{BASE}/invites")).json()
    assert all("@" not in i["email"] for i in invites)


async def test_a_manager_reads_the_advisor_of_their_branch_and_cannot_write(web):
    await as_persona(web, "manager")
    adv = (await web.get(f"{BASE}/advisor")).json()
    mine = {g["group_id"] for g in (await web.get(f"{BASE}/tree")).json()["groups"]}
    assert all(r["group_id"] in mine for r in adv["rows"]) and adv["saving_low_usd"] is None
    # writes (and the sample's own guard) never get through
    for method, path in (("post", "/advisor/snapshots"), ("post", "/accounts"), ("post", "/advisor/readings")):
        r = await web.request(method, BASE + path, json={})
        assert r.status_code == 403, (path, r.status_code)


async def test_a_manager_may_try_plans_only_for_groups_in_their_part(web):
    await as_persona(web, "manager")
    mine = (await web.get(f"{BASE}/advisor")).json()["rows"]
    assert (await web.post(f"{BASE}/advisor/whatif", json={"choices": []})).status_code == 200
    await as_persona(web, "admin")
    outside = next(r["group_id"] for r in (await web.get(f"{BASE}/advisor")).json()["rows"] if r["group_id"] not in {x["group_id"] for x in mine})
    plan = (await web.get("/v1/plans/catalog")).json()["plans"][0]["plan_id"]
    await as_persona(web, "manager")
    r = await web.post(f"{BASE}/advisor/whatif", json={"choices": [{"group_id": outside, "plan_id": plan}]})
    assert r.status_code == 404
