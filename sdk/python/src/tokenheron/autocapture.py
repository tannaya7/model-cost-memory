"""Zero-code recording: one line at startup and every AI call of the app is copied to TokenHeron.

    import tokenheron
    tokenheron.instrument()         # or:  python -m tokenheron run app.py

It patches the provider SDKs (OpenAI chat + responses, Anthropic messages create/stream, Google GenAI generate_content
and its stream), sync and async, the moment they are imported. The wrapper only observes: the application gets the
original result, stream or exception back, and nothing in here ever raises into the application.

What is sent per call: usage and model, a `group_key` (SHA-256 of the developer's fixed instruction text, see
fingerprint.py) and a `call_site` (file and function, no line number). End-user text is NOT sent unless
TOKENHERON_SEND_TEXT=true, and then only after redaction. An optional `task("name")` label sets `job` explicitly.
Optional raw HTTP capture (`instrument(http=True)` or TOKENHERON_CAPTURE_HTTP=true): httpx and requests calls to the Gemini,
OpenAI and Anthropic endpoints made without an SDK are recorded the same way, from a copy of the reply.
Settings: recorder_config.py. No API key means nothing is patched and nothing is sent.
"""

from __future__ import annotations

import atexit
import contextvars
import functools
import importlib.abc
import inspect
import json
import logging
import os
import re
import sys
import sysconfig
import threading
import time
import uuid
import weakref
from typing import Any, Callable

from .fingerprint import _text_of, fingerprint, sha256_hex, system_text
from .recorder import MANUAL_RECORDER_ACTIVE, Sender, provider_for, read_response
from .recorder_config import RecorderConfig, load_config
from .rules_sync import RulesClient, was_cut_off

log = logging.getLogger("agent_memory.autocapture")

PROMPT_PLACEHOLDER = "[instruction fingerprint only]"
OUTPUT_WITHHELD = "[withheld]"
MAX_TEXT = 4000

# module -> [(class, method, is_async, flavour, kind)]. kind: call = result is a response (or a stream when stream=True),
# manager = Anthropic messages.stream() context manager, gstream = Gemini stream method.
TARGETS: dict[str, list[tuple[str, str, bool, str, str]]] = {
    "openai.resources.chat.completions": [
        ("Completions", "create", False, "openai_chat", "call"), ("AsyncCompletions", "create", True, "openai_chat", "call")],
    "openai.resources.responses.responses": [
        ("Responses", "create", False, "openai_responses", "call"), ("AsyncResponses", "create", True, "openai_responses", "call")],
    "anthropic.resources.messages.messages": [
        ("Messages", "create", False, "anthropic", "call"), ("AsyncMessages", "create", True, "anthropic", "call"),
        ("Messages", "stream", False, "anthropic", "manager"), ("AsyncMessages", "stream", False, "anthropic", "manager")],
    "google.genai.models": [
        ("Models", "generate_content", False, "gemini", "call"), ("AsyncModels", "generate_content", True, "gemini", "call"),
        ("Models", "generate_content_stream", False, "gemini", "gstream"), ("AsyncModels", "generate_content_stream", True, "gemini", "gstream")],
}
TARGETS["anthropic.resources.messages"] = TARGETS["anthropic.resources.messages.messages"]  # older SDK layout
DEFAULT_PROVIDER = {"openai_chat": "openai", "openai_responses": "openai", "anthropic": "anthropic", "gemini": "gemini"}

_TASK: contextvars.ContextVar[str | None] = contextvars.ContextVar("mcm_task", default=None)
_IN_CALL: contextvars.ContextVar[bool] = contextvars.ContextVar("mcm_in_call", default=False)
_SEEN: weakref.WeakSet[Any] = weakref.WeakSet()  # responses already sent: no double record if wrappers nest
_lock = threading.RLock()


class _State:
    config: RecorderConfig = RecorderConfig()
    sender: Any = None
    own_sender: Sender | None = None
    finder: Any = None
    rules: Any = None  # a RulesClient: rule checks are judged here, on the answer already in memory, and only the verdict is sent


_S = _State()


# ----------------------------------------------------------------------------- call site

_PKG_DIR = os.path.normcase(os.path.dirname(os.path.abspath(__file__)))
_STDLIB = os.path.normcase(sysconfig.get_paths().get("stdlib", "\0"))
_site_cache: dict[tuple[str, str], str] = {}
_skip_cache: dict[str, bool] = {}


