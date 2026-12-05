"""The sample company ("Northwind Labs"): anyone may look, nobody may change anything.

How a visitor becomes a made-up person
- POST /v1/demo/session (or /v1/demo/start) with a persona (admin, manager or employee) sets ONE cookie, `mcm_demo`: signed, HttpOnly,
  SameSite=Lax, two hours, holding only the persona and the sample company's id. It is a different cookie from the sign-in cookie
  (`mcm_session`). A sign-in cookie is never read as a sample cookie and a sample cookie is never read as a sign-in cookie: the signing
  key and purpose differ, and while a valid sample cookie is present the sign-in cookie and any project key are removed from the request.
- The ordinary company routes then answer as that made-up person (their fixed user id, see simulation/demo_loader.persona_user_id), so the
  sample shows what the real permission rules show. There are no separate sample data routes.

What a sample request can never do (deny by default, one place: the two middlewares below, installed on the app)
- Change anything. Every request that is not GET, HEAD or OPTIONS gets 403 "This is sample data, so nothing can be saved here." The only
  exceptions: POST .../advisor/whatif (it only calculates), and the two cookie-only entry routes /v1/demo/session and /v1/demo/start
  (they write nothing but a choice of persona). A route added tomorrow is covered without anyone remembering.
- See another company: a path naming any company except the sample company answers 404.
- Use a real person's session, or a project key.
- Be indexed (X-Robots-Tag: noindex) or cached.
- Flood the server: sample requests have their own, stricter bucket (300 a minute per address, 30 sample starts an hour) and sit in a
  separate bucket of the general limiter, so they cannot use up a real user's allowance.
No prompt or answer is stored in the sample company (the loader writes none), so none can be returned.

Safety checks on the data: the company row must be flagged made-up, and every member must have an example.invalid address and a made-up
sign-in id. Checked when a visitor starts a sample (every time) and again at most every five minutes while serving. If a check fails the
sample is switched off (503).
"""

from __future__ import annotations

import json
import re
import time
import uuid
from http.cookies import SimpleCookie
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from itsdangerous import BadSignature, URLSafeTimedSerializer
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.middleware import Middleware

from ..config import MIN_SECRET_KEY_LENGTH, Settings, demo_org_config_problems, get_settings
from ..db import get_session
from ..models import Membership, Organisation, User
from ..ratelimit import TokenBuckets, client_ip
from ..security import derive
from .portal_schemas import DemoCompanyOut, DemoStartOut, NotBuilt

router = APIRouter(tags=["sample company"], responses={501: {"model": NotBuilt}})
O = "/v1/organisations/{org_id}"

DEMO_COOKIE = "mcm_demo"
REAL_COOKIE = "mcm_session"
COOKIE_SECONDS = 2 * 3600
READ_METHODS = ("GET", "HEAD", "OPTIONS")
NOTHING_SAVED = "This is sample data, so nothing can be saved here."
NOT_SWITCHED_ON = "The sample company is not switched on here."
SWITCHED_OFF = "The sample company is switched off because its data did not pass a safety check."
NO_SUCH_COMPANY = "No such company"
REQUESTS_PER_MINUTE = 300
STARTS_PER_HOUR = 30
RECHECK_SECONDS = 300
SAMPLE_ADDRESS_END = "@example.invalid"
PERSONA_NAMES = ("admin", "manager", "employee")
Persona = Literal["admin", "manager", "employee"]

# The POSTs a sample visitor may make. The first only calculates; the other two only choose which made-up person to look as.
ALLOWED_POSTS = (re.compile(r"^/v1/organisations/[^/]+/advisor/whatif/?$"), re.compile(r"^/v1/demo/(session|start)/?$"))
_ORG_IN_PATH = re.compile(r"/organisations/([^/]+)")

PERSONAS = {
    "admin": ("Explore as Admin", "The whole company: spending, plans, savings and the groups. Groups with too few people stay hidden."),
    "manager": ("Explore as Manager", "Only the Support department. Groups with fewer than 5 people are hidden, and nothing outside the department shows."),
    "employee": ("Explore as Employee", "Only your own use and your team's average. Nothing about anyone else."),
}


