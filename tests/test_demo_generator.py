"""The made-up company generator: same seed same data, the right shape, and every planted story is really in the
raw events (checked here with plain arithmetic, not with the real engines)."""

from __future__ import annotations

import json
import time
from collections import defaultdict
from datetime import date, timedelta

import pytest

from agent_memory.simulation.demo_company import (
    DAYS, MODEL_PRICES, build_demo_company, summary,
)

TODAY = date(2026, 12, 2)


@pytest.fixture(scope="module")
def dc():
    return build_demo_company(seed=11, today=TODAY)


def _monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


def _cost_by(dc, key):
    out = defaultdict(float)
    for e in dc.events:
        out[key(e)] += e["cost_usd"]
    return out


def test_same_seed_same_output_other_seed_different():
    a = build_demo_company(seed=5, today=TODAY)
    b = build_demo_company(seed=5, today=TODAY)
    c = build_demo_company(seed=6, today=TODAY)
    assert json.dumps(a.events) == json.dumps(b.events)
    assert [p["email"] for p in a.people] == [p["email"] for p in b.people]
    assert json.dumps(summary(a), sort_keys=True) == json.dumps(summary(b), sort_keys=True)
    assert json.dumps(a.events) != json.dumps(c.events)
    assert [p["name"] for p in a.people] != [p["name"] for p in c.people]


def test_shape(dc):
    assert len(dc.people) == 80
    deps = [n for n in dc.nodes if n["kind"] == "department"]
    assert len(deps) == 6
    assert {n["name"]: n["people_count"] for n in deps} == {
        "Engineering": 28, "Product": 12, "Design": 6, "Support": 14, "Sales": 12, "Data": 8}
    by_id = {n["id"]: n for n in dc.nodes}
    levels = set()
    for n in dc.nodes:
        depth, cur = 1, n
        while cur["parent_id"]:
            cur = by_id[cur["parent_id"]]
            depth += 1
        assert depth == n["level"] + 1
        levels.add(depth)
    assert max(levels) == 4
    assert by_id["company"]["people_count"] == 80
    # every parent's count equals its children's total
    for n in dc.nodes:
        kids = [k for k in dc.nodes if k["parent_id"] == n["id"]]
        if kids:
            assert n["people_count"] == sum(k["people_count"] for k in kids)
    under5 = [n for n in dc.nodes if n["level"] >= 2 and n["people_count"] < 5]
    assert len([n for n in under5 if n["kind"] == "group"]) >= 3
    assert len(dc.projects) == 10
    assert len(dc.accounts) >= 3
    assert {a["kind"] for a in dc.accounts} == {"pay_per_token", "seat_group"}
    assert all(p["email"].endswith("@example.invalid") for p in dc.people + dc.former_people)
    assert all(i["email"].endswith("@example.invalid") for i in dc.invites)
    assert len({p["email"] for p in dc.people}) == 80
    days = {e["day"] for e in dc.events}
    assert min(days) == (TODAY - timedelta(days=DAYS)).isoformat()
    assert max(days) == (TODAY - timedelta(days=1)).isoformat()
    assert len(days) == DAYS
    assert (date.fromisoformat(max(days)) - date.fromisoformat(min(days))).days + 1 == DAYS


def test_known_fees_and_models(dc):
    fees = {a["id"]: a["fee_per_seat_month_usd"] for a in dc.accounts}
    assert fees["a_product_max"] == 100 and fees["a_eng_pro"] == 20 and fees["a_sales_team"] == 25
    assert {e["model"] for e in dc.events} <= set(MODEL_PRICES)
    # only an example is claimed for the allowance
    for a in dc.accounts:
        if a["weekly_allowance_per_seat_usd_example"] is not None:
            assert "example" in a["allowance_note"]


def test_four_role_project(dc):
    pr = next(p for p in dc.projects if p["id"] == "pr_checkout")
    assert len(pr["roles"]) == 4 and pr["member_count"] >= 7


