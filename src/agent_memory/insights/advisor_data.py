"""From the database to the plan advisor engine (insights/advisor.py): the thin adapter.

What it reads: for each group that has seat plans typed in (org_account_nodes), the group's last 4 completed calendar weeks of use as
list-price dollars and tokens, the seats and plan, the admin's typed allowance (a plan row of the company's own catalog) or "percent
used" readings, extra usage the admin typed, and the group's advisor settings. It reads totals only.

Privacy: every weekly figure comes out of `disclosure.publish()`, called once for dollars and once for tokens, so a group that is hidden
(too few people, held after a change, dominated by one or two people, or its remainder) reaches the engine as visible=False with no numbers
at all and gets no advice, only a plain reason. The number of contributing people is used inside the engine for per-seat arithmetic and is
never returned. The engine still keeps its own minimum of 5 people, so a small-company-mode group of 3 or 4 is shown on analytics screens
but gets no plan advice. The skew factor is a typed aggregate number, never one person's value. A subscription account with fewer
than k linked contributors is treated as a small group here too: its groups are hidden.

Readings are kept as audit events (ids and a typed percentage, nothing about people) because the one-row-per-window team_limits table
holds a single reading, and the engine wants several.

The advice is a what-if from the admin's own typed numbers and recorded use, never a measurement, and "Apply" only updates the company's
own records, never the real plan at the provider.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from statistics import mean

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth.accounts import account_contributor_counts, catalog_rows, is_active, is_small_account
from ..models import (AdvisorSetting, GroupDailyTrend, Membership, OrgAccount, OrgAccountNode, OrgEvent, Organisation, PlanCatalog, Project, Run, Team,
                      TeamExtraUsage, TeamUsageArchive)
from . import advisor as adv
from . import portal_trends
from .disclosure import HoldEvent, Node, Unit, Usage, publish
from .disclosure_params import PROTECTED, SMALL_COMPANY, params_for

RULE_VERSION = "advisor-1"
WEEKS = adv.LOOKBACK_WEEKS
READING_ACTION = "advisor_reading"
_TOKENS = Run.tokens_in + Run.tokens_out + Run.cache_read_tokens + Run.cache_write_tokens


def monday_of(day: date) -> date:
    return day - timedelta(days=day.weekday())


def completed_weeks(now: datetime, n: int = WEEKS) -> list[date]:
    """The Mondays of the last n completed calendar weeks, oldest first."""
    this = monday_of(now.astimezone(UTC).date())
    return [this - timedelta(days=7 * k) for k in range(n, 0, -1)]


@dataclass
class GroupFacts:
    """Everything about one group's plan situation. `inp` is None only for a group with no usable plan row."""

    group_id: uuid.UUID
    name: str
    status: str  # "shown" or a publish hidden_* code
    reason: str | None
    inp: adv.GroupInput
    account: OrgAccount
    seat_group_ids: list[uuid.UUID]
    notes: list[str] = field(default_factory=list)  # plain-word extras for the screen ("this group has more than one plan")
    renewal: date | None = None  # a paid-up annual plan: do not advise leaving before this day
    inputs_hash: str = ""


@dataclass
class Loaded:
    now: datetime
    weeks: list[date]
    groups: dict[uuid.UUID, GroupFacts]
    catalog: list[adv.Plan]
    plans: dict[str, PlanCatalog]  # engine plan_id (the catalog id as text) -> row
    names: dict[str, str]  # plan name -> engine plan_id


def plan_for_engine(row: PlanCatalog, fee_override: float | None = None) -> adv.Plan:
    """One catalog row as the engine's Plan. A typed or published allowance with a known size multiple is the reference
    allowance (handled by `typed_reference`), so the plan itself then has none; without a multiple it is used as typed."""
    week = float(row.allowance_usd_week) if row.allowance_usd_week is not None else None
    if week is None and row.allowance_usd_month is not None:
        week = round(float(row.allowance_usd_month) / adv.WEEKS_PER_MONTH, 2)
    if row.multiple_of_reference is not None and row.allowance_source == "typed":
        week = None
    fee = fee_override if fee_override is not None else (float(row.fee_usd_month) if row.fee_usd_month is not None else None)
    return adv.Plan(str(row.catalog_id), row.name, fee, float(row.multiple_of_reference) if row.multiple_of_reference is not None else None,
                    week, int(row.min_seats or 1), row.max_seats)