class DemoPersonaOut(BaseModel):
    persona: Persona
    title: str
    what_you_see: str


class DemoPersonasOut(BaseModel):
    company_name: str
    personas: list[DemoPersonaOut]
    note: str


class DemoSessionIn(BaseModel):
    persona: Persona


# ----------------------------------------------------------------------------------------------------------------------
# The cookie

_FALLBACK_SECRET = uuid.uuid4().hex * 2  # no SECRET_KEY (a laptop): sample cookies then do not survive a restart


def _serializer(settings: Settings | None = None) -> URLSafeTimedSerializer:
    secret = (settings or get_settings()).secret_key
    key = derive(secret, "sample-company-cookie").hex() if len(secret) >= MIN_SECRET_KEY_LENGTH else _FALLBACK_SECRET
    return URLSafeTimedSerializer(key, salt="tokenheron-sample-company-v1")


def make_cookie(persona: str, org_id: str, settings: Settings | None = None) -> str:
    return _serializer(settings).dumps({"p": persona, "o": str(org_id)})


def read_cookie(raw: str | None, settings: Settings | None = None) -> str | None:
    """The persona in a valid, unexpired sample cookie for THIS sample company, else None."""
    settings = settings or get_settings()
    if not raw or not demo_configured(settings):
        return None
    try:
        data = _serializer(settings).loads(raw, max_age=COOKIE_SECONDS)
    except BadSignature:
        return None
    if not isinstance(data, dict) or data.get("p") not in PERSONA_NAMES or data.get("o") != str(uuid.UUID(settings.demo_org_id)):
        return None
    return data["p"]


def demo_configured(settings: Settings) -> bool:
    return bool(settings.demo_org_id) and not demo_org_config_problems(settings)


# ----------------------------------------------------------------------------------------------------------------------
# The data check

async def demo_org_problem(session: AsyncSession, org_id: uuid.UUID) -> str | None:
    """Why the sample company must not be served, or None when it is safe. Reads only."""
    org = await session.get(Organisation, org_id)
    if org is None or org.deleted_at is not None:
        return "the sample company does not exist"
    if not org.is_synthetic:
        return "the company is not marked as made-up"
    rows = (await session.execute(select(User.email, User.google_sub).join(Membership, Membership.user_id == User.user_id)
                                  .where(Membership.org_id == org_id))).all()
    if not rows:
        return "the sample company has no people"
    for email, sub in rows:
        if not email.lower().endswith(SAMPLE_ADDRESS_END):
            return "a member has an address that does not end in example.invalid"
        if not sub.startswith("demo:"):
            return "a member has a real sign-in id"
    return None


_checked: dict[str, tuple[float, str | None]] = {}


def reset_demo_state() -> None:
    """Forget cached checks and counters (tests call this between tests)."""
    _checked.clear()
    REQUESTS.clear()
    _starts.clear()


async def _cached_problem(app, org_id: uuid.UUID) -> str | None:
    hit = _checked.get(str(org_id))
    if hit and time.monotonic() - hit[0] < RECHECK_SECONDS:
        return hit[1]
    factory = app.dependency_overrides.get(get_session, get_session)
    problem = None
    async for session in factory():
        problem = await demo_org_problem(session, org_id)
    _checked[str(org_id)] = (time.monotonic(), problem)
    return problem


# ----------------------------------------------------------------------------------------------------------------------
# Limits and the one decision

REQUESTS = TokenBuckets()
_starts: dict[str, list[float]] = {}


def starts_allowed(ip: str, now: float | None = None) -> bool:
    now = time.monotonic() if now is None else now
    recent = [t for t in _starts.get(ip, []) if now - t < 3600]
    if len(recent) >= STARTS_PER_HOUR:
        _starts[ip] = recent
        return False
    recent.append(now)
    _starts[ip] = recent
    return True