def _skip_frame(filename: str) -> bool:
    hit = _skip_cache.get(filename)
    if hit is not None:
        return hit
    if not filename or filename.startswith("<"):
        result = True
    else:
        low = filename.replace("\\", "/").lower()
        if "/site-packages/" in low or "/dist-packages/" in low or "/node_modules/" in low:
            result = True
        else:
            norm = os.path.normcase(os.path.abspath(filename))
            result = norm.startswith(_PKG_DIR) or norm.startswith(_STDLIB)
    if len(_skip_cache) < 2000:
        _skip_cache[filename] = result
    return result


def call_site() -> str | None:
    """`relative/file.py:function` of the application code that made the call; no line number. Cached per code object."""
    try:
        frame = sys._getframe(1)
        while frame is not None:
            code = frame.f_code
            key = (code.co_filename, code.co_name)
            hit = _site_cache.get(key)
            if hit is not None:
                return hit
            if _skip_frame(code.co_filename):
                frame = frame.f_back
                continue
            try:
                rel = os.path.relpath(code.co_filename)
            except ValueError:
                rel = os.path.basename(code.co_filename)
            if rel.startswith(".."):
                rel = os.path.basename(code.co_filename)
            site = f"{rel.replace(os.sep, '/')}:{code.co_name}"[:200]
            if len(_site_cache) < 2000:
                _site_cache[key] = site
            return site
    except Exception:
        pass
    return None


# ----------------------------------------------------------------------------- text and redaction

_REDACT = (
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "[email]"),
    (re.compile(r"\b(?:sk|pk|rk|key|token|ghp|xox[bp])[-_][A-Za-z0-9_-]{16,}\b"), "[secret]"),
    (re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{16,}"), "Bearer [secret]"),
    (re.compile(r"\b(?:[0-9][ -]?){12,19}\b"), "[number]"),
)


def redact(text: str) -> str:
    """Masks emails, secret-looking tokens and long digit runs, and caps the length. Used only when TOKENHERON_SEND_TEXT=true."""
    for pattern, replacement in _REDACT:
        text = pattern.sub(replacement, text)
    return text[:MAX_TEXT]


def _role(item: Any) -> Any:
    return item.get("role") if isinstance(item, dict) else getattr(item, "role", None)


def _user_text(flavour: str, params: dict[str, Any]) -> str:
    key = {"openai_chat": "messages", "anthropic": "messages", "openai_responses": "input"}.get(flavour, "contents")
    items = params.get(key)
    if isinstance(items, str):
        return items
    pieces: list[str] = []
    for item in items if isinstance(items, (list, tuple)) else []:
        if _role(item) in ("system", "developer"):
            continue
        text = _text_of(item.get("content") if isinstance(item, dict) else getattr(item, "content", None))
        if text is None:
            text = _text_of(item)
        if text:
            pieces.append(text)
    return "\n".join(pieces)


# ----------------------------------------------------------------------------- one observed call

class _Ctx:
    __slots__ = ("started", "flavour", "kind", "model", "provider", "params", "group_key", "call_site", "task", "streaming")

    def __init__(self, instance: Any, flavour: str, kind: str, params: dict[str, Any]) -> None:
        self.started = time.perf_counter()
        self.flavour, self.kind, self.params = flavour, kind, params
        self.model = str(params["model"]) if isinstance(params.get("model"), str) else None
        self.provider = DEFAULT_PROVIDER[flavour]
        if flavour.startswith("openai"):
            base = getattr(getattr(instance, "_client", None), "base_url", None)
            self.provider = provider_for(base) or "openai"
        self.group_key = fingerprint(system_text(flavour, params), _S.config.normalise)
        self.call_site = call_site()
        self.task = _TASK.get()
        self.streaming = kind == "gstream" or params.get("stream") is True


def _begin(instance: Any, spec: tuple[str, str, bool, str, str], kwargs: dict[str, Any]) -> _Ctx | None:
    try:
        if _S.sender is None or MANUAL_RECORDER_ACTIVE.get() or _IN_CALL.get():
            return None
        return _Ctx(instance, spec[3], spec[4], kwargs)
    except Exception:
        return None


def _to_dict(value: Any) -> dict[str, Any]:
    if value is None:
        return {}
    if isinstance(value, dict):
        return dict(value)
    for name in ("model_dump", "to_dict"):
        fn = getattr(value, name, None)
        if callable(fn):
            try:
                return dict(fn())
            except Exception:
                pass
    return dict(getattr(value, "__dict__", {}))