def typed_reference(rows: list[PlanCatalog]) -> adv.TypedAllowance | None:
    """The admin's typed weekly allowance of the reference plan (Pro = 1x), from any own plan row that has both a typed allowance and a
    size multiple. A range is not stored, so the engine widens it by its own typed margin."""
    refs = [float(r.allowance_usd_week) / float(r.multiple_of_reference) for r in rows
            if r.org_id is not None and r.allowance_usd_week is not None and r.multiple_of_reference and float(r.multiple_of_reference) > 0]
    return adv.TypedAllowance(mean(refs)) if refs else None


def _fee_for_account(a: OrgAccount, plan: PlanCatalog) -> float | None:
    if a.fee_usd_month_override is not None:
        return float(a.fee_usd_month_override)
    return float(plan.fee_usd_month) if plan.fee_usd_month is not None else None


async def _use_between(session: AsyncSession, project_ids: list[str], start: datetime, end: datetime) -> float:
    if not project_ids:
        return 0.0
    return float((await session.execute(select(func.coalesce(func.sum(Run.cost_usd), 0)).where(
        Run.project_id.in_(project_ids), Run.run_kind == "PRODUCTION", Run.state != "INGESTION_FAILED",
        Run.created_at >= start, Run.created_at < end))).scalar_one())


async def api_equivalent_usd(session: AsyncSession, project_ids: list[str], since: datetime, until: datetime) -> dict[str, float]:
    """What each project's use would have cost at list price (cache-aware, as recorded). For a project on a flat plan this is NOT what
    the company paid: label it "API-equivalent, not what you pay". Totals only; no text."""
    if not project_ids:
        return {}
    rows = (await session.execute(select(Run.project_id, func.coalesce(func.sum(Run.cost_usd), 0)).where(
        Run.project_id.in_(project_ids), Run.run_kind == "PRODUCTION", Run.state != "INGESTION_FAILED",
        Run.created_at >= since, Run.created_at < until).group_by(Run.project_id))).all()
    return {pid: round(float(v), 4) for pid, v in rows}


