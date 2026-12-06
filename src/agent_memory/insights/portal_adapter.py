"""From the database to the disclosure engine: every group figure an admin or manager sees is decided here, by `publish()`.

What goes in (all of it stays inside this module, none of it is ever returned):
- Groups: the company layout (teams.parent_id). The company itself is a made-up top group (its id is the company id) so the company total
  is one more published figure.
- People-units (decision D6): every ACTIVE MEMBER assigned to a group is one unit that counts as a person (zero usage of its own).
  A member who joined with the join command or switched "count my usage" on carries the use of their private project on that unit.
- Company projects are units that do NOT count as people but do count in the "one source dominates" check.
- The anonymous archive of people who left is one more unit per group (not a person, still counted for dominance).
- Hold events (join, leave, move, count-my-usage switch) come from the audit trail; the engine lifts each event to every group above.

What comes out: `Combined`: per group a status, a plain reason, a band, period figures and weekly points when shown, and the
"Other small groups" amount so shown groups plus Other always add up to the total. Nothing here returns a person id, an email or a
private project id.

Three measures (calls, tokens, cost) are published with three engine calls (and three more for weekly points). A group is shown only when it is shown for all three.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from fractions import Fraction

from sqlalchemy import Integer, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import Membership, OrgAccount, OrgEvent, Organisation, Project, Run, Team, TeamUsageArchive
from .disclosure import (
    HIDDEN_DOMINANT, HIDDEN_FEW, HIDDEN_HOLD, HIDDEN_REMAINDER, SHOWN, HoldEvent, Node, Unit, Usage, _dominated, move_events, publish,
)
from .disclosure_params import DEFAULT_PARAMS, NAME_OF_REMAINDER, SMALL_COMPANY, DisclosureParams, params_for

MEASURES = ("calls", "tokens", "usd")
PERIOD = "period"  # the whole chosen period as ONE bucket: what is shown and what the totals are decided on
NOT_LINKED_ACCOUNT = "Not linked to an account"
NOT_IN_A_GROUP = "Not in a group"
_PRIORITY = (HIDDEN_FEW, HIDDEN_HOLD, HIDDEN_DOMINANT, HIDDEN_REMAINDER)


def params_for_org(org: Organisation | None) -> DisclosureParams:
    """Protected groups unless the owner chose Small company mode."""
    if org is not None and org.privacy_mode == "small":
        return params_for(SMALL_COMPANY, int(org.min_group))
    return DEFAULT_PARAMS


def reason_text(code: str | None, params: DisclosureParams) -> str | None:
    """The glossary's plain words for a hidden figure."""
    if code is None:
        return None
    k, days = params.k, params.hold_days
    return {
        HIDDEN_FEW: f"Hidden for privacy: fewer than {k} people used AI here, so we do not show it. Its use is still counted in the company total.",
        HIDDEN_HOLD: f"Hidden for now: someone joined, left or moved in the last {days} days. It comes back on its own after that.",
        HIDDEN_DOMINANT: "Hidden for privacy: one or two people account for most of this figure, so showing it could point at them.",
        HIDDEN_REMAINDER: "Hidden for privacy: showing this total would give away the small groups inside it.",
    }.get(code, "Hidden for privacy.")


def week_start(d: date) -> date:
    return d - timedelta(days=d.weekday())


def weeks_between(since: datetime, until: datetime) -> list[date]:
    out, cur = [], week_start(since.date())
    while cur <= until.date():
        out.append(cur)
        cur += timedelta(days=7)
    return out


def band_of(text_band: str) -> str:
    if text_band.startswith("fewer"):
        return "fewer_than_min"
    return "25_or_more" if text_band.startswith("25") else "min_or_more"


@dataclass
class GroupInfo:
    group_id: uuid.UUID
    parent_id: uuid.UUID | None
    name: str
    kind: str | None
    depth: int
    position: int
    plan_name: str | None


