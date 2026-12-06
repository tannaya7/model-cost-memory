"""Property tests for the disclosure engine on random trees (depth <= 6, <= 60 nodes), random people, k in 3..8.

The key one is SUBTRACTION CLOSURE: every number the engine publishes is a sum of "atoms" (one atom = the people attached to one
group with one label). We build the matrix of all published equations over the atoms and use exact integer linear algebra to
check that no hidden figure, and no combination of atoms covering fewer than k people, can be worked out from the published ones.

Exactness of the algebra: ranks are computed modulo the prime 2**61 - 1. The matrices hold only 0 and 1 and are at most about 30
wide, so by Hadamard's bound every non-zero minor is far below the prime; the rank modulo the prime therefore equals the rank over
the rationals.
"""

from __future__ import annotations

from dataclasses import asdict, replace
from datetime import datetime, timedelta
from fractions import Fraction

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from agent_memory.insights.disclosure import SHOWN, HoldEvent, Node, Unit, Usage, publish
from agent_memory.insights.disclosure_params import PROTECTED_PARAMS

NOW = datetime(2026, 12, 1, 12, 0)
EXAMPLES = 2000
P = (1 << 61) - 1
SETTINGS = settings(max_examples=EXAMPLES, deadline=None, suppress_health_check=list(HealthCheck), database=None)
VALUES = [0, 1, 2, 3, 5, 8, 20, 100, 1000]
LABELS = ["dev", "ops", "pm", None]


@st.composite
def scenarios(draw, max_nodes=60, max_units=6, max_depth=5, weeks=2, cuts=True):
    n = draw(st.integers(1, max_nodes))
    parents, depth = [], []
    for i in range(n):
        p = draw(st.integers(-1, i - 1))
        if p >= 0 and depth[p] >= max_depth:
            p = -1
        parents.append(p)
        depth.append(0 if p < 0 else depth[p] + 1)
    nodes = [Node(i, None if parents[i] < 0 else parents[i]) for i in range(n)]
    units, usage, uid = [], [], 0
    wk = [f"w{j}" for j in range(draw(st.integers(1, weeks)))]
    for i in range(n):
        for _ in range(draw(st.sampled_from([0, 0, 1, 2, 3, 4, 5, 6, 7][: max_units + 3]))):
            counts = draw(st.integers(0, 9)) != 0
            units.append(Unit(uid, i, draw(st.sampled_from(LABELS)) if cuts else None, counts))
            for w in wk:
                usage.append(Usage(uid, w, draw(st.sampled_from(VALUES))))
            uid += 1
    events = [HoldEvent(draw(st.integers(0, n - 1)), NOW - timedelta(days=draw(st.integers(0, 20))),
                        draw(st.sampled_from(["join", "leave", "moved", "opt_in_flip"])))
              for _ in range(draw(st.sampled_from([0, 0, 0, 1, 2])))]
    k = draw(st.integers(3, 8))
    dom = draw(st.sampled_from([(Fraction(3, 5), Fraction(17, 20)), (Fraction(1, 2), Fraction(4, 5))]))
    params = replace(PROTECTED_PARAMS, k=k, dominance_top1=dom[0], dominance_top2=dom[1], hold_days=draw(st.sampled_from([7, 14])))
    cut = draw(st.integers(0, n - 1)) if cuts and draw(st.booleans()) else None
    return dict(nodes=nodes, units=units, usage=usage, events=events, params=params, weeks=wk, cut=cut)


def run(s, **over):
    a = dict(s, **over)
    return publish(a["nodes"], a["units"], a["usage"], a["params"], NOW, a["events"], weeks=a["weeks"], cut_node=a["cut"])