def test_values_are_sane(dc):
    for e in dc.events:
        for k in ("calls", "tool_calls", "tokens_in", "tokens_out", "cache_read_tokens", "cache_write_tokens"):
            assert 0 <= e[k] < 10**9
        assert e["calls"] > 0 and 0 < e["cost_usd"] < 5000
    assert 10_000 < len(dc.events) < 60_000
    assert all(a["seats"] >= 0 and (a["fee_per_seat_month_usd"] or 0) >= 0 for a in dc.accounts)
    person_ids = {p["id"] for p in dc.people} | {p["id"] for p in dc.former_people}
    assert {e["person_id"] for e in dc.events} <= person_ids
    assert {e["project_id"] for e in dc.events} <= {p["id"] for p in dc.projects}
    assert {e["account_id"] for e in dc.events} <= {a["id"] for a in dc.accounts}


def test_rhythm_and_role_mixes(dc):
    wd = defaultdict(float)
    for e in dc.events:
        wd[date.fromisoformat(e["day"]).weekday()] += e["cost_usd"]
    weekday_avg = sum(wd[i] for i in range(5)) / 5
    assert (wd[5] + wd[6]) / 2 < 0.25 * weekday_avg
    dept = {p["group_id"]: p["department_id"] for p in dc.people}
    mix = defaultdict(lambda: defaultdict(float))
    for e in dc.events:
        mix[dept[e["group_id"]]][e["model"]] += e["cost_usd"]
    premium = {"claude-opus-5-5", "claude-fable-5-2"}
    eng = mix["d_engineering"]
    assert sum(v for m, v in eng.items() if m in premium) / sum(eng.values()) > 0.3
    for d in ("d_product", "d_design"):
        assert sum(v for m, v in mix[d].items() if m not in premium) / sum(mix[d].values()) >= 0.8
    # agents and tool calls come from engineering
    tools = defaultdict(int)
    for e in dc.events:
        tools[dept[e["group_id"]]] += e["tool_calls"]
    assert tools["d_engineering"] > 0 and tools["d_product"] == 0 and tools["d_design"] == 0


def test_story_team_over_limit(dc):
    lim = next(x for x in dc.team_limits if x["team_id"] == "t_email_help")
    team_of = {p["group_id"]: p["team_id"] for p in dc.people}
    weekly = defaultdict(float)
    for e in dc.events:
        if team_of[e["group_id"]] == "t_email_help":
            weekly[_monday(date.fromisoformat(e["day"]))] += e["cost_usd"]
    last = sorted(w for w in weekly if w + timedelta(days=6) <= TODAY - timedelta(days=1))[-4:]
    assert len(last) == 4
    for w in last:
        assert weekly[w] / lim["size_usd"] >= 2.0


def test_story_plans_too_big_too_small_and_saving(dc):
    st = dc.stories
    big, small, sav = st["plan_too_big"], st["plan_too_small"], st["subscription_saving"]
    assert big["fee_per_month_usd"] == 1200
    assert big["api_equivalent_per_month_usd"] < 0.5 * big["fee_per_month_usd"]
    assert sav["api_equivalent_per_month_usd"] < 0.6 * sav["fee_per_month_usd"]
    # Engineering Pro seats: the average person is far above the example allowance and extra usage is recorded
    acc = next(a for a in dc.accounts if a["id"] == "a_eng_pro")
    per_seat_week = small["api_equivalent_per_month_usd"] / (52 / 12) / acc["seats"]
    assert per_seat_week > 1.5 * acc["weekly_allowance_per_seat_usd_example"]
    assert sum(x["usd"] for x in dc.extra_usage if x["account_id"] == "a_eng_pro") > 1000
    assert not [x for x in dc.extra_usage if x["account_id"] == "a_product_max"]


def test_story_spike(dc):
    spike = dc.stories["spike"]
    d = date.fromisoformat(spike["day"])
    assert d.weekday() == 1
    day_cost = _cost_by(dc, lambda e: (e["day"], e["group_id"]))
    typical = [v for (day, g), v in day_cost.items() if g == "g_mobile_crew" and day != spike["day"]
               and date.fromisoformat(day).weekday() < 5]
    assert day_cost[(spike["day"], "g_mobile_crew")] > 8 * (sum(typical) / len(typical))


