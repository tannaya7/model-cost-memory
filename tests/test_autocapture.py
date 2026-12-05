"""Zero-code recording (autocapture.py, fingerprint.py, recorder_config.py): fakes only, no network and no real provider SDK.

The fake SDK modules carry the real class and method names, the wrapper is applied exactly as the import hook would, and every
run goes to a sink or an httpx MockTransport. This file is also copied into the small package (sdk/python/tests)."""

import asyncio
import json
import logging
import sys
import time
import types
from pathlib import Path
from types import SimpleNamespace as NS

import httpx
import pytest

from agent_memory import autocapture as ac
from agent_memory.fingerprint import fingerprint, normalise, system_text
from agent_memory.recorder import RunRecorder
from agent_memory.recorder_config import load_config

SYSTEM = "You are an invoice reader. Today is 2026-11-22."


def _find_cases() -> Path:
    for parent in Path(__file__).resolve().parents:
        for candidate in (parent / "sdk" / "fixtures", parent / "fixtures"):
            if (candidate / "fingerprint_cases.json").exists():
                return candidate / "fingerprint_cases.json"
    raise FileNotFoundError("fingerprint_cases.json")


CASES = json.loads(_find_cases().read_text(encoding="utf8"))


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
        monkeypatch.delenv(key.replace("TOKENHERON_", "MCM_", 1), raising=False)  # the older names still count, and a .env loaded by another test can set them
    monkeypatch.chdir(tmp_path)  # no ./.tokenheron/config from the repo folder
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    saved = (ac._S.sender, ac._S.config)
    yield
    ac._S.sender, ac._S.config = saved
    ac._uninstall_http()
    for name in [n for n in sys.modules if n.split(".")[0] in ("openai", "anthropic", "google") and n in ac.TARGETS]:
        sys.modules.pop(name, None)


@pytest.fixture
def sink():
    s = Sink()
    assert ac.instrument(api_key="test-key", sender=s)
    return s


def openai_response(**over):
    base = dict(model="gpt-test-2026", usage=NS(prompt_tokens=1000, completion_tokens=90, prompt_tokens_details=NS(cached_tokens=400)),
                choices=[NS(message=NS(content="answer for jane@example.com", tool_calls=None))])
    base.update(over)
    return NS(**base)


def fake_openai(create=None, async_create=None):
    class Completions:
        def __init__(self):
            self._client = NS(base_url="https://api.openai.com/v1")

        def create(self, *, model, messages, stream=False, **kw):
            return create(model=model, messages=messages, stream=stream, **kw) if create else openai_response()

    class AsyncCompletions:
        def __init__(self):
            self._client = NS(base_url="https://api.openai.com/v1")

        async def create(self, *, model, messages, stream=False, **kw):
            return await async_create(model=model, messages=messages, stream=stream, **kw) if async_create else openai_response()

    module = types.ModuleType("openai.resources.chat.completions")
    module.Completions, module.AsyncCompletions = Completions, AsyncCompletions
    assert ac._patch_module("openai.resources.chat.completions", module) == 2
    return module


MESSAGES = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": "secret user words"}]


# ----------------------------------------------------------------------------- fingerprint

@pytest.mark.parametrize("case", CASES["cases"], ids=lambda c: c["name"])
def test_fingerprint_matches_the_shared_cases(case):
    mode = case.get("mode", "full")
    assert fingerprint(case["input"], mode) == case["sha256"]
    if case["sha256"] is not None:
        assert normalise(case["input"], mode) == case["normalised"]


def test_the_shared_cases_say_which_texts_share_a_key_and_which_do_not():
    by = {c["name"]: c["sha256"] for c in CASES["cases"]}
    assert len(by) >= 12
    for a, b in CASES["same_key"]:
        assert by[a] == by[b], (a, b)
    for a, b in CASES["different_key"]:
        assert by[a] != by[b], (a, b)


def test_system_text_is_read_per_provider_and_never_from_user_messages():
    assert system_text("anthropic", {"system": [{"type": "text", "text": "A"}, {"type": "text", "text": "B"}], "messages": [{"role": "user", "content": "u"}]}) == "A\nB"
    assert system_text("openai_chat", {"messages": [{"role": "developer", "content": "D"}, {"role": "user", "content": "u"}]}) == "D"
    assert system_text("openai_responses", {"instructions": "I", "input": [{"role": "system", "content": "S"}, {"role": "user", "content": "u"}]}) == "I\nS"
    assert system_text("gemini", {"config": {"system_instruction": "G"}, "contents": "u"}) == "G"
    assert system_text("gemini", {"config": NS(system_instruction=NS(parts=[NS(text="P")])), "contents": "u"}) == "P"
    assert system_text("openai_chat", {"messages": [{"role": "user", "content": "only user"}]}) is None


