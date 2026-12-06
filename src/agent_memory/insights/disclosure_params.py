"""The one place for the privacy numbers that decide what a company screen may show.

Two modes exist. "Protected groups" is the default and is locked: a figure needs 5 people behind it. "Small company mode" is
optional, set by the company owner only, and is stricter in every other way to make up for the lower minimum. Nothing else in the
code base should repeat these numbers; read them from here (the privacy notice text is checked against these constants).

Five (and three) are design choices, not legal or industry standards.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from fractions import Fraction

MIN_K_FLOOR = 3          # nobody may set the minimum below this, even in small company mode
PROTECTED, SMALL_COMPANY = "protected", "small_company"
DEFAULT_MODE = PROTECTED
NAME_OF_REMAINDER = "Other small groups"
NAME_OF_REMAINDER_CUT = "Other"


@dataclass(frozen=True)
class DisclosureParams:
    """Everything the disclosure engine needs to know about how strict to be.

    k: the fewest people a shown figure may describe.
    dominance_top1 / dominance_top2: a figure is hidden when one person, or the top two, make up more than this share of it.
    hold_days: how long a group stays hidden after someone joins, leaves, moves or flips the opt-in switch.
    weekly_buckets_only: figures exist only for whole calendar weeks (no free date ranges).
    round_sig: round shown figures to this many significant figures (None means exact).
    """

    mode: str
    k: int
    dominance_top1: Fraction
    dominance_top2: Fraction
    hold_days: int
    weekly_buckets_only: bool
    round_sig: int | None

    def __post_init__(self) -> None:
        if self.k < MIN_K_FLOOR:
            raise ValueError(f"the minimum group size can never be below {MIN_K_FLOOR}")


PROTECTED_PARAMS = DisclosureParams(PROTECTED, 5, Fraction(60, 100), Fraction(85, 100), 7, False, None)
SMALL_COMPANY_PARAMS = DisclosureParams(SMALL_COMPANY, 3, Fraction(50, 100), Fraction(80, 100), 14, True, 2)
DEFAULT_PARAMS = PROTECTED_PARAMS


def params_for(mode: str, k: int | None = None) -> DisclosureParams:
    """The settings for a mode. Protected mode is locked at its own minimum; small company mode accepts 3, 4 or 5."""
    if mode == PROTECTED:
        if k not in (None, PROTECTED_PARAMS.k):
            raise ValueError("protected mode is locked at its default minimum")
        return PROTECTED_PARAMS
    if mode == SMALL_COMPANY:
        if k is None:
            return SMALL_COMPANY_PARAMS
        if not MIN_K_FLOOR <= k <= PROTECTED_PARAMS.k:
            raise ValueError(f"small company mode accepts a minimum from {MIN_K_FLOOR} to {PROTECTED_PARAMS.k}")
        return replace(SMALL_COMPANY_PARAMS, k=k)
    raise ValueError(f"unknown privacy mode: {mode}")
