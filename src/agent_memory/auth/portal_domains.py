"""Join by company address: a company proves it owns an email domain, then people who sign in with a Google-verified address at that
domain join on their own as employees.

Safety, in order:
- The domain is proven first. We generate a random token; an owner or admin publishes it as a DNS TXT record on the domain and presses
  Check. Only a DNS answer containing the token marks the domain proven, so nobody can claim a domain they do not control. Only one
  company can hold a domain as proven (a database rule), so a proven domain cannot be taken over.
- Free-mail domains (gmail.com, outlook.com, yahoo.com and the like) are always refused: anyone can get an address there.
- Only an address the sign-in provider says is verified counts (the Google callback checks this and passes it on). The domain must match
  exactly: a subdomain is not the domain.
- The switch is off until an owner or admin turns it on, and can be turned off at any time; it can only be on for a proven domain.
- A joiner gets the lowest working role (member, shown as employee) in the chosen landing group (none = unassigned). Someone who
  already has a seat in the company, left, or was removed is never re-added by this: they need an invite.
- Every join is written to the company's event log as `joined_by_domain` (role and domain only, the same kind of detail an accepted
  invite stores). Nothing is emailed.
"""

from __future__ import annotations

import logging
import re
import secrets
import uuid
from datetime import UTC, datetime

import httpx
from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_session
from ..models import Membership, OrgDomain, OrgEvent, Organisation, Team, User
from ..schemas import Model
from .access import current_user, role_in
from .departures import team_event

log = logging.getLogger("agent_memory.domains")
router = APIRouter(tags=["join by company address"])
O = "/v1/organisations/{org_id}"

ADMIN_ROLES = ("owner", "admin")
JOIN_ROLE = "member"  # the lowest working role (an employee: sees only their own use)
TXT_HOST = "_tokenheron"
MAX_DOMAINS = 10
DOMAIN_RE = re.compile(r"^(?=.{4,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")
FREE_MAIL = frozenset({
    "gmail.com", "googlemail.com", "outlook.com", "hotmail.com", "live.com", "msn.com", "yahoo.com", "ymail.com", "rocketmail.com",
    "aol.com", "icloud.com", "me.com", "mac.com", "proton.me", "protonmail.com", "pm.me", "gmx.com", "gmx.net", "gmx.de", "mail.com",
    "zoho.com", "yandex.com", "yandex.ru", "mail.ru", "qq.com", "163.com", "126.com", "naver.com", "hey.com", "fastmail.com",
    "tutanota.com", "tuta.io", "hotmail.co.uk", "yahoo.co.uk", "yahoo.co.in", "yahoo.in", "rediffmail.com", "web.de", "t-online.de",
    "comcast.net", "att.net", "sbcglobal.net", "verizon.net", "btinternet.com", "orange.fr", "free.fr", "libero.it", "mailinator.com",
})
FREE_WORDS = "Free email services such as Gmail, Outlook and Yahoo cannot be used: anyone in the world can get an address there."


def txt_name(domain: str) -> str:
    return f"{TXT_HOST}.{domain}"


def txt_value(token: str) -> str:
    return f"tokenheron-verify={token}"


async def lookup_txt(name: str) -> list[str]:
    """The TXT strings published at `name`, by a DNS-over-HTTPS lookup. Tests replace this function. Any failure is an empty answer."""
    try:
        async with httpx.AsyncClient(timeout=6) as c:
            r = await c.get("https://cloudflare-dns.com/dns-query", params={"name": name, "type": "TXT"}, headers={"accept": "application/dns-json"})
        r.raise_for_status()
        return [str(a.get("data", "")).strip('"') for a in r.json().get("Answer", []) if a.get("type") == 16]
    except Exception as exc:  # no answer is the same as "not published yet"
        log.warning("dns lookup failed: %s", type(exc).__name__)
        return []


def clean_domain(raw: str) -> str:
    d = raw.strip().lower()
    if "@" in d:
        d = d.rsplit("@", 1)[1]
    d = d.removeprefix("https://").removeprefix("http://").split("/")[0].rstrip(".")
    if d.startswith("www."):
        d = d[4:]
    return d


def domain_problem(domain: str) -> str | None:
    if not DOMAIN_RE.match(domain):
        return "That does not look like a company web address. Type it like example.com."
    if domain in FREE_MAIL:
        return FREE_WORDS
    return None


# ------------------------------------------------------------------ shapes
class DomainIn(Model):
    domain: str