def sample_decision(method: str, path: str, org_id: str) -> tuple[int, str] | None:
    """None when a sample visitor may make this request; otherwise (status, plain message). Pure, so it is easy to test."""
    named = _ORG_IN_PATH.search(path)
    if named:
        try:
            same = uuid.UUID(named.group(1)) == uuid.UUID(org_id)
        except ValueError:
            same = False
        if not same:
            return 404, NO_SUCH_COMPANY
    if method.upper() in READ_METHODS:
        return None
    if method.upper() == "POST" and any(p.match(path) for p in ALLOWED_POSTS):
        return None
    return 403, NOTHING_SAVED


async def require_readonly_for_sample(request: Request) -> None:
    """The same rule as a FastAPI dependency, for any route that wants to say it out loud. The middleware already enforces it everywhere."""
    sample = request.scope.get("sample")
    if sample:
        refused = sample_decision(request.method, request.url.path, sample["org_id"])
        if refused:
            raise HTTPException(*refused)


# ----------------------------------------------------------------------------------------------------------------------
# The two middlewares (plain ASGI, so streams pass through)

async def _json(send, status: int, detail: str) -> None:
    body = json.dumps({"detail": detail}).encode()
    await send({"type": "http.response.start", "status": status, "headers": [
        (b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()),
        (b"x-robots-tag", b"noindex, nofollow"), (b"cache-control", b"no-store")]})
    await send({"type": "http.response.body", "body": body})


def _cookies(scope) -> dict[str, str]:
    jar: SimpleCookie = SimpleCookie()
    for k, v in scope.get("headers", []):
        if k == b"cookie":
            try:
                jar.load(v.decode("latin-1"))
            except Exception:  # a malformed cookie header is simply not a sample cookie
                return {}
    return {k: m.value for k, m in jar.items()}


class SampleOuterMiddleware:
    """Outermost: spots a valid sample cookie, applies the sample limits and the deny-by-default rule, and removes everything that could
    make the request act as a real caller. Requests without a valid sample cookie pass through untouched."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        settings = get_settings()
        persona = read_cookie(_cookies(scope).get(DEMO_COOKIE), settings)
        if persona is None:
            await self.app(scope, receive, send)
            return
        org_id = str(uuid.UUID(settings.demo_org_id))
        ip = client_ip(scope)
        if REQUESTS.take(ip, REQUESTS_PER_MINUTE) > 0:
            await _json(send, 429, "Too many requests; slow down and try again shortly")
            return
        refused = sample_decision(scope["method"], scope["path"], org_id)
        if refused:
            await _json(send, *refused)
            return
        headers = [(k, v) for k, v in scope["headers"] if k not in (b"cookie", b"x-api-key", b"authorization")]
        scope = dict(scope, headers=headers, client=("sample:" + ip, 0), sample={"persona": persona, "org_id": org_id})

        async def guarded_send(message):
            if message["type"] == "http.response.start":
                out = [(k, v) for k, v in message["headers"] if not (k == b"set-cookie" and v.startswith(REAL_COOKIE.encode() + b"="))]
                out += [(b"x-robots-tag", b"noindex, nofollow"), (b"cache-control", b"no-store")]
                message = dict(message, headers=out)
            await send(message)

        await self.app(scope, receive, guarded_send)


class SampleInnerMiddleware:
    """Innermost (below the sign-in cookie reader): makes the ordinary routes see the persona's made-up user, after the data check."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        sample = scope.get("sample") if scope["type"] == "http" else None
        if not sample:
            await self.app(scope, receive, send)
            return
        from ..simulation.demo_loader import persona_user_id

        problem = await _cached_problem(scope["app"], uuid.UUID(sample["org_id"]))
        if problem:
            await _json(send, 503, SWITCHED_OFF)
            return
        session = scope["session"]  # the reader's own session object (it expects to keep it); the outer middleware drops its cookie
        session.clear()
        session["user_id"] = str(persona_user_id(sample["org_id"], sample["persona"]))
        session["epoch"] = 0
        await self.app(scope, receive, send)