def _estimate_input(ctx: _Ctx) -> int:
    try:
        return len(json.dumps({k: v for k, v in ctx.params.items() if k != "stream_options"}, default=str)) // 4
    except Exception:
        return 0


_RECENT: list[Any] = []  # the last few responses that cannot be weakly referenced (plain dicts, namespaces)


def _already_sent(response: Any) -> bool:
    """True when this exact response object was recorded before; otherwise remembers it."""
    try:
        if response in _SEEN:
            return True
        _SEEN.add(response)
        return False
    except TypeError:
        if any(r is response for r in _RECENT):
            return True
        _RECENT.append(response)
        del _RECENT[:-32]
        return False


def _finish(ctx: _Ctx, response: Any, *, streamed_chars: int = 0) -> None:
    """Build the run and hand it to the sender. Never raises."""
    try:
        if response is not None:
            if _already_sent(response):
                return
        sender = _S.sender
        if sender is None:
            return
        cfg = _S.config
        data = read_response(response) if response is not None else {}
        output = data.pop("output", None)
        gemini_version = None
        if response is not None:  # Gemini names the resolved model modelVersion (REST) or model_version (SDK)
            for key in ("model_version", "modelVersion"):
                found = response.get(key) if isinstance(response, dict) else getattr(response, key, None)
                if isinstance(found, str) and found:
                    gemini_version = found
                    break
        resolved = data.pop("model_version", None) or gemini_version or ctx.model or "unknown"
        if data.get("usage_shape") in (None, "none") and ctx.streaming:  # a stream that reported no usage: estimate (4 chars per token)
            data["usage_shape"] = "none"
            data["tokens_in"] = _estimate_input(ctx)
            data["tokens_out"] = streamed_chars // 4
        payload: dict[str, Any] = {
            "run_id": str(uuid.uuid4()),
            "model": ctx.model or resolved,
            "model_version": resolved,
            "provider": ctx.provider,
            "prompt": PROMPT_PLACEHOLDER,
            "output": OUTPUT_WITHHELD,
            **data,
            "latency_ms": int((time.perf_counter() - ctx.started) * 1000),
        }
        if ctx.call_site:
            payload["call_site"] = ctx.call_site
        if ctx.task:
            payload["job"] = ctx.task  # an explicit label from task(): the only way a job name is ever sent
        else:
            payload["group_key"] = ctx.group_key or sha256_hex("call_site:" + (ctx.call_site or "unknown"))
        rules = _S.rules
        if rules is not None and isinstance(output, str):
            kind, key = ("job", ctx.task) if ctx.task else ("group", payload.get("group_key"))
            try:  # first call of a new process: fetch the rules before recording (at most 1.5 s, after the app's own AI call returned)
                rules.wait_ready(kind, key)
            except Exception:
                pass
            verdict = rules.judge(kind, key, output, None if ctx.streaming else was_cut_off(response))
            if verdict is not None:
                payload["check_result"] = verdict  # pass or fail and short codes only: the answer text is not part of it
            else:
                payload["check_unavailable"] = True  # no verdict could be made here: the server may fall back to what it can judge without the text
        if cfg.send_text:
            user = _user_text(ctx.flavour, ctx.params)
            if user:
                payload["prompt"] = redact(user)
            if isinstance(output, str) and output:
                payload["output"] = redact(output)
        sender.submit(payload)
    except Exception:
        log.debug("could not record an AI call; the application is unaffected", exc_info=True)


# ----------------------------------------------------------------------------- streams

