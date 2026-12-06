"""Company analytics routes (lane 2A). The shapes are frozen in portal_schemas.py.

THE ONE RULE: every figure an admin or manager sees is decided by the disclosure engine (`publish()`), reached only through
`insights/portal_adapter.py` (`combine`). A route here never adds up usage on its own. All the cuts of one response (groups, roles,
accounts) come from ONE `combine` call, so they cannot be laid over each other. A group whose figures are hidden carries a status and
a plain reason, never a number and never an exact head count.

Who sees what: an owner or admin sees the whole company. A manager sees their own group and the groups inside it, never the group
above or the company total; a group outside their part answers 404. An employee gets only /me/usage, and only their own numbers.
No response holds a user id, an email or a private project id."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_session
from ..insights.company import MIN_CELL
from ..insights.disclosure import HIDDEN_REMAINDER, window_allowed
from ..insights.disclosure_params import SMALL_COMPANY_PARAMS
from ..insights import portal_story, portal_trends
from ..insights.portal_adapter import OTHER_NAME, Combined, combine, figures, load_snapshot
from ..models import Alert, Job, Membership, OrgEvent, OrgInvite, Organisation, Project, Run, Team, User
from .access import current_user
from .portal_schemas import *  # noqa: F401,F403  (the frozen request and response shapes)
from .portal_schemas import NotBuilt, not_built
from . import portal_alert_controls, privacy_mode
from .orgs import _require_role
from .privacy import JOB_ROLES
from .scope import manager_group, require_scoped, visible_group_ids
from .sizing import WEEK_HOURS, team_limit, team_project_ids, team_sizing, window_state

router = APIRouter(tags=["company analytics"], responses={501: {"model": NotBuilt}})
O = "/v1/organisations/{org_id}"
PERIODS = ("7d", "30d", "90d", "this_month", "last_month")
FOOTER = "Counts, models and cost only. Never what people typed or what the AI answered."
COVERS = ("This total includes every group that can be shown, \"Other small groups\" (groups too small to show alone) and use that is not in a group. "
          "It counts company projects, and the AI use of people who joined with the join command or switched counting on.")
FIT_WORDS = {"upsize": "Consider a bigger plan", "downsize": "A cheaper plan may fit", "fits": "Seems to fit", "unknown": "Not enough data yet"}


def period_bounds(period: str, now: datetime, small: bool) -> tuple[datetime, datetime]:
    if period not in PERIODS:
        raise HTTPException(422, "Choose a period: 7d, 30d, 90d, this_month or last_month")
    if small:  # Small company mode: one whole calendar week at a time (the engine's window_allowed rule)
        ok, why = window_allowed(SMALL_COMPANY_PARAMS, 1 if period == "7d" else 2, aligned=period == "7d")
        if not ok:
            raise HTTPException(422, why)
        monday = datetime.combine(now.date() - timedelta(days=now.weekday()), datetime.min.time(), tzinfo=UTC)
        return monday - timedelta(days=7), monday - timedelta(microseconds=1)
    first = datetime.combine(now.date().replace(day=1), datetime.min.time(), tzinfo=UTC)
    if period == "this_month":
        return first, now
    if period == "last_month":
        prev = datetime.combine((first - timedelta(days=1)).replace(day=1), datetime.min.time(), tzinfo=UTC)
        return prev, first - timedelta(microseconds=1)
    return now - timedelta(days={"7d": 7, "30d": 30, "90d": 90}[period]), now


async def _guard(session: AsyncSession, user: User, org_id: uuid.UUID, permission: str, group_id: uuid.UUID | None = None):
    """Role check, with a manager limited to their part. Returns (role, the manager's group or None, visible group ids or None)."""
    role = await require_scoped(session, user, org_id, permission, group_id)
    mine = await manager_group(session, user.user_id, org_id, role)
    if role == "member" and mine is None:  # an employee: the permission ladder alone would let a member in, so say no here
        raise HTTPException(403, "Group figures are for admins, managers and viewers. Your own numbers are on your own page.")
    visible = await visible_group_ids(session, user, org_id) if mine else None
    return role, mine, visible


def _status(code: str) -> str:
    return "rolled_up" if code == HIDDEN_REMAINDER else code


def published(done: Combined, node, *, series: bool = True) -> Published:
    r = done.results[node]
    if not r.shown:
        return Published(status=_status(r.status), reason=done.reason(node), band=r.band)
    return Published(status="shown", band=r.band, includes_small_groups=r.includes_small_groups, figures=Figures(**figures(r.totals)),
                     series=[SeriesPoint(start=w, calls=c, tokens=t, cost_usd=u) for w, c, t, u in r.series] if series else [])


def other_row(done: Combined, node) -> Published | None:
    r = done.results[node]
    if not r.shown or r.other is None:
        return None
    return Published(status="shown", band=r.band, includes_small_groups=True, figures=Figures(**figures(r.other)))


def _models_for(done: Combined, node) -> list[ModelShare]:
    """Share of calls and cost by model for a SHOWN group. A model needs 5 calls and 3 distinct sources, else it joins 'Other small groups'."""
    if not done.results[node].shown:
        return []
    sub = done.snap.subtree_units()[node]
    per: dict = {}
    for unit, model, calls, usd in done.snap.models:
        if unit in sub:
            a = per.setdefault(model, [0, 0.0, set()])
            a[0] += calls
            a[1] += usd
            a[2].add(unit)
    tot_calls = sum(a[0] for a in per.values()) or 1
    tot_usd = sum(a[1] for a in per.values())
    rows, other = [], [0, 0.0]
    for model, (calls, usd, units) in sorted(per.items(), key=lambda kv: (-kv[1][0], kv[0])):
        if calls < MIN_CELL or len(units) < 3:
            other[0] += calls
            other[1] += usd
        else:
            rows.append(ModelShare(model=model, share_of_calls=round(calls / tot_calls, 4), share_of_cost=round(usd / tot_usd, 4) if tot_usd else 0.0))
    if other[0]:
        rows.append(ModelShare(model=OTHER_NAME, share_of_calls=round(other[0] / tot_calls, 4), share_of_cost=round(other[1] / tot_usd, 4) if tot_usd else 0.0))
    return rows


async def _view(session: AsyncSession, org_id: uuid.UUID, period: str, *, label_by=None, cut_node=None, now: datetime | None = None):
    now = now or datetime.now(UTC)
    await privacy_mode.settle(session, org_id, now)
    org = await session.get(Organisation, org_id)
    since, until = period_bounds(period, now, org is not None and org.privacy_mode == "small")
    snap = await load_snapshot(session, org_id, since, until, now)
    return combine(snap, label_by=label_by, cut_node=cut_node), since, until


def _name(done: Combined, node) -> str:
    return done.snap.org_name if node == done.snap.root else done.snap.groups[node].name


def _child(done: Combined, node) -> ChildSummary:
    return ChildSummary(group_id=node, name=_name(done, node), published=published(done, node))


def _direct_children(done: Combined, node) -> list:
    snap = done.snap
    kids = [g for g in snap.groups.values() if (g.parent_id if g.parent_id in snap.groups else snap.root) == node]
    return [g.group_id for g in sorted(kids, key=lambda g: (g.position, g.name.lower()))]


def _children_for(done: Combined, node) -> tuple[list[ChildSummary], Published | None]:
    """Shown groups right below this one (with figures), hidden direct children (status only), and the 'Other small groups' row."""
    r = done.results[node]
    out = [_child(done, c) for c in r.shown_children] if r.shown else []
    listed = {c.group_id for c in out}
    out += [_child(done, c) for c in _direct_children(done, node) if c not in listed]
    return out, other_row(done, node)


async def _limit_status(session: AsyncSession, group: Team) -> str:
    tl = await team_limit(session, group.team_id, WEEK_HOURS)
    if tl is None:
        return "Not stated"
    st = await window_state(session, tl, group.team_id, await team_project_ids(session, group), datetime.now(UTC))
    word = {"OK": "Lasts", "AT_RISK": "At risk", "EXHAUSTED": "Used up"}.get(st["state"], "Not stated")
    share = st.get("share_used")
    return f"{word}. {round(share * 100)}% of this week's limit used so far." if share is not None else word


@router.get(O + "/tree/nodes/{group_id}/analytics", response_model=GroupAnalyticsOut, summary="One group's published figures", description="Needs: analytics.view (a manager: own part only; outside it is 404).")
async def group_analytics(org_id: uuid.UUID, group_id: uuid.UUID, period: str = "30d", user: User = Depends(current_user),
                          session: AsyncSession = Depends(get_session)) -> GroupAnalyticsOut:
    await _guard(session, user, org_id, "analytics.view", group_id)
    group = await session.get(Team, group_id)
    if group is None or group.org_id != org_id or group.deleted_at is not None:
        raise HTTPException(404, "No such group in this company")
    done, _, _ = await _view(session, org_id, period)
    pub = published(done, group_id)
    kids, other = _children_for(done, group_id)
    out = GroupAnalyticsOut(group_id=group_id, name=group.name, period=period, published=pub, models=_models_for(done, group_id),
                            children=kids, other_small_groups=other,
                            explain=("These are AI calls, tokens and cost at list price for this group and the groups inside it. "
                                     + (FOOTER if pub.status == "shown" else (pub.reason or ""))))
    await attach_trends(session, org_id, done, [out] + out.children)
    if pub.status == "shown":
        out.limit_status = await _limit_status(session, group)
        out.plan_fit = FIT_WORDS[(await team_sizing(session, group))["verdict"]]
    return out


async def attach_trends(session: AsyncSession, org_id: uuid.UUID, done: Combined, items: list) -> None:
    """Put the 14-day trend and spike flag on each item (a ChildSummary or a GroupAnalyticsOut) whose group the engine shows. Others get none."""
    trends = await portal_trends.trends_for(session, org_id, done)
    for it in items:
        t = trends.get(it.group_id)
        if t is not None:
            it.trend = GroupTrend(points=[TrendPoint(day=d, spend_usd=round(s, 2), calls=c) for d, s, c in t.points], spike=t.spike, note=t.note)


async def _model_hint_saving(session: AsyncSession, org_id: uuid.UUID) -> float | None:
    from ..recommend.cache import cached_recommend
    total, found = 0.0, False
    projects = (await session.execute(select(Project).where(Project.organisation_id == org_id))).scalars().all()
    for p in projects:
        for job in (await session.execute(select(Job).where(Job.project_id == p.project_id))).scalars():
            rec = await cached_recommend(session, job)
            if rec.decision.verdict == "DOWNGRADE" and rec.forecast is not None and rec.forecast.monthly_saving_usd > 0:
                total += rec.forecast.monthly_saving_usd
                found = True
    return round(total, 2) if found else None


@router.get(O + "/home", response_model=HomeOut, summary="Home page bundle", description="Needs: analytics.view.")
async def home(org_id: uuid.UUID, period: str = "30d", user: User = Depends(current_user), session: AsyncSession = Depends(get_session)) -> HomeOut:
    role, mine, visible = await _guard(session, user, org_id, "analytics.view")
    now = datetime.now(UTC)
    done, since, until = await _view(session, org_id, period, now=now)
    top = mine or done.snap.root
    r = done.results[top]
    prev = None
    if r.shown and period != "this_month" and period != "last_month":
        span = until - since
        psnap = await load_snapshot(session, org_id, since - span, since, now)
        prev = combine(psnap).results[top]
    change = None
    if r.shown and prev is not None and prev.shown and prev.totals["usd"] > 0:
        change = round((r.totals["usd"] - prev.totals["usd"]) / prev.totals["usd"] * 100, 1)
    story = await portal_story.build(session, org_id, done, now)
    sv = portal_story.saving_tile(story, visible)
    save_tile = HomeTile(
        key="save", label="We could save", value=sv["value"], low=sv["low"], high=sv["high"], text=sv["text"], tag="Estimate" if sv["value"] is not None else None, depends_on_unseen=sv["depends_on_unseen"],
        note=(f"Of which about ${sv['depends_on_unseen']:,.0f} a month depends on use we cannot see." if sv["depends_on_unseen"] else None),
        explain="Money a month you could keep by moving groups to the plan that fits their use, with a low and a high guess. Only groups with enough people "
                "to show are counted. An estimate from the plan advisor, not a promise.")
    why_hidden = None if r.shown else (done.reason(top) or "Hidden for privacy.")
    tiles = [
        HomeTile(key="spent", label="We spent", value=r.totals["usd"] if r.shown else None, text=why_hidden,
                 explain="What these calls would cost at the AI company's public price. Not your invoice."
                         + ("" if r.shown else " " + (done.reason(top) or ""))),
        HomeTile(key="change", label="Compared to the period before", value=change,
                 explain="How much this changed, in percent, compared with the same number of days just before. Empty when there is nothing to compare."),
        save_tile,
        HomeTile(key="calls", label="AI calls", value=r.totals["calls"] if r.shown else None, text=why_hidden,
                 explain="How many times your tools asked an AI. " + COVERS_SHORT),
    ]
    kids, other = _children_for(done, top)
    by_group = [c for c in kids if c.group_id in set(_direct_children(done, top)) | set(r.shown_children)]
    if other is not None:
        by_group.append(ChildSummary(group_id=uuid.uuid5(uuid.NAMESPACE_URL, f"other-small-groups:{top}"), name=OTHER_NAME, published=other))
    await attach_trends(session, org_id, done, by_group)
    alerts_out = await _alerts(session, org_id, done, visible, mine, story)
    steps: list[str] = []
    if mine is None:
        pending = (await session.execute(select(OrgInvite.invite_id).where(OrgInvite.org_id == org_id, OrgInvite.used_at.is_(None),
                                                                          OrgInvite.revoked_at.is_(None), OrgInvite.expires_at > now))).scalars().all()
        if pending:
            steps.append("Some people were invited but have not joined yet. Open People to send their links again.")
    if alerts_out:
        steps.append(f"Look at the {len(alerts_out)} heads-up{'s' if len(alerts_out) != 1 else ''} waiting for you.")
    if not r.shown:
        steps.append("This group is hidden for privacy. Its use is still counted. It shows once enough people use AI here.")
    snap = done.snap
    grouped = any(n != snap.root and snap.unit_counts.get(u) for u, n in snap.unit_node.items()) or any(
        n != snap.root and not snap.unit_counts.get(u) and not u.startswith("a:") for u, n in snap.unit_node.items())
    groups_note = None
    if mine is None and not grouped:
        groups_note = "Groups are not set up yet. Put your people and projects into groups to see them here."
        steps.insert(0, "Put your people and projects into groups to see them here. Open Company layout, then People.")
    return HomeOut(period=period, tiles=tiles, by_group=by_group, next_steps=steps[:3], alert_count=len(alerts_out), groups_note=groups_note)


COVERS_SHORT = "Only company projects and people who chose to count their use are included."


def _role_label(label) -> str:
    return JOB_ROLES.get(label, str(label))


def _level_nodes(done: Combined, top, level: int | None, by: str) -> list:
    """The groups at one level of the company layout (counted from the top of what this person may see)."""
    snap = done.snap
    base = 0 if top == snap.root else snap.groups[top].depth
    want = level if level is not None else (1 if by == "department" else 2 if any(g.depth == base + 2 for g in snap.groups.values()) else 1)
    rows = [g for g in snap.groups.values() if g.depth == base + want and (top == snap.root or _is_inside(snap, g.group_id, top))]
    return [g.group_id for g in sorted(rows, key=lambda g: (g.position, g.name.lower()))]


def _is_inside(snap, node, top) -> bool:
    cur = node
    while cur is not None and cur in snap.groups:
        if cur == top:
            return True
        cur = snap.groups[cur].parent_id
    return False


@router.get(O + "/breakdown", response_model=BreakdownOut, summary="Total split by group, role or account", description="Needs: analytics.view (a manager: own part only).")
async def breakdown(org_id: uuid.UUID, by: str = "team", level: int | None = None, period: str = "30d", metric: str = "cost", bucket: str = "week",
                    user: User = Depends(current_user), session: AsyncSession = Depends(get_session)) -> BreakdownOut:
    if by not in ("team", "department", "role", "account"):
        raise HTTPException(422, "Compare by team, department, role or account")
    _, mine, visible = await _guard(session, user, org_id, "analytics.view")
    now = datetime.now(UTC)
    await privacy_mode.settle(session, org_id, now)
    org = await session.get(Organisation, org_id)
    since, until = period_bounds(period, now, org is not None and org.privacy_mode == "small")
    snap = await load_snapshot(session, org_id, since, until, now)
    top = mine or snap.root
    done = combine(snap, label_by={"role": "role", "account": "account"}.get(by), cut_node=top if by in ("role", "account") else None)
    note = FOOTER
    rows: list[BreakdownRow] = []
    other = None
    not_linked = None
    if by in ("team", "department"):
        for n in _level_nodes(done, top, level, by):
            rows.append(BreakdownRow(key=str(n), label=_name(done, n), published=published(done, n)))
        total = done.results[top]
        if total.shown:
            shown_sum = {m: sum(done.results[uuid.UUID(r.key)].totals[m] for r in rows if r.published.status == "shown") for m in ("calls", "tokens", "usd")}
            rest = {m: max(0.0, total.totals[m] - shown_sum[m]) for m in shown_sum}
            other = Published(status="shown", band=total.band, includes_small_groups=True,
                              figures=Figures(calls=int(rest["calls"]), tokens=int(rest["tokens"]), cost_usd=round(rest["usd"], 6)))
            note = ("The groups shown, plus \"Other small groups\" (groups too small to show alone, and use that is not in a group), add up to the "
                    "total for this part of the company. " + FOOTER)
        else:
            note = (done.reason(top) or "") + " " + FOOTER
    else:
        cut = done.cut
        if cut["status"] != "shown":
            note = (reason_for_cut(done, cut) + " " + FOOTER).strip()
        else:
            for row in cut["rows"]:
                fig = Figures(**figures(row.totals))
                pub = Published(status="shown", band=row.band, figures=fig)
                if by == "role":
                    rows.append(BreakdownRow(key=f"role:{row.label}", label=_role_label(row.label) if row.label else "No role chosen", published=pub))
                elif row.label is None:
                    not_linked = pub
                else:
                    rows.append(BreakdownRow(key=str(row.label), label=snap.accounts.get(row.label, "An AI account"), published=pub))
            if cut["other"] and any(cut["other"].values()):
                o = cut["other"]
                other = Published(status="shown", band=done.results[top].band, includes_small_groups=True,
                                  figures=Figures(calls=o["calls"], tokens=o["tokens"], cost_usd=o["usd"]))
            if by == "role":
                for g in sorted((g for g in snap.groups.values() if (g.kind or "").lower() == "role" and (visible is None or g.group_id in visible)), key=lambda g: g.name.lower()):
                    rows.append(BreakdownRow(key=f"group:{g.group_id}", label=g.name, published=published(done, g.group_id)))
                note = ("Job roles cover only people who joined with the join command or switched counting on. Calls from company project keys have no "
                        "person, so they are in \"Other\". " + FOOTER)
            else:
                note = ("An account is shown only when enough people use it. \"Other small groups\" holds the rest. \"Not linked to an account\" is use "
                        "that no account was set for. " + FOOTER)
    return BreakdownOut(by=by, period=period, rows=rows, other_small_groups=other, not_linked_to_an_account=not_linked, note=note)


def reason_for_cut(done: Combined, cut: dict) -> str:
    from ..insights.disclosure import reason_message
    code = cut["status"]
    p = done.snap.params
    if cut.get("reason_code") and cut["reason_code"] not in ("hidden_group", "hidden_cross") and code in ("hidden_group",):
        from ..insights.portal_adapter import reason_text
        return reason_text(cut["reason_code"], p) or ""
    return reason_message(code, p.k, p.hold_days).replace("Hidden to protect privacy", "Hidden for privacy")


@router.get(O + "/breakdown/export.csv", summary="Download the breakdown as a spreadsheet", description="Needs: export.analytics.")
async def breakdown_export(org_id: uuid.UUID, by: str = "team", period: str = "30d", user: User = Depends(current_user),
                           session: AsyncSession = Depends(get_session)) -> Response:
    """The breakdown screen as a CSV: the same published figures (hidden rows stay hidden, with their reason), no person, no text from calls.
    Text a spreadsheet could run as a formula is neutralized, as in the other exports."""
    from ..exports import csv_file, write_csv
    await require_scoped(session, user, org_id, "export.analytics")  # admin or owner; a manager is refused
    out = await breakdown(org_id, by=by, level=None, period=period, metric="cost", bucket="week", user=user, session=session)
    cols = ("row", "name", "period", "status", "calls", "tokens", "cost_usd", "reason")
    items = [(r.label, r.published) for r in out.rows]
    for label, p in (("Other small groups", out.other_small_groups), ("Not linked to an account", out.not_linked_to_an_account)):
        if p is not None:
            items.append((label, p))
    rows = []
    for i, (label, p) in enumerate(items, 1):
        f = p.figures
        rows.append({"row": i, "name": label, "period": period, "status": p.status, "calls": f.calls if f else "", "tokens": f.tokens if f else "",
                     "cost_usd": f.cost_usd if f else "", "reason": p.reason or ""})
    body, changed = write_csv(cols, rows, text_columns=("name", "period", "status", "reason"))
    session.add(OrgEvent(org_id=org_id, actor_user_id=user.user_id, action="breakdown_exported", detail={"by": by, "period": period, "rows": len(rows)}))
    await session.commit()
    return Response(content=csv_file(body), media_type="text/csv; charset=utf-8", headers={
        "Content-Disposition": f'attachment; filename="tokenheron-breakdown-by-{by}-{period}.csv"', "Cache-Control": "no-store",
        "X-Export-Rows": str(len(rows)), "X-Export-Neutralized": str(changed), "X-Content-Type-Options": "nosniff"})


@router.get(O + "/models/mix", response_model=ModelMixOut, summary="Which models each group uses", description="Needs: analytics.view (a manager: own part only).")
async def model_mix(org_id: uuid.UUID, period: str = "30d", user: User = Depends(current_user), session: AsyncSession = Depends(get_session)) -> ModelMixOut:
    _, mine, visible = await _guard(session, user, org_id, "analytics.view")
    done, _, _ = await _view(session, org_id, period)
    top = mine or done.snap.root
    nodes = [g.group_id for g in sorted(done.snap.groups.values(), key=lambda g: (g.depth, g.name.lower())) if visible is None or g.group_id in visible]
    rows = []
    for n in ([top] if mine is None else []) + nodes:
        r = done.results[n]
        models = _models_for(done, n)
        rows.append(ModelMixRow(group_id=n, group_name=_name(done, n), status=_status(r.status) if not r.shown else "shown", models=models,
                                nudge=_nudge(done, n, models)))
    return ModelMixOut(period=period, rows=rows)


def _nudge(done: Combined, node, models: list[ModelShare]) -> str | None:
    """Only when one model takes most of the money and costs far more per call than another model this group uses. Names the two facts."""
    real = [m for m in models if m.model != OTHER_NAME]
    if len(real) < 2 or not done.results[node].shown:
        return None
    sub = done.snap.subtree_units()[node]
    per: dict = {}
    for unit, model, calls, usd in done.snap.models:
        if unit in sub:
            a = per.setdefault(model, [0, 0.0])
            a[0] += calls
            a[1] += usd
    top = max(real, key=lambda m: m.share_of_cost)
    cheap = min((m for m in real if per[m.model][0] and per[m.model][1] > 0), key=lambda m: per[m.model][1] / per[m.model][0], default=None)
    if cheap is None or cheap.model == top.model or top.share_of_cost < 0.7:
        return None
    ratio = (per[top.model][1] / per[top.model][0]) / (per[cheap.model][1] / per[cheap.model][0])
    if ratio < 3:
        return None
    return (f"{round(top.share_of_cost * 100)}% of the money goes to {top.model}. One call costs about {ratio:.0f} times as much as one call to {cheap.model}. "
            "A cheaper model may do some of that work. Try it on a few real tasks first. This is a hint from call counts and prices, never from what was written.")


@router.get(O + "/me/usage", response_model=MyUsageOut, summary="Your own usage", description="Needs: me.view (your own usage only; a user id is refused).")
async def my_usage(org_id: uuid.UUID, request: Request, period: str = "30d", user: User = Depends(current_user),
                   session: AsyncSession = Depends(get_session)) -> MyUsageOut:
    if any(k.lower() in ("user_id", "user", "email", "member_id", "person") for k in request.query_params):
        raise HTTPException(422, "This page shows only your own numbers. There is no way to ask for someone else's.")
    await require_scoped(session, user, org_id, "me.view")
    now = datetime.now(UTC)
    await privacy_mode.settle(session, org_id, now)
    org = await session.get(Organisation, org_id)
    since, until = period_bounds(period, now, org is not None and org.privacy_mode == "small")
    m = await session.get(Membership, (org_id, user.user_id))
    mine = (await session.execute(select(Project.project_id).where(
        Project.owner_user_id == user.user_id, Project.organisation_id.is_(None), Project.contributes_to_team_id.is_not(None)))).scalars().all()
    series, models, tips = [], [], []
    own_usd = 0.0
    if mine:
        from sqlalchemy import Integer, cast, func
        calls = func.coalesce(func.sum(func.coalesce(cast(Run.usage_raw["calls_in_row"].astext, Integer), 1)), 0)  # sample rows stand for many calls
        day = func.date_trunc("day", func.timezone("UTC", Run.created_at))
        tokens = Run.tokens_in + Run.tokens_out + Run.cache_read_tokens + Run.cache_write_tokens
        cond = (Run.project_id.in_(mine), Run.created_at >= since, Run.created_at <= until, Run.run_kind == "PRODUCTION")
        for d, n, tok, usd in (await session.execute(select(day, calls, func.coalesce(func.sum(tokens), 0), func.coalesce(func.sum(Run.cost_usd), 0))
                                                      .where(*cond).group_by(day).order_by(day))).all():
            series.append(SeriesPoint(start=d.date(), calls=int(n), tokens=int(tok), cost_usd=round(float(usd), 6)))
            own_usd += float(usd)
        rows = (await session.execute(select(Run.model, calls, func.coalesce(func.sum(Run.cost_usd), 0)).where(*cond).group_by(Run.model)
                                      .order_by(calls.desc()))).all()
        tc, tu = sum(int(r[1]) for r in rows) or 1, sum(float(r[2]) for r in rows)
        models = [ModelShare(model=r[0], share_of_calls=round(int(r[1]) / tc, 4), share_of_cost=round(float(r[2]) / tu, 4) if tu else 0.0) for r in rows]
        if models and models[0].share_of_calls >= 0.6:
            tips.append(f"Most of your calls use {models[0].model}. If some are short, a smaller model may cost less. Check on a few of them first.")
    else:
        tips.append("No calls yet. Run the setup line from your admin, and your numbers show here within a minute.")
    band = None
    if m is not None and m.team_id is not None and m.share_usage:
        done, _, _ = await _view(session, org_id, period, now=now)
        r = done.results.get(m.team_id)
        if r is not None and r.shown:
            people = max(1, sum(1 for u in done.snap.subtree_units()[m.team_id] if done.snap.unit_counts[u]))
            avg = r.totals["usd"] / people
            band = ("a little below" if own_usd < avg * 0.75 else "a little above" if own_usd > avg * 1.25 else "close to") + " your group's usual use"
    return MyUsageOut(period=period, series=series, models=models, tips=tips, group_average_band=band)


def _alert_why(a: Alert, task: str) -> str:
    """One line from the alert's own stored figures, so the words always match the data."""
    d = a.detail or {}
    try:
        if a.kind == "CALL_OUTLIER" and d.get("tokens") and d.get("usual_tokens"):
            return (f"In the task {task}, one call used {int(d['tokens']):,} tokens, about {float(d.get('times_usual') or int(d['tokens']) / int(d['usual_tokens'])):.0f} "
                    f"times the usual {int(d['usual_tokens']):,}.")
    except (TypeError, ValueError, ZeroDivisionError):
        pass
    if isinstance(d.get("message"), str) and d["message"]:
        return d["message"][:240]
    return f"Raised from the usage recorded for the task {task}."


async def _alerts(session: AsyncSession, org_id: uuid.UUID, done: Combined, visible: set | None, mine, story: portal_story.Story | None = None) -> list[PortalAlert]:
    out: list[PortalAlert] = []
    now = datetime.now(UTC)
    story = story or await portal_story.build(session, org_id, done, now)
    for a in story.alerts:
        if visible is not None and a.group_id not in visible:
            continue
        if a.group_id in done.results and not done.results[a.group_id].shown:
            continue  # the story is cached across periods: this period's privacy decision has the last word
        out.append(PortalAlert(kind=a.kind, group_id=a.group_id, message=f"{a.title}. {a.why}", at=a.at, title=a.title, why=a.why, group_name=a.group_name,
                               severity=a.severity))
    for g in done.snap.groups.values():
        if visible is not None and g.group_id not in visible:
            continue
        if not done.results[g.group_id].shown:
            continue  # a hidden group's limit state would give away its use
        team = await session.get(Team, g.group_id)
        tl = await team_limit(session, g.group_id, WEEK_HOURS)
        if tl is None:
            continue
        st = await window_state(session, tl, g.group_id, await team_project_ids(session, team), now)
        if st["state"] == "EXHAUSTED":
            out.append(PortalAlert(kind="limit_used_up", group_id=g.group_id, message=f"Plan limit used up: {g.name} has used all of its weekly limit.", at=now,
                                   title=f"{g.name} has used all of its weekly limit", why="It resets at the start of its next week.", group_name=g.name, severity="act"))
        elif st["state"] == "AT_RISK":
            out.append(PortalAlert(kind="limit_running_low", group_id=g.group_id, message=f"Plan limit running low: {g.name} may use up its weekly limit before it resets.", at=now,
                                   title=f"{g.name} may use up its weekly limit", why="At this pace it runs out before the week resets.", group_name=g.name, severity="look"))
    titles = {"BUDGET": "Spending limit warning", "TOKEN_BURST": "Use is rising fast", "CALL_OUTLIER": "One very large call", "LIMIT_RISK": "Plan limit running low",
              "MODEL_RETIRING": "A model is being shut down", "MODEL_DEPRECATED": "A model is being shut down"}
    rows = (await session.execute(select(Alert, Project.team_id, Job.name).join(Job, Job.job_id == Alert.job_id).join(Project, Project.project_id == Job.project_id)
                                  .where(Project.organisation_id == org_id, Alert.resolved_at.is_(None), Alert.kind.in_(list(titles))))).all()
    for a, team_id, task in rows:
        if visible is not None and team_id not in visible:
            continue
        if team_id in done.snap.groups and not done.results[team_id].shown:
            continue  # an alert about a hidden group is never listed
        where = done.snap.groups[team_id].name if team_id in done.snap.groups else "a company project"
        out.append(PortalAlert(kind=a.kind.lower(), group_id=team_id if team_id in done.snap.groups else None, message=f"{titles[a.kind]} in {where}.", at=a.created_at,
                               title=f"{titles[a.kind]} in {where}", why=_alert_why(a, task), group_name=where if team_id in done.snap.groups else None,
                               severity="look"))
    out = await portal_alert_controls.hide_controlled(session, org_id, out, now)  # snoozed, muted and switched-off kinds stay out of the list and the count
    return sorted(out, key=lambda x: (x.severity != "act", -x.at.timestamp()))


@router.get(O + "/alerts", response_model=AlertsOut, summary="Heads-ups for the company", description="Needs: analytics.view (a manager: own part only).")
async def alerts(org_id: uuid.UUID, user: User = Depends(current_user), session: AsyncSession = Depends(get_session)) -> AlertsOut:
    role, mine, visible = await _guard(session, user, org_id, "analytics.view")
    done, _, _ = await _view(session, org_id, "30d")
    return await portal_alert_controls.add_to_alerts(session, org_id, AlertsOut(alerts=await _alerts(session, org_id, done, visible, mine)), role)


@router.get(O + "/privacy", response_model=PrivacyOut, summary="Privacy mode and minimum group size", description="Needs: notice.view. Owners and admins also see how many people still have to accept.")
async def get_privacy(org_id: uuid.UUID, user: User = Depends(current_user), session: AsyncSession = Depends(get_session)) -> PrivacyOut:
    role = await _require_role(session, user, org_id, "notice.view")
    return await privacy_mode.get_privacy(session, org_id, role)


@router.put(O + "/privacy", response_model=PrivacyOut, summary="Switch Protected groups or Small company mode", description="Needs: privacy.mode.set (owner only).")
async def put_privacy(org_id: uuid.UUID, body: PrivacyPut, user: User = Depends(current_user), session: AsyncSession = Depends(get_session)) -> PrivacyOut:
    await _require_role(session, user, org_id, "privacy.mode.set")
    return await privacy_mode.put_privacy(session, org_id, user, body)


@router.get(O + "/privacy/acknowledgement-status", response_model=privacy_mode.AckStatusOut, summary="Do you still have to accept the new privacy notice?",
            description="Needs: notice.view. About you only.")
async def privacy_ack_status(org_id: uuid.UUID, user: User = Depends(current_user), session: AsyncSession = Depends(get_session)):
    await _require_role(session, user, org_id, "notice.view")
    return await privacy_mode.ack_status(session, org_id, user)

# ruff: noqa: F405  (the frozen request and response shapes come in by star import on purpose; see portal_schemas.py)