# ----------------------------------------------------------------------------- calls

def test_call_site_is_a_relative_file_and_function_without_a_line_number(sink):
    module = fake_openai()
    module.Completions().create(model="m", messages=MESSAGES)
    site = sink.runs[0]["call_site"]
    assert site.endswith("test_autocapture.py:test_call_site_is_a_relative_file_and_function_without_a_line_number"), site
    assert not Path(site.split(":")[0]).is_absolute()
    assert ac.call_site() is not None  # cached, and the same answer again
    assert ac._site_cache


def test_a_call_is_recorded_with_group_key_call_site_and_no_end_user_text(sink):
    module = fake_openai()
    result = module.Completions().create(model="gpt-test", messages=MESSAGES)
    assert result.model == "gpt-test-2026"
    (run,) = sink.runs
    assert run["group_key"] == fingerprint(SYSTEM)
    assert len(run["group_key"]) == 64
    assert "job" not in run
    assert run["provider"] == "openai" and run["model"] == "gpt-test" and run["model_version"] == "gpt-test-2026"
    assert (run["tokens_in"], run["tokens_out"], run["cache_read_tokens"]) == (600, 90, 400)
    assert run["prompt"] == "[instruction fingerprint only]" and run["output"] == "[withheld]"
    assert "secret user words" not in json.dumps(run) and "jane@example" not in json.dumps(run)


def test_end_user_text_is_sent_only_with_send_text_and_then_redacted():
    s = Sink()
    assert ac.instrument(api_key="k", sender=s, send_text=True)
    fake_openai().Completions().create(model="m", messages=[{"role": "system", "content": SYSTEM}, {"role": "user", "content": "mail bob@example.com"}])
    assert s.runs[0]["prompt"] == "mail [email]"
    assert s.runs[0]["output"] == "answer for [email]"
    assert "invoice reader" not in json.dumps(s.runs[0])


def test_without_system_text_the_group_comes_from_the_call_site_and_no_job_is_guessed(sink):
    fake_openai().Completions().create(model="m", messages=[{"role": "user", "content": "hi"}])
    run = sink.runs[0]
    assert len(run["group_key"]) == 64 and "job" not in run


def test_async_calls_are_recorded(sink):
    module = fake_openai()
    result = asyncio.run(module.AsyncCompletions().create(model="m", messages=MESSAGES))
    assert result.model == "gpt-test-2026"
    assert sink.runs[0]["group_key"] == fingerprint(SYSTEM)


def test_a_provider_error_passes_through_unchanged_and_nothing_is_recorded(sink):
    boom = RuntimeError("429 from provider")

    def create(**kw):
        raise boom

    module = fake_openai(create=create)
    with pytest.raises(RuntimeError) as caught:
        module.Completions().create(model="m", messages=MESSAGES)
    assert caught.value is boom
    assert sink.runs == []

    async def async_create(**kw):
        raise boom

    module = fake_openai(async_create=async_create)
    with pytest.raises(RuntimeError) as caught:
        asyncio.run(module.AsyncCompletions().create(model="m", messages=MESSAGES))
    assert caught.value is boom and sink.runs == []


def test_patching_twice_records_each_call_once(sink):
    module = fake_openai()
    assert ac._patch_module("openai.resources.chat.completions", module) == 0
    assert ac.instrument(api_key="k", sender=sink)
    module.Completions().create(model="m", messages=MESSAGES)
    assert len(sink.runs) == 1


def test_a_broken_sender_never_affects_the_app(sink):
    class Broken:
        def submit(self, payload):
            raise RuntimeError("sender exploded")

    module = fake_openai()
    ac._S.sender = Broken()
    assert module.Completions().create(model="m", messages=MESSAGES).model == "gpt-test-2026"
    assert asyncio.run(module.AsyncCompletions().create(model="m", messages=MESSAGES)).model == "gpt-test-2026"


def test_a_response_that_cannot_be_read_is_still_returned(sink):
    weird = object()
    module = fake_openai(create=lambda **kw: weird)
    assert module.Completions().create(model="m", messages=MESSAGES) is weird