class _Acc:
    """Collects usage (and text length) from stream chunks without altering them."""

    def __init__(self, ctx: _Ctx) -> None:
        self.ctx, self.usage, self.model, self.chars = ctx, None, None, 0
        self.texts: list[str] = []

    def _text(self, piece: Any) -> None:
        if isinstance(piece, str):
            self.chars += len(piece)
            if (_S.config.send_text or _S.rules is not None) and self.chars <= 262_144:
                self.texts.append(piece)

    def feed(self, chunk: Any) -> None:
        try:
            self._feed(chunk)
        except Exception:
            pass

    def _feed(self, c: Any) -> None:
        def get(o: Any, n: str) -> Any:
            return o.get(n) if isinstance(o, dict) else getattr(o, n, None)

        flavour = self.ctx.flavour
        if flavour == "openai_chat":
            self.model = get(c, "model") or self.model
            if get(c, "usage") is not None:
                self.usage = get(c, "usage")
            choices = get(c, "choices")
            if choices:
                self._text(get(get(choices[0], "delta"), "content"))
        elif flavour == "openai_responses":
            if get(c, "type") == "response.output_text.delta":
                self._text(get(c, "delta"))
            resp = get(c, "response")
            if resp is not None and get(resp, "usage") is not None:
                self.usage, self.model = get(resp, "usage"), get(resp, "model") or self.model
        elif flavour == "anthropic":
            kind = get(c, "type")
            if kind == "message_start":
                message = get(c, "message")
                self.model = get(message, "model") or self.model
                self.usage = _to_dict(get(message, "usage"))
            elif kind == "message_delta":
                merged = dict(self.usage or {})
                merged.update({k: v for k, v in _to_dict(get(c, "usage")).items() if v is not None})
                self.usage = merged
            elif kind == "content_block_delta":
                self._text(get(get(c, "delta"), "text"))
        else:  # gemini: the last chunk that carries usage metadata wins
            meta = get(c, "usage_metadata") or get(c, "usageMetadata")
            if meta is not None:
                self.usage = meta
            self.model = get(c, "model_version") or get(c, "modelVersion") or self.model
            if _S.config.send_text or _S.rules is not None:
                self._text(read_response(c).get("output"))

    def finish(self) -> None:
        response: dict[str, Any] | None = None
        if self.usage is not None:
            response = {"model": self.model, ("usage_metadata" if self.ctx.flavour == "gemini" else "usage"): self.usage}
            if self.texts:
                response["content"] = [{"type": "text", "text": "".join(self.texts)}]
        _finish(self.ctx, response, streamed_chars=self.chars)


class _StreamProxy:
    """Hands every chunk through unchanged and records the call when the stream ends. Everything else is delegated."""

    def __init__(self, inner: Any, ctx: _Ctx) -> None:
        self._inner, self._acc, self._ended, self._failed, self._it = inner, _Acc(ctx), False, False, None

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)

    def _end(self) -> None:
        if not self._ended:
            self._ended = True
            if not self._failed:
                self._acc.finish()

    def __iter__(self) -> "_StreamProxy":
        self._it = iter(self._inner)
        return self

    def __next__(self) -> Any:
        if self._it is None:
            self._it = iter(self._inner)
        try:
            chunk = next(self._it)
        except StopIteration:
            self._end()
            raise
        except BaseException:
            self._failed = True
            raise
        self._acc.feed(chunk)
        return chunk

    def __aiter__(self) -> "_StreamProxy":
        self._it = self._inner.__aiter__()
        return self

    async def __anext__(self) -> Any:
        if self._it is None:
            self._it = self._inner.__aiter__()
        try:
            chunk = await self._it.__anext__()
        except StopAsyncIteration:
            self._end()
            raise
        except BaseException:
            self._failed = True
            raise
        self._acc.feed(chunk)
        return chunk

    def __enter__(self) -> "_StreamProxy":
        self._inner.__enter__()
        return self

    def __exit__(self, *exc: Any) -> Any:
        try:
            return self._inner.__exit__(*exc)
        finally:
            self._failed = self._failed or exc[0] is not None
            self._end()

    async def __aenter__(self) -> "_StreamProxy":
        await self._inner.__aenter__()
        return self

    async def __aexit__(self, *exc: Any) -> Any:
        try:
            return await self._inner.__aexit__(*exc)
        finally:
            self._failed = self._failed or exc[0] is not None
            self._end()

    def close(self) -> Any:
        try:
            return self._inner.close()
        finally:
            self._end()

    async def aclose(self) -> Any:
        try:
            return await self._inner.aclose()
        finally:
            self._end()

    def __del__(self) -> None:
        try:
            self._end()
        except Exception:
            pass


class _ManagerProxy:
    """Anthropic messages.stream(): the context manager returns the real stream; the call is recorded on exit."""

    def __init__(self, manager: Any, ctx: _Ctx) -> None:
        self._m, self._ctx, self._stream = manager, ctx, None

    def __getattr__(self, name: str) -> Any:
        return getattr(self._m, name)

    def _record(self, failed: bool) -> None:
        try:
            if not failed and self._stream is not None:
                _finish(self._ctx, getattr(self._stream, "current_message_snapshot", None))
        except Exception:
            pass

    def __enter__(self) -> Any:
        self._stream = self._m.__enter__()
        return self._stream

    def __exit__(self, *exc: Any) -> Any:
        try:
            return self._m.__exit__(*exc)
        finally:
            self._record(exc[0] is not None)

    async def __aenter__(self) -> Any:
        self._stream = await self._m.__aenter__()
        return self._stream

    async def __aexit__(self, *exc: Any) -> Any:
        try:
            return await self._m.__aexit__(*exc)
        finally:
            self._record(exc[0] is not None)


