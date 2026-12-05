"""Small company mode: the owner's request, the wait for everyone to accept the new notice, and the switch itself.

How it works
- Protected groups (5 people, the default) can change to Small company mode (3 to 5 people, owner only) only after the new notice has been
  accepted. The owner's request is saved as a pending change (table org_privacy_changes). Until it takes effect the stricter mode keeps
  deciding every figure.
- It takes effect when every ACTIVE member has accepted the new notice version, or, if the owner set grace days (0 to 14), when those days have
  passed. 0 grace days is strict: everyone must accept. The check runs whenever someone accepts, when the owner looks at the setting, and
  on every analytics read, so nobody has to run a job.
- The switch changes the mode and the minimum together in one transaction and writes an audit event. The analytics adapter reads that event and
  holds every group for the mode's hold days (14 in Small company mode), so nobody can compare the figures just before and just after.
- Going back to Protected groups is immediate (it is stricter) and needs no wait.
- People are only ever counted here. No name, email or user id is returned by any route in this file.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..insights.disclosure_params import MIN_K_FLOOR, PROTECTED_PARAMS, SMALL_COMPANY_PARAMS
from ..models import Membership, OrgEvent, OrgNoticeAck, OrgPrivacyChange, Organisation, User
from .portal_schemas import PrivacyOut, PrivacyPut

SMALL_SUFFIX = "-small"
PENDING, ACTIVE, CANCELLED = "pending", "active", "cancelled"
_SMALL_DAYS = SMALL_COMPANY_PARAMS.hold_days


def base_version() -> str:
    from .privacy import NOTICE_VERSION
    return NOTICE_VERSION


def small_version() -> str:
    return base_version() + SMALL_SUFFIX


async def pending_change(session: AsyncSession, org_id: uuid.UUID, lock: bool = False) -> OrgPrivacyChange | None:
    q = select(OrgPrivacyChange).where(OrgPrivacyChange.org_id == org_id, OrgPrivacyChange.status == PENDING)
    return (await session.execute(q.with_for_update() if lock else q)).scalar_one_or_none()


def version_for(org: Organisation | None, pending: OrgPrivacyChange | None) -> str:
    """The notice version a person should accept now: the Small company one while it is on or has been asked for."""
    if (org is not None and org.privacy_mode == "small") or (pending is not None and pending.to_mode == "small"):
        return small_version()
    return base_version()


async def effective_version(session: AsyncSession, org_id: uuid.UUID) -> str:
    return version_for(await session.get(Organisation, org_id), await pending_change(session, org_id))


async def counts(session: AsyncSession, org_id: uuid.UUID, version: str) -> tuple[int, int]:
    """(accepted, members): active members only, counts only."""
    members = (await session.execute(select(func.count()).select_from(Membership).where(
        Membership.org_id == org_id, Membership.status == "active"))).scalar_one()
    done = (await session.execute(select(func.count()).select_from(OrgNoticeAck).join(
        Membership, (Membership.org_id == OrgNoticeAck.org_id) & (Membership.user_id == OrgNoticeAck.user_id)).where(
        OrgNoticeAck.org_id == org_id, OrgNoticeAck.version == version, Membership.status == "active"))).scalar_one()
    return int(done), int(members)


def deadline(change: OrgPrivacyChange) -> datetime | None:
    return change.created_at + timedelta(days=change.grace_days) if change.grace_days > 0 else None


def _event(session: AsyncSession, org_id, actor, action: str, **detail) -> None:
    session.add(OrgEvent(org_id=org_id, actor_user_id=actor, action=action, detail=detail))


def _apply(org: Organisation, change: OrgPrivacyChange, now: datetime, actor) -> None:
    """Flip mode and minimum together. The caller commits once, so a reader never sees one without the other."""
    org.privacy_mode, org.min_group = change.to_mode, change.min_group
    if change.to_mode == "small":
        org.small_mode_activated_at, org.small_mode_activated_by = now, change.changed_by
    change.status, change.effective_at = ACTIVE, now


async def settle(session: AsyncSession, org_id: uuid.UUID, now: datetime | None = None) -> bool:
    """Start Small company mode if everyone accepted or the grace days passed. Returns True when it started. Commits when it did."""
    now = now or datetime.now(UTC)
    change = await pending_change(session, org_id)
    if change is None:
        return False
    done, members = await counts(session, org_id, change.notice_version_required)
    due = deadline(change)
    if not (done >= members or (due is not None and now >= due)):
        return False
    change = await pending_change(session, org_id, lock=True)  # lock, then look again: two people may accept at the same moment
    if change is None:
        return False
    org = (await session.execute(select(Organisation).where(Organisation.org_id == org_id).with_for_update())).scalar_one()
    _apply(org, change, now, change.changed_by)
    _event(session, org_id, None, "privacy_mode_activated", change_id=str(change.change_id), from_mode=change.from_mode,
           to_mode=change.to_mode, min_group=change.min_group, by_grace=done < members)
    await session.commit()
    return True


def explanation(mode: str, k: int) -> str:
    if mode == "small":
        p = SMALL_COMPANY_PARAMS
        return (f"Small company mode is on. A group's figures show only when {k} or more people count toward it ({MIN_K_FLOOR} is the lowest allowed). "
                f"Figures are rounded to {p.round_sig} significant figures, hidden when one person makes up more than {int(p.dominance_top1 * 100)} in 100, "
                f"shown one calendar week at a time, and held back for {p.hold_days} days after anyone joins, leaves or moves.")
    p = PROTECTED_PARAMS
    return (f"Protected groups is on. A group's figures show only when {p.k} or more people count toward it. Figures are hidden when one person makes up "
            f"more than {int(p.dominance_top1 * 100)} in 100, and held back for {p.hold_days} days after anyone joins, leaves or moves.")


async def build_out(session: AsyncSession, org: Organisation, role: str) -> PrivacyOut:
    pending = await pending_change(session, org.org_id)
    admin = role in ("owner", "admin")
    still = None
    if pending is not None and admin:
        done, members = await counts(session, org.org_id, pending.notice_version_required)
        still = max(members - done, 0)
    note = None if pending is None else (
        f"Small company mode (groups of {pending.min_group} or more) will start when everyone has accepted the new privacy notice"
        + (f", or on {deadline(pending):%d %b %Y} at the latest." if pending.grace_days else ".")
        + " Until then the stricter Protected groups settings stay in force.")
    return PrivacyOut(
        mode=org.privacy_mode, min_group=int(org.min_group), notice_version=version_for(org, pending), reaccept_needed=pending is not None,
        activated_at=org.small_mode_activated_at if org.privacy_mode == "small" else None,
        pending_mode=pending.to_mode if pending else None, pending_min_group=int(pending.min_group) if pending else None,
        still_to_accept=still, grace_days=int(org.small_mode_grace_days), starts_by=deadline(pending) if pending else None,
        explanation=explanation(org.privacy_mode, int(org.min_group)), pending_note=note)


async def get_privacy(session: AsyncSession, org_id: uuid.UUID, role: str) -> PrivacyOut:
    await settle(session, org_id)
    org = await session.get(Organisation, org_id)
    await session.refresh(org)
    return await build_out(session, org, role)


async def put_privacy(session: AsyncSession, org_id: uuid.UUID, user: User, body: PrivacyPut) -> PrivacyOut:
    """Owner only (checked by the route). Floor of 3, stricter changes at once, looser ones wait for the new notice."""
    now = datetime.now(UTC)
    org = (await session.execute(select(Organisation).where(Organisation.org_id == org_id).with_for_update())).scalar_one()
    k = body.min_group
    if body.mode == "protected" and k not in (None, PROTECTED_PARAMS.k):
        raise HTTPException(400, f"Protected groups always uses {PROTECTED_PARAMS.k} people. To use a smaller number, choose Small company mode.")
    if body.mode == "small" and k is not None and not MIN_K_FLOOR <= k <= PROTECTED_PARAMS.k:
        raise HTTPException(400, f"The smallest group size can be {MIN_K_FLOOR} to {PROTECTED_PARAMS.k}. It can never be lower than {MIN_K_FLOOR}.")
    if body.grace_days is not None:
        org.small_mode_grace_days = body.grace_days
    old = await pending_change(session, org_id, lock=True)
    cur_mode, cur_k = org.privacy_mode, int(org.min_group)
    target_k = PROTECTED_PARAMS.k if body.mode == "protected" else (k or SMALL_COMPANY_PARAMS.k)

    def cancel_old() -> None:
        if old is not None:
            old.status = CANCELLED
            _event(session, org_id, user.user_id, "privacy_change_cancelled", change_id=str(old.change_id), to_mode=old.to_mode)

    stricter = target_k > cur_k if body.mode == cur_mode else body.mode == "protected"
    if body.mode == cur_mode and target_k == cur_k:
        cancel_old()  # nothing to change; a leftover request is dropped
    elif stricter:  # more private: no wait, no hold
        cancel_old()
        await session.flush()
        change = OrgPrivacyChange(org_id=org_id, changed_by=user.user_id, from_mode=cur_mode, to_mode=body.mode, min_group=target_k,
                                  notice_version_required=base_version() if body.mode == "protected" else small_version(),
                                  created_at=now, status=PENDING)
        session.add(change)
        _apply(org, change, now, user.user_id)
        _event(session, org_id, user.user_id, "privacy_mode_changed", change_id=str(change.change_id), from_mode=cur_mode,
               to_mode=body.mode, min_group=target_k)
    else:  # looser: wait for the new notice
        cancel_old()
        await session.flush()
        grace = int(org.small_mode_grace_days)
        change = OrgPrivacyChange(org_id=org_id, changed_by=user.user_id, from_mode=cur_mode, to_mode="small", min_group=target_k,
                                  grace_days=grace, notice_version_required=small_version(), created_at=now,
                                  effective_at=now + timedelta(days=grace) if grace else None, status=PENDING)
        session.add(change)
        _event(session, org_id, user.user_id, "privacy_mode_requested", change_id=str(change.change_id), from_mode=cur_mode,
               to_mode="small", min_group=target_k, grace_days=grace)
    await session.commit()
    await settle(session, org_id)
    org = await session.get(Organisation, org_id)
    await session.refresh(org)
    return await build_out(session, org, "owner")


class AckStatusOut(BaseModel):
    """What a member needs to know about the notice they should accept. Only about themselves, plus counts."""
    must_accept: bool
    notice_version: str
    change_pending: bool
    message: str
    starts_by: datetime | None = None


async def ack_status(session: AsyncSession, org_id: uuid.UUID, user: User) -> AckStatusOut:
    await settle(session, org_id)
    pending = await pending_change(session, org_id)
    org = await session.get(Organisation, org_id)
    version = version_for(org, pending)
    mine = (await session.execute(select(OrgNoticeAck).where(
        OrgNoticeAck.org_id == org_id, OrgNoticeAck.user_id == user.user_id, OrgNoticeAck.version == version))).scalar_one_or_none()
    if pending is None or mine is not None:
        return AckStatusOut(must_accept=False, notice_version=version, change_pending=pending is not None,
                            message="Nothing to accept right now." if pending is None else
                            "You have accepted the new privacy notice. Small company mode starts when everyone has.",
                            starts_by=deadline(pending) if pending else None)
    return AckStatusOut(must_accept=True, notice_version=version, change_pending=True,
                        message=f"Your company owner has asked to use Small company mode (groups of {pending.min_group} or more can show figures). "
                                "It starts only after everyone has read and accepted the new privacy notice. Please read it and accept it.",
                        starts_by=deadline(pending))