@dataclass
class Snapshot:
    """Everything one publish needs. Internal: holds person-level ids, never serialised."""

    org_id: uuid.UUID
    org_name: str
    params: DisclosureParams
    now: datetime
    since: datetime
    until: datetime
    weeks: list[date]
    groups: dict[uuid.UUID, GroupInfo]
    unit_node: dict[str, uuid.UUID]
    unit_counts: dict[str, bool]
    unit_role: dict[str, str | None]
    unit_account: dict[str, uuid.UUID | None]
    usage: dict[str, list[tuple[str, date, float]]]  # measure -> (unit, week, value)
    events: list[HoldEvent]
    models: list[tuple[str, str, int, float]]  # (unit, model, calls, usd)
    accounts: dict[uuid.UUID, str]
    seat_units: set[str] = field(default_factory=set)
    project_unit: dict[str, str] = field(default_factory=dict)  # project id -> unit id (internal; never returned)

    @property
    def root(self) -> uuid.UUID:
        return self.org_id

    def nodes(self) -> list[Node]:
        out = [Node(self.root, None)]
        for g in self.groups.values():
            out.append(Node(g.group_id, g.parent_id if g.parent_id in self.groups else self.root))
        return out

    def units(self, label_by: str | None = None, only: set[str] | None = None) -> list[Unit]:
        out = []
        for u, node in self.unit_node.items():
            if only is not None and u not in only:
                continue
            label = self.unit_role.get(u) if label_by == "role" else self.unit_account.get(u) if label_by == "account" else None
            out.append(Unit(u, node, label, self.unit_counts[u]))
        return out

    def usage_list(self, measure: str, only: set[str] | None = None, collapse: bool = False) -> list[Usage]:
        return [Usage(u, PERIOD if collapse else w, v) for u, w, v in self.usage[measure] if only is None or u in only]

    def subtree_units(self) -> dict:
        parent = {n.node_id: n.parent_id for n in self.nodes()}
        sub = {n: set() for n in parent}
        for u, node in self.unit_node.items():
            cur = node
            while cur is not None:
                sub[cur].add(u)
                cur = parent[cur]
        return sub


