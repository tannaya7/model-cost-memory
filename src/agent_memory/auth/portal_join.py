"""Invites and join: bulk invites, lost-link fixes, the join code, and the swap of a code for a private seat project.

How a person is identified when they join from a terminal. The terminal cannot sign in with Google, so the code itself is the proof. A
code is only ever made for ONE active member of ONE company, by that member (signed in on the website) or by an admin (or a manager,
for their own part) for them. It is random (12 characters from 32, about 60 bits), stored only as a hash, single use, short lived
(7 days, the same for a code you make yourself and one an admin makes for you, as the terminal tells people), withdrawn when a newer one is made, and refused if the
person has left, was removed, or the company was deleted. The terminal never names anyone: the server reads the person from the code.

What a code gives: the person's own private seat project (counted toward their group ONLY) and a project key shown once. It grants no
access to the company. No company-facing route returns the seat project, its id, or any figure of it.
"""

from __future__ import annotations

import hashlib
import re
import secrets
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy import exists, func, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from .. import ratelimit
from ..alerts.webhook_store import set_secret
from ..config import get_settings
from ..db import get_session
from ..models import JoinCode, Membership, OrgEvent, OrgInvite, Organisation, Project, Run, Team, User
from ..projects import rotate_key, unique_slug_for
from ..retention import DEFAULT_RETENTION_DAYS
from ..security import decrypt_invite_token, generate_webhook_secret
from .access import current_user, optional_user, role_in
from .departures import team_event
from .orgs import GENERIC_INVITE, INVITE_DAYS, MAX_PENDING_INVITES, hash_token, set_invite_token
from .permissions import ROLE_RANK, role_can
from .portal_schemas import *  # noqa: F401,F403  (the frozen request and response shapes)
from .portal_schemas import (
    BulkInviteIn, BulkInviteOut, BulkInviteResult, ConnectLineOut, InviteCheckOut, InviteLinkOut, JoinCheckIn, JoinCheckOut, JoinCodeIn,
    JoinCodeOut, JoinExchangeIn, JoinExchangeOut, NotBuilt, OnboardingGroup, OnboardingOut,
)
from .privacy import NOTICE_VERSION
from .scope import in_scope, manager_group, require_scoped, visible_group_ids

router = APIRouter(tags=["join"], responses={501: {"model": NotBuilt}})
O = "/v1/organisations/{org_id}"

CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0, 1, I or O: nothing to mix up when reading it out
CODE_GROUPS, CODE_GROUP_LEN = 3, 4
CODE_DAYS = 7  # the terminal says "codes last 7 days"; the same for your own code and one an admin makes for you
JOIN_TRIES_PER_MINUTE = 30  # per caller address, for the two code routes and the invite check

BAD_CODE = "This setup code is not valid, has expired or was already used. Ask your company admin for a new one."
NO_COMPANY = "No such company among yours"
NO_MEMBER = "No such member"
NO_GROUP = "No such group in this company"
EMAIL_RE = re.compile(r"^[^@\s,;]+@[^@\s,;]+\.[^@\s,;]+$")
ERROR_STATUS = {"invalid": 404, "used": 409, "expired": 410}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _display(user: User | None) -> str | None:
    return (user.name or "").strip() or None if user is not None else None


# ------------------------------------------------------------------------------------------------------------------ codes

def new_code() -> str:
    return "-".join("".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_GROUP_LEN)) for _ in range(CODE_GROUPS))


def _clean(raw: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(raw).upper())


def hash_code(raw: str) -> str:
    """Only this is stored. Dashes, spaces and case do not matter, so a code read out loud still works."""
    return hashlib.sha256(("join-code:" + _clean(raw)).encode()).hexdigest()


def _slow_down(request: Request) -> None:
    wait = ratelimit.BUCKETS.take("join:" + ratelimit.client_ip(request.scope), JOIN_TRIES_PER_MINUTE)
    if wait > 0:
        raise HTTPException(429, "Too many tries. Wait a minute and try again.", headers={"Retry-After": str(max(1, int(wait)))})


def _bad(kind: str) -> JSONResponse:
    """The terminal reads `error` (invalid, used or expired); everything else reads `detail`, which is always the same plain words."""
    return JSONResponse(status_code=ERROR_STATUS[kind], content={"error": kind, "detail": BAD_CODE})


