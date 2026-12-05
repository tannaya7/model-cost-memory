"""AI accounts and the plan catalog: what the company pays providers for, typed in by an admin.

An account is "one thing you pay a provider for": a pay-per-token account, or a group of subscription seats on a named plan. The
seat count is a typed whole number, never tied to named people: there is no person login and no per-person row anywhere here.
`org_account_nodes` says how many of an account's seats sit in which group, with dates, so past weeks are judged against the plan
that was in force then.

Who may do what (permissions.py, scope.py): anyone in the company with advisor.view (not a manager) reads; accounts.manage (admin and
owner) writes. A person outside the company gets "no such company" (404), and a group or account from another company is "no such ...".

The plan catalog has two kinds of rows. Our dated defaults (org_id NULL) are read-only for everyone. A company can add its own rows, or
type its own price or allowance for a plan we have no verified price for; an own row replaces the default row with the same key for that
company only. A plan with no verified price shows "type the price", and no number is ever made up.

Audit events carry ids and labels only (account names, plan names, group ids): never a person, never usage text.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import Membership, OrgAccount, OrgAccountNode, OrgEvent, PlanCatalog, Project, Team
from .access import role_in
from .portal_schemas import AccountIn, AccountOut, AccountPatch, PlanCatalogPut, PlanRow, SeatGroupRow

NO_SUCH_ACCOUNT = "No such account in this company"
NO_SUCH_GROUP = "No such group in this company"
NO_SUCH_PLAN = "No such plan. Pick one from your plan list, or add it first"
TYPE_THE_PRICE = "type the price"
MAX_ACCOUNTS = 500
TYPED_LABEL = "typed by you"


def today() -> date:
    return datetime.now(UTC).date()


def event(session: AsyncSession, org_id, actor, action: str, **detail) -> None:
    """One audit line: labels and ids only."""
    session.add(OrgEvent(org_id=org_id, actor_user_id=actor, action=action, target_user_id=None,
                         detail={k: (str(v) if isinstance(v, (uuid.UUID, date)) else v) for k, v in detail.items()}))


def _f(x: Decimal | float | None) -> float | None:
    return None if x is None else float(x)


# ---------------------------------------------------------------- the plan catalog

def plan_row_out(p: PlanCatalog) -> PlanRow:
    label = p.label
    if p.fee_usd_month is None:
        label = TYPE_THE_PRICE
    return PlanRow(plan_id=p.catalog_id, plan_key=p.plan_key, provider=p.provider, name=p.name, seat_kind=p.seat_kind,
                   fee_usd_month=_f(p.fee_usd_month), fee_note=p.fee_note, allowance_source=p.allowance_source,
                   source_label=p.source_label, source_url=p.source_url, as_of=p.as_of, label=label, is_default=p.org_id is None)


async def catalog_rows(session: AsyncSession, org_id: uuid.UUID | None) -> list[PlanCatalog]:
    """The plans this company sees: our dated defaults, with the company's own rows replacing a default of the same key."""
    if not (await session.execute(select(func.count()).select_from(PlanCatalog).where(PlanCatalog.org_id.is_(None)))).scalar_one():
        from ..catalog.plans_loader import load_plan_seed  # first use on a new database: put our dated defaults in (safe to repeat)
        await load_plan_seed(session)
    rows = list((await session.execute(select(PlanCatalog).where(PlanCatalog.archived_at.is_(None)).where(
        PlanCatalog.org_id.is_(None) if org_id is None else (PlanCatalog.org_id.is_(None) | (PlanCatalog.org_id == org_id))
    ).order_by(PlanCatalog.provider, PlanCatalog.fee_usd_month.nulls_last(), PlanCatalog.name))).scalars())
    own = {r.plan_key for r in rows if r.org_id is not None}
    return [r for r in rows if r.org_id is not None or r.plan_key not in own]


async def visible_plan(session: AsyncSession, org_id: uuid.UUID, plan_id: uuid.UUID | None) -> PlanCatalog:
    """A plan the company may use: a default row, or its own. Another company's row is 'no such plan'."""
    p = await session.get(PlanCatalog, plan_id) if plan_id else None
    if p is None or p.archived_at is not None or (p.org_id is not None and p.org_id != org_id):
        raise HTTPException(404, NO_SUCH_PLAN)
    return p