async def load_snapshot(session: AsyncSession, org_id: uuid.UUID, since: datetime, until: datetime, now: datetime | None = None,
                        *, production_only: bool = True, since_exclusive: bool = False) -> Snapshot:
    now = now or datetime.now(UTC)
    org = await session.get(Organisation, org_id)
    params = params_for_org(org)
    teams = (await session.execute(select(Team).where(Team.org_id == org_id, Team.deleted_at.is_(None)))).scalars().all()
    groups = {t.team_id: GroupInfo(t.team_id, t.parent_id, t.name, t.kind, t.depth, t.position, t.plan_name) for t in teams}
    root = org_id
    unit_node: dict[str, uuid.UUID] = {}
    unit_counts: dict[str, bool] = {}
    unit_role: dict[str, str | None] = {}
    unit_account: dict[str, uuid.UUID | None] = {}
    project_unit: dict[str, str] = {}

    members = (await session.execute(select(Membership).where(Membership.org_id == org_id, Membership.status == "active"))).scalars().all()
    member_by_user = {m.user_id: m for m in members}
    for m in members:
        u = f"m:{m.user_id}"
        unit_node[u] = m.team_id if m.team_id in groups else root
        unit_counts[u], unit_role[u], unit_account[u] = True, m.job_role, None
    seat_units: set[str] = set()
    seats = (await session.execute(select(Project.project_id, Project.owner_user_id, Project.account_id, Project.contributes_to_team_id)
                                   .where(Project.organisation_id.is_(None), Project.contributes_to_team_id.in_(list(groups) or [root])))).all()
    for pid, owner, account, team_id in seats:
        m = member_by_user.get(owner)
        if m is None or not m.share_usage or m.team_id != team_id:
            continue
        project_unit[pid] = f"m:{owner}"
        seat_units.add(f"m:{owner}")
        if account is not None:
            unit_account[f"m:{owner}"] = account
    company_account: dict[uuid.UUID, set] = {}
    for p in (await session.execute(select(Project).where(Project.organisation_id == org_id))).scalars():
        u = f"p:{p.project_id}"
        unit_node[u] = p.team_id if p.team_id in groups else root
        unit_counts[u], unit_role[u], unit_account[u] = False, None, p.account_id
        project_unit[p.project_id] = u
        company_account.setdefault(unit_node[u], set()).add(p.account_id)
    # a member with no usage of their own is labelled with the one account their group's company projects bill under
    for m in members:
        u = f"m:{m.user_id}"
        if unit_account[u] is None and u not in seat_units:
            accts = company_account.get(unit_node[u], set())
            if len(accts) == 1 and None not in accts:
                unit_account[u] = next(iter(accts))
    for gid in groups:
        u = f"a:{gid}"
        unit_node[u], unit_counts[u], unit_role[u], unit_account[u] = gid, False, None, None

    usage: dict[str, list] = {m: [] for m in MEASURES}
    models: list = []
    pids = list(project_unit)
    if pids:
        wk = func.date_trunc("week", func.timezone("UTC", Run.created_at))
        tokens = Run.tokens_in + Run.tokens_out + Run.cache_read_tokens + Run.cache_write_tokens
        # a row is a record; the demo loader stores one row per day and kind with the real call count in usage_raw.calls_in_row
        calls_in = func.coalesce(cast(Run.usage_raw["calls_in_row"].astext, Integer), 1)
        cond = [Run.project_id.in_(pids), Run.created_at <= until]
        cond.append(Run.created_at > since if since_exclusive else Run.created_at >= since)
        if production_only:
            cond += [Run.run_kind == "PRODUCTION", Run.state != "INGESTION_FAILED"]
        acc: dict = {}
        for pid, w, n, tok, usd in (await session.execute(
                select(Run.project_id, wk, func.coalesce(func.sum(calls_in), 0), func.coalesce(func.sum(tokens), 0), func.coalesce(func.sum(Run.cost_usd), 0))
                .where(*cond).group_by(Run.project_id, wk))).all():
            key = (project_unit[pid], w.date())
            a = acc.setdefault(key, [0, 0, 0.0])
            a[0] += int(n); a[1] += int(tok); a[2] += float(usd)
        for (u, w), (n, tok, usd) in acc.items():
            usage["calls"].append((u, w, n)); usage["tokens"].append((u, w, tok)); usage["usd"].append((u, w, usd))
        macc: dict = {}
        for pid, model, n, usd in (await session.execute(
                select(Run.project_id, Run.model, func.coalesce(func.sum(calls_in), 0), func.coalesce(func.sum(Run.cost_usd), 0)).where(*cond)
                .group_by(Run.project_id, Run.model))).all():
            a = macc.setdefault((project_unit[pid], model), [0, 0.0])
            a[0] += int(n); a[1] += float(usd)
        models = [(u, m, n, c) for (u, m), (n, c) in macc.items()]
    if groups:
        for gid, w, req, tok, usd in (await session.execute(
                select(TeamUsageArchive.team_id, TeamUsageArchive.week_start, TeamUsageArchive.requests, TeamUsageArchive.tokens,
                       TeamUsageArchive.cost_usd).where(TeamUsageArchive.team_id.in_(list(groups)),
                                                        TeamUsageArchive.week_start >= since.date(), TeamUsageArchive.week_start < until.date()))).all():
            u = f"a:{gid}"
            usage["calls"].append((u, w, int(req))); usage["tokens"].append((u, w, int(tok))); usage["usd"].append((u, w, float(usd)))

    # a project or an archive with no use in this period adds nothing, and an empty "source" would only make small leftovers look bigger
    used = {u for m in MEASURES for u, _, v in usage[m] if v}
    for u in [u for u in unit_node if not unit_counts[u] and u not in used]:
        for d in (unit_node, unit_counts, unit_role, unit_account):
            d.pop(u, None)
    events: list[HoldEvent] = []
    cutoff = now - timedelta(days=params.hold_days)
    for ev in (await session.execute(select(OrgEvent).where(
            OrgEvent.org_id == org_id, OrgEvent.at > cutoff,
            OrgEvent.action.in_(("team_membership_changed", "group_moved", "group_deleted", "privacy_mode_activated"))))).scalars():
        d = ev.detail or {}
        try:
            if ev.action == "team_membership_changed":
                events.append(HoldEvent(uuid.UUID(d["team_id"]), ev.at, "join"))
            elif ev.action == "privacy_mode_activated":
                if params.mode == SMALL_COMPANY:  # switching on Small company mode holds every group; going stricter again holds nothing
                    events += [HoldEvent(n, ev.at, "join") for n in (root, *groups)]  # the hold climbs to parents only, so name every group
            elif ev.action == "group_moved":
                def _u(x):
                    return uuid.UUID(x) if x else root
                events += move_events(uuid.UUID(d["team_id"]), _u(d.get("from_parent_id")), _u(d.get("to_parent_id")), ev.at)
            else:
                events.append(HoldEvent(uuid.UUID(d["parent_id"]) if d.get("parent_id") else root, ev.at, "leave"))
        except (KeyError, ValueError, TypeError):
            events.append(HoldEvent(root, ev.at, "join"))  # an event we cannot read holds the whole company, never nothing
    accounts = {a.account_id: a.name for a in (await session.execute(select(OrgAccount).where(OrgAccount.org_id == org_id))).scalars()}
    return Snapshot(org_id, org.name if org else "", params, now, since, until, weeks_between(since, until), groups, unit_node, unit_counts,
                    unit_role, unit_account, usage, events, models, accounts, seat_units, project_unit)


