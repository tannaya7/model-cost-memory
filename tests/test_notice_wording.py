"""The privacy notice: its version, its numbers (from the one constants module) and its plain words."""

import re
from pathlib import Path

from agent_memory.auth import privacy, sizing
from agent_memory.insights import advisor, disclosure_params as params

ROOT = Path(__file__).resolve().parents[1]


def body() -> str:
    return " ".join(" ".join([s.heading, *s.body]) for s in privacy.notice_sections())


def test_the_version_is_notice_four_and_nothing_else_names_a_notice_version():
    assert privacy.NOTICE_VERSION == "company-notice-4"
    src = (ROOT / "src/agent_memory/auth/privacy.py").read_text(encoding="utf-8")
    assert src.count("company-notice-") == 1  # bumped exactly once, in one place


def test_the_minimum_group_size_has_one_home():
    assert privacy.MIN_GROUP == params.DEFAULT_PARAMS.k == sizing.MIN_GROUP == 5
    assert sizing.SUPPRESS_DAYS == params.DEFAULT_PARAMS.hold_days == privacy.HOLD_DAYS == 7
    for name in ("auth/sizing.py", "auth/privacy.py"):
        text = (ROOT / "src/agent_memory" / name).read_text(encoding="utf-8")
        assert not re.search(r"^MIN_GROUP\s*=\s*\d", text, re.M), name  # imported, not repeated
    assert "insights.disclosure_params" in (ROOT / "src/agent_memory/auth/privacy.py").read_text(encoding="utf-8").replace("/", ".")


def test_the_numbers_in_the_notice_are_the_constants():
    low = body()
    d = params.DEFAULT_PARAMS
    assert f"{d.k} or more people" in low and f"{d.hold_days} days" in low
    assert f"more than {int(d.dominance_top1 * 100)} in 100" in low and f"more than {int(d.dominance_top2 * 100)} in 100" in low
    s = params.SMALL_COMPANY_PARAMS
    assert f"groups of {s.k} or more" in low and f"held for {s.hold_days} days" in low and f"fewer than {params.MIN_K_FLOOR} people" in low


def test_it_says_what_the_new_rules_are_in_plain_words():
    low = body().lower()
    for must in ("usage by group and role", "small groups are never shown on their own", "other small groups",
                 "join command", "nobody sees figures for one person", "only you see your own numbers",
                 "recording key can read the stored text only when", "we do not call this anonymous", "design choice"):
        assert must in low, must
    assert "joins, leaves, moves" in low or "joins, leaves, moves or switches counting" in low


def test_it_uses_no_hard_words_and_makes_no_legal_claim():
    low = body().lower()
    for banned in ("k-anonymity", "suppress", "dominance", "closure", "node", "sku", "cogs", "p90", "otlp", "rollup", "cohort", "differencing"):
        assert banned not in low, banned
    assert not re.search(r"complian|gdpr|ccpa|hipaa|certified|legally|guarantee|we comply", low)
    left = low.replace("we do not call this anonymous", "").replace("keep them as anonymous group totals", "")
    assert "anonymous" not in left  # only ever said in order to deny it, or for the leaver's totals with nobody attached


def test_sentences_are_short_enough_to_read_easily():
    sentences = [x for x in re.split(r"(?<=[.!?])\s+", body()) if x.strip()]
    words = [len(x.split()) for x in sentences]
    assert sum(words) / len(words) < 24, sum(words) / len(words)


def test_the_advisor_uses_the_same_minimum():
    assert advisor.MIN_GROUP == privacy.MIN_GROUP