async def load(session: AsyncSession, org_id: uuid.UUID, now: datetime | None = None) -> Loaded:
    now = now or datetime.now(UTC)
    org = await session.get(Organisation, org_id)
    mode = SMALL_COMPANY if org is not None and org.privacy_mode == "small" else PROTECTED
    params = params_for(mode, org.min_group if mode == SMALL_COMPANY and org is not None else None)
    weeks = completed_weeks(now)
    start = datetime.combine(weeks[0], time.min, tzinfo=UTC)
    end = datetime.combine(weeks[-1] + timedelta(days=7), time.min, tzinfo=UTC)

    teams = list((await session.execute(select(Team).where(Team.org_id == org_id, Team.deleted_at.is_(None)))).scalars())
    parent = {t.team_id: t.parent_id for t in teams}
    nodes = [Node(t.team_id, t.parent_id if t.parent_id in parent else None) for t in teams]
    team_ids = list(parent)

    # --- who counts (people, never shown), and which project belongs to which unit
    units: list[Unit] = []
    project_unit: dict[str, tuple[object, uuid.UUID]] = {}  # project_id -> (unit id, group id)
    people_of: dict[uuid.UUID, int] = {t: 0 for t in team_ids}
    members = (await session.execute(select(Membership.user_id, Membership.team_id).where(
        Membership.org_id == org_id, Membership.status == "active", Membership.share_usage.is_(True),
        Membership.team_id.in_(team_ids or [uuid.uuid4()])))).all()
    owner_group = {uid: tid for uid, tid in members}
    for uid, tid in members:
        units.append(Unit(("u", uid), tid, counts=True))
    if owner_group:
        for pid, owner, contributes in (await session.execute(select(Project.project_id, Project.owner_user_id, Project.contributes_to_team_id).where(
                Project.organisation_id.is_(None), Project.owner_user_id.in_(list(owner_group)),
                Project.contributes_to_team_id.is_not(None)))).all():
            if owner_group.get(owner) == contributes:
                project_unit[pid] = (("u", owner), contributes)
    for pid, tid in (await session.execute(select(Project.project_id, Project.team_id).where(
            Project.organisation_id == org_id, Project.team_id.in_(team_ids or [uuid.uuid4()])))).all():
        units.append(Unit(("p", pid), tid, counts=False))
        project_unit[pid] = (("p", pid), tid)
    arch_nodes = {a for a in (await session.execute(select(TeamUsageArchive.team_id).where(
        TeamUsageArchive.team_id.in_(team_ids or [uuid.uuid4()]), TeamUsageArchive.week_start >= weeks[0],
        TeamUsageArchive.week_start <= weeks[-1]).distinct())).scalars()}
    for tid in arch_nodes:
        units.append(Unit(("a", tid), tid, counts=False))

    # --- weekly use per unit
    usd_use: list[Usage] = []
    tok_use: list[Usage] = []
    week_expr = func.date_trunc("week", func.timezone("UTC", Run.created_at))
    if project_unit:
        q = select(Run.project_id, week_expr, func.coalesce(func.sum(Run.cost_usd), 0), func.coalesce(func.sum(_TOKENS), 0)).where(
            Run.project_id.in_(list(project_unit)), Run.run_kind == "PRODUCTION", Run.state != "INGESTION_FAILED",
            Run.created_at >= start, Run.created_at < end).group_by(Run.project_id, week_expr)
        agg_usd: dict[tuple, float] = {}
        agg_tok: dict[tuple, int] = {}
        for pid, wk, usd, tok in (await session.execute(q)).all():
            key = (project_unit[pid][0], wk.date())
            agg_usd[key] = agg_usd.get(key, 0.0) + float(usd)
            agg_tok[key] = agg_tok.get(key, 0) + int(tok)
        usd_use = [Usage(u, w, v) for (u, w), v in agg_usd.items()]
        tok_use = [Usage(u, w, v) for (u, w), v in agg_tok.items()]
    for tid, wk, cost, tok in (await session.execute(select(TeamUsageArchive.team_id, TeamUsageArchive.week_start, TeamUsageArchive.cost_usd,
                                                            TeamUsageArchive.tokens).where(
            TeamUsageArchive.team_id.in_(list(arch_nodes) or [uuid.uuid4()]), TeamUsageArchive.week_start >= weeks[0],
            TeamUsageArchive.week_start <= weeks[-1]))).all():
        usd_use.append(Usage(("a", tid), wk, float(cost)))
        tok_use.append(Usage(("a", tid), wk, int(tok)))

    # --- people who joined, left or moved recently: those groups are held
    events = [HoldEvent(uuid.UUID(e.detail["team_id"]), e.at, "join") for e in (await session.execute(select(OrgEvent).where(
        OrgEvent.org_id == org_id, OrgEvent.action == "team_membership_changed",
        OrgEvent.at > now - timedelta(days=params.hold_days)))).scalars() if e.detail.get("team_id") and uuid.UUID(e.detail["team_id"]) in parent]
    view_usd = publish(nodes, units, usd_use, params, now, events, weeks)
    view_tok = publish(nodes, units, tok_use, params, now, events, weeks)

    def chain(group_id):
        """The group and every group above it."""
        cur = group_id
        while cur is not None:
            yield cur
            cur = parent.get(cur)

    for u in units:
        if u.counts:
            for anc in chain(u.node_id):
                people_of[anc] += 1

    # --- the catalog, accounts and seat groups
    rows = await catalog_rows(session, org_id)
    plans = {str(r.catalog_id): r for r in rows}
    catalog = [plan_for_engine(r) for r in rows]
    typed = typed_reference(rows)
    today = now.astimezone(UTC).date()
    seat_rows = (await session.execute(select(OrgAccountNode, OrgAccount).join(OrgAccount, OrgAccount.account_id == OrgAccountNode.account_id).where(
        OrgAccount.org_id == org_id, OrgAccount.archived_at.is_(None), OrgAccount.kind == "seat_group",
        OrgAccount.plan_id.is_not(None)))).all()
    by_group: dict[uuid.UUID, list[tuple[OrgAccountNode, OrgAccount]]] = {}
    for n, a in seat_rows:
        if is_active(n, today) and n.node_id in parent:
            by_group.setdefault(n.node_id, []).append((n, a))
    contrib_counts = await account_contributor_counts(session, org_id)
    settings = {s.team_id: s for s in (await session.execute(select(AdvisorSetting).where(AdvisorSetting.org_id == org_id))).scalars()}
    extra = {}
    for tid in by_group:
        e = (await session.execute(select(TeamExtraUsage).where(TeamExtraUsage.team_id == tid, TeamExtraUsage.month >= today - timedelta(days=62))
                                   .order_by(TeamExtraUsage.month.desc()).limit(1))).scalar_one_or_none()
        if e is not None:
            extra[tid] = e
    reading_events = (await session.execute(select(OrgEvent).where(OrgEvent.org_id == org_id, OrgEvent.action == READING_ACTION)
                                            .order_by(OrgEvent.at))).scalars().all()
    projects_of: dict[uuid.UUID, list[str]] = {t: [] for t in team_ids}
    for pid, (_u, tid) in project_unit.items():
        for anc in chain(tid):
            projects_of[anc].append(pid)

    # --- daily totals for the rising-use check: read only for groups the privacy engine shows, and only group totals
    shown_groups = [gid for gid in by_group if all(view_usd.cell(gid, w).status == "shown" for w in weeks)]
    daily: dict[uuid.UUID, dict[date, float]] = {gid: {} for gid in shown_groups}
    if shown_groups:
        await portal_trends.ensure_fresh(session, org_id, now)
        first = today - timedelta(days=portal_trends.HISTORY_DAYS)
        for gid, day, spend in (await session.execute(select(GroupDailyTrend.group_id, GroupDailyTrend.day, GroupDailyTrend.spend).where(
                GroupDailyTrend.org_id == org_id, GroupDailyTrend.group_id.in_(shown_groups), GroupDailyTrend.day >= first,
                GroupDailyTrend.day < today))).all():
            daily[gid][day] = float(spend)

    def daily_list(gid: uuid.UUID) -> list[float]:
        rows_ = daily.get(gid) or {}
        if not rows_:
            return []
        return [rows_.get(today - timedelta(days=i), 0.0) for i in range(portal_trends.HISTORY_DAYS, 0, -1)]

    groups: dict[uuid.UUID, GroupFacts] = {}
    name_of = {t.team_id: t.name for t in teams}
    for gid, entries in by_group.items():
        entries.sort(key=lambda e: (-e[0].seats, str(e[0].seat_group_id)))
        node, acct = entries[0]
        plan_row = plans.get(str(acct.plan_id)) or await session.get(PlanCatalog, acct.plan_id)
        current = plan_for_engine(plan_row, _fee_for_account(acct, plan_row))
        notes = []
        if len({a.account_id for _n, a in entries}) > 1:
            notes.append("This group has more than one plan. This advice covers the one with the most seats.")

        cells = [view_usd.cell(gid, w) for w in weeks]
        bad = next((c for c in cells if c.status != "shown"), None)
        status, reason = ("shown", None) if bad is None else (bad.status, bad.message)
        small = is_small_account(acct, contrib_counts.get(acct.account_id, 0), params.k) and 0 < contrib_counts.get(acct.account_id, 0)
        if small and status == "shown":
            status, reason = "hidden_few", f"Hidden to protect privacy: fewer than {params.k} people use this account"
        usd = [float(c.value or 0) for c in cells] if status == "shown" else []
        toks = [float(view_tok.cell(gid, w).value or 0) for w in weeks] if status == "shown" else []
        st = settings.get(gid)
        ex = extra.get(gid)
        readings: list[adv.Reading] = []
        if status == "shown":
            for ev in reading_events:
                if ev.detail.get("group_id") != str(gid):
                    continue
                wk = date.fromisoformat(ev.detail.get("week_started") or monday_of(ev.at.astimezone(UTC).date()).isoformat())
                used = await _use_between(session, projects_of[gid], datetime.combine(wk, time.min, tzinfo=UTC), ev.at)
                share = float(ev.detail.get("share_used") or 0)
                if used > 0 and 0 < share:
                    readings.append(adv.Reading(used, share, int(ev.detail.get("seats") or node.seats) or None))
        inp = adv.GroupInput(
            name=name_of[gid], visible=status == "shown", contributors=people_of[gid] if status == "shown" else 0, seats=node.seats,
            current_plan=current, weekly_usd=usd, weekly_tokens=toks, readings=readings, typed=typed,
            skew_k=float(st.skew_k) if st else adv.DEFAULT_SKEW, growth_pct=float(st.growth_pct) if st else adv.DEFAULT_GROWTH_PCT,
            extra_usage_usd_month=float(ex.extra_usage_usd) if ex else None,
            extra_price_vs_list=float(ex.extra_price_vs_list) if ex and ex.extra_price_vs_list else adv.DEFAULT_EXTRA_PRICE,
            all_use_tracked_confirmed=bool(st.all_use_tracked_confirmed) if st else False,
            recent_membership_change=status == "hidden_hold", daily_usd=daily_list(gid) if status == "shown" else [])
        if status == "hidden_hold":
            inp.visible = True  # the engine words a held group as "someone joined or left", not "fewer than 5"
        renewal = acct.renewal_date if acct.billing_cadence == "annual" and acct.renewal_date and acct.renewal_date > today else None
        digest = hashlib.sha256(json.dumps([usd, toks, node.seats, str(acct.plan_id), len(readings)], sort_keys=True).encode()).hexdigest()
        groups[gid] = GroupFacts(gid, name_of[gid], status, reason, inp, acct, [n.seat_group_id for n, _a in entries], notes, renewal, digest)
    return Loaded(now, weeks, groups, catalog, plans, {r.name: str(r.catalog_id) for r in rows})