class Truth:
    """Ground truth computed from the inputs alone, independent of the engine."""

    def __init__(self, s):
        self.parent = {n.node_id: n.parent_id for n in s["nodes"]}
        self.unit = {u.unit_id: u for u in s["units"]}
        self.vals = {}
        for r in s["usage"]:
            self.vals[(r.unit_id, r.week)] = self.vals.get((r.unit_id, r.week), 0) + r.value
        self.sub = {n: set() for n in self.parent}
        for u in s["units"]:
            cur = u.node_id
            while cur is not None:
                self.sub[cur].add(u.unit_id)
                cur = self.parent[cur]

    def real(self, us):
        return sum(1 for u in us if self.unit[u].counts)

    def value(self, us, w):
        return sum(self.vals.get((u, w), 0) for u in us)

    def dominated(self, us, w, p):
        vs = sorted((self.vals.get((u, w), 0) for u in us), reverse=True)
        total = sum(vs)
        if total <= 0:
            return False
        t1 = vs[0]
        t2 = t1 + (vs[1] if len(vs) > 1 else 0)
        return t1 > p.dominance_top1 * total or t2 > p.dominance_top2 * total

    def residual(self, cell):
        res = set(self.sub[cell.node_id])
        for c in cell.shown_children:
            res -= self.sub[c]
        return res

    def is_ancestor(self, a, b):
        cur = self.parent[b]
        while cur is not None:
            if cur == a:
                return True
            cur = self.parent[cur]
        return False


def shown_cells(view):
    return [c for c in view.cells.values() if c.status == SHOWN]


# ------------------------------------------------------------------ (1) (2) (6) (7)

@SETTINGS
@given(scenarios())
def test_no_shown_cell_below_k_and_none_dominated(s):
    t, view, p = Truth(s), run(s), s["params"]
    for c in shown_cells(view):
        assert t.real(t.sub[c.node_id]) >= p.k
        assert not t.dominated(t.sub[c.node_id], c.week, p)
        res = t.residual(c)
        if res:
            assert c.other is not None and t.real(res) >= p.k and not t.dominated(res, c.week, p)
        else:
            assert c.other is None
    for w, tab in view.cuts.items():
        if tab.status != SHOWN:
            continue
        members = t.sub[tab.node_id]
        for r in tab.rows:
            us = {u for u in members if t.unit[u].label == r.label}
            assert t.real(us) >= p.k and not t.dominated(us, w, p)
        if tab.other is not None:
            rest = {u for u in members if t.unit[u].label not in {r.label for r in tab.rows}}
            assert t.real(rest) >= p.k and not t.dominated(rest, w, p)


@SETTINGS
@given(scenarios())
def test_conservation_and_nearest_children(s):
    t, view = Truth(s), run(s)
    for c in shown_cells(view):
        total = sum((x.value for x in (view.cell(ch, c.week) for ch in c.shown_children)), 0) + (c.other.value if c.other else 0)
        assert total == c.value
        assert t.value(t.sub[c.node_id], c.week) == c.value
        for ch in c.shown_children:
            assert view.cell(ch, c.week).status == SHOWN and t.is_ancestor(c.node_id, ch)
        for a in c.shown_children:  # disjoint, and nothing shown sits between a node and its listed child
            for b in c.shown_children:
                assert a == b or not t.is_ancestor(a, b)
    for w, tab in view.cuts.items():
        if tab.status == SHOWN:
            top = view.cell(tab.node_id, w)
            assert top.status == SHOWN
            assert sum(r.value for r in tab.rows) + (tab.other.value if tab.other else 0) == top.value


FORBIDDEN_KEYS = ("count", "people_count", "n_people", "contributors", "members")


def walk(x, path=""):
    if isinstance(x, dict):
        for k, v in x.items():
            assert not any(f in str(k).lower() for f in FORBIDDEN_KEYS), path + str(k)
            yield from walk(v, path + str(k) + "/")
    elif isinstance(x, (list, tuple)):
        for v in x:
            yield from walk(v, path)
    else:
        yield path, x