def _after(ctx: _Ctx, result: Any) -> Any:
    try:
        if ctx.kind == "manager":
            return _ManagerProxy(result, ctx)
        if ctx.streaming and (hasattr(result, "__iter__") or hasattr(result, "__aiter__")):
            return _StreamProxy(result, ctx)
        _finish(ctx, result)
    except Exception:
        pass
    return result


# ----------------------------------------------------------------------------- patching

def _wrap(orig: Callable[..., Any], spec: tuple[str, str, bool, str, str]) -> Callable[..., Any]:
    if spec[2]:
        @functools.wraps(orig)
        async def awrapper(self: Any, *args: Any, **kwargs: Any) -> Any:
            ctx = _begin(self, spec, kwargs)
            if ctx is None:
                return await orig(self, *args, **kwargs)
            token = _IN_CALL.set(True)
            try:
                result = await orig(self, *args, **kwargs)
            finally:
                _IN_CALL.reset(token)
            return _after(ctx, result)
        awrapper._mcm_patched = True  # type: ignore[attr-defined]
        return awrapper

    @functools.wraps(orig)
    def wrapper(self: Any, *args: Any, **kwargs: Any) -> Any:
        ctx = _begin(self, spec, kwargs)
        if ctx is None:
            return orig(self, *args, **kwargs)
        token = _IN_CALL.set(True)
        try:
            result = orig(self, *args, **kwargs)
        finally:
            _IN_CALL.reset(token)
        return _after(ctx, result)
    wrapper._mcm_patched = True  # type: ignore[attr-defined]
    return wrapper


def _patch_module(name: str, module: Any) -> int:
    """Patch the classes of one SDK module. Idempotent (a marker on the wrapper). Never raises. Returns methods patched."""
    done = 0
    for cls_name, method, is_async, flavour, kind in TARGETS.get(name, ()):
        try:
            cls = getattr(module, cls_name, None)
            orig = cls.__dict__.get(method) if cls is not None else None
            if orig is None or getattr(orig, "_mcm_patched", False) or not callable(orig):
                continue
            if is_async and not inspect.iscoroutinefunction(inspect.unwrap(orig)):
                is_async = False
            setattr(cls, method, _wrap(orig, (cls_name, method, is_async, flavour, kind)))
            done += 1
        except Exception:
            log.debug("could not patch %s.%s.%s", name, cls_name, method, exc_info=True)
    return done


class _Finder(importlib.abc.MetaPathFinder):
    """Patches an SDK module right after Python finishes importing it, so the app can import the SDK before or after instrument()."""

    def __init__(self) -> None:
        self._busy: set[str] = set()

    def find_spec(self, name: str, path: Any = None, target: Any = None) -> Any:
        if name not in TARGETS or name in self._busy:
            return None
        self._busy.add(name)
        try:
            for finder in sys.meta_path:
                if finder is self or not hasattr(finder, "find_spec"):
                    continue
                spec = finder.find_spec(name, path, target)
                if spec is None:
                    continue
                loader = spec.loader
                if loader is not None and hasattr(loader, "exec_module"):
                    original = loader.exec_module

                    def exec_module(module: Any, _o: Any = original, _n: str = name) -> None:
                        _o(module)
                        _patch_module(_n, module)

                    try:
                        loader.exec_module = exec_module  # type: ignore[method-assign]
                    except Exception:
                        pass
                return spec
        except Exception:
            return None
        finally:
            self._busy.discard(name)
        return None


# ----------------------------------------------------------------------------- raw HTTP (httpx, requests)

_GEMINI_PATH = re.compile(r"/models/([^/:]+):(generateContent|streamGenerateContent)$")
MAX_RAW_BODY = 4_000_000
_HTTP_ORIG: list[tuple[Any, str, Any]] = []  # (class, method name, original) for uninstrument()


def _match_endpoint(host: str, path: str) -> tuple[str, str, str | None, bool] | None:
    """(provider, flavour, model from the URL, is_stream) for a known provider endpoint, else None."""
    path = path.rstrip("/")
    host = host.lower()
    if host == "generativelanguage.googleapis.com":
        m = _GEMINI_PATH.search(path)
        return ("gemini", "gemini", m.group(1), m.group(2) == "streamGenerateContent") if m else None
    if host == "api.openai.com":
        if path == "/v1/chat/completions":
            return ("openai", "openai_chat", None, False)
        if path == "/v1/responses":
            return ("openai", "openai_responses", None, False)
        return None
    if host == "api.anthropic.com" and path == "/v1/messages":
        return ("anthropic", "anthropic", None, False)
    return None


