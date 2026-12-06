"""The disclosure engine: decides which group figures may be shown, and hides the rest, with no database and no clock.

What it promises (and no more): a figure is shown only when enough people stand behind it, no one or two people dominate it, and
nothing recently changed in who is in the group. Shown figures cannot be subtracted from each other to dig out a hidden small
group. It is "hidden below a minimum, no subtraction between shown figures". It is never "anonymous": someone who already knows
who sits in a group can still guess things (see docs/company_portal/disclosure_red_team.md).

How to use it: build the group tree (`Node`), list the people-units (`Unit`) and what each used per week (`Usage`), then call
`publish(...)` once. Every screen that shows several cuts of the same people (by group, by role) must take them from the same call,
so the cuts cannot be laid over each other. Call it once per measure (calls, tokens, cost).

Rules, in the order they are applied to each group, from the bottom of the tree up:
1. Fewer than k people: hidden, and rolled up into its parent's "Other small groups" row.
2. Held: someone joined, left, moved or flipped the opt-in switch in this group or below it (so also hidden for every group above
   it) within the last hold_days: hidden. Holds are events, not a net head count, so a leave and a join cannot cancel out.
3. Dominated: one person makes up more than the top-one share, or two people more than the top-two share: hidden (never capped).
4. Remainder rule: a group's own total is shown only if the part not covered by shown groups below it ("Other small groups",
   which includes people attached directly to the group) is empty, or has at least k people and is not dominated. Otherwise the
   total is hidden, because shown total minus shown children would point at fewer than k people. Shown groups below a hidden
   group are still shown, and count as that group's neighbours one level up.
5. A role (or other label) cut for one chosen group is shown only when the group's own total is shown and no cell of the cut
   crossed with the tree cells could be isolated by subtraction; otherwise the whole cut is hidden.

People are counted per unit, never shown: only a band ("fewer than 5", "5 or more", "25+") leaves this module. Units that do not
count (`counts=False`, for example the anonymous archive of people who left) still count as someone in dominance checks, so a
heavy user who leaves cannot be hiding in the archive.

Plain-words rule: every message here is everyday language for the person on the screen.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal, localcontext
from fractions import Fraction
from typing import Hashable, Iterable, Sequence

from .disclosure_params import NAME_OF_REMAINDER, NAME_OF_REMAINDER_CUT, DisclosureParams

SHOWN = "shown"
HIDDEN_FEW, HIDDEN_DOMINANT, HIDDEN_HOLD, HIDDEN_REMAINDER = "hidden_few", "hidden_dominant", "hidden_hold", "hidden_remainder"
CUT_HIDDEN_GROUP, CUT_HIDDEN_REMAINDER, CUT_HIDDEN_CROSS = "hidden_group", "hidden_remainder", "hidden_cross"
BAND_MANY = "25+"
EVENT_KINDS = ("join", "leave", "move_out", "move_in", "moved", "opt_in_flip")


def reason_message(code: str, k: int, hold_days: int) -> str:
    """The plain sentence for a hidden figure."""
    return {
        HIDDEN_FEW: f"Hidden to protect privacy: fewer than {k} people",
        HIDDEN_DOMINANT: "Hidden to protect privacy: one or two people account for most of this figure",
        HIDDEN_HOLD: f"Hidden for now: someone joined, left or moved in the last {hold_days} days. It comes back after that",
        HIDDEN_REMAINDER: "Hidden to protect privacy: showing this total would give away the small groups inside it",
        CUT_HIDDEN_GROUP: "Hidden to protect privacy: this group's own total is hidden",
        CUT_HIDDEN_REMAINDER: f"Hidden to protect privacy: this split would point at fewer than {k} people",
        CUT_HIDDEN_CROSS: f"Hidden to protect privacy: this split, next to the groups, would point at fewer than {k} people",
    }[code]


@dataclass(frozen=True)
class Node:
    """A group. parent_id is None for a top group."""
    node_id: Hashable
    parent_id: Hashable | None = None


@dataclass(frozen=True)
class Unit:
    """One person-unit (or project, or archive) attached directly to a group.

    label: optional tag for a role cut. counts: False for things that are not a person (the leaver archive): they add to
    the figures and to the dominance check but never to the number of people.
    """
    unit_id: Hashable
    node_id: Hashable
    label: Hashable | None = None
    counts: bool = True


@dataclass(frozen=True)
class Usage:
    """What one unit used in one week bucket (not negative)."""
    unit_id: Hashable
    week: Hashable
    value: int | float | Fraction


@dataclass(frozen=True)
class HoldEvent:
    """A change in who is in a group: join, leave, move_out, move_in, moved, opt_in_flip. `at` is when it happened."""
    node_id: Hashable
    at: datetime
    kind: str = "join"


def move_events(node_id: Hashable, old_parent: Hashable | None, new_parent: Hashable | None, at: datetime) -> list[HoldEvent]:
    """The events a move must record so the moved group and both old and new chains are held."""
    out = [HoldEvent(node_id, at, "moved")]
    if old_parent is not None:
        out.append(HoldEvent(old_parent, at, "move_out"))
    if new_parent is not None:
        out.append(HoldEvent(new_parent, at, "move_in"))
    return out


@dataclass(frozen=True)
class OtherRow:
    """The merged remainder row ("Other small groups"). Exact when shown; people are never counted out loud."""
    label: str
    value: int | float


@dataclass(frozen=True)
class Cell:
    """What a screen may show for one group in one week.

    shown_children: the nearest shown groups below, whose figures plus `other` add up to `value`.
    includes_small_groups: the remainder row holds people from groups that were too small to show.
    """
    node_id: Hashable
    week: Hashable
    status: str
    reason_code: str | None
    message: str | None
    value: int | float | None
    people_band: str
    includes_small_groups: bool = False
    shown_children: tuple = ()
    other: OtherRow | None = None


@dataclass(frozen=True)
class CutRow:
    label: Hashable
    value: int | float
    people_band: str


@dataclass(frozen=True)
class CutTable:
    """A split of one shown group by label (for example job role). status is "shown" or a hidden_* code."""
    node_id: Hashable
    week: Hashable
    status: str
    message: str | None
    rows: tuple = ()
    other: OtherRow | None = None


@dataclass(frozen=True)
class PublishedView:
    """Everything one call lets a screen show. cells and cuts are keyed (node_id, week) and week."""
    cells: dict
    cuts: dict
    weeks: tuple
    hidden_people_band: str
    hidden_groups: int
    notes: tuple = field(default_factory=tuple)

    def cell(self, node_id: Hashable, week: Hashable) -> Cell:
        return self.cells[(node_id, week)]


# ---------------------------------------------------------------- small helpers

def _key(x: Hashable) -> tuple:
    return (type(x).__name__, str(x))


def window_allowed(params: DisclosureParams, whole_weeks: int, aligned: bool = True) -> tuple[bool, str | None]:
    """May a screen ask for this date range? Only whole calendar weeks; small company mode only one week at a time."""
    if not aligned or whole_weeks < 1:
        return False, "Only whole calendar weeks can be shown for groups."
    if params.weekly_buckets_only and whole_weeks != 1:
        return False, "Only one calendar week at a time can be shown for small groups."
    return True, None


def held_nodes(nodes: Sequence[Node], events: Iterable[HoldEvent], now: datetime, hold_days: int) -> set:
    """Groups that are held now: an event at the group, or at any group below it, within hold_days."""
    parent = {n.node_id: n.parent_id for n in nodes}
    cutoff = now - timedelta(days=hold_days)
    held: set = set()
    for ev in events:
        if ev.node_id not in parent or ev.at <= cutoff:
            continue
        cur = ev.node_id
        while cur is not None:
            held.add(cur)
            cur = parent[cur]
    return held


def _out(x: Fraction, sig: int | None) -> int | float:
    if sig is not None and x != 0:
        with localcontext() as ctx:
            ctx.prec = 60
            d = Decimal(x.numerator) / Decimal(x.denominator)
            q = Decimal(1).scaleb(d.adjusted() - sig + 1)
            r = d.quantize(q, rounding=ROUND_HALF_UP)
        return int(r) if r == r.to_integral_value() else float(r)
    return int(x) if x.denominator == 1 else float(x)


def _dominated(values: list[Fraction], p: DisclosureParams) -> bool:
    total = sum(values, Fraction(0))
    if total <= 0:
        return False
    s = sorted(values, reverse=True)
    top1 = s[0]
    top2 = top1 + (s[1] if len(s) > 1 else 0)
    return top1 > p.dominance_top1 * total or top2 > p.dominance_top2 * total


def _band(real: int, k: int) -> str:
    if real < k:
        return f"fewer than {k}"
    return BAND_MANY if real >= 25 else f"{k} or more"


def _validate(nodes: Sequence[Node], units: Sequence[Unit], usage: Sequence[Usage]) -> dict:
    parent = {}
    for n in nodes:
        if n.node_id in parent:
            raise ValueError("duplicate group id")
        parent[n.node_id] = n.parent_id
    for pid in parent.values():
        if pid is not None and pid not in parent:
            raise ValueError("a group points at a parent that does not exist")
    for nid in parent:
        seen, cur = set(), nid
        while cur is not None:
            if cur in seen:
                raise ValueError("the group tree has a loop")
            seen.add(cur)
            cur = parent[cur]
    ids = set()
    for u in units:
        if u.unit_id in ids:
            raise ValueError("duplicate unit id")
        ids.add(u.unit_id)
        if u.node_id not in parent:
            raise ValueError("a unit is attached to a group that does not exist")
    for r in usage:
        if r.unit_id not in ids:
            raise ValueError("usage for an unknown unit")
        if r.value < 0:
            raise ValueError("usage cannot be negative")
    return parent


# ---------------------------------------------------------------- the engine

def publish(nodes: Sequence[Node], units: Sequence[Unit], usage: Sequence[Usage], params: DisclosureParams, now: datetime,
            events: Iterable[HoldEvent] = (), weeks: Iterable[Hashable] | None = None, cut_node: Hashable | None = None
            ) -> PublishedView:
    """Decide what may be shown, per group and per week bucket, for one measure.

    nodes/units/usage: the tree, the people-units, and each unit's use per week. events: recent joins, leaves, moves and
    opt-in flips. weeks: extra week buckets to include even when nobody used anything. cut_node: also split this one group by
    unit label (role) in the same call. The result never depends on the order of the inputs.
    """
    parent = _validate(nodes, units, usage)
    k = params.k
    held = held_nodes(nodes, events, now, params.hold_days)

    # unit sets per group (the group and everything below it)
    unit_by_id = {u.unit_id: u for u in units}
    sub: dict = {nid: set() for nid in parent}
    for u in units:
        cur = u.node_id
        while cur is not None:
            sub[cur].add(u.unit_id)
            cur = parent[cur]
    depth = {}
    for nid in parent:
        d, cur = 0, parent[nid]
        while cur is not None:
            d, cur = d + 1, parent[cur]
        depth[nid] = d
    children: dict = {nid: [] for nid in parent}
    for nid, pid in parent.items():
        if pid is not None:
            children[pid].append(nid)
    for lst in children.values():
        lst.sort(key=_key)
    bottom_up = sorted(parent, key=lambda n: (-depth[n], _key(n)))

    all_weeks = sorted({r.week for r in usage} | set(weeks or ()), key=_key)
    per_week: dict = {w: {} for w in all_weeks}
    for r in usage:
        d = per_week[r.week]
        d[r.unit_id] = d.get(r.unit_id, Fraction(0)) + Fraction(r.value)

    def real(us: Iterable) -> int:
        return sum(1 for u in us if unit_by_id[u].counts)

    cells: dict = {}
    cuts: dict = {}
    hidden_people: set = set()
    hidden_groups = 0
    sig = params.round_sig

    for w in all_weeks:
        vals = per_week[w]
        forced: dict = {}
        while True:
            shown, frontier, residual, code = {}, {}, {}, {}
            for nid in bottom_up:
                fr: list = []
                for c in children[nid]:
                    fr.extend([c] if shown[c] else frontier[c])
                frontier[nid] = fr
                res = set(sub[nid])
                for f in fr:
                    res -= sub[f]
                residual[nid] = res
                if nid in forced:
                    code[nid] = forced[nid]
                elif real(sub[nid]) < k:
                    code[nid] = HIDDEN_FEW
                elif nid in held:
                    code[nid] = HIDDEN_HOLD
                elif _dominated([vals.get(u, Fraction(0)) for u in sub[nid]], params):
                    code[nid] = HIDDEN_DOMINANT
                elif res and (real(res) < k or _dominated([vals.get(u, Fraction(0)) for u in res], params)):
                    code[nid] = HIDDEN_REMAINDER
                else:
                    code[nid] = SHOWN
                shown[nid] = code[nid] == SHOWN
            # A hidden group must not be the plain sum of figures that are shown. That happens when everything in it sits in
            # shown groups below it, or when the only unpublished part of the nearest shown group above is this group's own
            # leftover. In both cases hide more (below, or the group above) and look again.
            changed = False
            for nid in bottom_up:
                if shown[nid] or not sub[nid]:
                    continue
                if not residual[nid]:
                    for f in frontier[nid]:
                        if f not in forced:
                            forced[f], changed = code[nid], True
                    continue
                above = parent[nid]
                while above is not None and not shown[above]:
                    above = parent[above]
                if above is not None and residual[above] == residual[nid] and above not in forced:
                    forced[above], changed = HIDDEN_REMAINDER, True
            if not changed:
                break

        for nid in sorted(parent, key=_key):
            people = real(sub[nid])
            if shown[nid]:
                total = sum((vals.get(u, Fraction(0)) for u in sub[nid]), Fraction(0))
                res = residual[nid]
                other = None
                small = False
                if res:
                    other_total = sum((vals.get(u, Fraction(0)) for u in res), Fraction(0))
                    other = OtherRow(NAME_OF_REMAINDER, _out(other_total, sig))
                    small = any(unit_by_id[u].node_id != nid for u in res)
                cells[(nid, w)] = Cell(nid, w, SHOWN, None, None, _out(total, sig), _band(people, k), small,
                                       tuple(frontier[nid]), other)
            else:
                hidden_groups += 1
                hidden_people |= {u for u in sub[nid] if unit_by_id[u].counts}
                cells[(nid, w)] = Cell(nid, w, code[nid], code[nid], reason_message(code[nid], k, params.hold_days), None,
                                       f"fewer than {k}" if code[nid] == HIDDEN_FEW else _band(people, k))

        if cut_node is not None:
            if cut_node not in parent:
                raise ValueError("cut_node is not a group")
            cuts[w] = _cut(cut_node, w, shown, sub, unit_by_id, vals, parent, params)

    shown_cover = set()
    for (nid, w), c in cells.items():
        if c.status == SHOWN:
            shown_cover |= {u for u in sub[nid] if unit_by_id[u].counts}
    # people that never sit in any shown group (rolled up or hidden everywhere) are reported only as a band
    hidden_only = {u for u in unit_by_id if unit_by_id[u].counts} - shown_cover
    band = _band(len(hidden_only), k) if hidden_only else "none"
    return PublishedView(cells, cuts, tuple(all_weeks), band, hidden_groups)


def _cut(nid, week, shown: dict, sub: dict, unit_by_id: dict, vals: dict, parent: dict, params: DisclosureParams) -> CutTable:
    k = params.k
    sig = params.round_sig

    def hide(code: str) -> CutTable:
        return CutTable(nid, week, code, reason_message(code, k, params.hold_days))

    if not shown[nid]:
        return hide(CUT_HIDDEN_GROUP)

    def zero_sum(us) -> Fraction:
        return sum((vals.get(u, Fraction(0)) for u in us), Fraction(0))

    def real(us) -> int:
        return sum(1 for u in us if unit_by_id[u].counts)

    def klass(u):
        cur = unit_by_id[u].node_id
        while cur is not None and not shown[cur]:
            cur = parent[cur]
        return cur

    members = sub[nid]
    atoms: dict = {}
    for u in members:
        atoms.setdefault((klass(u), unit_by_id[u].label), set()).add(u)
    classes = {a[0] for a in atoms}
    if len(classes) > 1 and any(real(a) < k for a in atoms.values()):
        return hide(CUT_HIDDEN_CROSS)

    groups: dict = {}
    for u in members:
        groups.setdefault(unit_by_id[u].label, set()).add(u)
    ok = {lab: us for lab, us in groups.items()
          if real(us) >= k and not _dominated([vals.get(u, Fraction(0)) for u in us], params)}
    rest = set()
    for lab, us in groups.items():
        if lab not in ok:
            rest |= us
    while rest and (real(rest) < k or _dominated([vals.get(u, Fraction(0)) for u in rest], params)):
        if not ok:
            return hide(CUT_HIDDEN_REMAINDER)
        smallest = min(ok, key=lambda lab: (real(ok[lab]), _key(lab)))
        rest |= ok.pop(smallest)
    rows = tuple(CutRow(lab, _out(zero_sum(us), sig), _band(real(us), k)) for lab, us in sorted(ok.items(), key=lambda kv: _key(kv[0])))
    other = OtherRow(NAME_OF_REMAINDER_CUT, _out(zero_sum(rest), sig)) if rest else None
    return CutTable(nid, week, SHOWN, None, rows, other)
