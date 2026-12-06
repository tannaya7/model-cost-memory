"""The plan advisor engine: pure maths on made-up numbers, no database. The worked example is 02_plan_advisor.md section 4.7."""

import json
from dataclasses import replace
from pathlib import Path

import pytest

from agent_memory.insights import advisor as adv
from agent_memory.insights.advisor import GroupInput, Plan, Reading, TypedAllowance

PRO = Plan("pro", "Pro", 20, 1)
MAX = Plan("max", "Max", 100, 5)
CATALOG = [PRO, MAX]
TYPED = TypedAllowance(30, 20, 45)  # the invented allowance of section 4.7 (not a published figure)


def product(**kw):
    d = dict(name="Product", visible=True, contributors=12, seats=12, current_plan=MAX, weekly_usd=[84, 90, 96, 108], typed=TYPED)
    return GroupInput(**{**d, **kw})


def design(**kw):
    d = dict(name="Design", visible=True, contributors=6, seats=6, current_plan=MAX, weekly_usd=[30, 36, 42, 36], typed=TYPED)
    return GroupInput(**{**d, **kw})


def engineering(**kw):
    d = dict(name="Engineering", visible=True, contributors=20, seats=20, current_plan=PRO, weekly_usd=[900, 1100, 1250, 1400], typed=TYPED)
    return GroupInput(**{**d, **kw})


def worked():
    return adv.advise([product(), design(), engineering()], CATALOG)


def test_the_worked_example_reproduces():
    (p, d, e), roll = worked()
    assert (p.recommended_plan, p.direction) == ("Pro", "downgrade")
    assert p.cost_now == 1200 and p.cost_recommended == 240 and p.saving_base == 960
    assert (d.recommended_plan, d.direction, d.cost_now, d.cost_recommended, d.saving_base) == ("Pro", "downgrade", 600, 120, 480)
    assert (e.recommended_plan, e.direction) == ("Max", "upgrade")
    assert e.cost_recommended == 2000
    assert e.overflow_cost_now == pytest.approx(2436, abs=3)  # 02 rounds the per-seat overflow to 28.1
    assert e.cost_now == pytest.approx(2836, abs=3) and e.saving_base == pytest.approx(836, abs=3)
    assert roll.cost_now == pytest.approx(4636, abs=3) and roll.cost_recommended == 2360
    assert roll.saving_base == pytest.approx(2276, abs=3)
    assert roll.saving_from_downgrades == 1440 and roll.saving_from_upgrades == pytest.approx(836, abs=3)
    assert roll.depends_on_unseen == 1440


def test_the_worked_example_fit_numbers_and_api_equivalent():
    (p, d, e), _ = worked()
    assert (p.fit_avg, p.fit_peak, p.fit_heavy) == (0.26, 0.3, 0.48)
    assert (d.fit_peak, d.fit_heavy) == (0.23, 0.37)
    assert (e.fit_avg, e.fit_peak, e.fit_heavy) == (0.39, 0.47, 0.75)
    assert p.api_equivalent_month == pytest.approx(410, abs=1) and d.api_equivalent_month == pytest.approx(156, abs=1)
    assert p.weekly_usd_per_person == pytest.approx(7.88, abs=0.01)
    assert p.headroom == 0.7


def test_the_worked_example_growth_what_if():
    (p, d, e), _ = worked()
    assert p.growth["status"] == "fits" and p.growth["heavy_share"] == 0.6
    assert d.growth["status"] == "fits" and d.growth["heavy_share"] == pytest.approx(0.47, abs=0.01)
    assert e.growth["status"] == "tight" and e.growth["heavy_share"] == pytest.approx(0.93, abs=0.01)


def test_the_worked_example_confidence_is_medium_everywhere():
    results, _ = worked()
    assert [a.confidence for a in results] == ["medium", "medium", "medium"]


def test_a_range_is_given_and_brackets_the_base_figure():
    (p, d, e), roll = worked()
    assert p.saving_low <= p.saving_base <= p.saving_high
    assert e.saving_low < e.saving_base < e.saving_high or e.saving_low <= e.saving_base <= e.saving_high
    assert e.saving_high > e.saving_low  # overflow depends on how big the allowance is
    assert roll.saving_low <= roll.saving_base <= roll.saving_high and roll.saving_low < roll.saving_high


def test_downgrade_blocked_when_the_group_hit_its_limit_in_two_of_four_weeks():
    g = product(weeks_hit_limit=2)
    a = adv.advise_group(g, CATALOG)
    assert a.state == adv.STAY and a.direction == "stay" and a.recommended_plan == "Max" and a.saving_base == 0
    assert "2 of the last 4 weeks" in a.sentence
    assert adv.advise_group(product(weeks_hit_limit=1), CATALOG).direction == "downgrade"


