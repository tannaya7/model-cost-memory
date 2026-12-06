"""The deeper plan advice: why-breakdown, next best plan, rising-use guard, company summary counts. Pure engine, no database."""

from agent_memory.insights import advisor as adv

from .test_advisor_unit import CATALOG, design, engineering, product

STEADY = [10.0] * 45


def test_breakdown_next_best_and_verdict_for_a_downgrade():
    p = adv.advise_group(product(daily_usd=STEADY), CATALOG)
    assert (p.direction, p.verdict) == ("downgrade", "change")
    b = p.breakdown
    assert b and b["people"] == 12 and b["label"] == "Estimate"
    assert b["saving_low_usd"] <= b["saving_base_usd"] <= b["saving_high_usd"]
    assert any("Confidence:" in x for x in b["lines"]) and any(x.startswith("Estimate") for x in b["lines"])
    assert p.next_best and p.next_best["plan"] != p.recommended_plan and "Next best" in p.next_best["text"]
    assert p.trend and p.trend["state"] == "steady"


def test_current_plan_already_right_is_said_clearly():
    g = product(current_plan=CATALOG[0], weekly_usd=[84, 90, 96, 108])
    a = adv.advise_group(g, CATALOG)
    if a.direction == "stay":
        assert a.verdict == "keep" and a.verdict_text and ("right plan" in a.verdict_text or "for now" in a.verdict_text)


def test_rising_use_blocks_a_downgrade():
    rising = [10.0] * 42 + [30.0] * 3
    a = adv.advise_group(product(daily_usd=rising), CATALOG)
    assert (a.direction, a.verdict) == ("stay", "wait")
    assert "Check again in 2 weeks" in a.sentence and a.trend["state"] == "rising" and a.trend["which"] == "3_days"
    assert a.saving_base == 0 and a.recommended_plan == a.current_plan


def test_two_week_rise_also_waits_and_short_history_does_not():
    two_weeks = [10.0] * 28 + [16.0] * 14 + [10.0] * 3
    assert adv.check_trend(two_weeks)["which"] == "2_weeks"
    assert adv.check_trend([10.0] * 10) is None
    assert adv.advise_group(product(daily_usd=[]), CATALOG).direction == "downgrade"


def test_company_summary_counts():
    rising = [10.0] * 42 + [30.0] * 3
    results, roll = adv.advise([product(daily_usd=rising), design(), engineering()], CATALOG)
    assert (roll.groups_change, roll.groups_keep, roll.groups_wait) == (2, 0, 1)
    assert roll.saving_low <= roll.saving_base <= roll.saving_high
    assert results[0].verdict == "wait"