# ----------------------------------------------------------------------------- streams

CHUNKS = [NS(model="gpt-s", usage=None, choices=[NS(delta=NS(content="hello "))]), NS(model="gpt-s", usage=None, choices=[NS(delta=NS(content="world"))])]


class FakeStream:
    def __init__(self, chunks):
        self.chunks, self.closed = chunks, False
        self.response = "raw"

    def __iter__(self):
        return iter(self.chunks)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.closed = True

    def close(self):
        self.closed = True


class FakeAsyncStream:
    def __init__(self, chunks):
        self.chunks = chunks

    def __aiter__(self):
        async def gen():
            for chunk in self.chunks:
                yield chunk
        return gen()


def test_an_openai_stream_without_usage_is_passed_through_and_marked_estimated(sink):
    original = FakeStream(CHUNKS)
    module = fake_openai(create=lambda **kw: original)
    stream = module.Completions().create(model="gpt-s", messages=MESSAGES, stream=True)
    assert stream.response == "raw"  # other attributes are delegated
    assert list(stream) == CHUNKS  # the same chunks, in order
    (run,) = sink.runs
    assert run["usage_shape"] == "none"
    assert run["tokens_out"] == len("hello world") // 4 and run["tokens_in"] > 0
    assert run["group_key"] == fingerprint(SYSTEM)


def test_an_openai_stream_that_reports_usage_is_recorded_with_it_and_works_as_a_context_manager(sink):
    chunks = CHUNKS + [NS(model="gpt-s", choices=[], usage=NS(prompt_tokens=50, completion_tokens=7))]
    original = FakeStream(chunks)
    module = fake_openai(create=lambda **kw: original)
    with module.Completions().create(model="gpt-s", messages=MESSAGES, stream=True) as stream:
        assert [c for c in stream] == chunks
    assert original.closed
    (run,) = sink.runs
    assert (run["usage_shape"], run["tokens_in"], run["tokens_out"]) == ("openai_chat", 50, 7)


def test_an_async_anthropic_stream_merges_start_and_delta_usage(sink):
    events = [
        NS(type="message_start", message=NS(model="claude-test", usage={"input_tokens": 20, "cache_read_input_tokens": 5, "output_tokens": 1})),
        NS(type="content_block_delta", delta=NS(type="text_delta", text="hi")),
        NS(type="message_delta", usage={"output_tokens": 33, "input_tokens": None}),
    ]

    class AsyncMessages:
        async def create(self, *, model, messages, system=None, stream=False, **kw):
            return FakeAsyncStream(events)

        def stream(self, **kw):
            raise AssertionError("not used here")

    module = types.ModuleType("anthropic.resources.messages.messages")
    module.AsyncMessages = AsyncMessages
    ac._patch_module("anthropic.resources.messages.messages", module)

    async def run():
        stream = await AsyncMessages().create(model="claude-test", system=SYSTEM, messages=[], stream=True)
        return [e async for e in stream]

    assert asyncio.run(run()) == events
    (record,) = sink.runs
    assert record["provider"] == "anthropic" and record["group_key"] == fingerprint(SYSTEM)
    assert (record["tokens_in"], record["tokens_out"], record["cache_read_tokens"], record["model_version"]) == (20, 33, 5, "claude-test")


def test_an_anthropic_messages_stream_manager_is_recorded_on_exit_and_hands_back_the_real_stream(sink):
    snapshot = NS(model="claude-test", usage={"input_tokens": 9, "output_tokens": 4}, content=[NS(type="text", text="ok")])
    real = NS(current_message_snapshot=snapshot, text_stream=iter(["o", "k"]))

    class Manager:
        def __enter__(self):
            return real

        def __exit__(self, *exc):
            return False

    class Messages:
        def create(self, **kw):
            raise AssertionError("not used here")

        def stream(self, **kw):
            return Manager()

    module = types.ModuleType("anthropic.resources.messages.messages")
    module.Messages = Messages
    ac._patch_module("anthropic.resources.messages.messages", module)
    with Messages().stream(model="claude-test", system=SYSTEM, messages=[]) as stream:
        assert stream is real
        assert "".join(stream.text_stream) == "ok"
    (run,) = sink.runs
    assert (run["tokens_in"], run["tokens_out"]) == (9, 4)