# ---------------------------------------------------------------- advice

HIDDEN_LINE = " You can still try plans by hand."


def hidden_sentence(f: GroupFacts, advice: adv.GroupAdvice) -> str:
    """The plain reason a group has no advice. Few people and held groups use the engine's own words; other reasons use the privacy text."""
    if f.status in ("shown", "hidden_few", "hidden_hold") or not f.reason:
        return advice.sentence
    return f"{f.name}: no advice for this group. {f.reason}.{HIDDEN_LINE}"


def advise_all(loaded: Loaded) -> tuple[list[tuple[GroupFacts, adv.GroupAdvice]], adv.RollUp]:
    pairs = [(f, adv.advise_group(f.inp, loaded.catalog)) for f in loaded.groups.values()]
    pairs.sort(key=lambda p: p[0].name.lower())
    return pairs, adv.roll_up([a for _f, a in pairs])


def renewal_sentence(f: GroupFacts) -> str:
    return (f"Your plan is paid up until {f.renewal.isoformat()}. Wait until then before you change it, and check the provider's site first.")


# ---------------------------------------------------------------- the what-if calculator (pure: reads, writes nothing)

def _lower(level: str | None, steps: int = 1) -> str:
    order = list(adv.CONFIDENCE)
    return order[max(0, (order.index(level) if level in order else 0) - steps)]


