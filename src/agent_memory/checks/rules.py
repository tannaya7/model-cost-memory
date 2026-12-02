"""Rule check on stored output: the server's copy of what the package does locally.

Used for the dashboard's sample tester, for tests, and as a fallback when a rule-checked call arrives with its (redacted) text
but no result from the package. The fallback is lower confidence: the stored text may have been redacted or capped, so it is
marked `SERVER_RULES`, never `CLIENT_RULES`. The rule logic itself is rules_eval.py, shared with the package.
"""

from __future__ import annotations

from typing import Any

from ..rules_eval import evaluate
from .base import CheckResult, Outcome, OutcomeChecker


class RulesChecker(OutcomeChecker):
    def __init__(self, rules: list[dict[str, Any]]) -> None:
        self._rules = rules

    def check(self, output: str | None, expected: dict[str, Any] | None = None) -> CheckResult:
        verdict = evaluate(self._rules, output)
        if verdict is None:
            return CheckResult(Outcome.UNKNOWN, "the rules could not be applied")
        passed, reasons = verdict
        return CheckResult(Outcome.PASS if passed else Outcome.FAIL, rules_reason(passed, reasons))


def rules_reason(passed: bool, reasons: list[str]) -> str:
    return "rules: passed" if passed else "rules: " + ",".join(reasons)