def test_gemini_calls_and_streams_use_usage_metadata_with_thoughts_added_to_output(sink):
    usage = NS(prompt_token_count=100, cached_content_token_count=30, candidates_token_count=12, thoughts_token_count=8)
    response = NS(usage_metadata=usage, candidates=[NS(content=NS(parts=[NS(text="a")]))], model_version="gemini-test-001")

    class Models:
        def generate_content(self, *, model, contents, config=None):
            return response

        def generate_content_stream(self, *, model, contents, config=None):
            return iter([NS(usage_metadata=None, candidates=[]), response])

    class AsyncModels:
        async def generate_content(self, *, model, contents, config=None):
            return NS(usage_metadata=usage, candidates=[])

        async def generate_content_stream(self, *, model, contents, config=None):
            return FakeAsyncStream([response])

    module = types.ModuleType("google.genai.models")
    module.Models, module.AsyncModels = Models, AsyncModels
    assert ac._patch_module("google.genai.models", module) == 4
    cfg = {"system_instruction": SYSTEM}
    Models().generate_content(model="gemini-test", contents="hi", config=cfg)
    assert len(list(Models().generate_content_stream(model="gemini-test", contents="hi", config=cfg))) == 2
    asyncio.run(AsyncModels().generate_content(model="gemini-test", contents="hi", config=cfg))

    async def consume():
        return [c async for c in await AsyncModels().generate_content_stream(model="gemini-test", contents="hi", config=cfg)]

    assert asyncio.run(consume()) == [response]
    assert len(sink.runs) == 4
    for run in sink.runs:
        assert run["provider"] == "gemini" and run["group_key"] == fingerprint(SYSTEM)
        assert (run["tokens_in"], run["tokens_out"], run["cache_read_tokens"]) == (70, 20, 30)


# ----------------------------------------------------------------------------- the explicit label and the manual recorder

def test_task_sets_the_job_explicitly_as_a_context_manager_and_a_decorator_and_nothing_else_does(sink):
    module = fake_openai()
    client = module.Completions()
    with ac.task("read-invoices"):
        client.create(model="m", messages=MESSAGES)
    client.create(model="m", messages=MESSAGES)

    @ac.task("summaries")
    def summarise():
        return client.create(model="m", messages=MESSAGES)

    @ac.task("async-jobs")
    async def later():
        return await module.AsyncCompletions().create(model="m", messages=MESSAGES)

    summarise()
    asyncio.run(later())
    jobs = [r.get("job") for r in sink.runs]
    assert jobs == ["read-invoices", None, "summaries", "async-jobs"]
    assert "group_key" not in sink.runs[0] and "group_key" in sink.runs[1]
    assert ac.task("x", lambda: 5)() == 5


def test_a_manual_run_recorder_suppresses_the_automatic_record(sink):
    module = fake_openai()
    manual = Sink()
    with RunRecorder(job="invoices", sender=manual) as rec:
        response = module.Completions().create(model="m", messages=MESSAGES)
        rec.capture(response, prompt="p", model="m")
    assert sink.runs == [] and len(manual.runs) == 1
    module.Completions().create(model="m", messages=MESSAGES)  # outside the block it records again
    assert len(sink.runs) == 1


def test_the_same_response_is_never_recorded_twice(sink):
    module = fake_openai()
    ctx = ac._Ctx(module.Completions(), "openai_chat", "call", {"model": "m", "messages": MESSAGES})
    response = openai_response()
    ac._finish(ctx, response)
    ac._finish(ctx, response)
    assert len(sink.runs) == 1


# ----------------------------------------------------------------------------- config, launcher, hook, overhead

def test_config_order_is_arguments_then_environment_then_project_file_then_home_file(tmp_path):
    cwd, home = tmp_path / "proj", tmp_path / "home"
    (cwd / ".tokenheron").mkdir(parents=True)
    (home / ".tokenheron").mkdir(parents=True)
    (home / ".tokenheron" / "config").write_text("TOKENHERON_API_URL=http://home\nTOKENHERON_API_KEY=home-key\nTOKENHERON_SEND_TEXT=true\n# comment\n", encoding="utf8")
    (cwd / ".tokenheron" / "config").write_text("TOKENHERON_API_URL=http://cwd/\nexport TOKENHERON_API_KEY='cwd-key'\n", encoding="utf8")

    def at(args=None, env=None):
        return load_config(args, env=env or {}, cwd=cwd, home=home)

    base = at()
    assert (base.api_url, base.api_key, base.send_text, base.normalise) == ("http://cwd", "cwd-key", True, "full")
    assert at(env={"TOKENHERON_API_KEY": "env-key"}).api_key == "env-key"
    assert at({"api_key": "arg-key"}, {"TOKENHERON_API_KEY": "env-key"}).api_key == "arg-key"
    assert at(env={"TOKENHERON_SEND_TEXT": "false"}).send_text is False
    assert at({"send_text": False}).send_text is False
    assert at(env={"TOKENHERON_NORMALISE": "whitespace"}).normalise == "whitespace"
    assert load_config({}, env={}, cwd=tmp_path / "none", home=tmp_path / "nohome").api_key == ""


