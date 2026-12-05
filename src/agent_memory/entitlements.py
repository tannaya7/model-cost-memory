"""Which plan unlocks which feature: the one table to change. Roles (who may act) are a separate check in auth/permissions.py.

A project is on 'free' or 'pro'. Everything not listed here is available on every plan. No payments are handled here.
"""

from __future__ import annotations

from fastapi import Depends, HTTPException

from .auth.access import current_project
from .models import Project

PLANS = ("free", "pro")

FEATURES: dict[str, dict] = {
    "retest": {
        "plans": ("pro",),
        "label": "Trials on another model",
        "missing_text": "Trials are on the Pro plan. They let you run the same prompts on another model to check quality and cost before you switch.",
    },
    "plan_fee": {
        "plans": ("pro",),
        "label": "Real dollar cost from your plan fee",
        "missing_text": "Real dollar cost from your plan fee is on the Pro plan. Free shows token use and list price.",
    },
}


def has(plan: str | None, feature: str) -> bool:
    """True when `plan` includes `feature`. An unlisted feature is open to everyone; an unknown plan counts as free."""
    entry = FEATURES.get(feature)
    if entry is None:
        return True
    return (plan if plan in PLANS else "free") in entry["plans"]


def entitlements(plan: str | None) -> dict[str, bool]:
    return {key: has(plan, key) for key in FEATURES}


def missing(plan: str | None, feature: str) -> list[str]:
    return [] if has(plan, feature) else [FEATURES[feature]["missing_text"]]


def not_on_plan(plan: str | None, feature: str) -> HTTPException:
    shown = plan if plan in PLANS else "free"
    texts = missing(shown, feature)
    return HTTPException(403, {"error": "not_on_plan", "feature": feature, "plan": shown, "required_plan": FEATURES[feature]["plans"][0],
                               "missing": texts, "message": texts[0]})


def require_feature(feature: str):
    """A route dependency: 403 not_on_plan when the project's plan lacks `feature`. Runs after the role check in current_project."""
    async def check(project: Project = Depends(current_project)) -> Project:
        if not has(project.plan, feature):
            raise not_on_plan(project.plan, feature)
        return project
    return check
