"""The plan advisor's words. Everyday words only, always 'Estimate', and plan names allowed here and nowhere else.

The repo's other advice text (auth/sizing.py) must never name a vendor plan or a price; test_sizing.py checks it for '$'. The advisor is
the one place the owner allowed plan names and prices (decision D3), and only names that exist in the organisation's plan catalog. The
allow-list below is that rule written down: a vendor plan name passes only when it is a name in the catalog the text was built from."""

import json
import re
from pathlib import Path

import pytest

from agent_memory.auth.sizing import CLOSING, sentence_for, verdict_for
from agent_memory.insights import advisor as adv
from agent_memory.insights.advisor import GroupInput, Plan, TypedAllowance

SEED = json.loads((Path(adv.__file__).resolve().parents[1] / "catalog" / "plans_seed.json").read_text(encoding="utf-8"))["plans"]
CATALOG_NAMES = {r["name"] for r in SEED}  # the organisation's catalog (the dated defaults here)
VENDOR_PLAN_NAMES = ("Claude Pro", "Claude Max", "Claude Team", "Claude Enterprise", "Copilot", "ChatGPT", "Google AI", "Cursor")
BANNED_JARGON = ("confidence interval", "quantile", "percentile", "calibrat", "p90", "p95", "skew", "standard deviation", "optimis", "optimiz")


def vendor_names_in(text: str, allowed: set[str]) -> list[str]:
    """Vendor plan names found in text that are not in the allow-list (the plan catalog)."""
    found = [n for n in VENDOR_PLAN_NAMES if n.lower() in text.lower()]
    return [n for n in found if not any(n.lower() in a.lower() and a in allowed and a in text for a in allowed)]


def has_price(text: str) -> bool:
    return bool(re.search(r"\$\s?\d", text))


PLANS = {r["plan_id"]: Plan.from_seed(r) for r in SEED}
PRO, MAX = PLANS["claude_pro"], PLANS["claude_max_5x"]
CATALOG = [PRO, MAX]
TYPED = TypedAllowance(30, 20, 45)


def groups():
    return [
        GroupInput("Product", True, 12, 12, MAX, [84, 90, 96, 108], typed=TYPED),
        GroupInput("Design", True, 6, 6, MAX, [30, 36, 42, 36], typed=TYPED),
        GroupInput("Engineering", True, 20, 20, PRO, [900, 1100, 1250, 1400], typed=TYPED),
    ]


def all_text() -> list[str]:
    results, roll = adv.advise(groups(), CATALOG)
    texts = [a.sentence for a in results] + [r for a in results for r in a.reasons] + [roll.sentence]
    g = groups()[0]
    texts += [adv.advise_group(GroupInput("X", False, 3, 3, MAX, [1, 2, 3]), CATALOG).sentence,
              adv.advise_group(GroupInput("X", True, 8, 8, MAX, [1, 2]), CATALOG).sentence,
              adv.advise_group(GroupInput("X", True, 8, 8, MAX, [9, 9, 9, 9]), CATALOG).sentence,
              adv.advise_group(GroupInput("X", True, 8, 8, PLANS["chatgpt_plus"], [9, 9, 9, 9]), CATALOG).sentence,
              adv.advise_group(GroupInput("X", True, 12, 12, MAX, [84, 90, 96, 108], typed=TYPED, weeks_hit_limit=3), CATALOG).sentence,
              adv.advise_group(GroupInput("X", True, g.contributors, 12, MAX, g.weekly_usd, readings=[adv.Reading(1350, 0.5)]),
                               CATALOG).sentence]
    return texts


def test_the_three_example_recommendations_have_the_agreed_shape():
    (p, d, e), _ = adv.advise(groups(), CATALOG)
    assert p.sentence.startswith(
        "Product: 12 people. Your last 4 weeks of recorded use were worth about $95 a week at list price, or $8 a week per person. "
        "Claude Max".replace("Claude Max", "Claude Pro") + " fits that with plenty of room: in your busiest week the average person used "
        "about 30 percent of a Claude Pro allowance, and the heaviest person we would expect about 50 percent. "
        "Moving from Claude Max to Claude Pro would save about $960 a month.")
    assert "If use grows by a quarter, Claude Pro still fits." in p.sentence
    assert d.sentence.startswith("Design: 6 people. Your last 4 weeks of recorded use were worth about $36 a week at list price, "
                                 "or $6 a week per person.")
    assert "Moving from Claude Max to Claude Pro would save about $480 a month." in d.sentence
    assert "Paying per token would cost about $160 a month for the same use, so seats still make sense." in d.sentence
    assert e.sentence.startswith("Engineering: 20 people. This team used about $1,160 a week at list price, $58 a week per person: "
                                 "about twice what one Claude Pro allowance covers. You are paying for the overflow as extra usage, "
                                 "about $2,440 a month on top of $400 in fees. A bigger plan (Claude Max) would cover your busiest week")
    assert "for $2,000 a month in total. That is about $840 a month less than today, and people would stop running into limits." in e.sentence
    assert "it gets tight (about 95 percent for the heaviest person)" in e.sentence
    for a in (p, d, e):
        assert "Confidence: medium." in a.sentence