async def _read_code(session: AsyncSession, raw: str, *, lock: bool):
    """(code row, organisation, membership, user, problem). `problem` is None for a good code, else invalid, used or expired.
    Withdrawn codes, codes of a deleted company, and codes of someone who has left or was removed are all `invalid`."""
    stmt = select(JoinCode).where(JoinCode.code_hash == hash_code(raw))
    jc = (await session.execute(stmt.with_for_update() if lock else stmt)).scalar_one_or_none()
    if jc is None:
        return None, None, None, None, "invalid"
    org = await session.get(Organisation, jc.org_id)
    m = await session.get(Membership, (jc.org_id, jc.user_id))
    user = await session.get(User, jc.user_id)
    if jc.withdrawn_at is not None or org is None or org.deleted_at is not None or m is None or m.status != "active" or user is None:
        return jc, org, m, user, "invalid"
    if jc.intended_email and user.email.strip().lower() != jc.intended_email:
        return jc, org, m, user, "invalid"  # the address on the account changed since the code was made
    if jc.used_at is not None:
        return jc, org, m, user, "used"
    if jc.expires_at <= _now():
        return jc, org, m, user, "expired"
    return jc, org, m, user, None


@router.post("/v1/join/check", response_model=JoinCheckOut, summary="Look at a join code without using it",
             description="Needs: a join code (rate-limited). Changes nothing: the code stays usable.")
async def join_check(body: JoinCheckIn, request: Request, session: AsyncSession = Depends(get_session)):
    _slow_down(request)
    jc, org, m, user, problem = await _read_code(session, body.code, lock=False)
    if problem:
        return _bad(problem)
    maker = user if jc.made_by in (None, jc.user_id) else await session.get(User, jc.made_by)
    mine = jc.made_by == jc.user_id
    return JoinCheckOut(company_name=org.name, made_by_name="you" if mine else _display(maker), for_name=None if mine else _display(user),
                        min_group=int(org.min_group))


@router.post("/v1/join/exchange", response_model=JoinExchangeOut, summary="Swap a join code for a private setup",
             description="Needs: a join code (rate-limited). Uses the code up. Returns the project key once, to this caller only.")
async def join_exchange(body: JoinExchangeIn, request: Request, session: AsyncSession = Depends(get_session)):
    _slow_down(request)
    jc, org, m, user, problem = await _read_code(session, body.code, lock=True)
    if problem:
        await session.rollback()
        return _bad(problem)
    now = _now()
    team = await session.get(Team, jc.team_id) if jc.team_id else None
    if team is not None and (team.org_id != org.org_id or team.deleted_at is not None):
        team = None
    if team is None and m.team_id is not None:
        current = await session.get(Team, m.team_id)
        team = current if current is not None and current.deleted_at is None and current.org_id == org.org_id else None
    if team is not None and m.team_id != team.team_id:  # the code names a group: the person counts there (old and new group both enter the hold)
        if m.team_id is not None:
            team_event(session, org.org_id, None, m.team_id)
        m.team_id = team.team_id

    seat = (await session.execute(select(Project).where(
        Project.owner_user_id == user.user_id, Project.kind == "seat", Project.seat_org_id == org.org_id).with_for_update())).scalar_one_or_none()
    if seat is None:
        slug = await unique_slug_for(session, user.user_id, f"Joined {org.name}", None)
        seat = Project(project_id="seat-" + secrets.token_hex(8), slug=slug, name=f"Joined {org.name}"[:80], owner_user_id=user.user_id,
                       organisation_id=None, kind="seat", seat_org_id=org.org_id, plan="free", billing_mode="both",
                       content_retention_days=DEFAULT_RETENTION_DAYS, api_key_hash="")
        set_secret(seat, generate_webhook_secret())
        session.add(seat)
    seat.contributes_to_team_id = team.team_id if team is not None else None  # this group ONLY
    key = rotate_key(seat)
    m.share_usage = True
    m.counted_via_join_at = now
    jc.used_at = now
    if team is not None:
        team_event(session, org.org_id, None, team.team_id)  # a join changes the group: it and the groups above hold for 7 days
    session.add(OrgEvent(org_id=org.org_id, actor_user_id=user.user_id, action="usage_counted_via_join", target_user_id=user.user_id,
                         detail={"notice_version": NOTICE_VERSION, "group_id": str(team.team_id) if team is not None else None}))
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        return JSONResponse(status_code=409, content={"error": "invalid", "detail": "That did not work this time. Try the same line again."})
    where = f"{team.name}'s totals" if team is not None else "no group's totals yet"
    consent = (f"Your AI call counts, models and cost are added to {where} with other people's. Nobody sees them as yours. "
               f"Never what you type. Totals show only when {org.min_group} or more people are counted together.")
    return JoinExchangeOut(key=key, group_name=team.name if team is not None else None, consent_text=consent, company_name=org.name,
                           person_name=_display(user) or "", email=user.email, project_key=key, notice_version=NOTICE_VERSION,
                           privacy_url=get_settings().public_url.rstrip("/") + "/privacy")