async def put_plan(session: AsyncSession, org_id: uuid.UUID, actor, body: PlanCatalogPut, *, must_be_new: bool) -> tuple[PlanRow, bool]:
    """Add the company's own plan row, or change it. A row for a key we already list is the company's own price or allowance for it."""
    key = body.plan_key.strip()
    if not key:
        raise HTTPException(422, "Give the plan a short key")
    own = (await session.execute(select(PlanCatalog).where(PlanCatalog.org_id == org_id, PlanCatalog.plan_key == key))).scalar_one_or_none()
    if own is not None and must_be_new and own.archived_at is None:
        raise HTTPException(409, "Your plan list already has a plan with that key. Change it instead of adding it again")
    default = (await session.execute(select(PlanCatalog).where(PlanCatalog.org_id.is_(None), PlanCatalog.plan_key == key))).scalar_one_or_none()
    created = own is None
    row = own or PlanCatalog(org_id=org_id, plan_key=key, provider=body.provider, name=body.name, seat_kind=body.seat_kind)
    if created and default is not None:  # the company's price for a plan we list: keep what we know about its size
        row.multiple_of_reference = default.multiple_of_reference
        row.min_seats, row.max_seats = default.min_seats, default.max_seats
        row.source_url = default.source_url
        row.fee_usd_month, row.allowance_usd_month = default.fee_usd_month, default.allowance_usd_month
        row.allowance_source, row.fee_note = default.allowance_source, default.fee_note
    row.provider, row.name, row.seat_kind, row.archived_at = body.provider, body.name, body.seat_kind, None
    if body.fee_usd_month is not None:
        row.fee_usd_month = Decimal(str(body.fee_usd_month))
        row.source_label, row.as_of, row.label = TYPED_LABEL, today(), None
    elif created and default is None:
        row.fee_usd_month, row.source_label, row.label = None, TYPE_THE_PRICE, TYPE_THE_PRICE
    elif created:
        row.source_label, row.as_of, row.label = default.source_label, default.as_of, default.label
    if body.fee_note is not None:
        row.fee_note = body.fee_note
    if body.allowance_usd_week is not None:
        row.allowance_usd_week = Decimal(str(body.allowance_usd_week))
        row.allowance_source = "typed"
    if created:
        session.add(row)
    await session.flush()
    event(session, org_id, actor, "plan_catalog_changed", plan_key=key, plan=row.name, added=created)
    await session.commit()
    await session.refresh(row)
    return plan_row_out(row), created


async def org_for_catalog(session: AsyncSession, user_id, org_id: uuid.UUID | None) -> uuid.UUID:
    """The company a catalog request is about: the one named, or the person's only company. Never one they are not in."""
    if org_id is not None:
        if await role_in(session, user_id, org_id) is None:
            raise HTTPException(404, "No such company among yours")
        return org_id
    mine = list((await session.execute(select(Membership.org_id).where(
        Membership.user_id == user_id, Membership.status == "active"))).scalars())
    if not mine:
        raise HTTPException(403, "The plan list is for people in a company")
    live = [o for o in mine if await role_in(session, user_id, o) is not None]
    if not live:
        raise HTTPException(403, "The plan list is for people in a company")
    if len(live) > 1:
        raise HTTPException(400, "You are in more than one company. Say which one with ?org_id=")
    return live[0]


# ---------------------------------------------------------------- accounts

async def live_account(session: AsyncSession, org_id: uuid.UUID, account_id: uuid.UUID, *, allow_archived: bool = False) -> OrgAccount:
    a = await session.get(OrgAccount, account_id)
    if a is None or a.org_id != org_id or (a.archived_at is not None and not allow_archived):
        raise HTTPException(404, NO_SUCH_ACCOUNT)
    return a


async def live_group(session: AsyncSession, org_id: uuid.UUID, group_id: uuid.UUID | None) -> Team:
    t = await session.get(Team, group_id) if group_id else None
    if t is None or t.org_id != org_id or t.deleted_at is not None:
        raise HTTPException(404, NO_SUCH_GROUP)
    return t


def is_active(row: OrgAccountNode, on: date) -> bool:
    return row.effective_from <= on and (row.effective_to is None or row.effective_to > on)