def test_every_advice_says_estimate_and_what_was_not_seen():
    (p, d, e), roll = adv.advise(groups(), CATALOG)
    for a in (p, d, e):
        assert adv.LABEL_ESTIMATE in a.labels and "Estimate" in a.sentence
        assert "not counted" in a.sentence
    assert adv.LABEL_UNSEEN in p.labels and adv.LABEL_UNSEEN in d.labels and adv.LABEL_UNSEEN not in e.labels
    assert adv.LABEL_ESTIMATE == "Estimate" and adv.LABEL_UNSEEN == "depends on use we cannot see"
    assert "depends on use we cannot see" in roll.sentence and roll.sentence.endswith("Estimate.")


def test_the_basis_is_named_in_plain_words():
    readings = GroupInput("Product", True, 12, 12, MAX, [84, 90, 96, 108], readings=[adv.Reading(900, 0.5), adv.Reading(1000, 0.5)])
    a = adv.advise_group(readings, CATALOG)
    assert "your readings" in a.sentence


def test_hidden_group_wording_never_gives_the_count():
    a = adv.advise_group(GroupInput("Legal", True, 3, 3, MAX, [1, 2, 3, 4]), CATALOG)
    assert a.sentence.startswith("Legal: no advice for this group. Fewer than 5 people used AI here")
    assert "You can still try plans by hand." in a.sentence and "3" not in a.sentence
    b = adv.advise_group(GroupInput("Legal", True, 9, 9, MAX, [1, 2, 3, 4], recent_membership_change=True), CATALOG)
    assert "last 7 days" in b.sentence


def test_other_states_have_a_next_step_in_plain_words():
    few = adv.advise_group(GroupInput("A", True, 8, 8, MAX, [1, 2]), CATALOG).sentence
    assert "at least 3 full weeks" in few and "Come back next week." in few
    nolimit = adv.advise_group(GroupInput("A", True, 8, 8, MAX, [9, 9, 9, 9]), CATALOG).sentence
    assert "how much percent is used" in nolimit and "type it here" in nolimit
    noprice = adv.advise_group(GroupInput("A", True, 8, 8, PLANS["chatgpt_plus"], [9, 9, 9, 9]), CATALOG)
    assert noprice.state == adv.TYPE_PRICE and noprice.reasons == ["Price for ChatGPT Plus: type the price."]
    blocked = adv.advise_group(GroupInput("A", True, 12, 12, MAX, [84, 90, 96, 108], typed=TYPED, weeks_hit_limit=3), CATALOG).sentence
    assert "Stay on Claude Max for now." in blocked and "3 of the last 4 weeks" in blocked


def test_the_money_and_percent_helpers_round_like_a_guess():
    assert adv.money(94.5) == "$95" and adv.money(7.875) == "$8" and adv.money(2437.3) == "$2,440" and adv.money(-837.5) == "$840"
    assert adv.pct(0.48) == "50" and adv.pct(0.93) == "95" and adv.pct(0.02) == "under 5"


def test_no_jargon_anywhere_a_person_will_read():
    for t in all_text():
        low = t.lower()
        assert not [w for w in BANNED_JARGON if w in low], t
        assert "readings" in low or "reading" not in low or "calibrat" not in low


def test_sentences_are_short_enough_to_read_aloud():
    for t in all_text():
        for s in re.split(r"(?<=[.?!])\s+", t):
            assert len(s.split()) <= 45, s


def test_plan_names_are_allowed_inside_the_advisor_wording_from_the_catalog():
    (p, _d, e), roll = adv.advise(groups(), CATALOG)
    assert "Claude Pro" in p.sentence and "Claude Max" in p.sentence and "$" in p.sentence
    for t in (p.sentence, e.sentence, roll.sentence):
        assert vendor_names_in(t, CATALOG_NAMES) == []


def test_a_plan_name_is_still_rejected_outside_the_allow_list():
    # Same text, but the organisation's catalog does not hold these names: the guard rejects it.
    (p, _d, _e), _ = adv.advise(groups(), CATALOG)
    assert set(vendor_names_in(p.sentence, {"Starter"})) >= {"Claude Pro", "Claude Max"}
    # A plan the catalog does not hold is rejected even when another vendor name is allowed.
    assert vendor_names_in("Move to Copilot Max today.", {"Claude Pro"}) == ["Copilot"]
    # The plan-size sentences from auth/sizing.py keep the strict rule: no vendor plan name and no price, ever.
    for v in (verdict_for([0.95] * 4), verdict_for([0.05] * 4), verdict_for([0.5] * 4), verdict_for([])):
        s = sentence_for("Design", v)
        assert not [n for n in VENDOR_PLAN_NAMES if n.lower() in s.lower()] and not has_price(s)
        assert CLOSING.strip() in s or "not enough data" in s
    assert vendor_names_in("Switch to Claude Pro", set()) == ["Claude Pro"]


def test_prices_in_wording_come_only_from_numbers_given_never_invented():
    nofee = adv.advise_group(GroupInput("A", True, 8, 8, PLANS["chatgpt_plus"], [9, 9, 9, 9]), CATALOG)
    assert not has_price(nofee.sentence)
    unpriced_candidates = [PLANS["chatgpt_plus"], PLANS["cursor"], PLANS["claude_enterprise"]]
    a = adv.advise_group(groups()[0], CATALOG + unpriced_candidates)
    assert a.recommended_plan == "Claude Pro" and "ChatGPT" not in a.sentence and "Cursor" not in a.sentence


@pytest.mark.parametrize("name", ["Product", "Design", "Engineering"])
def test_nothing_blames_a_person(name):
    results, _ = adv.advise(groups(), CATALOG)
    text = next(a.sentence for a in results if a.name == name).lower()
    assert not [w for w in ("wasted", "overspending", "waste", "blame", "careless") if w in text]
