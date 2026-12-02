"""The route-permission walk (plan 8.2): every (method, route) in the app's own OpenAPI document, called as each kind of caller, and the
status compared with the expectation table in tests/_walk_table.py. A NEW route with no row fails here, so the table stays current.

contract/openapi.json is not read or written: the document is built in memory by app.openapi()."""


import pytest

from agent_memory.auth import portal_demo

from . import _walk_table as T
from ._scope_world import EMAILS, scope_world
from ._teams_helpers import sign_in
from .demo_support import company  # noqa: F401
from ._walk_engine import IDENTITIES, NEVER_WALKED, become, call, routes


@pytest.fixture(autouse=True)
def _dev(monkeypatch):
    monkeypatch.setenv("DEV_LOGIN", "true")


def _letter(identity: str, status: int) -> str:
    if status == 401:
        return "U"
    if status == 403:
        return "F"
    if status == 501:
        return "N"
    if status == 503:
        return "S"
    if status == 404 and identity in ("stranger", "manager_out"):
        return "H"
    assert status < 500 or status in (501, 503), f"server error {status}"
    return "P"


def test_every_route_has_an_expectation_and_no_row_is_stale():
    found = set(routes())
    known = set(T.TABLE) | set(NEVER_WALKED) | T.DEMO_ROUTES
    assert not (found - known), f"NEW routes with no expectation (add a row to tests/_walk_table.py): {sorted(found - known)}"
    assert not (known - found), f"rows for routes that no longer exist: {sorted(known - found)}"
    assert all(len(code) == len(IDENTITIES) and set(code) <= set("PFHUNS") for code in T.TABLE.values())
    assert len(T.TABLE) >= 160


async def test_walk_every_route_as_every_caller(client, session):
    w = await scope_world(client, session)
    wrong = []
    for identity in IDENTITIES:
        await become(client, identity)
        for (method, path), code in sorted(T.TABLE.items()):
            r = await call(client, session, w, identity, method, path)
            got = _letter(identity, r.status_code)
            want = code[IDENTITIES.index(identity)]
            if got != want:
                wrong.append(f"{identity:11} {method:6} {path}: expected {want} got {r.status_code} {r.text[:80]!r}")
    assert not wrong, "\n".join(wrong)


async def test_a_manager_outside_their_part_gets_the_same_404_as_a_made_up_id(client, session):
    w = await scope_world(client, session)
    await sign_in(client, EMAILS["manager"])
    base, g = w["base"], w["g"]
    import uuid
    for tmpl in ("/tree/nodes/{}/analytics",):
        outside = await client.get(base + tmpl.format(g["Sales"]))
        missing = await client.get(base + tmpl.format(uuid.uuid4()))
        assert outside.status_code == missing.status_code == 404 and outside.json() == missing.json()
    # a project outside the branch, and one that does not exist: same status, same body, on every project read
    for path in ("/v1/jobs", "/v1/runs", "/v1/insights/spend", "/v1/limits"):
        a = await client.get(path, headers={"X-Project-Id": w["pids"]["Sales"]})
        b = await client.get(path, headers={"X-Project-Id": "no-such-" + uuid.uuid4().hex[:6]})
        assert a.status_code == b.status_code == 404 and a.json() == b.json(), path
    inside = await client.get("/v1/jobs", headers={"X-Project-Id": w["pids"]["Platform"]})
    assert inside.status_code == 200


async def test_the_routes_the_walk_never_calls_are_still_guarded(client, session):
    w = await scope_world(client, session)
    org = w["org"]
    await sign_in(client, EMAILS["stranger"])  # in no company
    assert (await client.post(f"/v1/organisations/{org}/leave")).status_code == 404
    assert (await client.delete(f"/v1/organisations/{org}", params={"confirm": "Acme"})).status_code == 404
    for who in ("admin", "manager", "viewer", "member"):  # only the owner may delete the company
        await sign_in(client, EMAILS[who])
        assert (await client.delete(f"/v1/organisations/{org}", params={"confirm": "Acme"})).status_code == 403, who
    await client.post("/auth/logout")
    for method, path in (("delete", "/v1/me"), ("post", f"/v1/organisations/{org}/leave"), ("delete", f"/v1/organisations/{org}?confirm=Acme")):
        assert (await client.request(method, path)).status_code == 401, (method, path)


async def test_a_manager_is_read_only_and_never_reads_text_in_any_project(client, session):
    w = await scope_world(client, session)
    await sign_in(client, EMAILS["manager"])
    h = {"X-Project-Id": w["pids"]["Platform"]}
    for method, path in (("post", "/v1/runs"), ("post", "/v1/jobs"), ("post", "/v1/limits"), ("put", "/v1/provider-key")):
        r = await client.request(method, path, headers=h, json={})
        assert r.status_code == 403, (path, r.status_code)
    # not even the manager's own company role (a member) reaches write rights on a project through the branch
    assert (await client.get("/v1/projects", params={"workspace": w["org"]})).json()
    listed = {p["project_id"]: p["role"] for p in (await client.get("/v1/projects", params={"workspace": w["org"]})).json()}
    assert listed == {w["pids"]["Platform"]: "viewer"}  # Sales' project is not even listed


async def test_demo_is_read_only_on_every_route(company, monkeypatch):
    """A sample visitor: every write except the one pure calculation is refused with the sample company's own sentence."""
    import re
    import uuid

    from agent_memory import ratelimit
    from agent_memory.simulation.demo_loader import DEMO_ORG_ID

    from .demo_support import SampleClient

    org = str(DEMO_ORG_ID)
    monkeypatch.setenv("DEMO_ORG_ID", org)
    monkeypatch.setenv("DEMO_ORG_IS_SYNTHETIC", "true")
    portal_demo.reset_demo_state()
    allowed = (re.compile(r"/advisor/whatif$"), re.compile(r"^/v1/demo/(session|start)$"))
    async with SampleClient(company["url"]) as web:
        assert (await web.post("/v1/demo/session", json={"persona": "admin"})).status_code == 200
        seen = 0
        for method, path in routes():
            if (method, path) in NEVER_WALKED:
                continue
            ratelimit.reset()
            portal_demo.REQUESTS.clear()
            url = re.sub(r"\{(\w+)\}", lambda m: org if m.group(1) == "org_id" else "x" + uuid.uuid4().hex[:8], path)
            r = await web.request(method, url, json={} if method != "GET" else None)
            if method != "GET" and not any(a.search(path) for a in allowed):
                assert r.status_code == 403 and r.json()["detail"] == portal_demo.NOTHING_SAVED, (method, path, r.status_code)
            else:
                assert not (r.status_code == 403 and "nothing can be saved" in r.text), (method, path)
            seen += 1
        assert seen > 150
    portal_demo.reset_demo_state()

# ruff: noqa: F811  (pytest fixtures are imported, then used by name)