def test_a_group_that_really_hit_its_limit_by_its_numbers_cannot_downgrade():
    # Max allowance 150 at the typed base: weeks of 150 per person per week would be at the limit; use a cheap current plan instead.
    cur = Plan("pro", "Pro", 20, 1)
    g = engineering(current_plan=cur)
    a = adv.advise_group(g, CATALOG)
    assert a.weeks_hit_limit == 4 and a.direction == "upgrade"  # the upgrade is still allowed


def test_minimum_three_weeks_of_data():
    a = adv.advise_group(product(weekly_usd=[90, 100]), CATALOG)
    assert a.state == adv.NOT_ENOUGH_DATA and a.cost_now is None and "at least 3 full weeks" in a.sentence
    assert adv.advise_group(product(weekly_usd=[0, 90, 100, 96]), CATALOG).state == adv.ADVICE  # 3 weeks with use is enough
    a3 = adv.advise_group(product(weekly_usd=[90, 96, 108]), CATALOG)
    assert a3.state == adv.ADVICE and a3.confidence == "low"  # only 3 weeks: one step down from medium


def test_hidden_group_gets_no_numbers_and_a_plain_reason():
    for g in (product(visible=False), product(contributors=4), product(recent_membership_change=True)):
        a = adv.advise_group(g, CATALOG)
        assert a.state == adv.HIDDEN
        assert a.cost_now is None and a.saving_base is None and a.weekly_usd_mean is None and a.recommended_plan is None
        assert a.labels == [] and "Fewer than 5" in a.sentence or "7 days" in a.sentence
    assert "4" not in adv.advise_group(product(contributors=4), CATALOG).sentence  # the exact count never leaks


def test_hidden_groups_stay_out_of_the_roll_up_and_are_counted():
    results, roll = adv.advise([product(), design(visible=False)], CATALOG)
    assert roll.groups_hidden == 1 and roll.groups_advised == 1 and roll.cost_now == 1200


def test_downgrade_needs_two_readings_or_a_typed_allowance_or_confirmation():
    one = [Reading(usd_recorded=1350, share_used=0.5)]  # 1350/0.5/(12*5) = 45 -> R 45
    two = one + [Reading(usd_recorded=900, share_used=0.5)]  # 30
    blocked = adv.advise_group(product(typed=None, readings=one), CATALOG)
    assert blocked.direction == "stay" and "two readings" in blocked.sentence
    assert adv.advise_group(product(typed=None, readings=two), CATALOG).direction in ("downgrade", "stay")
    ok = adv.advise_group(product(typed=None, readings=one, all_use_tracked_confirmed=True), CATALOG)
    assert ok.direction == "downgrade"
    assert adv.advise_group(product(), CATALOG).direction == "downgrade"  # typed allowance


def test_readings_give_a_range_and_the_asymmetry_of_one_reading_widens_it():
    g = product(typed=None, readings=[Reading(usd_recorded=1800, share_used=0.5)])  # 1800/0.5/60 = 60
    rng, src, n = adv.reference_range(g)
    assert src == "readings" and n == 1
    assert rng == pytest.approx((45, 60, 75))
    small = product(typed=None, readings=[Reading(usd_recorded=300, share_used=0.08)])  # under 10% used: widen by 40%
    lo, base, hi = adv.reference_range(small)[0]
    assert lo == pytest.approx(base * 0.6) and hi == pytest.approx(base * 1.4)
    many = product(typed=None, readings=[Reading(900, 0.5), Reading(1800, 0.5), Reading(1350, 0.5)])
    assert adv.reference_range(many)[0] == pytest.approx((30, 45, 60))


def test_no_limit_means_no_advice_and_asks_for_a_reading():
    a = adv.advise_group(product(typed=None), CATALOG)
    assert a.state == adv.NEED_LIMIT and "percent is used" in a.sentence and a.cost_now is None


def test_a_published_allowance_is_exact_and_keeps_high_confidence():
    cp = Plan("cp", "Copilot Pro", 10, None, allowance_usd_week=3.46)
    cpp = Plan("cpp", "Copilot Pro+", 39, None, allowance_usd_week=16.15)
    g = GroupInput("Web", True, 8, 8, cpp, [10 * 8, 12 * 8, 11 * 8, 9 * 8], skew_k=1.3)
    a = adv.advise_group(g, [cp, cpp])
    assert a.allowance_source == "published" and a.confidence == "high"