@router.post(O + "/join/code", response_model=JoinCodeOut, status_code=201, summary="Make a join code",
             description="Needs: a signed-in member for their own code. An admin (a manager: own part only) may make one for another member.")
async def join_code(org_id: uuid.UUID, body: JoinCodeIn | None = None, user: User = Depends(current_user),
                    session: AsyncSession = Depends(get_session)) -> JoinCodeOut:
    body = body or JoinCodeIn()
    role = await role_in(session, user.user_id, org_id)
    if role is None:
        raise HTTPException(404, NO_COMPANY)
    org = await session.get(Organisation, org_id)
    target_id = body.user_id or user.user_id
    own = target_id == user.user_id
    m = await session.get(Membership, (org_id, target_id))
    if m is None or m.status != "active":
        raise HTTPException(404, NO_MEMBER)
    team_id = m.team_id
    if not own:
        root = await manager_group(session, user.user_id, org_id, role)
        if root is not None and (m.team_id is None or not await in_scope(session, root, m.team_id)):
            raise HTTPException(404, NO_MEMBER)
        await require_scoped(session, user, org_id, "invites.manage", m.team_id)
        if ROLE_RANK[m.role] >= ROLE_RANK["admin"] and not role_can(role, "roles.grant_admin"):
            raise HTTPException(403, "Only an owner can make a setup code for an admin or owner")
    if body.group_id is not None:
        if own:
            raise HTTPException(403, "Only an admin can choose which group someone's AI calls count toward")
        team = await session.get(Team, body.group_id)
        if team is None or team.org_id != org_id or team.deleted_at is not None:
            raise HTTPException(404, NO_GROUP)
        await require_scoped(session, user, org_id, "invites.manage", team.team_id)  # a manager: only into their own part
        team_id = team.team_id
    target = user if own else await session.get(User, target_id)
    now = _now()
    await session.execute(update(JoinCode).where(JoinCode.org_id == org_id, JoinCode.user_id == target_id, JoinCode.used_at.is_(None),
                                                 JoinCode.withdrawn_at.is_(None)).values(withdrawn_at=now))  # only the newest code works
    code = new_code()
    expires = now + timedelta(days=CODE_DAYS)
    session.add(JoinCode(code_hash=hash_code(code), org_id=org_id, team_id=team_id, user_id=target_id, role=m.role, made_by=user.user_id,
                         intended_email=target.email.strip().lower(), intended_name=_display(target), expires_at=expires))
    session.add(OrgEvent(org_id=org_id, actor_user_id=user.user_id, action="join_code_created", target_user_id=None if own else target_id,
                         detail={"for": "self" if own else "member", "group_id": str(team_id) if team_id else None}))
    await session.commit()
    return JoinCodeOut(code=code, command=_command(org, code), expires_at=expires)


def _command(org: Organisation, code: str) -> str:
    public = get_settings().public_url.rstrip("/")
    extra = f" --address {public}" if public.lower().startswith("https://") and public.lower() != "https://app.tokenheron.com" else ""
    return f"npx tokenheron join {code}{extra}"


@router.get(O + "/connect-line", response_model=ConnectLineOut, summary="The line to paste in a terminal", description="Needs: any member.")
async def connect_line(org_id: uuid.UUID, user: User = Depends(current_user), session: AsyncSession = Depends(get_session)) -> ConnectLineOut:
    if await role_in(session, user.user_id, org_id) is None:
        raise HTTPException(404, NO_COMPANY)
    org = await session.get(Organisation, org_id)
    return ConnectLineOut(command=_command(org, "<your code>"),
                          note="Get your code on the Join page, then paste this line into a terminal and put your code where it says <your code>. "
                               "The code works once. It is not a password and it never shows what you type.")