def _raw_begin(host: str, path: str, method: str, body: Any) -> _Ctx | None:
    """Context for one raw HTTP call to a known provider endpoint, or None (not ours, or an SDK wrapper is already recording it)."""
    try:
        if _S.sender is None or MANUAL_RECORDER_ACTIVE.get() or _IN_CALL.get() or str(method).upper() != "POST":
            return None
        hit = _match_endpoint(host, path)
        if hit is None:
            return None
        provider, flavour, url_model, url_stream = hit
        params: dict[str, Any] = {}
        if isinstance(body, (bytes, bytearray, str)):  # a stream or file body is skipped: grouping falls back to the call site
            try:
                parsed = json.loads(body)
                if isinstance(parsed, dict):
                    params = parsed
            except Exception:
                pass
        if flavour == "gemini":
            instruction = system_text("gemini", {"config": {"systemInstruction": params.get("systemInstruction") or params.get("system_instruction")}})
        else:
            instruction = system_text(flavour, params)
        ctx = _Ctx(None, flavour, "call", params)
        ctx.provider = provider
        ctx.model = url_model or ctx.model
        ctx.group_key = fingerprint(instruction, _S.config.normalise)
        ctx.streaming = url_stream or params.get("stream") is True
        return ctx
    except Exception:
        return None


class _RawFeed:
    """Reads a provider reply (JSON body, JSON array of chunks or event stream) from byte pieces, then records the call."""

    def __init__(self, ctx: _Ctx, content_type: str) -> None:
        import codecs

        self.ctx, self.acc = ctx, _Acc(ctx)
        self.sse = "event-stream" in (content_type or "").lower()
        if self.sse:
            ctx.streaming = True
        self.dec = codecs.getincrementaldecoder("utf-8")("replace")
        self.line = ""
        self.whole: list[str] = []
        self.size = 0
        self.too_big = False
        self.ended = False

    def _line(self, raw: str) -> None:
        raw = raw.rstrip("\r")
        if raw.startswith("data:"):
            data = raw[5:].strip()
            if data and data != "[DONE]":
                try:
                    self.acc.feed(json.loads(data))
                except Exception:
                    pass

    def feed(self, piece: bytes) -> None:
        try:
            text = self.dec.decode(piece)
            if self.sse:
                self.line += text
                *lines, self.line = self.line.split("\n")
                for ln in lines:
                    self._line(ln)
                if len(self.line) > 1_000_000:
                    self.line = ""
            elif not self.too_big:
                self.whole.append(text)
                self.size += len(text)
                if self.size > MAX_RAW_BODY:
                    self.too_big, self.whole = True, []
        except Exception:
            pass

    def end(self, failed: bool = False) -> None:
        if self.ended:
            return
        self.ended = True
        try:
            if failed:
                return
            if self.sse:
                if self.line:
                    self._line(self.line)
                self.acc.finish()
                return
            if self.too_big:
                return
            parsed = json.loads("".join(self.whole))
            if isinstance(parsed, list):  # Gemini :streamGenerateContent without alt=sse
                self.ctx.streaming = True
                for chunk in parsed:
                    self.acc.feed(chunk)
                self.acc.finish()
            elif isinstance(parsed, dict):
                _finish(self.ctx, parsed)
        except Exception:
            pass  # not JSON (an error page): nothing to record


_TEE: list[Any] = []


def _tee_class() -> Any:
    """The httpx stream stand-in, built on first use (httpx is optional). It is both a sync and an async byte stream, so
    httpx's own isinstance checks (close/aclose) accept it."""
    if not _TEE:
        import httpx

        class _TeeStream(httpx.SyncByteStream, httpx.AsyncByteStream):
            """Bytes pass through unchanged, a copy goes to the reader, the call is recorded at the end."""

            def __init__(self, inner: Any, feed: _RawFeed) -> None:
                self._inner, self._feed = inner, feed

            def __iter__(self) -> Any:
                failed = True
                try:
                    for piece in self._inner:
                        self._feed.feed(piece)
                        yield piece
                    failed = False
                finally:
                    self._feed.end(failed)

            async def __aiter__(self) -> Any:
                failed = True
                try:
                    async for piece in self._inner:
                        self._feed.feed(piece)
                        yield piece
                    failed = False
                finally:
                    self._feed.end(failed)

            def close(self) -> None:
                close = getattr(self._inner, "close", None)
                if close is not None:
                    close()

            async def aclose(self) -> None:
                aclose = getattr(self._inner, "aclose", None)
                if aclose is not None:
                    await aclose()

        _TEE.append(_TeeStream)
    return _TEE[0]


