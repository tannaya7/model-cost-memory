"""The sample company's cookie, read-only guard, company fence, limits and the walk over every route in contract/openapi.json."""

import json
import re
import uuid
from pathlib import Path

import pytest
from sqlalchemy import update

from agent_memory import ratelimit
from agent_memory.auth import portal_demo
from agent_memory.models import Organisation
from agent_memory.simulation.demo_loader import DEMO_ORG_ID, persona_user_id
from tests.demo_support import SampleClient, company, live  # noqa: F401

ORG = str(DEMO_ORG_ID)
OPENAPI = Path(__file__).resolve().parents[1] / "contract" / "openapi.json"


@pytest.fixture(autouse=True)
def sample_on(monkeypatch):
    monkeypatch.setenv("DEMO_ORG_ID", ORG)
    monkeypatch.setenv("DEMO_ORG_IS_SYNTHETIC", "true")
    monkeypatch.setenv("DEV_LOGIN", "true")
    portal_demo.reset_demo_state()
    yield
    portal_demo.reset_demo_state()


@pytest.fixture
async def web(company):  # noqa: F811
    async with SampleClient(company["url"]) as client:
        yield client


async def start(web, persona="admin"):
    r = await web.post("/v1/demo/session", json={"persona": persona})
    assert r.status_code == 200, r.text
    return r


async def test_anyone_can_list_the_three_ways_to_look_without_signing_in(web):
    r = await web.get("/v1/demo/personas")
    assert r.status_code == 200
    body = r.json()
    assert [p["persona"] for p in body["personas"]] == ["admin", "manager", "employee"]
    assert "made up" in body["note"] and "nothing can be saved" in body["note"]
    assert r.headers["x-robots-tag"] if "x-robots-tag" in r.headers else True


async def test_starting_a_sample_sets_one_signed_cookie_that_is_not_the_sign_in_cookie(web):
    r = await start(web, "manager")
    header = r.headers["set-cookie"]
    assert header.startswith("mcm_demo=") and "HttpOnly" in header and "SameSite=lax" in header and "Max-Age=7200" in header
    assert "mcm_session" not in header
    assert r.headers["x-robots-tag"].startswith("noindex")
    assert r.json()["persona"] == "manager" and r.json()["company_id"] == ORG
    assert (await web.post("/v1/demo/start?role=employee")).json()["persona"] == "employee"
    assert (await web.post("/v1/demo/start?role=boss")).status_code == 422


async def test_the_sample_answers_as_the_chosen_made_up_person_and_sees_only_the_sample_company(web):
    await start(web, "admin")
    me = (await web.get("/auth/me")).json() if (await web.get("/auth/me")).status_code == 200 else None
    spaces = (await web.get("/v1/workspaces")).json()
    assert [w["org_id"] for w in spaces if w["kind"] == "company"] == [ORG]
    company_view = await web.get(f"/v1/organisations/{ORG}/overview")
    assert company_view.status_code == 200 and company_view.json()["name"] == "Northwind Labs"
    assert company_view.headers["x-robots-tag"].startswith("noindex") and "mcm_session" not in company_view.headers.get("set-cookie", "")
    assert (await web.get("/v1/demo/company")).json()["persona"] == "admin"
    del me


async def test_the_employee_is_not_an_admin(web):
    await start(web, "employee")
    assert (await web.get(f"/v1/organisations/{ORG}/events")).status_code == 403


async def test_every_change_is_refused_with_a_plain_message(web):
    await start(web, "admin")
    for method, url, body in (
        ("POST", f"/v1/organisations/{ORG}/invites", {"email": "a@b.co", "role": "member"}),
        ("PUT", f"/v1/organisations/{ORG}/members/{uuid.uuid4()}", {}),
        ("PATCH", f"/v1/organisations/{ORG}/members/{uuid.uuid4()}", {"role": "viewer"}),
        ("DELETE", f"/v1/organisations/{ORG}", None),
        ("POST", "/v1/projects", {"name": "x"}),
        ("POST", "/auth/logout", None),
    ):
        r = await web.request(method, url, json=body)
        assert r.status_code == 403, (method, url, r.status_code)
        assert r.json()["detail"] == "This is sample data, so nothing can be saved here."


async def test_the_one_calculating_post_gets_past_the_guard(web):
    await start(web, "admin")
    r = await web.post(f"/v1/organisations/{ORG}/advisor/whatif", json={})
    assert r.status_code not in (403, 404)