def test_story_heavy_user_dominates_one_group_only(dc):
    person_group = {p["id"]: p["group_id"] for p in dc.people}
    per_person = _cost_by(dc, lambda e: e["person_id"])
    by_group = defaultdict(list)
    for pid, v in per_person.items():
        if pid in person_group:
            by_group[person_group[pid]].append(v)
    group_ids = {n["id"]: n for n in dc.nodes}
    shares = {g: max(v) / sum(v) for g, v in by_group.items() if group_ids[g]["people_count"] >= 5}
    assert shares[dc.stories["heavy_user_group"]["group_id"]] > 0.6
    others = {g: s for g, s in shares.items() if g != dc.stories["heavy_user_group"]["group_id"]}
    assert max(others.values()) < 0.6


def test_story_hidden_structures(dc):
    by_id = {n["id"]: n for n in dc.nodes}
    st = dc.stories
    h = st["hidden_child_in_shown_parent"]
    assert by_id[h["parent_id"]]["people_count"] >= 5 and by_id[h["hidden_child_id"]]["people_count"] < 5
    assert by_id[h["hidden_child_id"]]["parent_id"] == h["parent_id"]
    assert by_id[h["shown_sibling_id"]]["parent_id"] == h["parent_id"]
    assert by_id[h["shown_sibling_id"]]["people_count"] >= 5
    m = st["manager_department"]
    kids = [n for n in dc.nodes if n["parent_id"] == m["department_id"]]
    assert sum(1 for k in kids if k["people_count"] >= 5) >= 2
    assert sum(1 for k in kids if k["people_count"] < 5) == 1
    assert {k["id"] for k in kids if k["people_count"] < 5} == set(m["hidden_children"])
    assert len([g for g in st["hidden_groups"] if by_id[g]["kind"] == "group"]) >= 3


def test_story_savings_have_real_numbers(dc):
    sav = {s["id"]: s for s in dc.stories["savings"]}
    assert sav["sav_ticket_sorter"]["list_price_saving_per_30_days_usd"] > 100
    assert sav["sav_report_helper"]["list_price_saving_per_30_days_usd"] > 30
    # the premium model really is used for the short sorting job, and nothing else uses that project
    models = {e["model"] for e in dc.events if e["project_id"] == "pr_ticket_sorter"}
    assert models == {"claude-opus-5-5"}


def test_summary_is_private_and_plain(dc):
    info = summary(dc)
    text = json.dumps(info)
    assert not any(p["id"] in text for p in dc.people)
    assert not any(p["email"] in text or p["name"] in text for p in dc.people)
    assert "_spike_person" not in text and "@" not in text
    for n in dc.nodes:
        assert n["name"] and not any(w in n["name"].lower() for w in ("api", "tenant", "cohort", "org"))
    for p in dc.projects:
        assert "api" not in p["name"].lower().split()
    assert info["people"] == 80 and info["days"] == 90


def test_runs_fast():
    t = time.time()
    build_demo_company(seed=3, today=TODAY)
    assert time.time() - t < 20


def test_one_shown_team_is_higher_than_usual_over_its_last_three_days(dc):
    """The sample tells the spike story: Email help crew (6 people) with the same rule the portal uses."""
    from agent_memory.insights.portal_trends import judge

    per_day: dict[date, tuple[float, int]] = {}
    for e in dc.events:
        if e["group_id"] == "g_email_crew":
            d = date.fromisoformat(e["day"])
            old = per_day.get(d, (0.0, 0))
            per_day[d] = (old[0] + e["cost_usd"], old[1] + e["calls"])
    assert sum(1 for p in dc.people if p["group_id"] == "g_email_crew") >= 5
    verdict = judge(per_day, dc.last_day + timedelta(days=1))
    assert verdict.spike, (verdict.recent_daily, verdict.usual_daily)
    assert verdict.recent_daily >= 10 and verdict.recent_daily >= 2 * verdict.usual_daily