# ---------------------------------------------------------------- combining the three measures

@dataclass
class NodeResult:
    node_id: uuid.UUID
    status: str = SHOWN
    reason_code: str | None = None
    band: str = "fewer_than_min"
    includes_small_groups: bool = False
    totals: dict | None = None            # calls, tokens, usd (period)
    series: list = field(default_factory=list)  # (week, calls, tokens, usd)
    shown_children: list = field(default_factory=list)
    other: dict | None = None             # what is in this group but in none of the shown groups below it

    @property
    def shown(self) -> bool:
        return self.status == SHOWN


@dataclass
class CutRow:
    label: object
    totals: dict
    band: str


@dataclass
class Combined:
    snap: Snapshot
    results: dict
    cut: dict | None = None  # {"status", "reason_code", "rows": [CutRow], "other": totals|None}

    def reason(self, node_id) -> str | None:
        return reason_text(self.results[node_id].reason_code, self.snap.params)


def _sum(vals) -> dict:
    return {m: sum(v[m] for v in vals) for m in MEASURES}


def _round_out(totals: dict) -> dict:
    return {"calls": int(totals["calls"]), "tokens": int(totals["tokens"]), "usd": round(float(totals["usd"]), 6)}


def combine(snap: Snapshot, *, label_by: str | None = None, cut_node=None, only: set[str] | None = None, series: bool = True) -> Combined:
    """Run the engine once per measure and merge to what a screen may show. `only` limits the units (for example, no company projects).

    What is shown, and the period totals, are decided on the whole period as one bucket, so one quiet week with a single user cannot hide
    a good period. The weekly points (series) are added only for a group when every week on its own is also shown for all three measures:
    then the weeks add up to the total and tell nothing more. Otherwise the group simply has no weekly points."""
    nodes, units = snap.nodes(), snap.units(label_by, only)
    views = {m: publish(nodes, units, snap.usage_list(m, only, collapse=True), snap.params, snap.now, snap.events, [PERIOD], cut_node)
             for m in MEASURES}
    weekly = ({m: publish(nodes, units, snap.usage_list(m, only), snap.params, snap.now, snap.events, snap.weeks) for m in MEASURES}
              if series else None)
    parent = {n.node_id: n.parent_id for n in nodes}
    unit_set = {u.unit_id for u in units}
    sub_all = snap.subtree_units()
    sub = {n: s & unit_set for n, s in sub_all.items()}
    results: dict = {}
    for n in parent:
        r = NodeResult(n)
        codes = []
        for m in MEASURES:
            c = views[m].cell(n, PERIOD)
            if c.status != SHOWN:
                codes.append(c.status)
            r.band = band_of(c.people_band)
            r.includes_small_groups = r.includes_small_groups or c.includes_small_groups
        if codes:
            r.status = r.reason_code = next((c for c in _PRIORITY if c in codes), codes[0])
        else:
            r.totals = {m: float(views[m].cell(n, PERIOD).value or 0) for m in MEASURES}
            if weekly is not None and all(weekly[m].cell(n, w).status == SHOWN for m in MEASURES for w in snap.weeks):
                r.series = [(w, *(float(weekly[m].cell(n, w).value or 0) for m in MEASURES)) for w in snap.weeks]
        results[n] = r
    # a group is only shown if what is left over after the shown groups below it is itself safe (people and one-source checks)
    vals = {m: {} for m in MEASURES}
    for m in MEASURES:
        for u, w, v in snap.usage[m]:
            if u in unit_set:
                vals[m][u] = vals[m].get(u, Fraction(0)) + Fraction(v).limit_denominator(10**9)
    depth = {n: 0 for n in parent}
    for n in parent:
        cur = parent[n]
        while cur is not None:
            depth[n] += 1
            cur = parent[cur]
    children: dict = {n: [] for n in parent}
    for n, p in parent.items():
        if p is not None:
            children[p].append(n)

    def real(us):
        return sum(1 for u in us if snap.unit_counts[u])

    for n in sorted(parent, key=lambda x: -depth[x]):
        r = results[n]
        frontier: list = []
        stack = list(children[n])
        while stack:
            c = stack.pop()
            if results[c].shown:
                frontier.append(c)
            else:
                stack.extend(children[c])
        r.shown_children = sorted(frontier, key=str)
        if not r.shown:
            continue
        res = set(sub[n])
        for f in frontier:
            res -= sub[f]
        if res and (real(res) < snap.params.k or any(_dominated([vals[m].get(u, Fraction(0)) for u in res], snap.params) for m in MEASURES)):
            r.status, r.reason_code, r.totals, r.series = HIDDEN_REMAINDER, HIDDEN_REMAINDER, None, []
            continue
        if frontier:
            other = {m: r.totals[m] - sum(results[f].totals[m] for f in frontier) for m in MEASURES}
        else:
            other = dict(r.totals)
        r.other = {m: max(0.0, v) for m, v in other.items()} if res else None
        r.includes_small_groups = bool(res) and any(snap.unit_node[u] != n for u in res)
    for r in results.values():
        if r.totals is not None:
            r.totals = _round_out(r.totals)
            r.series = [(w, int(c), int(t), round(float(u), 6)) for w, c, t, u in r.series]
        if r.other is not None:
            r.other = _round_out(r.other)
    out = Combined(snap, results)
    if cut_node is not None:
        out.cut = _combine_cut(snap, views, cut_node, results[cut_node])
    return out