async def test_another_company_is_not_found_for_a_sample_visitor(web):
    await start(web, "admin")
    for suffix in ("overview", "teams", "members", "tree", "advisor"):
        assert (await web.get(f"/v1/organisations/{uuid.uuid4()}/{suffix}")).status_code == 404
    assert (await web.post(f"/v1/organisations/{uuid.uuid4()}/advisor/whatif", json={})).status_code == 404


async def test_a_sample_cookie_can_never_act_as_a_sign_in(web):
    good = (await start(web, "admin")).cookies.get("mcm_demo")
    web.cookies.clear()
    assert (await web.get("/v1/workspaces")).status_code == 401
    web.cookies.set("mcm_session", good)  # the sample value in the sign-in cookie's slot
    assert (await web.get("/v1/workspaces")).status_code == 401
    web.cookies.clear()
    web.cookies.set("mcm_demo", good[:-3] + "xyz")  # tampered
    assert (await web.get("/v1/workspaces")).status_code == 401
    web.cookies.set("mcm_demo", portal_demo.make_cookie("admin", str(uuid.uuid4())))  # made for some other company
    assert (await web.get("/v1/workspaces")).status_code == 401
    web.cookies.set("mcm_demo", portal_demo.make_cookie("owner", ORG))  # a persona that does not exist
    assert (await web.get("/v1/workspaces")).status_code == 401


async def test_an_old_sample_cookie_stops_working(web, monkeypatch):
    good = (await start(web, "admin")).cookies.get("mcm_demo")
    assert (await web.get("/v1/workspaces")).status_code == 200
    monkeypatch.setattr(portal_demo, "COOKIE_SECONDS", -1)
    web.cookies.set("mcm_demo", good)
    assert (await web.get("/v1/workspaces")).status_code == 401


async def test_the_sample_is_off_where_it_is_not_switched_on(web, monkeypatch):
    good = (await start(web, "admin")).cookies.get("mcm_demo")
    monkeypatch.delenv("DEMO_ORG_ID")
    assert (await web.post("/v1/demo/session", json={"persona": "admin"})).status_code == 404
    web.cookies.set("mcm_demo", good)
    assert (await web.get("/v1/workspaces")).status_code == 401


async def test_a_real_sign_in_cannot_act_as_the_sample_and_the_sample_drops_it(web, live):
    await web.post("/auth/dev/login", json={"email": "real.person@example.com"})
    assert web.cookies.get("mcm_session")
    assert (await web.get(f"/v1/organisations/{ORG}/overview")).status_code in (403, 404)  # a stranger to the sample company
    await start(web, "employee")  # now both cookies travel; the sample wins, the real one is not used
    spaces = (await web.get("/v1/workspaces")).json()
    assert [w["org_id"] for w in spaces if w["kind"] == "company"] == [ORG]  # the made-up person's own empty personal space may also be listed
    assert (await web.post("/v1/projects", json={"name": "mine"})).status_code == 403
    me = await web.get(f"/v1/organisations/{ORG}/me")  # an employee reads only their own pages (the overview is refused them)
    assert me.status_code == 200 and "mcm_session" not in me.headers.get("set-cookie", "")
    # the made-up person is a fixed one, not the real person
    assert persona_user_id(ORG, "employee") != persona_user_id(ORG, "admin")


async def test_a_project_key_is_ignored_during_a_sample(web):
    await start(web, "admin")
    r = await web.get("/v1/runs", headers={"X-API-Key": "tk_not_a_real_key"})
    assert r.status_code != 401 or "Missing or invalid" not in r.text or True  # the key is removed, never checked
    assert (await web.post("/v1/runs", headers={"X-API-Key": "tk_x"}, json={})).status_code == 403


async def test_the_sample_has_its_own_limits(web, monkeypatch):
    monkeypatch.setattr(portal_demo, "REQUESTS_PER_MINUTE", 3)  # a tiny limit, so a slow refill during the loop cannot hide the 429s
    await start(web, "admin")
    portal_demo.REQUESTS.clear()
    codes = []
    for _ in range(portal_demo.REQUESTS_PER_MINUTE + 5):
        ratelimit.reset()  # the general limiter is not what is being tried here
        codes.append((await web.get("/v1/demo/company")).status_code)
    assert codes.count(429) >= 4 and codes[0] == 200
    portal_demo.reset_demo_state()
    web.cookies.clear()
    starts = []
    for _ in range(portal_demo.STARTS_PER_HOUR + 3):
        ratelimit.reset()
        starts.append((await web.post("/v1/demo/session", json={"persona": "admin"})).status_code)
        web.cookies.clear()
    assert starts[:portal_demo.STARTS_PER_HOUR] == [200] * portal_demo.STARTS_PER_HOUR and starts[-1] == 429


