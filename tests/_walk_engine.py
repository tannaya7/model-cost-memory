"""The route walker used by the permission-walk and no-person-field tests: every (method, path) from the app's own OpenAPI document
(built in memory by app.openapi(); contract/openapi.json is never read or written), a minimal valid body for each, and one call per caller."""

import uuid


from agent_memory import ratelimit
from agent_memory.api import app
from agent_memory.models import Project

from ._scope_world import EMAILS
from ._teams_helpers import sign_in

WRITE = ("post", "put", "patch", "delete")
IDENTITIES = ("owner", "admin", "manager", "manager_out", "viewer", "employee", "stranger", "key")
WHO = {"owner": "owner", "admin": "admin", "manager": "manager", "manager_out": "manager2", "viewer": "viewer", "employee": "member", "stranger": "stranger"}
# Never walked: these end the session, delete the caller or stream forever. Each has its own targeted test in test_route_permission_walk.py.
NEVER_WALKED = {
    ("POST", "/auth/logout"): "ends the session being walked",
    ("POST", "/auth/dev/login"): "signs in as someone else",
    ("GET", "/auth/google/login"): "starts a redirect to Google",
    ("GET", "/auth/google/callback"): "finishes a Google sign-in",
    ("GET", "/v1/flow/stream"): "never ends (a live stream)",
    ("DELETE", "/v1/me"): "deletes the caller's account",
    ("POST", "/v1/organisations/{org_id}/leave"): "removes the caller from the company",
    ("DELETE", "/v1/organisations/{org_id}"): "deletes the company",
    ("POST", "/v1/organisations"): "makes the caller the owner of a second company, which changes later answers for that caller",
}
# Query strings that make a permitted write harmless (a preview) or valid.
QUERY_OVERRIDES = {("POST", "/v1/organisations/{org_id}/invites/bulk"): {"dry_run": "true"}}


def routes() -> list[tuple[str, str]]:
    spec = app.openapi()
    return sorted((m.upper(), p) for p, ms in spec["paths"].items() for m in ms if m in ("get", "post", "put", "patch", "delete"))


def _resolve(spec, node):
    while isinstance(node, dict) and "$ref" in node:
        node = spec["components"]["schemas"][node["$ref"].split("/")[-1]]
    return node


def sample(spec, node, name=""):
    """The smallest valid value for a schema: required fields only, the schema's own default if it has one."""
    node = _resolve(spec, node)
    if "default" in node and node["default"] is not None:
        return node["default"]
    for key in ("anyOf", "oneOf"):
        if key in node:
            opts = [o for o in node[key] if o.get("type") != "null"]
            return sample(spec, opts[0], name)
    if "allOf" in node:
        return sample(spec, node["allOf"][0], name)
    if "enum" in node:
        return node["enum"][0]
    if "const" in node:
        return node["const"]
    t = node.get("type")
    if t == "object" or "properties" in node:
        props = node.get("properties", {})
        return {k: sample(spec, props[k], k) for k in node.get("required", []) if k in props}
    if t == "array":
        return [sample(spec, node["items"], name)] if node.get("minItems") else []
    if t == "integer":
        return max(1, node.get("minimum", 1))
    if t == "number":
        return max(1.0, node.get("minimum", 1.0))
    if t == "boolean":
        return False
    fmt = node.get("format")
    if fmt == "uuid":
        return str(uuid.uuid4())
    if fmt == "email" or name == "email":
        return f"walk{uuid.uuid4().hex[:6]}@example.com"
    return ("walk" + uuid.uuid4().hex[:8])[: node.get("maxLength", 40)].ljust(node.get("minLength", 1), "x")


def body_for(method: str, path: str):
    op = app.openapi()["paths"][path][method.lower()]
    schema = (((op.get("requestBody") or {}).get("content") or {}).get("application/json") or {}).get("schema")
    return None if schema is None else sample(app.openapi(), schema)


def required_query(method: str, path: str) -> dict:
    out = {}
    for p in app.openapi()["paths"][path][method.lower()].get("parameters", []):
        if p["in"] == "query" and p.get("required"):
            out[p["name"]] = sample(app.openapi(), p["schema"], p["name"])
    return {**out, **QUERY_OVERRIDES.get((method, path), {})}


async def fresh_project(session, w) -> str:
    """A company project nobody else uses, in Platform, so a walked write that really succeeds cannot spoil the next caller's call."""
    pid = "walk-" + uuid.uuid4().hex[:10]
    session.add(Project(project_id=pid, api_key_hash=uuid.uuid4().hex, organisation_id=uuid.UUID(w["org"]), name=pid, team_id=uuid.UUID(w["g"]["Platform"])))
    await session.commit()
    return pid


async def fill(session, w, method: str, path: str) -> str:
    """Path parameters: the real company and the real Tech group for reads; for writes a throwaway project or a made-up id, so a permitted write is harmless."""
    out = path
    for name in set(__import__("re").findall(r"\{(\w+)\}", path)):
        if name == "org_id":
            val = w["org"]
        elif name == "group_id":
            val = w["g"]["Tech"] if method == "GET" else str(uuid.uuid4())
        elif name == "project_id":
            val = w["pids"]["Platform"] if method == "GET" else await fresh_project(session, w)
        elif name == "team_id" and method == "GET":
            val = w["g"]["Tech"]
        elif name in ("user_id",):
            val = str(uuid.uuid4())
        elif name == "job":
            val = "no-such-task"
        elif name == "token":
            val = "walk-token-" + uuid.uuid4().hex
        else:
            val = str(uuid.uuid4())
        out = out.replace("{" + name + "}", val)
    return out


async def call(client, session, w, identity: str, method: str, path: str):
    ratelimit.reset()
    url = await fill(session, w, method, path)
    kw = {"params": required_query(method, path), "headers": {}}
    body = body_for(method, path)
    if body is not None:
        kw["json"] = body
    if identity == "key":
        kw["headers"]["X-API-Key"] = w["keys"]["Platform"]
    else:
        kw["headers"]["X-Project-Id"] = w["pids"]["Platform"]
    return await client.request(method, url, **kw)


async def become(client, identity: str):
    if identity == "key":
        await client.post("/auth/logout")
    else:
        await sign_in(client, EMAILS[WHO[identity]])
