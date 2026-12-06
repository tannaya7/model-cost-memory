"""The daily trend per group (migration 0058) and the team spike flag: a group's last 3 days against its own usual 14, only for shown groups."""

from datetime import date, timedelta

import pytest

from agent_memory.auth import portal_demo
from agent_memory.insights import portal_story, portal_trends
from agent_memory.insights.portal_trends import Trend, judge
from agent_memory.simulation.demo_loader import DEMO_ORG_ID
from tests.demo_support import SampleClient, company  # noqa: F401
from tests.test_portal_story import as_persona, hidden_groups  # noqa: F401

TODAY = date(2026, 12, 6)
ORG = str(DEMO_ORG_ID)
BASE = f"/v1/organisations/{ORG}"


def series(usual: float, recent: float, usual_days: int = 14):
    out = {TODAY - timedelta(days=i): (usual, 10) for i in range(4, 4 + usual_days)}
    out.update({TODAY - timedelta(days=i): (recent, 30) for i in (1, 2, 3)})
    return out


def test_a_jump_to_twice_the_usual_and_over_the_floor_is_a_spike():
    t = judge(series(10.0, 25.0), TODAY)
    assert t.spike and "times" in (t.note or "") and "usual" in (t.note or "")
    assert len(t.points) == portal_trends.SHOW_DAYS and t.points[-1][0] == TODAY - timedelta(days=1)


def test_no_spike_when_the_jump_is_small_or_the_money_is_tiny_or_there_is_no_history():
    assert not judge(series(10.0, 15.0), TODAY).spike  # under twice the usual
    assert not judge(series(1.0, 5.0), TODAY).spike  # five times, but under the dollar floor
    assert not judge(series(10.0, 40.0, usual_days=3), TODAY).spike  # the usual rests on too few days
    assert judge({}, TODAY) == Trend(points=[(TODAY - timedelta(days=i), 0.0, 0) for i in range(portal_trends.SHOW_DAYS, 0, -1)])


@pytest.fixture(autouse=True)
def sample_on(monkeypatch):
    monkeypatch.setenv("DEMO_ORG_ID", ORG)
    monkeypatch.setenv("DEMO_ORG_IS_SYNTHETIC", "true")
    monkeypatch.setenv("DEV_LOGIN", "true")
    portal_demo.reset_demo_state()
    portal_story.clear_cache()
    portal_trends._TRIED.clear()  # an earlier test's empty try must not stop this one's first fill
    yield
    portal_demo.reset_demo_state()
    portal_story.clear_cache()


@pytest.fixture
async def web(company):  # noqa: F811
    async with SampleClient(company["url"]) as client:
        yield client


async def test_trends_appear_only_on_shown_groups(web):
    await as_persona(web, "admin")
    hidden = await hidden_groups(web)
    home = (await web.get(f"{BASE}/home")).json()
    shown = [g for g in home["by_group"] if g["published"]["status"] == "shown" and g["trend"]]
    assert shown and all(len(g["trend"]["points"]) == portal_trends.SHOW_DAYS for g in shown)
    for g in home["by_group"]:
        if g["published"]["status"] != "shown":
            assert g["trend"] is None
    for gid in hidden:
        body = (await web.get(f"{BASE}/tree/nodes/{gid}/analytics")).json()
        assert body["trend"] is None


async def test_a_spike_becomes_a_plain_alert_and_a_flag_for_shown_groups_only(web, monkeypatch):
    await as_persona(web, "admin")
    hidden = await hidden_groups(web)
    real = portal_trends.trends_for

    async def spiking(session, org_id, done, now=None):
        out = await real(session, org_id, done, now)
        for t in out.values():
            t.spike, t.note = True, "The last 3 days cost about $40 a day, about 4 times this group's usual $10 a day."
        return out

    monkeypatch.setattr(portal_trends, "trends_for", spiking)
    portal_story.clear_cache()
    alerts = (await web.get(f"{BASE}/alerts")).json()["alerts"]
    spikes = [a for a in alerts if a["kind"] == "team_spike"]
    assert spikes and all(a["group_id"] not in hidden and a["severity"] == "look" and a["title"] and a["why"] for a in spikes)
    assert len({a["group_id"] for a in spikes}) == len(spikes)
    home = (await web.get(f"{BASE}/home")).json()
    assert any(g["trend"] and g["trend"]["spike"] for g in home["by_group"])
    assert home["alert_count"] == len((await web.get(f"{BASE}/alerts")).json()["alerts"])
