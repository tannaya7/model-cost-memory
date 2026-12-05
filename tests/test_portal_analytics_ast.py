"""Every analytics route gets its figures from the disclosure engine. Checked by reading the code (AST) and by watching the engine run."""

import ast
import inspect
from pathlib import Path

import pytest

from agent_memory.auth import portal_analytics
from agent_memory.insights import disclosure, portal_adapter

SRC = Path(portal_analytics.__file__)
ANALYTICS_ROUTES = {"group_analytics", "home", "breakdown", "model_mix", "alerts", "my_usage"}
NOT_ANALYTICS = {"breakdown_export", "get_notifications", "put_notifications", "get_privacy", "put_privacy", "privacy_ack_status"}  # allow-list: no figures (settings, or whether the caller still has to accept a notice)


def _functions():
    tree = ast.parse(SRC.read_text(encoding="utf-8"))
    return {n.name: n for n in ast.walk(tree) if isinstance(n, ast.AsyncFunctionDef)}


def _calls(node):
    out = set()
    for n in ast.walk(node):
        if isinstance(n, ast.Call):
            f = n.func
            out.add(f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else "")
    return out


def test_every_analytics_route_reaches_the_engine_through_the_adapter():
    funcs = _functions()
    routes = {name for name, fn in funcs.items() if any(isinstance(d, ast.Call) and getattr(d.func, "attr", "") in ("get", "put") for d in fn.decorator_list)}
    assert ANALYTICS_ROUTES <= routes and NOT_ANALYTICS <= routes
    unknown = routes - ANALYTICS_ROUTES - NOT_ANALYTICS
    assert not unknown, f"a new route must call the engine or be put on the allow-list on purpose: {unknown}"
    for name in ANALYTICS_ROUTES - {"alerts", "home", "my_usage"}:
        assert _calls(funcs[name]) & {"_view", "combine"}, name
    assert "_alerts" in _calls(funcs["alerts"]) and "_view" in _calls(funcs["alerts"])
    assert "_view" in _calls(funcs["home"])
    assert "_view" in _calls(funcs["my_usage"])  # the group average is the engine's
    helper_calls = _calls(funcs["_view"]) | _calls(ast.parse(SRC.read_text(encoding="utf-8")))
    assert "combine" in helper_calls and "load_snapshot" in helper_calls


def test_no_admin_route_adds_up_usage_by_itself():
    funcs = _functions()
    for name in ANALYTICS_ROUTES - {"my_usage"}:  # my_usage adds up the caller's own private projects, which only the caller sees
        for n in ast.walk(funcs[name]):
            if isinstance(n, ast.Attribute) and n.attr in ("sum", "count") and isinstance(n.value, ast.Name) and n.value.id == "func":
                pytest.fail(f"{name} adds up usage itself")
            if isinstance(n, ast.Name) and n.id == "Run":
                pytest.fail(f"{name} reads runs itself")


def test_the_adapter_calls_publish_once_per_measure():
    src = inspect.getsource(portal_adapter)
    tree = ast.parse(src)
    imported = any(isinstance(n, ast.ImportFrom) and any(a.name == "publish" for a in n.names) for n in ast.walk(tree))
    combine = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "combine")
    assert imported and "publish" in _calls(combine)
    assert portal_adapter.MEASURES == ("calls", "tokens", "usd")


@pytest.fixture(autouse=True)
def _dev(monkeypatch):
    monkeypatch.setenv("DEV_LOGIN", "true")


async def test_each_analytics_route_runs_the_engine_when_called(client, session, monkeypatch):
    from ._portal_helpers import add_people, sign_in, world
    w = await world(client, session)
    await add_people(w, session, "Platform", 5, "pf")
    await sign_in(client, "owner@example.com")
    seen = []
    real = disclosure.publish

    def spy(*a, **k):
        seen.append(1)
        return real(*a, **k)

    monkeypatch.setattr(portal_adapter, "publish", spy)
    for path in ("/home", "/breakdown?by=team", "/breakdown?by=role", "/breakdown?by=account", "/models/mix", "/alerts",
                 f"/tree/nodes/{w['g']['Platform']}/analytics"):
        before = len(seen)
        assert (await client.get(w["base"] + path)).status_code == 200, path
        assert len(seen) - before >= 3, path  # once for calls, once for tokens, once for cost