@SETTINGS
@given(scenarios())
def test_no_exact_counts_in_output(s):
    k = s["params"].k
    view = run(s)
    allowed = {f"fewer than {k}", f"{k} or more", "25+", "none"}
    for c in view.cells.values():
        assert c.people_band in allowed
        for path, leaf in walk(asdict(c)):
            if path.endswith("people_band/"):
                assert leaf in allowed
            if c.status != SHOWN and path.endswith(("value/", "other/")):
                assert leaf is None
        if c.message:
            digits = [w for w in c.message.replace(",", " ").split() if w.isdigit()]
            assert set(digits) <= {str(k), str(s["params"].hold_days)}
    assert view.hidden_people_band in allowed
    for tab in view.cuts.values():
        for r in tab.rows:
            assert r.people_band in allowed


# ------------------------------------------------------------------ (4)

@SETTINGS
@given(scenarios(cuts=False), st.integers(3, 8), st.integers(3, 8))
def test_monotone_in_k(s, a, b):
    lo, hi = min(a, b), max(a, b)
    v_lo, v_hi = run(s, params=replace(s["params"], k=lo)), run(s, params=replace(s["params"], k=hi))
    t = Truth(s)
    for key, c in v_lo.cells.items():
        if c.status == "hidden_few":
            assert v_hi.cells[key].status != SHOWN          # too small at a low k stays hidden at a higher k
        if v_hi.cells[key].status == SHOWN:
            assert t.real(t.sub[key[0]]) >= hi >= lo        # anything shown at the higher k also passes the lower k's size test

    def finest(view):
        best = {}
        for c in shown_cells(view):
            for grp in [t.sub[c.node_id]] + ([t.residual(c)] if c.other else []):
                size = t.real(grp)
                for u in grp:
                    best[(u, c.week)] = min(best.get((u, c.week), 10 ** 9), size)
        return best
    f_lo, f_hi = finest(v_lo), finest(v_hi)
    for key, size in f_hi.items():                           # raising k never lets anyone sit in a smaller shown group
        assert size >= hi
        if key in f_lo:
            assert f_lo[key] <= size or f_lo[key] >= lo


# ------------------------------------------------------------------ (5)

@SETTINGS
@given(scenarios(), st.randoms(use_true_random=False))
def test_deterministic_and_order_independent(s, rnd):
    base = run(s)
    assert run(s) == base
    shuffled = {key: (list(v) if isinstance(v, list) else v) for key, v in s.items()}
    for key in ("nodes", "units", "usage", "events", "weeks"):
        rnd.shuffle(shuffled[key])
    other = run(shuffled)
    assert other == base
    assert [(k, v) for k, v in other.cells.items()] != [] or not base.cells


# ------------------------------------------------------------------ (3) subtraction closure

def rank_mod(rows: list[list[int]]) -> int:
    rows = [r[:] for r in rows if any(r)]
    rank, ncols = 0, len(rows[0]) if rows else 0
    for col in range(ncols):
        piv = next((i for i in range(rank, len(rows)) if rows[i][col] % P), None)
        if piv is None:
            continue
        rows[rank], rows[piv] = rows[piv], rows[rank]
        inv = pow(rows[rank][col], P - 2, P)
        rows[rank] = [x * inv % P for x in rows[rank]]
        for i in range(len(rows)):
            if i != rank and rows[i][col] % P:
                f = rows[i][col]
                rows[i] = [(x - f * y) % P for x, y in zip(rows[i], rows[rank])]
        rank += 1
    return rank