def what_if(loaded: Loaded, choices: list[tuple[uuid.UUID, PlanCatalog, int | None]]) -> dict:
    """Cost now against cost on the chosen plan, per group, as a saving range. Uses the engine's own arithmetic. Hidden groups, groups
    with no readings or typed limit, and plans with no size are compared on fees only, and the notes say so."""
    now_total = then_total = lo_total = hi_total = 0.0
    counted = 0
    notes: list[str] = []
    levels: list[str] = []
    for gid, row, seats in choices:
        f = loaded.groups.get(gid)
        if f is None:
            notes.append("A group you chose has no plan recorded yet, so we cannot compare it. Add its account first.")
            continue
        g, cur = f.inp, f.inp.current_plan
        plan = plan_for_engine(row)
        s_new = seats if seats is not None else g.seats
        if plan.fee_usd_month is None:
            notes.append(f"{row.name}: we have no price for this plan. Type the price you pay per seat, and we will compare it.")
            continue
        if cur.fee_usd_month is None:
            notes.append(f"{g.name}: we have no price for {cur.name}. Type the price you pay per seat each month, and we will compare plans.")
            continue
        fees_now = cur.fee_usd_month * adv._billed(cur, g.seats)
        fees_then = plan.fee_usd_month * adv._billed(plan, s_new)
        u_all = [x for x in g.weekly_usd[-adv.LOOKBACK_WEEKS:] if x and x > 0]
        rng, source, _n = adv.reference_range(g)
        sizes_known = g.visible and len(u_all) >= adv.MIN_WEEKS and g.contributors >= adv.MIN_GROUP and not g.recent_membership_change and (
            rng is not None or (cur.allowance_usd_week is not None and plan.allowance_usd_week is not None))
        if not sizes_known:
            why = ("figures for this group are hidden" if not g.visible or g.contributors < adv.MIN_GROUP else
                   "we do not have enough weeks of use yet" if len(u_all) < adv.MIN_WEEKS else "we need a reading or a typed limit")
            notes.append(f"{g.name}: {why}, so only the fees are compared (not extra usage).")
            now_total, then_total = now_total + fees_now, then_total + fees_then
            lo_total, hi_total = lo_total + (fees_now - fees_then), hi_total + (fees_now - fees_then)
            counted += 1
            levels.append("low")
            continue
        c = max(g.contributors, 1)
        u = [x / c for x in u_all]
        lows = []
        status_base = None
        peak_base = None
        unknown_size = False
        for idx, r in enumerate(rng if rng else (None, None, None)):
            a_now, a_new = adv._allowance(cur, r), adv._allowance(plan, r)
            if a_now is None or a_now <= 0 or a_new is None or a_new <= 0:
                unknown_size = True
                break
            cost_then = plan.fee_usd_month * adv._billed(plan, s_new) + adv._overflow(u, a_new, s_new, g.extra_price_vs_list)
            if g.extra_usage_usd_month is not None:
                cost_now = fees_now + g.extra_usage_usd_month
            else:
                cost_now = fees_now + adv._overflow(u, a_now, g.seats, g.extra_price_vs_list)
            lows.append((cost_now, cost_then))
            if idx == 1:
                status_base, _avg, peak_base, _heavy = adv._status(u, a_new, g.skew_k)
        if unknown_size:
            notes.append(f"{row.name}: we do not know how big its allowance is, so only the fees are compared (not extra usage).")
            now_total, then_total = now_total + fees_now, then_total + fees_then
            lo_total, hi_total = lo_total + (fees_now - fees_then), hi_total + (fees_now - fees_then)
            counted += 1
            levels.append("low")
            continue
        savings = [n - t for n, t in lows]
        base_now, base_then = lows[1]
        now_total, then_total = now_total + base_now, then_total + base_then
        lo_total, hi_total = lo_total + min(savings), hi_total + max(savings)
        counted += 1
        level = adv.advise_group(g, loaded.catalog).confidence or "low"
        if status_base == "fits":
            notes.append(f"{row.name} fits {g.name}: in the busiest week the average person used about {adv.pct(peak_base or 0)} percent of its allowance.")
        elif status_base == "tight":
            level = _lower(level)
            notes.append(f"{row.name} would be tight for {g.name}: in the busiest week the average person used about {adv.pct(peak_base or 0)} percent of its allowance.")
        else:
            level = _lower(level, 2)
            notes.append(f"{row.name} is probably too small for {g.name}, so extra usage is likely. We counted an estimate of it.")
        if f.renewal is not None:
            notes.append(renewal_sentence(f))
        levels.append(level)
    if counted == 0:
        return dict(cost_now_usd=None, cost_then_usd=None, saving_low_usd=None, saving_high_usd=None, confidence=None, notes=notes)
    notes.append(adv.estimate_line())
    return dict(cost_now_usd=round(now_total, 2), cost_then_usd=round(then_total, 2), saving_low_usd=round(lo_total, 2),
                saving_high_usd=round(hi_total, 2), confidence=min(levels, key=adv.CONFIDENCE.index), notes=notes)