class AutoJoinIn(Model):
    enabled: bool = False
    landing_group_id: uuid.UUID | None = None


class DomainOut(Model):
    domain_id: uuid.UUID
    domain: str
    verified: bool
    auto_join_enabled: bool
    landing_group_id: uuid.UUID | None = None
    landing_group_name: str | None = None
    txt_name: str
    txt_value: str
    txt_line: str
    note: str | None = None


class GroupChoice(Model):
    group_id: uuid.UUID
    name: str


class DomainsOut(Model):
    domains: list[DomainOut]
    groups: list[GroupChoice]
    free_mail_note: str
    joins_as: str


def _out(d: OrgDomain, group_name: str | None = None, note: str | None = None) -> DomainOut:
    n, v = txt_name(d.domain), txt_value(d.token)
    return DomainOut(domain_id=d.domain_id, domain=d.domain, verified=d.verified_at is not None, auto_join_enabled=d.auto_join_enabled,
                     landing_group_id=d.landing_group_id, landing_group_name=group_name, txt_name=n, txt_value=v, txt_line=f"{n}  TXT  {v}", note=note)


async def _admin(session: AsyncSession, user: User, org_id: uuid.UUID) -> None:
    role = await role_in(session, user.user_id, org_id)
    if role is None:
        raise HTTPException(404, "No such company among yours")
    if role not in ADMIN_ROLES:
        raise HTTPException(403, f"Your role ({role}) cannot do this: only owners and admins set up joining by company address.")


async def _group_name(session: AsyncSession, d: OrgDomain) -> str | None:
    if d.landing_group_id is None:
        return None
    t = await session.get(Team, d.landing_group_id)
    return t.name if t is not None and t.deleted_at is None else None


async def _mine(session: AsyncSession, org_id: uuid.UUID, domain_id: uuid.UUID, lock: bool = False) -> OrgDomain:
    stmt = select(OrgDomain).where(OrgDomain.org_id == org_id, OrgDomain.domain_id == domain_id)
    d = (await session.execute(stmt.with_for_update() if lock else stmt)).scalar_one_or_none()
    if d is None:
        raise HTTPException(404, "No such domain in this company")
    return d


def _event(session: AsyncSession, org_id, actor, action: str, target=None, **detail) -> None:
    session.add(OrgEvent(org_id=org_id, actor_user_id=actor, action=action, target_user_id=target, detail=detail))


# ------------------------------------------------------------------ routes
@router.get(O + "/domains", response_model=DomainsOut, summary="Company domains for joining by address", description="Needs: an owner or admin.")
async def list_domains(org_id: uuid.UUID, user: User = Depends(current_user), session: AsyncSession = Depends(get_session)) -> DomainsOut:
    await _admin(session, user, org_id)
    rows = (await session.execute(select(OrgDomain).where(OrgDomain.org_id == org_id).order_by(OrgDomain.created_at))).scalars().all()
    teams = (await session.execute(select(Team).where(Team.org_id == org_id, Team.deleted_at.is_(None)).order_by(Team.name))).scalars().all()
    return DomainsOut(domains=[_out(d, await _group_name(session, d)) for d in rows], groups=[GroupChoice(group_id=t.team_id, name=t.name) for t in teams], free_mail_note=FREE_WORDS,
                      joins_as="Employee: sees only their own use. They land in the group you choose, or unassigned.")


@router.post(O + "/domains", response_model=DomainOut, status_code=201, summary="Add a company domain", description="Needs: an owner or admin. Free-mail domains are refused.")
async def add_domain(org_id: uuid.UUID, body: DomainIn, user: User = Depends(current_user), session: AsyncSession = Depends(get_session)) -> DomainOut:
    await _admin(session, user, org_id)
    domain = clean_domain(body.domain)
    problem = domain_problem(domain)
    if problem:
        raise HTTPException(422, problem)
    count = len((await session.execute(select(OrgDomain.domain_id).where(OrgDomain.org_id == org_id))).all())
    if count >= MAX_DOMAINS:
        raise HTTPException(409, f"A company can list up to {MAX_DOMAINS} domains.")
    d = OrgDomain(org_id=org_id, domain=domain, token=secrets.token_hex(16), created_by=user.user_id)
    session.add(d)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(409, "This domain is already on your list.") from None
    _event(session, org_id, user.user_id, "domain_added", domain=domain)
    await session.commit()
    return _out(d)


@router.post(O + "/domains/{domain_id}/verify", response_model=DomainOut, summary="Check the DNS record for a domain",
             description="Needs: an owner or admin. Looks for the token in a DNS TXT record on the domain; proves the domain when found.")