# ------------------------------------------------------------------------------------------------------------------ invites

def _link(token: str) -> str:
    return f"/join/{token}"


async def _scoped_invite(session: AsyncSession, user: User, org_id: uuid.UUID, invite_id: uuid.UUID) -> OrgInvite:
    """The invite, if the caller may manage it: admins any, a manager only invites into their own part (else 404)."""
    role = await role_in(session, user.user_id, org_id)
    if role is None:
        raise HTTPException(404, NO_COMPANY)
    invite = (await session.execute(select(OrgInvite).where(OrgInvite.invite_id == invite_id, OrgInvite.org_id == org_id).with_for_update())).scalar_one_or_none()
    if invite is None:
        raise HTTPException(404, "No such invite")
    root = await manager_group(session, user.user_id, org_id, role)
    if root is not None and (invite.team_id is None or not await in_scope(session, root, invite.team_id)):
        raise HTTPException(404, "No such invite")
    await require_scoped(session, user, org_id, "invites.manage", invite.team_id)
    return invite


@router.post(O + "/invites/{invite_id}/refresh", response_model=InviteLinkOut, summary="Make a new link for an invite",
             description="Needs: invites.manage. The old link stops working at once.")
async def refresh_invite(org_id: uuid.UUID, invite_id: uuid.UUID, user: User = Depends(current_user),
                         session: AsyncSession = Depends(get_session)) -> InviteLinkOut:
    invite = await _scoped_invite(session, user, org_id, invite_id)
    if invite.used_at is not None:
        raise HTTPException(409, "This invite was already used, so there is no link to replace.")
    if invite.revoked_at is not None:
        raise HTTPException(409, "This invite was withdrawn. Make a new invite instead.")
    token = secrets.token_urlsafe(32)
    now = _now()
    set_invite_token(invite, token)  # the old token's hash is gone: its link now says "not valid"
    invite.refreshed_at, invite.expires_at = now, now + timedelta(days=INVITE_DAYS)
    session.add(OrgEvent(org_id=org_id, actor_user_id=user.user_id, action="invite_link_refreshed", detail={"invite_id": str(invite.invite_id), "role": invite.role}))
    await session.commit()
    return InviteLinkOut(link=_link(token), expires_at=invite.expires_at)


@router.get(O + "/invites/{invite_id}/link", response_model=InviteLinkOut, summary="Show an invite's link again", description="Needs: invites.manage.")
async def invite_link(org_id: uuid.UUID, invite_id: uuid.UUID, user: User = Depends(current_user),
                      session: AsyncSession = Depends(get_session)) -> InviteLinkOut:
    invite = await _scoped_invite(session, user, org_id, invite_id)
    if invite.used_at is not None or invite.revoked_at is not None:
        raise HTTPException(404, "No open invite here. It was used or withdrawn.")
    link = None
    if invite.token_enc and invite.expires_at > _now():
        try:
            link = _link(decrypt_invite_token(invite.token_enc, get_settings().secret_key))
        except Exception:  # noqa: BLE001  (the server's secret changed: the link cannot be shown, a new one can be made)
            link = None
    session.add(OrgEvent(org_id=org_id, actor_user_id=user.user_id, action="invite_link_viewed", detail={"invite_id": str(invite.invite_id)}))
    await session.commit()
    return InviteLinkOut(link=link, expires_at=invite.expires_at)


@router.post(O + "/invites/bulk", response_model=BulkInviteOut, summary="Invite many people at once",
             description="Needs: invites.manage (a manager: own part only, as member or viewer). With dry_run=true nothing is saved.")
