"""After Small company mode starts the engine really uses 3 people, two-figure rounding, the 50 percent rule, whole weeks and a 14-day hold.
Before it starts (and after switching back) it uses 5 people. Real Postgres, made-up people."""

from datetime import UTC, datetime

import pytest
from sqlalchemy import text

from ._portal_helpers import add_people, age_events, sign_in, world

LAST_WEEK = datetime.now(UTC).weekday() + 3  # days ago that fall inside the last full calendar week


@pytest.fixture(autouse=True)
def _dev(monkeypatch):
    monkeypatch.setenv("DEV_LOGIN", "true")


async def turn_on_small(client, w, session):
    """The made-up people added by the helpers never accept the notice, so the owner uses one grace day and the day passes."""
    await sign_in(client, "owner@example.com")
    assert (await client.put(f"{w['base']}/privacy", json={"mode": "small", "grace_days": 1})).status_code == 200
    await session.execute(text("UPDATE org_privacy_changes SET created_at = now() - interval '2 days'"))
    await session.commit()
    await sign_in(client, "owner@example.com")
    assert (await client.get(f"{w['base']}/privacy")).json()["mode"] == "small"


async def figures(client, w, group, period):
    await sign_in(client, "owner@example.com")
    r = await client.get(f"{w['base']}/tree/nodes/{w['g'][group]}/analytics?period={period}")
    assert r.status_code == 200, r.text
    return r.json()["published"]


async def test_three_people_are_hidden_before_and_shown_rounded_after_the_hold(client, session):
    w = await world(client, session)
    await add_people(w, session, "Platform", 3, "pf", calls=41, cost=0.1, days_ago=LAST_WEEK)
    assert (await figures(client, w, "Platform", "30d"))["status"] == "hidden_few"  # 5 are needed before
    await turn_on_small(client, w, session)
    held = await figures(client, w, "Platform", "7d")
    assert held["status"] == "hidden_hold" and "14 days" in held["reason"]  # every group waits after the switch
    await age_events(session, days=8)
    assert (await figures(client, w, "Platform", "7d"))["status"] == "hidden_hold"  # 8 days is not enough: it is 14 now
    await age_events(session, days=7)
    shown = await figures(client, w, "Platform", "7d")
    assert shown["status"] == "shown"
    assert shown["figures"]["calls"] == 120  # 3 x 41 = 123, rounded to 2 significant figures
    assert shown["figures"]["cost_usd"] == pytest.approx(12.0)  # 12.3 rounded


async def test_free_date_ranges_are_refused_in_small_mode_but_fine_before(client, session):
    w = await world(client, session)
    await add_people(w, session, "Platform", 5, "pf", calls=2, cost=1.0, days_ago=LAST_WEEK)
    assert (await figures(client, w, "Platform", "30d"))["status"] == "shown"
    await turn_on_small(client, w, session)
    await sign_in(client, "owner@example.com")
    assert (await client.get(f"{w['base']}/tree/nodes/{w['g']['Platform']}/analytics?period=30d")).status_code == 422


async def test_one_person_over_half_hides_the_group_in_small_mode_but_not_before(client, session):
    w = await world(client, session)
    # shares of cost 6:2:1:1:1 = 54.5 percent for the biggest: under the 60 percent rule, over the 50 percent rule
    await add_people(w, session, "Platform", 5, "pf", calls=2, cost=1.0, weights=[6, 2, 1, 1, 1], days_ago=LAST_WEEK)
    assert (await figures(client, w, "Platform", "30d"))["status"] == "shown"
    await turn_on_small(client, w, session)
    await age_events(session, days=15)
    out = await figures(client, w, "Platform", "7d")
    assert out["status"] == "hidden_dominant" and out["figures"] is None


async def test_switching_back_needs_five_again_at_once_with_no_hold(client, session):
    w = await world(client, session)
    await add_people(w, session, "Platform", 3, "pf", calls=41, cost=0.1, days_ago=LAST_WEEK)
    await add_people(w, session, "Data", 5, "da", calls=2, cost=1.0, days_ago=LAST_WEEK)
    await turn_on_small(client, w, session)
    await age_events(session, days=15)
    assert (await figures(client, w, "Platform", "7d"))["status"] == "shown"
    await sign_in(client, "owner@example.com")
    assert (await client.put(f"{w['base']}/privacy", json={"mode": "protected"})).status_code == 200
    assert (await figures(client, w, "Platform", "30d"))["status"] == "hidden_few"
    data = await figures(client, w, "Data", "30d")
    assert data["status"] == "shown" and data["figures"]["calls"] == 10  # exact again, and no 7-day hold from the activation


async def test_the_hold_comes_from_the_switch_event_and_only_while_small_mode_is_on(client, session):
    w = await world(client, session)
    await add_people(w, session, "Data", 5, "da", calls=2, cost=1.0, days_ago=LAST_WEEK)
    await turn_on_small(client, w, session)
    assert await session.scalar(text("SELECT count(*) FROM org_events WHERE action = 'privacy_mode_activated'")) == 1
    assert (await figures(client, w, "Data", "7d"))["status"] == "hidden_hold"
