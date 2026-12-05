"""Group figures through the privacy engine: shown or hidden, small groups rolled up, one source dominating, holds, and the plain reasons.

Real Postgres, made-up data. The numbers on screen come only from the disclosure engine (insights/disclosure.py)."""

import pytest

from ._portal_helpers import add_company_project, add_people, age_events, hold, sign_in, world


@pytest.fixture(autouse=True)
def _dev(monkeypatch):
    monkeypatch.setenv("DEV_LOGIN", "true")


async def analytics(client, w, group, period="30d"):
    r = await client.get(f"{w['base']}/tree/nodes/{w['g'][group]}/analytics?period={period}")
    assert r.status_code == 200, r.text
    return r.json()


async def status_of(client, w, group):
    return (await analytics(client, w, group))["published"]["status"]


async def test_five_people_show_and_four_are_hidden_with_a_plain_reason_and_no_figures(client, session):
    w = await world(client, session)
    await add_people(w, session, "Platform", 5, "pf", calls=2, cost=1.0)
    await add_people(w, session, "Data", 4, "da", calls=2, cost=1.0)
    await sign_in(client, "owner@example.com")
    shown = await analytics(client, w, "Platform")
    assert shown["published"]["status"] == "shown" and shown["published"]["band"] == "min_or_more"
    assert shown["published"]["figures"]["calls"] == 10 and shown["published"]["figures"]["cost_usd"] == 10.0
    assert shown["published"]["series"]
    hidden = await analytics(client, w, "Data")
    pub = hidden["published"]
    assert pub["status"] == "hidden_few" and pub["figures"] is None and pub["series"] == [] and pub["band"] == "fewer_than_min"
    assert "fewer than 5 people" in pub["reason"] and "still counted in the company total" in pub["reason"]
    assert hidden["models"] == [] and hidden["limit_status"] is None


async def test_small_groups_roll_up_into_the_group_above_and_the_total_still_adds_up(client, session):
    w = await world(client, session)
    await add_people(w, session, "Platform", 2, "pf", calls=2, cost=1.0)
    await add_people(w, session, "Data", 2, "da", calls=2, cost=1.0)
    await add_people(w, session, "Tech", 3, "te", calls=2, cost=1.0)
    await sign_in(client, "owner@example.com")
    tech = await analytics(client, w, "Tech")
    assert tech["published"]["status"] == "shown" and tech["published"]["includes_small_groups"] is True
    assert tech["published"]["figures"]["calls"] == 14
    kids = {c["name"]: c["published"]["status"] for c in tech["children"]}
    assert kids == {"Platform": "hidden_few", "Data": "hidden_few"}
    assert all(c["published"]["figures"] is None for c in tech["children"])
    assert tech["other_small_groups"]["figures"]["calls"] == 14  # nothing below is shown, so everything is in "Other small groups"


async def test_one_person_making_most_of_a_figure_hides_it_instead_of_capping_it(client, session):
    w = await world(client, session)
    await add_people(w, session, "Platform", 5, "pf", calls=2, cost=1.0, weights=[18, 1, 1, 1, 1])
    await sign_in(client, "owner@example.com")
    out = await analytics(client, w, "Platform")
    assert out["published"]["status"] == "hidden_dominant" and out["published"]["figures"] is None
    assert "one or two people" in out["published"]["reason"]
    await add_people(w, session, "Sales", 5, "sa", calls=2, cost=1.0)
    assert await status_of(client, w, "Sales") == "shown"


async def test_a_join_hides_the_group_and_everything_above_it_until_the_quiet_days_pass(client, session):
    w = await world(client, session)
    await add_people(w, session, "Platform", 5, "pf")
    await add_people(w, session, "Data", 5, "da")
    await sign_in(client, "owner@example.com")
    assert await status_of(client, w, "Platform") == "shown"
    assert await status_of(client, w, "Tech") == "shown"
    await hold(session, w["org"], w["g"]["Platform"])
    pf = (await analytics(client, w, "Platform"))["published"]
    assert pf["status"] == "hidden_hold" and "joined, left or moved in the last 7 days" in pf["reason"]
    assert await status_of(client, w, "Tech") == "hidden_hold"
    assert await status_of(client, w, "Data") == "shown"  # the sibling is untouched
    await age_events(session)
    assert await status_of(client, w, "Platform") == "shown"


async def test_a_leave_and_a_join_in_the_same_week_cannot_cancel_each_other(client, session):
    w = await world(client, session)
    await add_people(w, session, "Platform", 5, "pf")
    await sign_in(client, "owner@example.com")
    await hold(session, w["org"], w["g"]["Platform"], age_days=3)  # someone left (the head count falls to 4) ...
    await hold(session, w["org"], w["g"]["Platform"], age_days=2)  # ... and someone joined (back to 5)
    assert await status_of(client, w, "Platform") == "hidden_hold"


async def test_moving_a_group_holds_the_old_and_the_new_chain(client, session):
    w = await world(client, session)
    for group, tag in (("Platform", "pf"), ("Data", "da"), ("Sales", "sa"), ("Design", "de")):
        await add_people(w, session, group, 5, tag)
    await sign_in(client, "owner@example.com")
    assert (await client.patch(f"{w['base']}/tree/nodes/{w['g']['Platform']}", json={"parent_id": w["g"]["Sales"]})).status_code == 200
    for group in ("Platform", "Tech", "Sales"):
        assert await status_of(client, w, group) == "hidden_hold", group
    assert await status_of(client, w, "Design") == "shown"


async def test_members_of_a_group_count_even_when_only_company_projects_carry_its_use(client, session):
    """Decision D6: for company projects the people counted are the members put in the group, not only those who counted themselves."""
    w = await world(client, session)
    await add_people(w, session, "Platform", 5, "pf", counting=False)
    for _ in range(3):  # three projects, none above 60 percent
        await add_company_project(w, session, "Platform", calls=3, cost=1.0)
    await sign_in(client, "owner@example.com")
    out = await analytics(client, w, "Platform")
    assert out["published"]["status"] == "shown" and out["published"]["figures"]["calls"] == 9


async def test_one_project_alone_is_a_single_source_and_is_hidden(client, session):
    w = await world(client, session)
    await add_people(w, session, "Platform", 5, "pf", counting=False)
    await add_company_project(w, session, "Platform", calls=9, cost=1.0)
    await sign_in(client, "owner@example.com")
    assert await status_of(client, w, "Platform") == "hidden_dominant"


async def test_models_need_five_calls_and_three_sources_or_they_join_other_small_groups(client, session):
    w = await world(client, session)
    await add_people(w, session, "Platform", 5, "pf", calls=2, model="big")
    await add_people(w, session, "Platform", 1, "px", calls=2, model="rare")
    await sign_in(client, "owner@example.com")
    out = await analytics(client, w, "Platform")
    names = [m["model"] for m in out["models"]]
    assert "big" in names and "rare" not in names and "Other small groups" in names
    assert abs(sum(m["share_of_calls"] for m in out["models"]) - 1) < 0.01


async def test_a_period_that_is_not_known_is_refused_in_plain_words(client, session):
    w = await world(client, session)
    await sign_in(client, "owner@example.com")
    r = await client.get(f"{w['base']}/home?period=5d")
    assert r.status_code == 422 and "Choose a period" in r.json()["detail"]
