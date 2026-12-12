"""Heads-up controls for a company: which kinds are switched on (Settings > Notifications), and snoozing or muting a heads-up.

Everything is shown in the app. Nothing is emailed (there is no email sending in the product yet), so the settings only decide which
heads-ups are listed and counted, and the digest wish is stored for when the app shows a summary.

A heads-up is identified by its kind and the group it is about (or no group). Snoozed, muted and switched-off heads-ups are left out of the
open list and the open count, and a snooze ends by itself. The rows hold a kind, a group id and times only: no person and no figures, so
nothing here can give away a hidden group. Reading is for anyone who may see the heads-ups; changing is for owners and admins."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_session
from ..models import OrgAlertMute, OrgEvent, OrgNotificationSettings, Team, User
from .access import current_user, role_in
from .portal_schemas import (AlertsOut, MuteIn, MutedKind, NotificationsOut, NotificationsPut, NotifyKind, PortalAlert, SnoozedAlert, SnoozeIn, UnmuteIn)
from ..schemas import Model
from .scope import manager_group, require_scoped

router = APIRouter(tags=["heads-up controls"])
O = "/v1/organisations/{org_id}"

# kind -> (plain name, when it appears). Unknown kinds (added later) are on by default and are named by their kind.
KINDS: dict[str, tuple[str, str]] = {
    "spend_spike": ("Spending jumped", "A group spent about three times a usual day on one day."),
    "plan_too_small": ("A plan looks too small", "A group's use is close to or above what its plan covers."),
    "plan_too_big": ("A plan looks too big", "A group pays for more than it uses, so a cheaper plan could save money."),
    "over_weekly_limit": ("Weekly plan limit passed", "A group went over its weekly plan limit, often or last week."),
    "limit_used_up": ("Weekly limit used up", "A group has used all of its weekly limit."),
    "limit_running_low": ("Weekly limit running low", "A group may use up its weekly limit before it resets."),
    "budget": ("Spending limit warning", "A project is close to the spending limit you set."),
    "token_burst": ("Use is rising fast", "A task is using many more tokens than usual."),
    "call_outlier": ("One very large call", "A single call used far more tokens than the usual call for its task."),
    "limit_risk": ("Plan limit running low", "A project may run out of its plan allowance."),
    "model_retiring": ("A model is being shut down", "A model your tasks use is about to be shut down."),
    "model_deprecated": ("A model is being shut down", "A model your tasks use has been marked as going away."),
}
WHERE = "Heads-ups show in the app: on the Home page and on the Heads-ups page. Nothing is sent by email."
DIGEST_WORDS = ("off", "daily", "weekly")
ADMIN_ROLES = ("owner", "admin")


def kind_label(kind: str) -> str:
    return KINDS[kind][0] if kind in KINDS else kind.replace("_", " ").capitalize()


class AlertControlsOut(Model):
    snoozed: list[SnoozedAlert]
    muted_kinds: list[MutedKind]


async def _admin(session: AsyncSession, user: User, org_id: uuid.UUID) -> None:
    role = await role_in(session, user.user_id, org_id)
    if role is None:
        raise HTTPException(404, "No such company among yours")
    if role not in ADMIN_ROLES:
        raise HTTPException(403, f"Your role ({role}) cannot do this: only owners and admins change heads-up settings.")


async def _reader(session: AsyncSession, user: User, org_id: uuid.UUID) -> str:
    """Who may read the settings: the same people who may see heads-ups (not an employee)."""
    role = await require_scoped(session, user, org_id, "analytics.view")
    if role == "member" and await manager_group(session, user.user_id, org_id, role) is None:
        raise HTTPException(403, "Heads-up settings are for admins, managers and viewers.")
    return role


# ------------------------------------------------------------------ what the open list leaves out
async def settings_row(session: AsyncSession, org_id: uuid.UUID) -> OrgNotificationSettings | None:
    return await session.get(OrgNotificationSettings, org_id)


async def hide_controlled(session: AsyncSession, org_id: uuid.UUID, alerts: list[PortalAlert], now: datetime | None = None) -> list[PortalAlert]:
    """Drop switched-off kinds, muted kinds and heads-ups still asleep. They come back by themselves when a snooze ends."""
    now = now or datetime.now(UTC)
    row = await settings_row(session, org_id)
    off = set(row.kinds_off or []) if row else set()
    muted: set[str] = set()
    asleep: set[tuple[str, uuid.UUID | None]] = set()
    for m in (await session.execute(select(OrgAlertMute).where(OrgAlertMute.org_id == org_id))).scalars():
        if m.mode == "mute":
            muted.add(m.kind)
        elif m.until is not None and m.until > now:
            asleep.add((m.kind, m.group_id))
    return [a for a in alerts if a.kind not in off and a.kind not in muted and (a.kind, a.group_id) not in asleep]


async def overview(session: AsyncSession, org_id: uuid.UUID, now: datetime | None = None) -> tuple[list[SnoozedAlert], list[MutedKind]]:
    now = now or datetime.now(UTC)
    rows = (await session.execute(select(OrgAlertMute).where(OrgAlertMute.org_id == org_id).order_by(OrgAlertMute.created_at))).scalars().all()
    ids = {m.group_id for m in rows if m.group_id}
    names = dict((await session.execute(select(Team.team_id, Team.name).where(Team.team_id.in_(ids)))).all()) if ids else {}
    snoozed = [SnoozedAlert(kind=m.kind, kind_label=kind_label(m.kind), group_id=m.group_id, group_name=names.get(m.group_id) if m.group_id else None, until=m.until)
               for m in rows if m.mode == "snooze" and m.until is not None and m.until > now]
    muted = [MutedKind(kind=m.kind, kind_label=kind_label(m.kind)) for m in rows if m.mode == "mute"]
    return snoozed, muted


async def add_to_alerts(session: AsyncSession, org_id: uuid.UUID, out: AlertsOut, role: str) -> AlertsOut:
    out.open_count = len(out.alerts)
    out.snoozed, out.muted_kinds = await overview(session, org_id)
    out.can_manage = role in ADMIN_ROLES
    return out


# ------------------------------------------------------------------ settings routes
async def _notify_out(session: AsyncSession, org_id: uuid.UUID, can_edit: bool) -> NotificationsOut:
    row = await settings_row(session, org_id)
    off = set(row.kinds_off or []) if row else set()
    return NotificationsOut(kinds=[NotifyKind(kind=k, label=v[0], help=v[1], on=k not in off) for k, v in KINDS.items()],
                            digest=row.digest if row else "off", where=WHERE, can_edit=can_edit)  # type: ignore[arg-type]


@router.get(O + "/notifications", response_model=NotificationsOut, summary="Heads-up settings", description="Needs: analytics.view (not an employee). Owners and admins may change them.")
async def get_notifications(org_id: uuid.UUID, user: User = Depends(current_user), session: AsyncSession = Depends(get_session)) -> NotificationsOut:
    role = await _reader(session, user, org_id)
    return await _notify_out(session, org_id, role in ADMIN_ROLES)


@router.put(O + "/notifications", response_model=NotificationsOut, summary="Change heads-up settings", description="Needs: an owner or admin.")
async def put_notifications(org_id: uuid.UUID, body: NotificationsPut, user: User = Depends(current_user), session: AsyncSession = Depends(get_session)) -> NotificationsOut:
    await _admin(session, user, org_id)
    unknown = [k for k in (body.kinds or {}) if k not in KINDS]
    if unknown:
        raise HTTPException(422, "Unknown kind of heads-up: " + ", ".join(sorted(unknown)[:3]))
    row = await settings_row(session, org_id)
    if row is None:
        row = OrgNotificationSettings(org_id=org_id, kinds_off=[], digest="off")
        session.add(row)
    off = set(row.kinds_off or [])
    for k, on in (body.kinds or {}).items():
        (off.discard if on else off.add)(k)
    row.kinds_off = sorted(off)
    if body.digest is not None:
        row.digest = body.digest
    row.updated_by, row.updated_at = user.user_id, datetime.now(UTC)
    session.add(OrgEvent(org_id=org_id, actor_user_id=user.user_id, action="notifications_changed", detail={"kinds_off": row.kinds_off, "digest": row.digest}))
    await session.commit()
    return await _notify_out(session, org_id, True)


# ------------------------------------------------------------------ snooze, mute, un-mute
async def _controls(session: AsyncSession, org_id: uuid.UUID) -> AlertControlsOut:
    s, m = await overview(session, org_id)
    return AlertControlsOut(snoozed=s, muted_kinds=m)


def _same_group(group_id):
    return OrgAlertMute.group_id.is_(None) if group_id is None else OrgAlertMute.group_id == group_id


@router.post(O + "/alerts/snooze", response_model=AlertControlsOut, summary="Snooze a heads-up for 1 or 7 days", description="Needs: an owner or admin.")
async def snooze(org_id: uuid.UUID, body: SnoozeIn, user: User = Depends(current_user), session: AsyncSession = Depends(get_session)) -> AlertControlsOut:
    await _admin(session, user, org_id)
    if body.group_id is not None:
        g = await session.get(Team, body.group_id)
        if g is None or g.org_id != org_id or g.deleted_at is not None:
            raise HTTPException(404, "No such group in this company")
    await session.execute(delete(OrgAlertMute).where(OrgAlertMute.org_id == org_id, OrgAlertMute.kind == body.kind, OrgAlertMute.mode == "snooze", _same_group(body.group_id)))
    until = datetime.now(UTC) + timedelta(days=body.days)
    session.add(OrgAlertMute(org_id=org_id, kind=body.kind, group_id=body.group_id, mode="snooze", until=until, created_by=user.user_id))
    session.add(OrgEvent(org_id=org_id, actor_user_id=user.user_id, action="alert_snoozed", detail={"kind": body.kind, "days": body.days}))
    await session.commit()
    return await _controls(session, org_id)


@router.post(O + "/alerts/mute", response_model=AlertControlsOut, summary="Mute one kind of heads-up for the company", description="Needs: an owner or admin.")
async def mute(org_id: uuid.UUID, body: MuteIn, user: User = Depends(current_user), session: AsyncSession = Depends(get_session)) -> AlertControlsOut:
    await _admin(session, user, org_id)
    have = (await session.execute(select(OrgAlertMute.mute_id).where(OrgAlertMute.org_id == org_id, OrgAlertMute.kind == body.kind, OrgAlertMute.mode == "mute"))).first()
    if have is None:
        session.add(OrgAlertMute(org_id=org_id, kind=body.kind, group_id=None, mode="mute", until=None, created_by=user.user_id))
        session.add(OrgEvent(org_id=org_id, actor_user_id=user.user_id, action="alert_kind_muted", detail={"kind": body.kind}))
        await session.commit()
    return await _controls(session, org_id)


@router.post(O + "/alerts/unmute", response_model=AlertControlsOut, summary="Wake a snoozed heads-up, or un-mute a kind", description="Needs: an owner or admin.")
async def unmute(org_id: uuid.UUID, body: UnmuteIn, user: User = Depends(current_user), session: AsyncSession = Depends(get_session)) -> AlertControlsOut:
    await _admin(session, user, org_id)
    cond = [OrgAlertMute.org_id == org_id, OrgAlertMute.kind == body.kind]
    if body.group_id is not None:
        cond += [OrgAlertMute.mode == "snooze", OrgAlertMute.group_id == body.group_id]
    gone = (await session.execute(delete(OrgAlertMute).where(*cond))).rowcount
    if gone:
        session.add(OrgEvent(org_id=org_id, actor_user_id=user.user_id, action="alert_unmuted", detail={"kind": body.kind}))
    await session.commit()
    return await _controls(session, org_id)