async def account_out(session: AsyncSession, a: OrgAccount, on: date | None = None) -> AccountOut:
    on = on or today()
    rows = (await session.execute(select(OrgAccountNode).where(OrgAccountNode.account_id == a.account_id)
                                  .order_by(OrgAccountNode.effective_from, OrgAccountNode.seat_group_id))).scalars().all()
    return AccountOut(account_id=a.account_id, name=a.name, provider=a.provider, kind=a.kind, plan_id=a.plan_id, seats=a.seats,
                      fee_usd_month_override=_f(a.fee_usd_month_override), billing_cadence=a.billing_cadence, renewal_date=a.renewal_date,
                      home_group_id=a.home_node_id, archived=a.archived_at is not None,
                      seat_groups=[SeatGroupRow(seat_group_id=r.seat_group_id, group_id=r.node_id, seats=r.seats,
                                                effective_from=r.effective_from, effective_to=r.effective_to)
                                   for r in rows if r.effective_to is None or r.effective_to > on])


async def list_accounts(session: AsyncSession, org_id: uuid.UUID) -> list[AccountOut]:
    rows = (await session.execute(select(OrgAccount).where(OrgAccount.org_id == org_id, OrgAccount.archived_at.is_(None))
                                  .order_by(OrgAccount.name, OrgAccount.account_id))).scalars().all()
    return [await account_out(session, a) for a in rows]


def _check_kind(kind: str, plan_id, seats) -> None:
    if kind == "api_key" and (plan_id is not None or seats is not None):
        raise HTTPException(422, "A pay-per-token account has no seats and no seat plan. Leave them out")
    if kind == "seat_group" and plan_id is None:
        raise HTTPException(422, "Pick the plan these seats are on (add it to your plan list first if it is not there)")


async def create_account(session: AsyncSession, org_id: uuid.UUID, actor, body: AccountIn) -> AccountOut:
    _check_kind(body.kind, body.plan_id, body.seats)
    if body.plan_id is not None:
        await visible_plan(session, org_id, body.plan_id)
    if body.home_group_id is not None:
        await live_group(session, org_id, body.home_group_id)
    n = (await session.execute(select(func.count()).select_from(OrgAccount).where(
        OrgAccount.org_id == org_id, OrgAccount.archived_at.is_(None)))).scalar_one()
    if n >= MAX_ACCOUNTS:
        raise HTTPException(409, f"A company can have at most {MAX_ACCOUNTS} accounts. Archive ones you no longer use")
    a = OrgAccount(org_id=org_id, name=body.name.strip(), provider=body.provider.strip(), kind=body.kind, plan_id=body.plan_id,
                   seats=body.seats, fee_usd_month_override=None if body.fee_usd_month_override is None else Decimal(str(body.fee_usd_month_override)),
                   billing_cadence=body.billing_cadence, renewal_date=body.renewal_date, home_node_id=body.home_group_id)
    session.add(a)
    await session.flush()
    event(session, org_id, actor, "account_created", account_id=a.account_id, name=a.name, kind=a.kind)
    await session.commit()
    return await account_out(session, a)


async def patch_account(session: AsyncSession, org_id: uuid.UUID, actor, account_id: uuid.UUID, body: AccountPatch) -> AccountOut:
    a = await live_account(session, org_id, account_id)
    sent = body.model_fields_set
    if "plan_id" in sent:
        if a.kind == "api_key" and body.plan_id is not None:
            raise HTTPException(422, "A pay-per-token account has no seat plan")
        if body.plan_id is None and a.kind == "seat_group":
            raise HTTPException(422, "A seat group needs a plan")
        if body.plan_id is not None:
            await visible_plan(session, org_id, body.plan_id)
        a.plan_id = body.plan_id
    if "home_group_id" in sent:
        if body.home_group_id is not None:
            await live_group(session, org_id, body.home_group_id)
        a.home_node_id = body.home_group_id
    if "name" in sent and body.name is not None:
        a.name = body.name.strip()
    if "seats" in sent:
        if a.kind == "api_key" and body.seats is not None:
            raise HTTPException(422, "A pay-per-token account has no seats")
        a.seats = body.seats
    if "fee_usd_month_override" in sent:
        a.fee_usd_month_override = None if body.fee_usd_month_override is None else Decimal(str(body.fee_usd_month_override))
    if "billing_cadence" in sent and body.billing_cadence is not None:
        a.billing_cadence = body.billing_cadence
    if "renewal_date" in sent:
        a.renewal_date = body.renewal_date
    event(session, org_id, actor, "account_changed", account_id=a.account_id, name=a.name, fields=sorted(sent))
    await session.commit()
    return await account_out(session, a)


