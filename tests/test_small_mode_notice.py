"""The notice states, for whichever mode is on, the same numbers the engine uses: the minimum, the one-person rule, rounding, the hold."""

import pytest

from agent_memory.auth.privacy import MIN_GROUP, NOTICE_VERSION, notice_sections
from agent_memory.insights.disclosure_params import MIN_K_FLOOR, PROTECTED_PARAMS, SMALL_COMPANY_PARAMS


def text_of(**kw) -> str:
    return " ".join(" ".join([s.heading, *s.body]) for s in notice_sections(**kw))


def test_the_notice_version_is_still_four():
    assert NOTICE_VERSION == "company-notice-4"


def test_protected_notice_binds_to_the_protected_numbers():
    t = text_of()
    assert f"{PROTECTED_PARAMS.k} or more people must count" in t
    assert f"more than {int(PROTECTED_PARAMS.dominance_top1 * 100)} in 100" in t and f"{PROTECTED_PARAMS.hold_days} days" in t
    assert f"{MIN_GROUP} or more people" in t


@pytest.mark.parametrize("k", [3, 4, 5])
def test_small_mode_notice_states_the_minimum_the_rule_rounding_and_the_hold(k):
    p = SMALL_COMPANY_PARAMS
    t = text_of(mode="small", k=k)
    assert f"{k} or more people count toward it" in t
    assert f"{MIN_K_FLOOR} is the lowest it can ever be" in t
    assert f"rounded to {p.round_sig} significant figures" in t
    assert f"more than {int(p.dominance_top1 * 100)} in 100" in t and f"more than {int(p.dominance_top2 * 100)} in 100 for two together" in t
    assert f"held back for {p.hold_days} days" in t and "one calendar week at a time" in t
    assert "not a legal or industry standard" in t


def test_a_waiting_request_is_described_with_its_own_numbers_before_it_starts():
    p = SMALL_COMPANY_PARAMS
    t = text_of(mode="protected", pending_k=3)
    assert "Your company uses Protected groups" in t
    assert "asked to switch to Small company mode" in t and "groups of 3 or more" in t
    assert f"rounded to {p.round_sig} significant figures" in t and f"held back for {p.hold_days} days" in t
    assert "stricter settings stay in force" in t