async def verify_domain(org_id: uuid.UUID, domain_id: uuid.UUID, user: User = Depends(current_user), session: AsyncSession = Depends(get_session)) -> DomainOut:
    await _admin(session, user, org_id)
    d = await _mine(session, org_id, domain_id)
    if d.verified_at is not None:
        return _out(d, await _group_name(session, d))
    found = await lookup_txt(txt_name(d.domain))
    if txt_value(d.token) not in [f.strip() for f in found]:
        return _out(d, note="We could not find the line yet. DNS changes can take a few minutes (sometimes longer). Check it was added exactly as shown, then press Check again.")
    d = await _mine(session, org_id, domain_id, lock=True)
    d.verified_at = datetime.now(UTC)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(409, "This domain is already proven by another company, so it cannot be used here.") from None
    _event(session, org_id, user.user_id, "domain_verified", domain=d.domain)
    await session.commit()
    return _out(d)


@router.put(O + "/domains/{domain_id}/auto-join", response_model=DomainOut, summary="Switch joining by company address on or off",
            description="Needs: an owner or admin. Can only be switched on for a proven domain.")
async def set_auto_join(org_id: uuid.UUID, domain_id: uuid.UUID, body: AutoJoinIn, user: User = Depends(current_user),
                        session: AsyncSession = Depends(get_session)) -> DomainOut:
    await _admin(session, user, org_id)
    d = await _mine(session, org_id, domain_id, lock=True)
    if body.enabled and d.verified_at is None:
        raise HTTPException(409, "Prove the domain first (add the line to your DNS and press Check).")
    team = None
    if body.landing_group_id is not None:
        team = await session.get(Team, body.landing_group_id)
        if team is None or team.org_id != org_id or team.deleted_at is not None:
            raise HTTPException(404, "No such group in this company")
    d.auto_join_enabled, d.landing_group_id = body.enabled, body.landing_group_id
    _event(session, org_id, user.user_id, "domain_auto_join_on" if body.enabled else "domain_auto_join_off", domain=d.domain,
           **({"team_id": str(body.landing_group_id)} if body.landing_group_id else {}))
    await session.commit()
    return _out(d, team.name if team is not None else None)


@router.delete(O + "/domains/{domain_id}", status_code=204, summary="Remove a company domain", description="Needs: an owner or admin. Stops joining by that address at once.")
async def remove_domain(org_id: uuid.UUID, domain_id: uuid.UUID, user: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    await _admin(session, user, org_id)
    d = await _mine(session, org_id, domain_id)
    _event(session, org_id, user.user_id, "domain_removed", domain=d.domain)
    await session.delete(d)
    await session.commit()
    return Response(status_code=204)


# ------------------------------------------------------------------ the sign-in hook
async def join_by_domain(session: AsyncSession, user: User, email_verified: bool) -> list[uuid.UUID]:
    """Called after a sign-in. Adds the person as an employee to every company that proved their address's domain and switched joining on.
    Does nothing unless the sign-in provider reported the address as verified. Returns the companies joined."""
    if email_verified is not True:
        return []
    email = (user.email or "").strip().lower()
    if email.count("@") != 1:
        return []
    domain = email.rsplit("@", 1)[1]
    if domain in FREE_MAIL:
        return []
    rows = (await session.execute(
        select(OrgDomain, Organisation).join(Organisation, Organisation.org_id == OrgDomain.org_id).where(
            OrgDomain.domain == domain, OrgDomain.verified_at.is_not(None), OrgDomain.auto_join_enabled.is_(True), Organisation.deleted_at.is_(None))
    )).all()
    joined: list[uuid.UUID] = []
    for d, org in rows:
        if await session.get(Membership, (org.org_id, user.user_id)) is not None:
            continue  # already in, or left or was removed earlier: only an invite brings them back
        team = await session.get(Team, d.landing_group_id) if d.landing_group_id else None
        team_id = team.team_id if team is not None and team.deleted_at is None and team.org_id == org.org_id else None
        session.add(Membership(org_id=org.org_id, user_id=user.user_id, role=JOIN_ROLE, team_id=team_id))
        if team_id is not None:
            team_event(session, org.org_id, None, team_id)
        _event(session, org.org_id, user.user_id, "joined_by_domain", user.user_id, role=JOIN_ROLE, domain=domain)
        joined.append(org.org_id)
    if joined:
        await session.commit()
    return joined