async def bulk_invites(org_id: uuid.UUID, body: BulkInviteIn, dry_run: bool = False, user: User = Depends(current_user),
                       session: AsyncSession = Depends(get_session)) -> BulkInviteOut:
    role = await require_scoped(session, user, org_id, "invites.manage")
    root = await manager_group(session, user.user_id, org_id, role)
    now = _now()
    if not dry_run:  # two bulk runs at once must not both fit under the limit
        await session.execute(select(Organisation.org_id).where(Organisation.org_id == org_id).with_for_update())
    groups = {t.team_id for t in (await session.execute(select(Team).where(Team.org_id == org_id, Team.deleted_at.is_(None)))).scalars()}
    members = {e.strip().lower() for e in (await session.execute(
        select(User.email).join(Membership, Membership.user_id == User.user_id).where(Membership.org_id == org_id, Membership.status == "active"))).scalars()}
    open_emails = {e for e in (await session.execute(select(OrgInvite.email).where(
        OrgInvite.org_id == org_id, OrgInvite.used_at.is_(None), OrgInvite.revoked_at.is_(None), OrgInvite.expires_at > now))).scalars()}
    pending = (await session.execute(select(func.count()).select_from(OrgInvite).where(
        OrgInvite.org_id == org_id, OrgInvite.used_at.is_(None), OrgInvite.revoked_at.is_(None), OrgInvite.expires_at > now))).scalar_one()
    open_emails = {e.strip().lower() for e in open_emails}
    seen: set[str] = set()
    results: list[BulkInviteResult] = []
    made = 0

    def add(i: int, result: str, message: str, invite: OrgInvite | None = None) -> None:
        results.append(BulkInviteResult(row=i, result=result, message=message, invite_id=invite.invite_id if invite else None))

    for i, row in enumerate(body.rows, start=1):
        email = row.email.strip().lower()
        if not EMAIL_RE.match(email) or len(email) > 254:
            add(i, "bad_email", f"Row {i}: \"{row.email.strip()[:60]}\" is not an email address. Check it for typos.")
            continue
        if email in seen:
            add(i, "already_invited", f"Row {i}: {email} is in your list more than once. We use the first one.")
            continue
        seen.add(email)
        if ROLE_RANK[row.role] > ROLE_RANK[role] or (row.role == "admin" and not role_can(role, "roles.grant_admin")) or (root is not None and row.role not in ("member", "viewer")):
            add(i, "not_allowed", f"Row {i}: you cannot invite {email} as {row.role}. "
                                  + ("Only an owner can invite an admin." if row.role == "admin" else "Pick a role that is not above your own."))
            continue
        group = row.group_id if row.group_id is not None else root
        if group is not None and (group not in groups or (root is not None and not await in_scope(session, root, group))):
            add(i, "no_such_group", f"Row {i}: that group is not in your company. Pick one from the list.")
            continue
        if email in members:
            add(i, "already_member", f"Row {i}: {email} is already in the company. No invite needed.")
            continue
        if email in open_emails:
            add(i, "already_invited", f"Row {i}: {email} already has an open invite. Use Make a new link if they lost it.")
            continue
        if pending + made >= MAX_PENDING_INVITES:
            add(i, "limit_reached", f"Row {i}: the company can have {MAX_PENDING_INVITES} open invites at once and that is full. Withdraw some, then try again.")
            continue
        made += 1
        if dry_run:
            add(i, "invited", f"Row {i}: {email} would be invited as {row.role}.")
            continue
        token = secrets.token_urlsafe(32)
        invite = OrgInvite(org_id=org_id, email=email, role=row.role, token_hash=hash_token(token), created_by=user.user_id,
                           expires_at=now + timedelta(days=INVITE_DAYS), team_id=group)
        set_invite_token(invite, token)
        session.add(invite)
        await session.flush()
        session.add(OrgEvent(org_id=org_id, actor_user_id=user.user_id, action="invite_created",
                             detail={"role": row.role, "group_id": str(group) if group else None, "bulk": True}))
        add(i, "invited", f"Row {i}: {email} was invited as {row.role}.", invite)
    if not dry_run:
        await session.commit()
    else:
        await session.rollback()
    return BulkInviteOut(dry_run=dry_run, results=results)


@router.get("/v1/invites/{token}/check", response_model=InviteCheckOut, summary="Is this invite link good?",
            description="Needs: nothing (rate-limited). Changes nothing. A link that does not exist gets one plain answer.")