def test_no_api_key_means_a_quiet_no_op_with_one_log_line(caplog):
    ac._S.sender = None
    with caplog.at_level(logging.WARNING, logger="agent_memory.autocapture"):
        assert ac.instrument() is False
    assert ac._S.sender is None
    assert len([r for r in caplog.records if "has no project key" in r.getMessage()]) == 1


def test_runs_reach_the_api_with_the_key_and_the_new_fields_through_a_mock_transport():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.url.path, request.headers["X-API-Key"], json.loads(request.content)))
        return httpx.Response(201, json={})

    assert ac.instrument(api_url="http://mcm.test", api_key="the-key", transport=httpx.MockTransport(handler))
    fake_openai().Completions().create(model="m", messages=MESSAGES)
    assert ac._S.sender.flush(5.0)
    path, key, body = seen[0]
    assert (path, key) == ("/v1/runs", "the-key")
    assert body["group_key"] == fingerprint(SYSTEM) and body["call_site"] and body["prompt"] == "[instruction fingerprint only]"
    ac._S.own_sender.close()


def test_the_import_hook_patches_an_sdk_that_is_imported_after_instrument(tmp_path, monkeypatch):
    pkg = tmp_path / "libs" / "openai" / "resources" / "chat"
    pkg.mkdir(parents=True)
    for folder in (tmp_path / "libs" / "openai", tmp_path / "libs" / "openai" / "resources", pkg):
        (folder / "__init__.py").write_text("", encoding="utf8")
    (pkg / "completions.py").write_text(
        "from types import SimpleNamespace as NS\n"
        "class Completions:\n"
        "    def create(self, *, model, messages, **kw):\n"
        "        return NS(model=model, usage=NS(prompt_tokens=3, completion_tokens=2), choices=[])\n"
        "class AsyncCompletions:\n"
        "    async def create(self, **kw):\n"
        "        return None\n",
        encoding="utf8",
    )
    monkeypatch.syspath_prepend(str(tmp_path / "libs"))
    for name in [n for n in sys.modules if n.split(".")[0] == "openai"]:
        monkeypatch.delitem(sys.modules, name)
    s = Sink()
    assert ac.instrument(api_key="k", sender=s)
    import importlib

    module = importlib.import_module("openai.resources.chat.completions")
    module.Completions().create(model="m", messages=MESSAGES)
    assert getattr(module.Completions.create, "_mcm_patched", False)
    assert s.runs and s.runs[0]["tokens_in"] == 3
    for name in [n for n in sys.modules if n.split(".")[0] == "openai"]:
        sys.modules.pop(name, None)


def test_the_launcher_runs_the_script_unchanged_and_needs_a_script(tmp_path, capsys):
    script = tmp_path / "app.py"
    script.write_text("import sys\nopen(sys.argv[1], 'w').write(__name__ + ' ' + str(len(sys.argv)))\n", encoding="utf8")
    out = tmp_path / "out.txt"
    saved = list(sys.argv), list(sys.path)
    try:
        assert ac.main(["run", str(script), str(out)]) == 0
    finally:
        sys.argv[:], sys.path[:] = saved
    assert out.read_text(encoding="utf8") == "__main__ 2"
    assert ac.main(["run", str(tmp_path / "missing.py")]) == 2
    assert ac.main(["nonsense"]) == 2
    assert "Usage: python -m tokenheron run app.py" in capsys.readouterr().err


def test_the_synchronous_cost_of_the_wrapper_is_small_loose_budget(sink):
    module = fake_openai()
    client = module.Completions()
    messages = [{"role": "system", "content": SYSTEM * 20}, {"role": "user", "content": "x"}]
    for _ in range(20):
        client.create(model="m", messages=messages)
    started = time.perf_counter()
    n = 300
    for _ in range(n):
        client.create(model="m", messages=messages)
    per_call_ms = (time.perf_counter() - started) / n * 1000
    assert per_call_ms < 5, per_call_ms


