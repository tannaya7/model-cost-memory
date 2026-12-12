"""Plan advisor, accounts and plan catalog routes (lane 2B). The request and response shapes are frozen in portal_schemas.py.

Who may do what (permissions.py, scope.py): reading needs advisor.view (any company role except a manager: a manager never gets the plan
advisor); writing needs accounts.manage or advisor.edit (admin and owner). Someone outside the company gets 404.

What these routes never do: change a real plan at a provider ("Apply" updates only this company's own records and says so), name a person,
or show a figure for a hidden group. /advisor/whatif only calculates and saves nothing: it is the one write-looking route a sample (demo)
session may use. All advice words come from insights/advisor.py. Prices are dated, labelled "Estimate", and shown as a range.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_session
from ..insights import advisor as adv
from ..insights import advisor_data as data
from ..models import AdvisorScenario, OrgAccount, OrgAccountNode, OrgEvent, PlanAdviceSnapshot, PlanCatalog, Team, User
from ..schemas import Model
from . import accounts as acc
from .access import current_user
from .portal_schemas import *  # noqa: F401,F403  (the frozen request and response shapes)
from .portal_schemas import NotBuilt
from .scope import manager_group, require_scoped, visible_group_ids

NOT_FOR_MANAGERS = "This shows figures for the whole company, so it is for admins and owners. Your part of the company is in the advice list."


async def _branch(session: AsyncSession, user: User, org_id: uuid.UUID, role: str) -> set[uuid.UUID] | None:
    """None for everyone who sees the whole company; the manager's own groups otherwise (read-only, owner decision 2026-12-02)."""
    return await visible_group_ids(session, user, org_id) if await manager_group(session, user.user_id, org_id, role) else None


async def _whole_company_only(session: AsyncSession, user: User, org_id: uuid.UUID, role: str) -> None:
    if await manager_group(session, user.user_id, org_id, role) is not None:
        raise HTTPException(403, NOT_FOR_MANAGERS)

router = APIRouter(tags=["plan advisor"], responses={501: {"model": NotBuilt}})
O = "/v1/organisations/{org_id}"
MAX_SCENARIOS = 100
APPLY_NOTE = "Your real plan at the provider has not changed. Change it on the provider's own site as well."


# ---- models that exist only here: readings and saved advice (the frozen file has none; see the lane report) ----------------------
class ReadingIn(Model):
    group_id: uuid.UUID
    percent_used: float = Field(gt=0, le=100, description="The percent used that your provider's usage page shows")
    week_started: date | None = Field(default=None, description="The day your weekly allowance last reset. Leave out to use this Monday")


class ReadingOut(Model):
    reading_id: uuid.UUID
    group_id: uuid.UUID
    percent_used: float
    week_started: date
    read_at: datetime
    message: str = "Saved. Two readings on different days give a better answer."


class SnapshotOut(Model):
    snapshot_id: uuid.UUID
    group_id: uuid.UUID
    group_name: str
    computed_at: datetime
    recommended_plan: str | None
    cost_now_usd: float | None
    cost_then_usd: float | None
    saving_low_usd: float | None
    saving_base_usd: float | None
    saving_high_usd: float | None
    confidence: Confidence | None
    reasons: list[str] = []
    rule_version: str | None
    applied_at: datetime | None
    label: str = "Estimate"


class SnapshotsSaved(Model):
    saved: int
    message: str


def _f(x) -> float | None:
    return None if x is None else float(x)


# ---------------------------------------------------------------- accounts

@router.put(O + "/tree/nodes/{group_id}/plan", response_model=AccountOut, summary="Say which account's seats sit in a group", description="Needs: tree.edit and accounts.manage.")
async def put_group_plan(org_id: uuid.UUID, group_id: uuid.UUID, body: GroupPlanPut, user: User = Depends(current_user),
                         session: AsyncSession = Depends(get_session)) -> AccountOut:
    await require_scoped(session, user, org_id, "tree.edit", group_id)
    await require_scoped(session, user, org_id, "accounts.manage", group_id)
    return await acc.put_group_plan(session, org_id, user.user_id, group_id, body.account_id, body.seats, body.seat_group_id)