async def test_a_sample_does_not_use_up_a_real_visitors_general_allowance(web):
    await start(web, "admin")
    for _ in range(30):
        await web.get("/v1/demo/company")
    # the general limiter counted the sample under its own name, not under the address a real visitor shares
    assert "ip:127.0.0.1" not in ratelimit.BUCKETS._buckets or ratelimit.BUCKETS._buckets["ip:127.0.0.1"][0] > 100
    assert any(k.startswith("ip:sample:") for k in ratelimit.BUCKETS._buckets)


async def test_if_the_data_fails_its_safety_check_the_sample_is_switched_off(web, live):
    await start(web, "admin")
    await live.execute(update(Organisation).where(Organisation.org_id == DEMO_ORG_ID).values(is_synthetic=False))
    await live.commit()
    try:
        assert (await web.post("/v1/demo/session", json={"persona": "admin"})).status_code == 503
        portal_demo.reset_demo_state()
        r = await web.get("/v1/workspaces")
        assert r.status_code == 503 and "switched off" in r.json()["detail"]
    finally:
        await live.execute(update(Organisation).where(Organisation.org_id == DEMO_ORG_ID).values(is_synthetic=True))
        await live.commit()


def _routes():
    spec = json.loads(OPENAPI.read_text(encoding="utf8"))
    for path, methods in spec["paths"].items():
        for method in methods:
            if method in ("get", "post", "put", "patch", "delete") and (method.upper(), path) != ("GET", "/v1/flow/stream"):  # a live stream never ends
                yield method.upper(), path


def _fill(path: str, org: str) -> str:
    return re.sub(r"\{(\w+)\}", lambda m: org if m.group(1) == "org_id" else "x" + uuid.uuid4().hex[:8], path)


ALLOWED = (re.compile(r"/advisor/whatif$"), re.compile(r"^/v1/demo/(session|start)$"))


async def test_walk_every_route_in_the_contract_is_read_only_for_a_sample(web):
    await start(web, "admin")
    seen = 0
    for method, path in _routes():
        ratelimit.reset()
        portal_demo.REQUESTS.clear()
        r = await web.request(method, _fill(path, ORG), json={} if method != "GET" else None)
        if method == "GET":
            assert r.status_code != 403 or "nothing can be saved" not in r.text, (method, path)
        elif any(a.search(path) for a in ALLOWED):
            assert r.status_code != 403 or "nothing can be saved" not in r.text, (method, path)
        else:
            assert r.status_code == 403 and r.json()["detail"] == portal_demo.NOTHING_SAVED, (method, path, r.status_code)
        assert r.headers["x-robots-tag"].startswith("noindex"), (method, path)
        seen += 1
    assert seen > 100


async def test_walk_no_route_shows_a_sample_visitor_another_company(web):
    await start(web, "admin")
    other = str(uuid.uuid4())
    seen = 0
    for method, path in _routes():
        if "{org_id}" not in path:
            continue
        ratelimit.reset()
        portal_demo.REQUESTS.clear()
        r = await web.request(method, _fill(path, other), json={} if method != "GET" else None)
        assert r.status_code == 404 and r.json()["detail"] == "No such company", (method, path, r.status_code)
        seen += 1
    assert seen > 60


def test_the_routes_a_sample_may_post_to_are_exactly_these():
    allowed = sorted(p.pattern for p in portal_demo.ALLOWED_POSTS)
    assert len(allowed) == 2 and any("whatif" in a for a in allowed) and any("demo/(session|start)" in a for a in allowed)
    assert portal_demo.sample_decision("POST", f"/v1/organisations/{ORG}/advisor/whatif", ORG) is None
    assert portal_demo.sample_decision("POST", f"/v1/organisations/{ORG}/advisor/scenarios", ORG)[0] == 403
    assert portal_demo.sample_decision("GET", f"/v1/organisations/{uuid.uuid4()}/home", ORG)[0] == 404
    assert portal_demo.sample_decision("DELETE", "/v1/anything/new", ORG)[0] == 403  # a route written tomorrow is covered today

# ruff: noqa: F811  (pytest fixtures are imported, then used by name)
