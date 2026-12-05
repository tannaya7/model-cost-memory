"""Rule checks inside the package (rules_eval.py, rules_sync.py, the hook in autocapture.py): fakes only, no network.

Also copied into the small package (sdk/python/tests), where it runs against the generated modules."""

import json
import sys
import types
from pathlib import Path
from types import SimpleNamespace as NS

import httpx
import pytest

from agent_memory import autocapture as ac
from agent_memory.fingerprint import fingerprint
from agent_memory.rules_eval import evaluate
from agent_memory.rules_sync import RulesClient, was_cut_off


def _find_cases() -> Path:
    for parent in Path(__file__).resolve().parents:
        for candidate in (parent / "sdk" / "fixtures", parent / "fixtures"):
            if (candidate / "rules_cases.json").exists():
                return candidate / "rules_cases.json"
    raise FileNotFoundError("rules_cases.json")


CASES = json.loads(_find_cases().read_text(encoding="utf8"))["cases"]
SYSTEM = "You are an invoice reader."
GROUP = fingerprint(SYSTEM)
ENTRY = {"job": "read-invoices", "kind": "RULES", "check_version": 3, "rules": [{"type": "required_keys", "keys": ["total"]}]}
RULES = {"version": "v1", "by_job": {"read-invoices": ENTRY}, "by_group": {GROUP: ENTRY}}


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["name"])
def test_the_shared_rules_cases(case):
    got = evaluate(case["rules"], case["text"], truncated=case.get("truncated", False))
    if case["passed"] is None:
        assert got is None
    else:
        assert got == (case["passed"], case["reasons"])


def test_a_streamed_answer_cannot_tell_whether_it_was_cut_off():
    assert evaluate([{"type": "finish_ok"}], "x", truncated=None) is None
    assert evaluate([{"type": "non_empty"}], "x", truncated=None) == (True, [])


def test_the_cut_off_signal_for_each_provider_shape():
    assert was_cut_off({"stop_reason": "max_tokens"})
    assert was_cut_off(NS(choices=[NS(finish_reason="length")]))
    assert was_cut_off({"candidates": [{"finishReason": "MAX_TOKENS"}]})
    assert not was_cut_off(NS(choices=[NS(finish_reason="stop")]))
    assert not was_cut_off(None)


def api(body=RULES, status=200, fail=False):
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if fail:
            raise httpx.ConnectError("offline")
        return httpx.Response(status, json=body, headers={"etag": '"abc"'})

    return calls, httpx.MockTransport(handler)


def client_for(transport, **kw):
    return RulesClient("http://mcm.test/", "k", transport=transport, **kw)


def test_the_first_judge_returns_nothing_and_fetches_in_the_background_then_has_the_verdict():
    calls, transport = api()
    client = client_for(transport)
    assert client.judge("group", GROUP, '{"total": 1}') is None
    client.wait_idle()
    assert len(calls) == 1 and calls[0].url.path == "/v1/check-rules" and calls[0].url.params["groups"] == GROUP
    assert calls[0].headers["x-api-key"] == "k"
    assert client.judge("group", GROUP, '{"total": 1}') == {"passed": True, "reasons": [], "rules_version": "3"}
    assert client.judge("group", GROUP, '{"x": 1}') == {"passed": False, "reasons": ["missing_key:total"], "rules_version": "3"}
    assert client.judge("job", "read-invoices", "nope") == {"passed": False, "reasons": ["not_json"], "rules_version": "3"}
    assert len(calls) == 1


def test_an_unknown_group_is_asked_about_once_and_the_rules_refresh_after_five_minutes():
    calls, transport = api()
    now = [0.0]
    client = client_for(transport, now=lambda: now[0])
    other = "a" * 64
    client.judge("group", other, "x")
    client.wait_idle()
    now[0] = 20.0
    assert client.judge("group", other, "x") is None
    client.wait_idle()
    assert len(calls) == 1
    now[0] = 21.0
    client.judge("group", "b" * 64, "x")
    client.wait_idle()
    assert len(calls) == 2 and calls[1].url.params["groups"] == f"{other},{'b' * 64}"
    now[0] = 21.0 + 301
    client.judge("group", other, "x")
    client.wait_idle()
    assert len(calls) == 3


@pytest.mark.parametrize("make", [lambda: api(fail=True), lambda: api(status=500), lambda: api(body={"nonsense": True})])
def test_a_failed_fetch_or_odd_reply_leaves_the_run_unknown_and_raises_nothing(make):
    _, transport = make()
    client = client_for(transport)
    assert client.judge("group", GROUP, '{"total": 1}') is None
    client.wait_idle()
    assert client.judge("group", GROUP, '{"total": 1}') is None