def _raw_after_httpx(ctx: _Ctx, response: Any, streamed: bool) -> None:
    try:
        if not 200 <= int(response.status_code) < 300:
            return  # a failed call records nothing, like the SDK path
        feed = _RawFeed(ctx, response.headers.get("content-type", ""))
        if streamed and not getattr(response, "is_stream_consumed", False) and not getattr(response, "is_closed", False):
            response.stream = _tee_class()(response.stream, feed)
        else:
            feed.feed(response.content)
            feed.end()
    except Exception:
        log.debug("could not read a raw HTTP reply", exc_info=True)


def _httpx_request_parts(request: Any) -> tuple[str, str, str, Any]:
    try:
        body = request.content
    except Exception:
        body = None  # a streamed request body: skipped
    return request.url.host, request.url.path, request.method, body


def _wrap_httpx_send(orig: Callable[..., Any], is_async: bool) -> Callable[..., Any]:
    if is_async:
        @functools.wraps(orig)
        async def asend(self: Any, request: Any, *args: Any, **kwargs: Any) -> Any:
            try:
                ctx = _raw_begin(*_httpx_request_parts(request))
            except Exception:
                ctx = None
            response = await orig(self, request, *args, **kwargs)
            if ctx is not None:
                _raw_after_httpx(ctx, response, bool(kwargs.get("stream", args[0] if args else False)))
            return response
        asend._mcm_patched = True  # type: ignore[attr-defined]
        return asend

    @functools.wraps(orig)
    def send(self: Any, request: Any, *args: Any, **kwargs: Any) -> Any:
        try:
            ctx = _raw_begin(*_httpx_request_parts(request))
        except Exception:
            ctx = None
        response = orig(self, request, *args, **kwargs)
        if ctx is not None:
            _raw_after_httpx(ctx, response, bool(kwargs.get("stream", args[0] if args else False)))
        return response
    send._mcm_patched = True  # type: ignore[attr-defined]
    return send


def _wrap_requests_send(orig: Callable[..., Any]) -> Callable[..., Any]:
    @functools.wraps(orig)
    def send(self: Any, request: Any, **kwargs: Any) -> Any:
        try:
            from urllib.parse import urlsplit

            parts = urlsplit(str(request.url))
            ctx = _raw_begin(parts.hostname or "", parts.path, request.method or "", request.body)
        except Exception:
            ctx = None
        response = orig(self, request, **kwargs)
        if ctx is not None and not kwargs.get("stream"):  # a streamed requests reply is not recorded
            try:
                if 200 <= int(response.status_code) < 300:
                    feed = _RawFeed(ctx, response.headers.get("content-type", ""))
                    feed.feed(response.content)
                    feed.end()
            except Exception:
                log.debug("could not read a raw HTTP reply", exc_info=True)
        return response
    send._mcm_patched = True  # type: ignore[attr-defined]
    return send


def _install_http() -> int:
    """Patch httpx.Client.send, httpx.AsyncClient.send and requests.Session.send when installed. Idempotent. Returns methods patched."""
    done = 0
    targets: list[tuple[str, str, str, Callable[[Any], Callable[..., Any]]]] = [
        ("httpx", "Client", "send", lambda o: _wrap_httpx_send(o, False)),
        ("httpx", "AsyncClient", "send", lambda o: _wrap_httpx_send(o, True)),
        ("requests", "Session", "send", _wrap_requests_send),
    ]
    for module_name, cls_name, method, make in targets:
        try:
            module = sys.modules.get(module_name) or __import__(module_name)
            cls = getattr(module, cls_name)
            orig = cls.__dict__.get(method)
            if orig is None or getattr(orig, "_mcm_patched", False):
                continue
            setattr(cls, method, make(orig))
            _HTTP_ORIG.append((cls, method, orig))
            done += 1
        except Exception:
            continue  # not installed
    return done


def _uninstall_http() -> None:
    while _HTTP_ORIG:
        cls, method, orig = _HTTP_ORIG.pop()
        try:
            setattr(cls, method, orig)
        except Exception:
            pass