# ----------------------------------------------------------------------------- raw HTTP (no SDK): httpx and requests

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent"
GEMINI_REPLY = {
    "candidates": [{"content": {"parts": [{"text": "hello there"}]}}], "modelVersion": "gemini-3.5-flash-lite-001",
    "usageMetadata": {"promptTokenCount": 1000, "candidatesTokenCount": 50, "thoughtsTokenCount": 30, "cachedContentTokenCount": 400},
}
GEMINI_BODY = {"systemInstruction": {"parts": [{"text": SYSTEM}]}, "contents": [{"role": "user", "parts": [{"text": "my diary jane@example.com"}]}]}


@pytest.fixture
def raw(sink):
    assert ac.instrument(api_key="test-key", sender=sink, http=True)
    return sink


def _client(handler, cls=httpx.Client):
    return cls(transport=httpx.MockTransport(handler))


def test_raw_gemini_call_through_httpx_is_recorded_and_the_caller_still_reads_the_body(raw):
    with _client(lambda request: httpx.Response(200, json=GEMINI_REPLY)) as client:
        reply = client.post(GEMINI_URL, json=GEMINI_BODY, headers={"x-goog-api-key": "k"})
    assert reply.json() == GEMINI_REPLY
    (run,) = raw.runs
    assert run["group_key"] == fingerprint(SYSTEM)
    assert (run["provider"], run["model"], run["model_version"]) == ("gemini", "gemini-3.5-flash-lite", "gemini-3.5-flash-lite-001")
    assert (run["tokens_in"], run["cache_read_tokens"], run["tokens_out"]) == (600, 400, 80)
    assert run["prompt"] == "[instruction fingerprint only]" and run["output"] == "[withheld]"
    assert "test_autocapture.py" in run["call_site"]
    assert "diary" not in json.dumps(run)


def test_raw_http_is_off_unless_asked_for_and_other_hosts_are_untouched(sink):
    with _client(lambda request: httpx.Response(200, json=GEMINI_REPLY)) as client:
        client.post(GEMINI_URL, json=GEMINI_BODY)
    assert sink.runs == []  # instrument() without http=True does not patch httpx
    assert ac.instrument(api_key="test-key", sender=sink, http=True)
    with _client(lambda request: httpx.Response(200, json=GEMINI_REPLY)) as client:
        client.post("https://example.com/v1/chat/completions", json=GEMINI_BODY)
        client.get(GEMINI_URL)
        client.post("https://api.openai.com/v1/embeddings", json={})
    assert sink.runs == []


def test_raw_http_failed_replies_record_nothing_and_errors_pass_through(raw):
    with _client(lambda request: httpx.Response(429, json={"error": "quota"})) as client:
        assert client.post(GEMINI_URL, json=GEMINI_BODY).status_code == 429

    def boom(request):
        raise httpx.ConnectError("down")

    with _client(boom) as client, pytest.raises(httpx.ConnectError):
        client.post(GEMINI_URL, json=GEMINI_BODY)
    assert raw.runs == []


def test_raw_http_openai_and_anthropic_bodies_give_the_same_group_key(raw):
    chat = {"model": "gpt-x", "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": "hi"}]}
    reply = {"model": "gpt-x-2026", "usage": {"prompt_tokens": 100, "completion_tokens": 10}, "choices": [{"message": {"content": "ok"}}]}
    claude = {"model": "claude-x", "system": [{"type": "text", "text": SYSTEM}], "messages": []}
    claude_reply = {"model": "claude-x-1", "usage": {"input_tokens": 7, "output_tokens": 3}, "content": [{"type": "text", "text": "ok"}]}
    with _client(lambda r: httpx.Response(200, json=reply if "openai" in str(r.url) else claude_reply)) as client:
        client.post("https://api.openai.com/v1/chat/completions", json=chat)
        client.post("https://api.anthropic.com/v1/messages", json=claude)
    a, b = raw.runs
    assert (a["provider"], a["model"], a["model_version"], a["usage_shape"]) == ("openai", "gpt-x", "gpt-x-2026", "openai_chat")
    assert (b["provider"], b["tokens_in"], b["tokens_out"]) == ("anthropic", 7, 3)
    assert a["group_key"] == b["group_key"] == fingerprint(SYSTEM)