def _combine_cut(snap: Snapshot, views: dict, cut_node, node_result: NodeResult) -> dict:
    if not node_result.shown:
        return {"status": "hidden_group", "reason_code": node_result.reason_code, "rows": [], "other": None}
    per = [views[m].cuts[PERIOD] for m in MEASURES]
    bad = next((c for c in per if c.status != SHOWN), None)
    if bad is not None:
        return {"status": bad.status, "reason_code": bad.status, "rows": [], "other": None}
    labels = None
    for c in per:
        here = {r.label for r in c.rows}
        labels = here if labels is None else labels & here
    rows = []
    for lab in sorted(labels or (), key=str):
        tot = {m: next((r.value for r in views[m].cuts[PERIOD].rows if r.label == lab), 0) for m in MEASURES}
        band = next(r.people_band for r in per[0].rows if r.label == lab)
        rows.append(CutRow(lab, _round_out(tot), band_of(band)))
    total = node_result.totals
    other = {m: max(0.0, total[m] - sum(r.totals[m] for r in rows)) for m in MEASURES}
    return {"status": SHOWN, "reason_code": None, "rows": rows, "other": _round_out(other)}


def figures(totals: dict | None) -> dict | None:
    return None if totals is None else {"calls": totals["calls"], "tokens": totals["tokens"], "cost_usd": totals["usd"]}


def node_ids_in_scope(snap: Snapshot, visible: set | None) -> set:
    ids = set(snap.groups) | {snap.root}
    return ids if visible is None else (ids & visible)


OTHER_NAME = NAME_OF_REMAINDER