@router.get(O + "/accounts", response_model=list[AccountOut], summary="AI accounts", description="Needs: advisor.view.")
async def list_accounts(org_id: uuid.UUID, user: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    role = await require_scoped(session, user, org_id, "advisor.view")
    out = await acc.list_accounts(session, org_id)
    mine = await _branch(session, user, org_id, role)
    if mine is None:
        return out
    # a manager sees an account only through the seat groups inside their part, and no company-wide seat count or fee
    shown = []
    for a in out:
        rows = [r for r in a.seat_groups if r.group_id in mine]
        if rows or a.home_group_id in mine:
            shown.append(a.model_copy(update={"seat_groups": rows, "seats": sum(r.seats for r in rows) if rows else None, "fee_usd_month_override": None}))
    return shown


@router.post(O + "/accounts", response_model=AccountOut, status_code=201, summary="Add an AI account", description="Needs: accounts.manage.")
async def create_account(org_id: uuid.UUID, body: AccountIn, user: User = Depends(current_user),
                         session: AsyncSession = Depends(get_session)) -> AccountOut:
    await require_scoped(session, user, org_id, "accounts.manage")
    return await acc.create_account(session, org_id, user.user_id, body)


@router.patch(O + "/accounts/{account_id}", response_model=AccountOut, summary="Change an AI account", description="Needs: accounts.manage.")
async def patch_account(org_id: uuid.UUID, account_id: uuid.UUID, body: AccountPatch, user: User = Depends(current_user),
                        session: AsyncSession = Depends(get_session)) -> AccountOut:
    await require_scoped(session, user, org_id, "accounts.manage")
    return await acc.patch_account(session, org_id, user.user_id, account_id, body)


@router.delete(O + "/accounts/{account_id}", status_code=204, summary="Archive an AI account", description="Needs: accounts.manage.")
async def archive_account(org_id: uuid.UUID, account_id: uuid.UUID, user: User = Depends(current_user),
                          session: AsyncSession = Depends(get_session)):
    await require_scoped(session, user, org_id, "accounts.manage")
    await acc.archive_account(session, org_id, user.user_id, account_id)
    return Response(status_code=204)


@router.put(O + "/accounts/{account_id}/nodes", response_model=AccountOut, summary="Say how many seats sit in which group", description="Needs: accounts.manage.")
async def put_account_groups(org_id: uuid.UUID, account_id: uuid.UUID, body: AccountNodesPut, user: User = Depends(current_user),
                             session: AsyncSession = Depends(get_session)) -> AccountOut:
    await require_scoped(session, user, org_id, "accounts.manage")
    return await acc.put_account_nodes(session, org_id, user.user_id, account_id, body.seat_groups)


# ---------------------------------------------------------------- the plan catalog (the company comes from ?org_id, or the person's only company)

@router.get("/v1/plans/catalog", response_model=PlanCatalogOut, summary="The plan catalog", description="Needs: any signed-in company member.")
async def plan_catalog(org_id: uuid.UUID | None = Query(default=None, description="Only needed when you are in more than one company"),
                       user: User = Depends(current_user), session: AsyncSession = Depends(get_session)) -> PlanCatalogOut:
    org = await acc.org_for_catalog(session, user.user_id, org_id)
    return PlanCatalogOut(plans=[acc.plan_row_out(r) for r in await acc.catalog_rows(session, org)])


@router.put("/v1/plans/catalog", response_model=PlanRow, summary="Add or change a plan in this company's catalog", description="Needs: accounts.manage.")
async def put_plan(body: PlanCatalogPut, org_id: uuid.UUID | None = Query(default=None), user: User = Depends(current_user),
                   session: AsyncSession = Depends(get_session)) -> PlanRow:
    org = await acc.org_for_catalog(session, user.user_id, org_id)
    await require_scoped(session, user, org, "accounts.manage")
    return (await acc.put_plan(session, org, user.user_id, body, must_be_new=False))[0]


@router.post("/v1/plans/catalog", response_model=PlanRow, status_code=201, summary="Add a plan to this company's catalog", description="Needs: accounts.manage.")
async def post_plan(body: PlanCatalogPut, org_id: uuid.UUID | None = Query(default=None), user: User = Depends(current_user),
                    session: AsyncSession = Depends(get_session)) -> PlanRow:
    org = await acc.org_for_catalog(session, user.user_id, org_id)
    await require_scoped(session, user, org, "accounts.manage")
    return (await acc.put_plan(session, org, user.user_id, body, must_be_new=True))[0]


# ---------------------------------------------------------------- advice

def _rows(pairs, loaded: data.Loaded) -> list[AdvisorRow]:
    out = []
    for f, a in pairs:
        if a.state == adv.HIDDEN:
            out.append(AdvisorRow(group_id=f.group_id, group_name=f.name, status=f.status if f.status != "shown" else "hidden_few",
                                  advice=data.hidden_sentence(f, a)))
            continue
        why = list(a.reasons) + list(f.notes)
        advice = a.sentence
        if f.renewal is not None and a.direction in ("downgrade", "upgrade"):
            why.insert(0, data.renewal_sentence(f))
            advice = f"{data.renewal_sentence(f)} {advice}"
        out.append(AdvisorRow(group_id=f.group_id, group_name=f.name, status="shown", advice=advice, cost_now_usd=a.cost_now,
                              cost_then_usd=a.cost_recommended, saving_low_usd=a.saving_low, saving_base_usd=a.saving_base,
                              saving_high_usd=a.saving_high, confidence=a.confidence, why=why[:5], verdict=a.verdict,
                              verdict_text=a.verdict_text, breakdown=AdvisorBreakdown(**_bd(a)) if a.breakdown else None,
                              next_best=_nb(a), trend=TrendCheck(**{k: v for k, v in a.trend.items() if k in TrendCheck.model_fields}) if a.trend else None))
    return out


def _bd(a) -> dict:
    return {k: v for k, v in a.breakdown.items() if k in AdvisorBreakdown.model_fields}


def _nb(a):
    n = a.next_best
    if not n:
        return None
    return NextBestPlan(plan=n["plan"], cost_month_usd=n["cost_month"], difference_month_usd=n["difference_month"], fit_status=n["fit_status"], text=n["text"])


def _summary(roll) -> AdvisorSummary:
    return AdvisorSummary(saving_low_usd=roll.saving_low, saving_base_usd=roll.saving_base, saving_high_usd=roll.saving_high,
                          groups_change=roll.groups_change, groups_keep=roll.groups_keep, groups_wait=roll.groups_wait, groups_hidden=roll.groups_hidden,
                          groups_unknown=roll.groups_unknown, sentence=roll.sentence)


@router.get(O + "/advisor", response_model=AdvisorOut, summary="Plan advice per group", description="Needs: advisor.view.")
async def advisor(org_id: uuid.UUID, period: str = "30d", user: User = Depends(current_user), session: AsyncSession = Depends(get_session)) -> AdvisorOut:
    role = await require_scoped(session, user, org_id, "advisor.view")
    loaded = await data.load(session, org_id)
    pairs, roll = data.advise_all(loaded)
    mine = await _branch(session, user, org_id, role)
    if mine is not None:  # a manager: their own groups only, and no company-wide saving
        return AdvisorOut(period=period, rows=_rows([(f, a) for f, a in pairs if f.group_id in mine], loaded))
    shown = roll.groups_advised > 0
    return AdvisorOut(period=period, rows=_rows(pairs, loaded), summary=_summary(roll) if shown else None, saving_low_usd=roll.saving_low if shown else None,
                      saving_high_usd=roll.saving_high if shown else None, depends_on_unseen_use_usd=roll.depends_on_unseen if shown else None)


async def _choices(session: AsyncSession, org_id: uuid.UUID, choices) -> list[tuple[uuid.UUID, PlanCatalog, int | None]]:
    seen: set[uuid.UUID] = set()
    out = []
    for ch in choices:
        if ch.group_id in seen:
            raise HTTPException(422, "Each group can appear only once")
        seen.add(ch.group_id)
        await acc.live_group(session, org_id, ch.group_id)
        out.append((ch.group_id, await acc.visible_plan(session, org_id, ch.plan_id), ch.seats))
    return out


@router.post(O + "/advisor/whatif", response_model=WhatIfOut, summary="What if each group used this plan", description="Needs: advisor.view. A manager may try plans only for groups in their own part. The only POST a sample (demo) session may use: it only calculates and saves nothing.")
async def advisor_whatif(org_id: uuid.UUID, body: WhatIfIn, user: User = Depends(current_user), session: AsyncSession = Depends(get_session)) -> WhatIfOut:
    role = await require_scoped(session, user, org_id, "advisor.view")
    mine = await _branch(session, user, org_id, role)
    if mine is not None and any(c.group_id not in mine for c in body.choices):  # a manager may try plans only for groups inside their part
        raise HTTPException(404, "No such group in this company")
    chosen = await _choices(session, org_id, body.choices)
    return WhatIfOut(**data.what_if(await data.load(session, org_id), chosen))


# ---------------------------------------------------------------- scenarios and apply

def _scenario_out(s: AdvisorScenario) -> ScenarioOut:
    c = s.choices or {}
    return ScenarioOut(scenario_id=s.scenario_id, name=s.name, choices=[WhatIfChoice(**x) for x in c.get("choices", [])], created_at=s.created_at,
                       applied=bool(c.get("applied_at")))


async def _scenario(session: AsyncSession, org_id: uuid.UUID, scenario_id: uuid.UUID) -> AdvisorScenario:
    s = await session.get(AdvisorScenario, scenario_id)
    if s is None or s.org_id != org_id:
        raise HTTPException(404, "No such saved scenario in this company")
    return s


@router.get(O + "/advisor/scenarios", response_model=list[ScenarioOut], summary="Saved plan scenarios", description="Needs: advisor.view.")
async def list_scenarios(org_id: uuid.UUID, user: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    role = await require_scoped(session, user, org_id, "advisor.view")
    await _whole_company_only(session, user, org_id, role)
    rows = (await session.execute(select(AdvisorScenario).where(AdvisorScenario.org_id == org_id).order_by(AdvisorScenario.created_at.desc()))).scalars()
    return [_scenario_out(s) for s in rows]


@router.post(O + "/advisor/scenarios", response_model=ScenarioOut, status_code=201, summary="Save a plan scenario", description="Needs: advisor.edit.")
async def create_scenario(org_id: uuid.UUID, body: ScenarioIn, user: User = Depends(current_user), session: AsyncSession = Depends(get_session)) -> ScenarioOut:
    await require_scoped(session, user, org_id, "advisor.edit")
    await _choices(session, org_id, body.choices)
    n = (await session.execute(select(func.count()).select_from(AdvisorScenario).where(AdvisorScenario.org_id == org_id))).scalar_one()
    if n >= MAX_SCENARIOS:
        raise HTTPException(409, f"You can keep at most {MAX_SCENARIOS} saved scenarios. Delete some you no longer need")
    s = AdvisorScenario(org_id=org_id, name=body.name.strip(), created_by=user.user_id,
                        choices={"choices": [{"group_id": str(c.group_id), "plan_id": str(c.plan_id), "seats": c.seats} for c in body.choices]})
    session.add(s)
    await session.flush()
    acc.event(session, org_id, user.user_id, "scenario_saved", scenario_id=s.scenario_id, name=s.name, groups=len(body.choices))
    await session.commit()
    await session.refresh(s)
    return _scenario_out(s)


@router.delete(O + "/advisor/scenarios/{scenario_id}", status_code=204, summary="Delete a saved scenario", description="Needs: advisor.edit.")
async def delete_scenario(org_id: uuid.UUID, scenario_id: uuid.UUID, user: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    await require_scoped(session, user, org_id, "advisor.edit")
    s = await _scenario(session, org_id, scenario_id)
    acc.event(session, org_id, user.user_id, "scenario_deleted", scenario_id=s.scenario_id, name=s.name)
    await session.delete(s)
    await session.commit()
    return Response(status_code=204)


async def _active_seat_rows(session: AsyncSession, org_id: uuid.UUID, group_id: uuid.UUID) -> list[tuple[OrgAccountNode, OrgAccount]]:
    today = acc.today()
    rows = (await session.execute(select(OrgAccountNode, OrgAccount).join(OrgAccount, OrgAccount.account_id == OrgAccountNode.account_id).where(
        OrgAccount.org_id == org_id, OrgAccount.archived_at.is_(None), OrgAccount.kind == "seat_group", OrgAccountNode.node_id == group_id))).all()
    return sorted([(n, a) for n, a in rows if acc.is_active(n, today)], key=lambda r: (-r[0].seats, str(r[0].seat_group_id)))


async def _apply_choice(session: AsyncSession, org_id: uuid.UUID, group_id: uuid.UUID, plan: PlanCatalog, seats: int | None) -> bool:
    """Change this company's own record of the group's plan. True if something changed. Never touches a provider."""
    rows = await _active_seat_rows(session, org_id, group_id)
    if not rows:
        return False
    node, account = rows[0]
    if account.plan_id == plan.catalog_id and (seats is None or seats == node.seats):
        return False
    shared = (await session.execute(select(func.count()).select_from(OrgAccountNode).where(
        OrgAccountNode.account_id == account.account_id, OrgAccountNode.effective_to.is_(None), OrgAccountNode.seat_group_id != node.seat_group_id))).scalar_one()
    if account.plan_id != plan.catalog_id and shared:
        # the account also serves other groups: give this group its own account on the new plan, and end its seats on the old one today
        new = OrgAccount(org_id=org_id, name=f"{account.name} ({plan.name})", provider=account.provider, kind="seat_group", plan_id=plan.catalog_id,
                         seats=seats if seats is not None else node.seats, billing_cadence=account.billing_cadence, renewal_date=account.renewal_date,
                         home_node_id=account.home_node_id)
        session.add(new)
        await session.flush()
        session.add(OrgAccountNode(account_id=new.account_id, node_id=group_id, seats=seats if seats is not None else node.seats, effective_from=acc.today()))
        node.effective_to = acc.today()
    else:
        if account.plan_id != plan.catalog_id:
            account.plan_id = plan.catalog_id
            account.fee_usd_month_override = None  # a price typed for the old plan does not carry over
        if seats is not None:
            node.seats = seats
            if account.seats is not None and not shared:
                account.seats = seats
    snaps = (await session.execute(select(PlanAdviceSnapshot).where(
        PlanAdviceSnapshot.org_id == org_id, PlanAdviceSnapshot.team_id == group_id, PlanAdviceSnapshot.applied_at.is_(None),
        PlanAdviceSnapshot.recommended_plan_id == plan.catalog_id))).scalars()
    for s in snaps:
        s.applied_at = datetime.now(UTC)
    return True


@router.post(O + "/advisor/scenarios/{scenario_id}/apply", response_model=ScenarioApplyOut, summary="Apply a scenario to the company's own records", description="Needs: advisor.edit.")
async def apply_scenario(org_id: uuid.UUID, scenario_id: uuid.UUID, user: User = Depends(current_user), session: AsyncSession = Depends(get_session)) -> ScenarioApplyOut:
    await require_scoped(session, user, org_id, "advisor.edit")
    s = await _scenario(session, org_id, scenario_id)
    changed = skipped = 0
    for c in (s.choices or {}).get("choices", []):
        plan = await acc.visible_plan(session, org_id, uuid.UUID(c["plan_id"]))
        gid = uuid.UUID(c["group_id"])
        await acc.live_group(session, org_id, gid)
        if await _apply_choice(session, org_id, gid, plan, c.get("seats")):
            changed += 1
        else:
            skipped += 1
    s.choices = {**(s.choices or {}), "applied_at": datetime.now(UTC).isoformat()}
    acc.event(session, org_id, user.user_id, "scenario_applied", scenario_id=s.scenario_id, name=s.name, groups=changed)
    await session.commit()
    word = "group" if changed == 1 else "groups"
    left = f" {skipped} had nothing to change (already on that plan, or no plan recorded yet)." if skipped else ""
    return ScenarioApplyOut(applied_to=changed, message=f"Done. We updated our own records for {changed} {word}.{left} {APPLY_NOTE}")


# ---------------------------------------------------------------- readings and saved advice

@router.post(O + "/advisor/readings", response_model=ReadingOut, status_code=201, summary="Save a percent-used reading from your provider's usage page", description="Needs: advisor.edit.")
async def add_reading(org_id: uuid.UUID, body: ReadingIn, user: User = Depends(current_user), session: AsyncSession = Depends(get_session)) -> ReadingOut:
    await require_scoped(session, user, org_id, "advisor.edit")
    await acc.live_group(session, org_id, body.group_id)
    rows = await _active_seat_rows(session, org_id, body.group_id)
    if not rows:
        raise HTTPException(409, "Say which plan this group is on first, then add a reading")
    now = datetime.now(UTC)
    week = body.week_started or data.monday_of(now.date())
    if week > now.date():
        raise HTTPException(422, "The day your allowance reset cannot be in the future")
    ev = OrgEvent(org_id=org_id, actor_user_id=user.user_id, action=data.READING_ACTION, at=now,
                  detail={"group_id": str(body.group_id), "percent_used": body.percent_used, "share_used": body.percent_used / 100,
                          "week_started": week.isoformat(), "seats": rows[0][0].seats})
    session.add(ev)
    await session.commit()
    await session.refresh(ev)
    return ReadingOut(reading_id=ev.event_id, group_id=body.group_id, percent_used=body.percent_used, week_started=week, read_at=ev.at)


@router.get(O + "/advisor/readings", response_model=list[ReadingOut], summary="Readings saved for a group", description="Needs: advisor.view.")
async def list_readings(org_id: uuid.UUID, group_id: uuid.UUID, user: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    await require_scoped(session, user, org_id, "advisor.view", group_id)  # a manager outside the group gets the same 404 as a missing one
    await acc.live_group(session, org_id, group_id)
    evs = (await session.execute(select(OrgEvent).where(OrgEvent.org_id == org_id, OrgEvent.action == data.READING_ACTION,
                                                         OrgEvent.detail["group_id"].astext == str(group_id)).order_by(OrgEvent.at.desc()).limit(50))).scalars()
    return [ReadingOut(reading_id=e.event_id, group_id=group_id, percent_used=float(e.detail["percent_used"]),
                       week_started=date.fromisoformat(e.detail["week_started"]), read_at=e.at, message="Saved reading.") for e in evs]


@router.post(O + "/advisor/snapshots", response_model=SnapshotsSaved, status_code=201, summary="Keep today's advice so you can compare later", description="Needs: advisor.edit.")
async def save_snapshots(org_id: uuid.UUID, user: User = Depends(current_user), session: AsyncSession = Depends(get_session)) -> SnapshotsSaved:
    await require_scoped(session, user, org_id, "advisor.edit")
    loaded = await data.load(session, org_id)
    pairs, _roll = data.advise_all(loaded)
    saved = 0
    for f, a in pairs:
        if a.state not in (adv.ADVICE, adv.STAY) or a.cost_now is None:
            continue  # a hidden group, or one with no advice yet, has nothing to keep
        session.add(PlanAdviceSnapshot(
            org_id=org_id, team_id=f.group_id, seat_group_ids=[str(x) for x in f.seat_group_ids],
            recommended_plan_id=uuid.UUID(loaded.names[a.recommended_plan]) if a.recommended_plan in loaded.names else None,
            cost_now=a.cost_now, cost_recommended=a.cost_recommended, saving_low=a.saving_low, saving_base=a.saving_base, saving_high=a.saving_high,
            confidence=a.confidence, reasons=a.reasons, inputs_hash=f.inputs_hash, rule_version=data.RULE_VERSION))
        saved += 1
    acc.event(session, org_id, user.user_id, "advice_saved", groups=saved)
    await session.commit()
    return SnapshotsSaved(saved=saved, message=f"Saved today's advice for {saved} {'group' if saved == 1 else 'groups'}. Estimate.")


@router.get(O + "/advisor/snapshots", response_model=list[SnapshotOut], summary="Advice saved earlier", description="Needs: advisor.view.")
async def list_snapshots(org_id: uuid.UUID, group_id: uuid.UUID | None = None, limit: int = Query(default=50, ge=1, le=200),
                         user: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    """Only groups whose figures may be shown today: if a group has become hidden, its older numbers are not returned either."""
    role = await require_scoped(session, user, org_id, "advisor.view", group_id)
    mine = await _branch(session, user, org_id, role)
    loaded = await data.load(session, org_id)
    ok = {g for g, f in loaded.groups.items() if (mine is None or g in mine) and f.inp.visible and f.status == "shown" and f.inp.contributors >= adv.MIN_GROUP}
    q = select(PlanAdviceSnapshot, PlanCatalog.name, Team.name).join(Team, Team.team_id == PlanAdviceSnapshot.team_id).outerjoin(
        PlanCatalog, PlanCatalog.catalog_id == PlanAdviceSnapshot.recommended_plan_id).where(
        PlanAdviceSnapshot.org_id == org_id, PlanAdviceSnapshot.team_id.in_(ok or {uuid.uuid4()}))
    if group_id is not None:
        q = q.where(PlanAdviceSnapshot.team_id == group_id)
    rows = (await session.execute(q.order_by(PlanAdviceSnapshot.computed_at.desc()).limit(limit))).all()
    return [SnapshotOut(snapshot_id=s.snapshot_id, group_id=s.team_id, group_name=gname, computed_at=s.computed_at,
                        recommended_plan=pname or (adv.PAY_PER_TOKEN if s.cost_recommended is not None else None), cost_now_usd=_f(s.cost_now),
                        cost_then_usd=_f(s.cost_recommended), saving_low_usd=_f(s.saving_low), saving_base_usd=_f(s.saving_base),
                        saving_high_usd=_f(s.saving_high), confidence=s.confidence, reasons=list(s.reasons or []), rule_version=s.rule_version,
                        applied_at=s.applied_at) for s, pname, gname in rows]

# ruff: noqa: F405  (the frozen request and response shapes come in by star import on purpose; see portal_schemas.py)