def test_raw_http_streams_are_teed_and_usage_comes_from_the_last_chunk(raw):
    chunks = [
        {"candidates": [{"content": {"parts": [{"text": "he"}]}}], "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 1}},
        {"modelVersion": "g-1", "usageMetadata": {"promptTokenCount": 1000, "candidatesTokenCount": 20, "thoughtsTokenCount": 5}},
    ]
    body = "".join(f"data: {json.dumps(c)}\r\n\r\n" for c in chunks)
    url = GEMINI_URL.replace("generateContent", "streamGenerateContent") + "?alt=sse"
    class Pieces(httpx.SyncByteStream):  # a live stream: the pieces are produced while the caller reads
        def __iter__(self):
            yield body.encode()[:40]
            yield body.encode()[40:]

    with _client(lambda r: httpx.Response(200, stream=Pieces(), headers={"content-type": "text/event-stream"})) as client:
        with client.stream("POST", url, json=GEMINI_BODY) as response:
            assert raw.runs == []  # nothing yet: the caller has not read the stream
            assert b"".join(response.iter_bytes()) == body.encode()
    (run,) = raw.runs
    assert (run["tokens_in"], run["tokens_out"], run["model_version"], run["group_key"]) == (1000, 25, "g-1", fingerprint(SYSTEM))


def test_raw_http_async_client_is_recorded(raw):
    async def go():
        async with _client(lambda r: httpx.Response(200, json=GEMINI_REPLY), httpx.AsyncClient) as client:
            return (await client.post(GEMINI_URL, json=GEMINI_BODY)).json()

    assert asyncio.run(go()) == GEMINI_REPLY
    assert raw.runs[0]["tokens_out"] == 80


def test_raw_http_call_inside_an_sdk_wrapper_is_recorded_once(raw):
    def create(**kw):
        reply = {"model": "gpt-x", "usage": {"prompt_tokens": 5, "completion_tokens": 1}, "choices": []}
        with _client(lambda r: httpx.Response(200, json=reply)) as c:
            return NS(**c.post("https://api.openai.com/v1/chat/completions", json=kw).json())

    fake_openai(create=create).Completions().create(model="m", messages=MESSAGES)
    assert len(raw.runs) == 1


def test_raw_http_a_broken_sender_never_matters(raw):
    class Broken:
        def submit(self, payload):
            raise RuntimeError("down")

    assert ac.instrument(api_key="k", sender=Broken(), http=True)
    with _client(lambda r: httpx.Response(200, json=GEMINI_REPLY)) as client:
        assert client.post(GEMINI_URL, json=GEMINI_BODY).json() == GEMINI_REPLY
    with _client(lambda r: httpx.Response(200, text="<html>oops</html>")) as client:
        assert client.post(GEMINI_URL, content=b"not json").text == "<html>oops</html>"


def test_raw_http_send_text_is_opt_in_and_redacted(sink):
    assert ac.instrument(api_key="k", sender=sink, send_text=True, http=True)
    with _client(lambda r: httpx.Response(200, json=GEMINI_REPLY)) as client:
        client.post(GEMINI_URL, json=GEMINI_BODY)
    assert "[email]" in sink.runs[0]["prompt"] and "jane@example.com" not in sink.runs[0]["prompt"]
    assert sink.runs[0]["output"] == "hello there"


def test_raw_http_patching_twice_patches_once_and_uninstrument_restores(sink):
    before = httpx.Client.send
    assert ac.instrument(api_key="k", sender=sink, http=True)
    patched = httpx.Client.send
    assert patched is not before and ac.instrument(api_key="k", sender=sink, http=True) and httpx.Client.send is patched
    ac.uninstrument()
    assert httpx.Client.send is before


def test_raw_http_requests_session_is_recorded_when_requests_is_installed(raw):
    requests = pytest.importorskip("requests")

    class Adapter(requests.adapters.BaseAdapter):
        def send(self, request, **kwargs):
            response = requests.Response()
            response.status_code, response._content = 200, json.dumps(GEMINI_REPLY).encode()
            response.headers["content-type"] = "application/json"
            return response

        def close(self):
            pass

    session = requests.Session()
    session.mount("https://", Adapter())
    assert session.post(GEMINI_URL, json=GEMINI_BODY).json() == GEMINI_REPLY
    assert raw.runs[0]["group_key"] == fingerprint(SYSTEM) and raw.runs[0]["tokens_out"] == 80