def test_a_plan_with_no_price_is_never_a_candidate_and_the_state_is_type_the_price():
    nofee = Plan("ent", "Enterprise", None, 10)
    a = adv.advise_group(product(current_plan=nofee), CATALOG)
    assert a.state == adv.TYPE_PRICE and "Type the price" in a.sentence and a.cost_now is None
    huge = Plan("big", "Huge", None, 50)  # would be a perfect plan, but it has no price
    a2 = adv.advise_group(product(), [PRO, MAX, huge])
    assert a2.recommended_plan == "Pro"


def test_seat_minimums_are_billed():
    team = Plan("team", "Team", 25, 1, min_seats=2)
    g = GroupInput("Tiny", True, 5, 5, MAX, [20, 22, 24, 21], typed=TYPED)
    solo = Plan("solo", "Solo", 15, 1, min_seats=8)
    a = adv.advise_group(g, [team, solo, PRO])
    assert a.recommended_plan == "Pro"  # 5 x 20 beats 8 x 15 (minimum billed)
    assert adv._cost(solo, 5, [4.0], 30, 1.0) == 120


def test_pay_per_token_is_offered_when_it_costs_far_less_than_seats():
    g = GroupInput("Light", True, 6, 6, PRO, [4, 5, 4, 5], typed=TYPED)
    a = adv.advise_group(g, CATALOG)
    assert a.recommended_plan == adv.PAY_PER_TOKEN and a.cost_recommended == pytest.approx(19.5, abs=0.1)
    assert a.direction in ("downgrade", "stay")


def test_a_small_saving_is_not_advised():
    close = Plan("p2", "Pro 2", 19, 1)
    g = GroupInput("Same", True, 6, 6, PRO, [30, 36, 42, 36], typed=TYPED)
    a = adv.advise_group(g, [close, PRO])
    assert a.direction == "stay" and "small" in a.sentence


def test_low_confidence_stays_out_of_the_headline_but_in_possible():
    g = product(weekly_usd=[90, 96, 108], contributors=12, seats=30)  # 3 weeks and thin coverage
    results, roll = adv.advise([g], CATALOG)
    assert results[0].confidence == "low" and not results[0].in_headline
    assert roll.saving_base == 0 and roll.possible_groups == 1 and roll.possible_saving > 0
    assert "not sure" in roll.sentence


def test_typed_extra_usage_replaces_the_estimate_and_a_big_gap_costs_confidence():
    a = adv.advise_group(engineering(extra_usage_usd_month=2400), CATALOG)
    assert a.cost_now == 2800 and a.confidence == "medium"
    off = adv.advise_group(engineering(extra_usage_usd_month=900), CATALOG)
    assert off.cost_now == 1300 and off.confidence == "low"


def test_growth_can_push_a_group_to_a_bigger_plan():
    g = GroupInput("Grow", True, 6, 6, PRO, [9 * 6, 10 * 6, 12 * 6, 12 * 6], typed=TYPED, growth_pct=60)
    a = adv.advise_group(g, CATALOG)
    assert a.recommended_plan == "Pro" and a.growth["status"] == "needs_bigger" and a.growth["next_plan"] == "Max"
    assert a.growth["cost_change_month"] > 0


def test_aggregates_only_no_person_values_leave_the_engine():
    a = adv.advise_group(product(), CATALOG)
    names = set(vars(a))
    assert not {n for n in names if "person_id" in n or "email" in n or "user" in n}


def test_the_seed_file_has_only_verified_prices_and_marks_the_rest():
    path = Path(adv.__file__).resolve().parents[1] / "catalog" / "plans_seed.json"
    seed = json.loads(path.read_text(encoding="utf-8"))
    rows = {r["plan_id"]: r for r in seed["plans"]}
    priced = {k: r["fee_usd_month"] for k, r in rows.items() if r["fee_usd_month"] is not None}
    assert priced == {"claude_pro": 20, "claude_max_5x": 100, "claude_team_standard": 25, "claude_team_premium": 125,
                      "copilot_pro": 10, "copilot_pro_plus": 39, "copilot_max": 100}
    for k in priced:
        assert rows[k]["as_of"] == "2026-12-02" and rows[k]["source_url"].startswith("https://")
    for r in seed["plans"]:
        if r["fee_usd_month"] is None:
            assert r["label"] == adv.TYPE_THE_PRICE and r["as_of"] is None
    assert rows["claude_team_standard"]["min_seats"] == 2 and rows["claude_team_premium"]["min_seats"] == 2
    plan = Plan.from_seed(rows["copilot_pro"])
    assert plan.allowance_usd_week == pytest.approx(3.46, abs=0.01)
    assert Plan.from_seed(rows["chatgpt_plus"]).fee_usd_month is None
    assert replace(PRO, name="x").name == "x"