def install(app) -> None:
    """Put both middlewares on the app (once). The outer one runs first of all; the inner one runs last, after the sign-in cookie is read."""
    if getattr(app.state, "sample_company_installed", False):
        return
    app.user_middleware.insert(0, Middleware(SampleOuterMiddleware))
    app.user_middleware.append(Middleware(SampleInnerMiddleware))
    app.middleware_stack = None  # rebuilt on the next request
    app.state.sample_company_installed = True


# ----------------------------------------------------------------------------------------------------------------------
# Routes

def _need_demo(settings: Settings) -> uuid.UUID:
    if not demo_configured(settings):
        raise HTTPException(404, NOT_SWITCHED_ON)
    return uuid.UUID(settings.demo_org_id)


@router.get("/v1/demo/personas", response_model=DemoPersonasOut, summary="The three ways to look at the sample company",
            description="Needs: nothing. Plain names and one sentence each.")
async def demo_personas(request: Request, session: AsyncSession = Depends(get_session)) -> DemoPersonasOut:
    org_id = _need_demo(get_settings())
    org = await session.get(Organisation, org_id)
    return DemoPersonasOut(
        company_name=org.name if org else "Northwind Labs",
        personas=[DemoPersonaOut(persona=k, title=t, what_you_see=w) for k, (t, w) in PERSONAS.items()],
        note="Northwind Labs is made up. Everything here is sample data, and nothing can be saved.")


async def _start(persona: str, request: Request, response: Response, session: AsyncSession) -> DemoStartOut:
    settings = get_settings()
    org_id = _need_demo(settings)
    if persona not in PERSONA_NAMES:
        raise HTTPException(422, "Choose admin, manager or employee")
    if not starts_allowed(client_ip(request.scope)):
        raise HTTPException(429, "Too many sample starts from this address. Please try again in a while.")
    problem = await demo_org_problem(session, org_id)
    _checked[str(org_id)] = (time.monotonic(), problem)
    if problem:
        raise HTTPException(503, SWITCHED_OFF)
    response.set_cookie(DEMO_COOKIE, make_cookie(persona, str(org_id), settings), max_age=COOKIE_SECONDS, httponly=True, samesite="lax",
                        secure=settings.is_public, path="/")
    response.headers["X-Robots-Tag"] = "noindex, nofollow"
    return DemoStartOut(persona=persona, expires_in_seconds=COOKIE_SECONDS, company_id=org_id)


@router.post("/v1/demo/session", response_model=DemoStartOut, summary="Start looking at the sample company",
             description="Needs: nothing (rate-limited). Sets a sample-only cookie; changes are always turned off.")
async def demo_session(body: DemoSessionIn, request: Request, response: Response,
                       session: AsyncSession = Depends(get_session)) -> DemoStartOut:
    return await _start(body.persona, request, response, session)


@router.post("/v1/demo/start", response_model=DemoStartOut, summary="Start looking at the sample company",
             description="Needs: nothing (rate-limited). Sets a sample-only cookie; changes are always turned off.")
async def demo_start(request: Request, response: Response, role: str = "admin",
                     session: AsyncSession = Depends(get_session)) -> DemoStartOut:
    return await _start(role, request, response, session)


@router.get("/v1/demo/company", response_model=DemoCompanyOut, summary="The sample company", description="Needs: a sample session.")
async def demo_company(request: Request, session: AsyncSession = Depends(get_session),
                       _guard: None = Depends(require_readonly_for_sample)) -> DemoCompanyOut:
    sample = request.scope.get("sample")
    if not sample:
        raise HTTPException(401, "Start the sample first")
    org = await session.get(Organisation, uuid.UUID(sample["org_id"]))
    return DemoCompanyOut(company_id=org.org_id, name=org.name, persona=sample["persona"])


# The app is built before this module is imported by api.py, so the guard can put itself on it: nothing else has to remember.
def _self_install() -> None:
    try:
        from .. import api
    except ImportError:  # pragma: no cover
        return
    app = getattr(api, "app", None)
    if app is not None:
        install(app)


_self_install()