def test_the_last_good_copy_is_kept_when_a_refresh_fails_and_the_etag_is_sent_back():
    mode = ["ok"]
    seen = []

    def handler(request):
        seen.append(request.headers.get("if-none-match"))
        if mode[0] == "fail":
            raise httpx.ConnectError("down")
        if mode[0] == "304":
            return httpx.Response(304)
        return httpx.Response(200, json=RULES, headers={"etag": '"v1"'})

    now = [0.0]
    client = client_for(httpx.MockTransport(handler), now=lambda: now[0])
    client.judge("group", GROUP, "x")
    client.wait_idle()
    for mode[0] in ("fail", "304"):
        now[0] += 400
        assert client.judge("group", GROUP, '{"total": 2}') == {"passed": True, "reasons": [], "rules_version": "3"}
        client.wait_idle()
    assert seen == [None, '"v1"', '"v1"']


def test_a_rule_this_package_does_not_know_sends_no_verdict():
    body = {**RULES, "by_group": {GROUP: {**ENTRY, "rules": [{"type": "sentiment"}]}}}
    _, transport = api(body)
    client = client_for(transport)
    client.judge("group", GROUP, "x")
    client.wait_idle()
    assert client.judge("group", GROUP, "x") is None


class Sink:
    def __init__(self):
        self.runs = []

    def submit(self, payload):
        self.runs.append(payload)
        return True


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    for key in ("TOKENHERON_API_URL", "TOKENHERON_API_KEY", "TOKENHERON_SEND_TEXT", "TOKENHERON_NORMALISE"):
        monkeypatch.delenv(key, raising=False)
        monkeypatch.delenv(key.replace("TOKENHERON_", "MCM_", 1), raising=False)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    saved = (ac._S.sender, ac._S.config, ac._S.rules)
    yield
    ac._S.sender, ac._S.config, ac._S.rules = saved
    ac._uninstall_http()
    for name in [n for n in sys.modules if n.split(".")[0] in ("openai", "anthropic", "google") and n in ac.TARGETS]:
        sys.modules.pop(name, None)


def fake_openai(text, finish="stop"):
    class Completions:
        def __init__(self):
            self._client = NS(base_url="https://api.openai.com/v1")

        def create(self, *, model, messages, stream=False, **kw):
            return NS(model="gpt-test-2026", usage=NS(prompt_tokens=10, completion_tokens=5),
                      choices=[NS(message=NS(content=text, tool_calls=None), finish_reason=finish)])

    module = types.ModuleType("openai.resources.chat.completions")
    module.Completions = Completions
    module.AsyncCompletions = type("AsyncCompletions", (), {})
    ac._patch_module("openai.resources.chat.completions", module)
    return module.Completions()


MESSAGES = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": "private words"}]


def test_end_to_end_the_verdict_is_sent_the_answer_text_is_not_and_a_cut_off_answer_fails_finish_ok():
    entry = {**ENTRY, "check_version": 2, "rules": [{"type": "json_valid"}, {"type": "finish_ok"}]}
    _, transport = api({**RULES, "by_group": {GROUP: entry}})
    rules = client_for(transport)
    sink = Sink()
    assert ac.instrument(api_key="k", sender=sink, rules=rules)
    call = lambda text, finish="stop": fake_openai(text, finish).create(model="m", messages=MESSAGES)  # noqa: E731
    call('{"secret_answer": 1}')
    rules.wait_idle()
    call('{"secret_answer": 1}')
    call('{"secret_answer": 1', "length")
    first, good, cut = sink.runs
    # a cold cache no longer leaves the first call unknown: the package fetches the rules (at most 1.5 s) before it records
    assert first["check_result"] == {"passed": True, "reasons": [], "rules_version": "2"}
    assert good["check_result"] == {"passed": True, "reasons": [], "rules_version": "2"}
    assert cut["check_result"] == {"passed": False, "reasons": ["not_json", "cut_off"], "rules_version": "2"}
    for run in sink.runs:
        assert "secret_answer" not in json.dumps(run)
        assert run["output"] == "[withheld]"


def test_rules_can_be_switched_off_and_a_sender_given_by_a_test_does_not_start_them():
    sink = Sink()
    assert ac.instrument(api_key="k", sender=sink)
    assert ac._S.rules is None
    assert ac.instrument(api_key="k", sender=sink, rules=False)
    assert ac._S.rules is None