def _install_hooks() -> None:
    for name in TARGETS:
        module = sys.modules.get(name)
        if module is not None:
            _patch_module(name, module)
    if _S.finder is None:
        _S.finder = _Finder()
        sys.meta_path.insert(0, _S.finder)


def instrument(
    *,
    api_url: str | None = None,
    api_key: str | None = None,
    send_text: bool | None = None,
    normalise: str | None = None,
    sender: Any = None,
    transport: Any = None,
    http: bool | None = None,
    rules: Any = None,
) -> bool:
    """Start recording every AI call of this app. Safe to call twice. Returns False (and does nothing) without an API key.

    `http=True` (or TOKENHERON_CAPTURE_HTTP=true) also records raw httpx and requests calls to the Gemini, OpenAI and Anthropic
    endpoints made without an SDK (see "raw HTTP" above). `rules=False` switches rule checks off (a RulesClient can be passed for
    tests); they are on whenever the app sends to a real server. `sender` (anything with .submit(dict)) and `transport` (an httpx
    transport) exist for tests."""
    try:
        cfg = load_config({"api_url": api_url, "api_key": api_key, "send_text": send_text, "normalise": normalise})
        with _lock:
            _S.config = cfg
            if not cfg.api_key and sender is None:
                log.warning("TokenHeron has no project key, so your AI calls are not being counted. Next: python -m tokenheron login")
                return False
            if sender is not None:
                _S.sender = sender
            else:
                old = _S.own_sender
                _S.own_sender = _S.sender = Sender(cfg.api_url, cfg.api_key, transport=transport)
                atexit.register(_S.own_sender.close)
                if old is not None:
                    old.close()
            if rules is False:
                _S.rules = None
            elif rules is not None:
                _S.rules = rules
            elif sender is None:
                _S.rules = RulesClient(cfg.api_url, cfg.api_key, transport=transport)
            else:
                _S.rules = None
            _install_hooks()
            if http is True or (http is None and os.environ.get("TOKENHERON_CAPTURE_HTTP", "").strip().lower() in ("1", "true", "yes", "on")):
                _install_http()
        return True
    except Exception:
        log.debug("instrument() failed; the application is unaffected", exc_info=True)
        return False


def uninstrument() -> None:
    """Stop recording (the patched methods stay in place but pass straight through). Mainly for tests."""
    with _lock:
        _S.sender = None
        _S.rules = None
        _uninstall_http()


class task:
    """Optional explicit label: `with task("read-invoices"):` or `@task("read-invoices")` (also on async functions) or
    `task("read-invoices", fn)`. Calls made inside are sent with this name as their job, and grouping is not used.
    The name must already exist as a task in the dashboard, otherwise the server rejects those runs."""

    def __new__(cls, name: str, fn: Callable[..., Any] | None = None) -> Any:
        self = super().__new__(cls)
        self.__init__(name)
        return self(fn) if fn is not None else self

    def __init__(self, name: str, fn: Callable[..., Any] | None = None) -> None:
        self.name = str(name).strip()[:100] or None
        self._token: Any = None

    def __enter__(self) -> "task":
        self._token = _TASK.set(self.name)
        return self

    def __exit__(self, *exc: Any) -> bool:
        try:
            _TASK.reset(self._token)
        except Exception:
            _TASK.set(None)
        return False

    def __call__(self, fn: Callable[..., Any]) -> Callable[..., Any]:
        name = self.name or ""
        if inspect.iscoroutinefunction(fn):
            @functools.wraps(fn)
            async def awrapper(*args: Any, **kwargs: Any) -> Any:
                with task(name):
                    return await fn(*args, **kwargs)
            return awrapper

        @functools.wraps(fn)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            with task(name):
                return fn(*args, **kwargs)
        return wrapper


def main(argv: list[str] | None = None) -> int:
    """The launcher: `python -m tokenheron run app.py [args]` starts recording, then runs the app unchanged."""
    import runpy

    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) < 2 or args[0] != "run":
        print("Usage: python -m tokenheron run app.py   (starts app.py and counts its AI calls)", file=sys.stderr)
        return 2
    script = args[1]
    if not os.path.isfile(script):
        print(f"We cannot find {script} in this folder. Check the file name and folder.", file=sys.stderr)
        return 2
    instrument()
    sys.argv = args[1:]
    sys.path.insert(0, os.path.dirname(os.path.abspath(script)))
    runpy.run_path(script, run_name="__main__")
    return 0