async def archive_account(session: AsyncSession, org_id: uuid.UUID, actor, account_id: uuid.UUID) -> None:
    """Archive, never delete: past weeks still point at it. Its seat groups end today."""
    a = await live_account(session, org_id, account_id)
    a.archived_at = datetime.now(UTC)
    for r in (await session.execute(select(OrgAccountNode).where(OrgAccountNode.account_id == a.account_id,
                                                                 OrgAccountNode.effective_to.is_(None)))).scalars():
        r.effective_to = today()
    await session.execute(Project.__table__.update().where(Project.account_id == a.account_id).values(account_id=None))
    event(session, org_id, actor, "account_archived", account_id=a.account_id, name=a.name)
    await session.commit()


async def set_seat_group(session: AsyncSession, org_id: uuid.UUID, a: OrgAccount, group_id: uuid.UUID, seats: int,
                         seat_group_id: uuid.UUID | None = None) -> OrgAccountNode:
    """Say how many of an account's seats sit in a group. An existing open row is changed; otherwise a row starts today."""
    await live_group(session, org_id, group_id)
    if a.kind != "seat_group":
        raise HTTPException(422, "Only a seat group account has seats in groups")
    row = None
    if seat_group_id is not None:
        row = await session.get(OrgAccountNode, seat_group_id)
        if row is None or row.account_id != a.account_id:
            raise HTTPException(404, "No such seat group on this account")
    else:
        row = (await session.execute(select(OrgAccountNode).where(
            OrgAccountNode.account_id == a.account_id, OrgAccountNode.node_id == group_id, OrgAccountNode.effective_to.is_(None))
            .order_by(OrgAccountNode.effective_from.desc()).limit(1))).scalar_one_or_none()
    if row is None:
        row = OrgAccountNode(account_id=a.account_id, node_id=group_id, seats=seats, effective_from=today())
        session.add(row)
    elif seats == 0:
        row.effective_to = today()  # no seats left here: the row stops today and its past stays
    else:
        row.node_id, row.seats = group_id, seats
    await session.flush()
    return row


async def put_account_nodes(session: AsyncSession, org_id: uuid.UUID, actor, account_id: uuid.UUID, items) -> AccountOut:
    """Change how many seats an account has in the groups it already sits in. Each item names an existing seat group (seat_group_id)
    and a new seat count; 0 ends that seat group today (its past stays). A group is added with PUT /tree/nodes/{group}/plan."""
    a = await live_account(session, org_id, account_id)
    for it in items:
        if it.account_id != a.account_id:
            raise HTTPException(422, "Every item must be about this account")
        if it.seat_group_id is None:
            raise HTTPException(422, "Say which seat group to change. To put seats in a new group, use the group's plan setting")
        row = await session.get(OrgAccountNode, it.seat_group_id)
        if row is None or row.account_id != a.account_id:
            raise HTTPException(404, "No such seat group on this account")
        if it.seats == 0:
            row.effective_to = today()
        else:
            row.seats = it.seats
    event(session, org_id, actor, "account_groups_set", account_id=a.account_id, name=a.name, groups=len(items))
    await session.commit()
    return await account_out(session, a)


async def put_group_plan(session: AsyncSession, org_id: uuid.UUID, actor, group_id: uuid.UUID, account_id: uuid.UUID, seats: int,
                         seat_group_id: uuid.UUID | None) -> AccountOut:
    """PUT /tree/nodes/{group}/plan: this group has this many seats of this account."""
    a = await live_account(session, org_id, account_id)
    row = await set_seat_group(session, org_id, a, group_id, seats, seat_group_id)
    event(session, org_id, actor, "group_plan_set", account_id=a.account_id, name=a.name, group_id=group_id, seat_group_id=row.seat_group_id)
    await session.commit()
    return await account_out(session, a)


# ---------------------------------------------------------------- small accounts

async def account_contributor_counts(session: AsyncSession, org_id: uuid.UUID) -> dict[uuid.UUID, int]:
    """Internal only: how many different people's personal projects bill under each account. Never returned: callers compare it with k."""
    rows = (await session.execute(
        select(Project.account_id, func.count(func.distinct(Project.owner_user_id))).where(
            Project.account_id.is_not(None), Project.organisation_id.is_(None), Project.owner_user_id.is_not(None),
            Project.account_id.in_(select(OrgAccount.account_id).where(OrgAccount.org_id == org_id)))
        .group_by(Project.account_id))).all()
    return {aid: int(n) for aid, n in rows}


def is_small_account(a: OrgAccount, contributors: int, k: int) -> bool:
    """A subscription account with fewer than k contributors is treated as a small group: hidden, folded into 'Other accounts'.
    A pay-per-token account is shared company spend, not people, so it is never folded by this rule."""
    return a.kind == "seat_group" and contributors < k