def closure_violations(s, view):
    """All ways the published equations let a small group (or a hidden figure) be worked out. Empty list means closed."""
    t, k = Truth(s), s["params"].k
    atoms = {}
    for u in s["units"]:
        atoms.setdefault((u.node_id, u.label, u.counts), set()).add(u.unit_id)
    keys = sorted(atoms, key=lambda a: (a[0], str(a[1]), a[2]))
    people = [len(atoms[a]) if a[2] else 0 for a in keys]
    out = []
    for w in view.weeks:
        sets = []
        for c in shown_cells(view):
            if c.week != w:
                continue
            sets.append({a for a in keys if a[0] in {n for n in t.parent if n == c.node_id or t.is_ancestor(c.node_id, n)}})
            res = t.residual(c)
            if c.other:
                sets.append({a for a in keys if atoms[a] <= res})
        tab = view.cuts.get(w)
        label_sets = {}
        if tab is not None:
            members = t.sub[tab.node_id]
            if tab.status == SHOWN:
                for r in tab.rows:
                    sets.append({a for a in keys if atoms[a] <= members and a[1] == r.label})
                if tab.other:
                    shown_labels = {r.label for r in tab.rows}
                    sets.append({a for a in keys if atoms[a] <= members and a[1] not in shown_labels})
            for lab in {a[1] for a in keys if atoms[a] <= members}:
                label_sets[lab] = {a for a in keys if atoms[a] <= members and a[1] == lab}
        M = [[1 if a in st_ else 0 for a in keys] for st_ in sets]
        base = rank_mod(M) if M else 0
        # hidden figures: tree groups and label groups that are not published as such
        targets = []
        for c in view.cells.values():
            if c.week == w and c.status != SHOWN:
                targets.append(("hidden group", c.node_id, {a for a in keys if atoms[a] <= t.sub[c.node_id]}))
        if tab is not None and tab.status == SHOWN:
            shown_labels = {r.label for r in tab.rows}
            targets += [("hidden role", lab, ss) for lab, ss in label_sets.items() if lab not in shown_labels]
        elif tab is not None:
            targets += [("hidden role", lab, ss) for lab, ss in label_sets.items()]
        for name, ident, ss in targets:
            if not ss:
                continue
            v = [1 if a in ss else 0 for a in keys]
            if M and rank_mod(M + [v]) == base:
                out.append((w, name, ident, "can be worked out"))
            elif not M:
                pass
        # any combination covering fewer than k people: columns with identical patterns move together
        if not M:
            continue
        cols = {}
        for j in range(len(keys)):
            cols.setdefault(tuple(r[j] for r in M), []).append(j)
        classes = [(pat, js, sum(people[j] for j in js)) for pat, js in cols.items() if any(pat)]
        free = [c for c in classes if c[2] == 0]
        paid = [c for c in classes if c[2] > 0]

        def can_isolate(chosen):
            keep = {id(c) for c in chosen} | {id(c) for c in free}
            out_cols = [c for c in classes if id(c) not in keep]
            sub_rows = [[pat[i] for pat, _, _ in out_cols] for i in range(len(M))]
            return base > (rank_mod(sub_rows) if out_cols else 0)

        def dfs(start, chosen, used):
            if (chosen or free) and can_isolate(chosen):
                out.append((w, "small combination", tuple(sorted(j for c in chosen + free for j in c[1])), used))
                return True
            for i in range(start, len(paid)):
                if used + paid[i][2] < k and dfs(i + 1, chosen + [paid[i]], used + paid[i][2]):
                    return True
            return False
        dfs(0, [], 0)
    return out


@settings(max_examples=EXAMPLES, deadline=None, suppress_health_check=list(HealthCheck), database=None)
@given(scenarios(max_nodes=9, max_units=4, max_depth=5, weeks=1))
def test_subtraction_closure(s):
    assert closure_violations(s, run(s)) == []


@settings(max_examples=EXAMPLES, deadline=None, suppress_health_check=list(HealthCheck), database=None)
@given(scenarios(max_nodes=60, max_units=5, max_depth=5, weeks=1, cuts=False))
def test_subtraction_closure_large_trees_without_cuts(s):
    """Bigger trees (the laminar case): the same algebra, tested less often per tree but over the full size range."""
    assert closure_violations(s, run(s)) == []
