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


TOKEN_COUNT_SOURCE = "SERVER_TOKEN_COUNT"
TOKEN_COUNT_REASON = "judged from the answer's token count (lower confidence)"


def token_count_verdict(rules_config: dict[str, Any] | None, *, tokens_out: int | None, usage_shape: str | None,
                        tool_call_count: int | None) -> CheckResult | None:
    """A verdict for a task whose rules are ALL `non_empty`, decided from the answer's token count alone, so no answer text is read
    or stored. tokens_out > 0 means the answer was not empty; tokens_out == 0 with no tool calls means it was. Any other rule needs
    the text, so it returns None (the run keeps waiting for the package). None too when no usage was reported (a zero
    then means unknown, not empty). Lower confidence than the package's own check, and marked as such."""
    rules = (rules_config or {}).get("rules") if isinstance(rules_config, dict) else None
    if not isinstance(rules, list) or not rules or not all(isinstance(r, dict) and r.get("type") == "non_empty" for r in rules):
        return None
    if tokens_out is not None and tokens_out > 0:
        return CheckResult(Outcome.PASS, TOKEN_COUNT_REASON)
    if tokens_out == 0 and not tool_call_count and usage_shape not in (None, "none"):  # a zero is only "empty" when usage was reported
        return CheckResult(Outcome.FAIL, TOKEN_COUNT_REASON)
    return None