async def check_invite(token: str, request: Request, user: User | None = Depends(optional_user),
                       session: AsyncSession = Depends(get_session)) -> InviteCheckOut:
    _slow_down(request)
    invite = (await session.execute(select(OrgInvite).where(OrgInvite.token_hash == hash_token(token)))).scalar_one_or_none()
    org = await session.get(Organisation, invite.org_id) if invite else None
    if invite is None or invite.revoked_at is not None or org is None or org.deleted_at is not None:
        return InviteCheckOut(ok=False, message=GENERIC_INVITE)
    if invite.used_at is not None:
        return InviteCheckOut(ok=False, message="This link has already been used.")
    if invite.expires_at <= _now():
        return InviteCheckOut(ok=False, message="This link has expired. Ask your admin for a new one.")
    group = await session.get(Team, invite.team_id) if invite.team_id else None
    group_name = group.name if group is not None and group.deleted_at is None else None
    if user is not None:
        mine = user.email.strip().lower()
        if invite.email != mine:
            return InviteCheckOut(ok=False, company_name=org.name, message=f"This link was made for {invite.email}, but you are signed in as {mine}. "
                                                                           "Sign in with that address.")
        m = await session.get(Membership, (invite.org_id, user.user_id))
        if m is not None and m.status == "active":
            return InviteCheckOut(ok=False, company_name=org.name, message="You are already in this company.")
        if m is not None and m.ended_reason == "removed" and m.ended_at is not None and invite.created_at <= m.ended_at:
            return InviteCheckOut(ok=False, message=GENERIC_INVITE)  # made before they were removed: only a new invite counts
    return InviteCheckOut(ok=True, company_name=org.name, group_name=group_name,
                          message=f"You are invited to join {org.name}" + (f" in {group_name}." if group_name else "."))


# ------------------------------------------------------------------------------------------------------------------ onboarding

def _band(n: int, total: int) -> str:
    return "none" if n == 0 else "all" if n == total else "some"


@router.get(O + "/onboarding/status", response_model=OnboardingOut, summary="Who is invited, joined and connected, as bands",
            description="Needs: admin (a manager: own part only). Words only (none, some, all): never a count and never a name.")
async def onboarding_status(org_id: uuid.UUID, user: User = Depends(current_user), session: AsyncSession = Depends(get_session)) -> OnboardingOut:
    await require_scoped(session, user, org_id, "invites.manage")
    visible = await visible_group_ids(session, user, org_id)
    now = _now()
    groups = [t for t in (await session.execute(select(Team).where(Team.org_id == org_id, Team.deleted_at.is_(None)).order_by(Team.name))).scalars()
              if visible is None or t.team_id in visible]
    below: dict[uuid.UUID, set[uuid.UUID]] = {}
    for a, d in (await session.execute(text("SELECT ancestor_id, descendant_id FROM org_node_closure WHERE org_id = :o"), {"o": org_id})).all():
        below.setdefault(a, set()).add(d)
    members = [(uid, tid) for uid, tid in (await session.execute(select(Membership.user_id, Membership.team_id).where(
        Membership.org_id == org_id, Membership.status == "active", Membership.team_id.is_not(None)))).all()]
    open_invites = [tid for tid in (await session.execute(select(OrgInvite.team_id).where(
        OrgInvite.org_id == org_id, OrgInvite.used_at.is_(None), OrgInvite.revoked_at.is_(None), OrgInvite.expires_at > now,
        OrgInvite.team_id.is_not(None)))).scalars()]
    via_invite = set((await session.execute(select(OrgInvite.used_by).where(OrgInvite.org_id == org_id, OrgInvite.used_at.is_not(None)))).scalars())
    seen_call = set((await session.execute(select(Project.owner_user_id).where(
        Project.kind == "seat", Project.seat_org_id == org_id,
        (Project.otlp_first_event_at.is_not(None)) | exists().where(Run.project_id == Project.project_id)))).scalars())
    out = []
    for g in groups:
        inside = below.get(g.team_id, {g.team_id})
        mem = [uid for uid, tid in members if tid in inside]
        waiting = sum(1 for tid in open_invites if tid in inside)
        people = len(mem) + waiting
        out.append(OnboardingGroup(
            group_id=g.team_id, group_name=g.name,
            invited=_band(waiting + sum(1 for u in mem if u in via_invite), people),
            joined=_band(len(mem), people),
            connected=_band(sum(1 for u in mem if u in seen_call), people)))
    return OnboardingOut(groups=out)
