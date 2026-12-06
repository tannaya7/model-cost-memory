"""Unit cases for the disclosure engine (06_master_plan 8.1): the worked examples, boundaries and plain-words rules."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta
from fractions import Fraction

import pytest

from agent_memory.insights.disclosure import (
    HIDDEN_DOMINANT, HIDDEN_FEW, HIDDEN_HOLD, HIDDEN_REMAINDER, SHOWN, HoldEvent, Node, Unit, Usage, held_nodes,
    publish, reason_message, window_allowed)
from agent_memory.insights.disclosure_params import (
    DEFAULT_PARAMS, MIN_K_FLOOR, PROTECTED_PARAMS, SMALL_COMPANY_PARAMS, params_for)

NOW = datetime(2026, 12, 1, 12, 0)
W = "2026-W48"


def build(spec: dict, k: int = 5, params=None, events=(), week=W, cut=None):
    """spec: {node: (parent, [values of the units attached directly])}. Returns the published view."""
    nodes = [Node(n, p) for n, (p, _) in spec.items()]
    units, usage = [], []
    for n, (_, vals) in spec.items():
        for i, v in enumerate(vals):
            uid = f"{n}-{i}"
            units.append(Unit(uid, n))
            usage.append(Usage(uid, week, v))
    p = params or replace(PROTECTED_PARAMS, k=k)
    return publish(nodes, units, usage, p, NOW, events, cut_node=cut)


def cell(view, n):
    return view.cell(n, W)


def test_params_are_the_agreed_numbers():
    p = PROTECTED_PARAMS
    assert (p.k, p.dominance_top1, p.dominance_top2, p.hold_days, p.weekly_buckets_only, p.round_sig) == (5, Fraction(3, 5), Fraction(17, 20), 7, False, None)
    s = SMALL_COMPANY_PARAMS
    assert (s.k, s.dominance_top1, s.hold_days, s.weekly_buckets_only, s.round_sig) == (3, Fraction(1, 2), 14, True, 2)
    assert DEFAULT_PARAMS is PROTECTED_PARAMS
    with pytest.raises(ValueError):
        replace(PROTECTED_PARAMS, k=MIN_K_FLOOR - 1)
    with pytest.raises(ValueError):
        params_for("small_company", 2)
    with pytest.raises(ValueError):
        params_for("protected", 3)


def test_worked_example_one_hidden_child():
    # Region 1000 = A 600 + B 300 + hidden C (2 people) 100: the plain difference must not be shown.
    spec = {"R": (None, []), "A": ("R", [100] * 6), "B": ("R", [50] * 6), "C": ("R", [50, 50])}
    v = build(spec)
    assert cell(v, "A").status == SHOWN and cell(v, "B").status == SHOWN
    assert cell(v, "C").status == HIDDEN_FEW
    assert cell(v, "R").status == HIDDEN_REMAINDER and cell(v, "R").value is None


def test_one_hidden_child_with_enough_in_the_remainder_is_rolled_up():
    spec = {"R": (None, [10, 10, 10]), "A": ("R", [100] * 6), "C": ("R", [50, 50])}
    v = build(spec)
    r = cell(v, "R")
    assert r.status == SHOWN and r.includes_small_groups
    assert r.other.label == "Other small groups"
    assert r.value == 600 + 100 + 30 and r.other.value == 130 and r.shown_children == ("A",)
    assert cell(v, "C").status == HIDDEN_FEW and cell(v, "C").value is None


def test_two_hidden_children_together_must_reach_k():
    four = build({"R": (None, []), "A": ("R", [100] * 6), "B": ("R", [5, 5]), "C": ("R", [5, 5])})
    assert cell(four, "R").status == HIDDEN_REMAINDER and cell(four, "A").status == SHOWN
    five = build({"R": (None, []), "A": ("R", [100] * 6), "B": ("R", [5, 5]), "C": ("R", [5, 5, 5])})
    assert cell(five, "R").status == SHOWN and cell(five, "R").other.value == 25


def test_direct_only_contributors():
    v = build({"R": (None, [10] * 7)})
    r = cell(v, "R")
    assert r.status == SHOWN and r.value == 70 and r.shown_children == ()
    assert build({"R": (None, [10] * 4)}).cell("R", W).status == HIDDEN_FEW


def test_empty_node_and_empty_view():
    v = build({"R": (None, [10] * 6), "E": ("R", [])})
    assert cell(v, "E").status == HIDDEN_FEW and cell(v, "R").status == SHOWN and cell(v, "R").value == 60
    empty = publish([Node("x")], [], [], DEFAULT_PARAMS, NOW, weeks=[W])
    assert empty.cell("x", W).status == HIDDEN_FEW


def test_single_child_chains():
    big = build({"A": (None, []), "B": ("A", []), "C": ("B", [10] * 6)})
    assert {cell(big, n).status for n in "ABC"} == {SHOWN} and {cell(big, n).value for n in "ABC"} == {60}
    small = build({"A": (None, []), "B": ("A", []), "C": ("B", [10] * 3)})
    assert {cell(small, n).status for n in "ABC"} == {HIDDEN_FEW}


def test_dominance_top_one_is_hidden_not_capped():
    over = build({"R": (None, [70, 6, 6, 6, 6, 6])})  # 70 of 100
    assert cell(over, "R").status == HIDDEN_DOMINANT and cell(over, "R").value is None
    exactly = build({"R": (None, [60, 10, 10, 10, 10])})  # exactly 60 percent is allowed
    assert cell(exactly, "R").status == SHOWN


def test_dominance_top_two():
    over = build({"R": (None, [45, 45, 4, 3, 3])})  # top two 90 percent
    assert cell(over, "R").status == HIDDEN_DOMINANT
    ok = build({"R": (None, [40, 45, 5, 5, 5])})  # top two exactly 85 percent
    assert cell(ok, "R").status == SHOWN


def test_dominated_remainder_hides_the_total():
    # the remainder (two small groups + direct) is itself dominated by one heavy unit
    spec = {"R": (None, [1000]), "A": ("R", [100] * 6), "B": ("R", [1, 1]), "C": ("R", [1, 1])}
    v = build(spec)
    assert cell(v, "R").status in (HIDDEN_DOMINANT, HIDDEN_REMAINDER) and cell(v, "A").status == SHOWN


@pytest.mark.parametrize("k", range(3, 9))
def test_exact_k_boundary(k):
    at = build({"R": (None, [10] * k)}, k=k)
    below = build({"R": (None, [10] * (k - 1))}, k=k)
    assert cell(at, "R").status == SHOWN and cell(below, "R").status == HIDDEN_FEW
    assert cell(below, "R").message == f"Hidden to protect privacy: fewer than {k} people"
    # a remainder of exactly k is fine, one fewer hides the parent
    ok = build({"R": (None, []), "A": ("R", [9] * k), "B": ("R", [9] * k)}, k=k)
    assert cell(ok, "R").status == SHOWN and cell(ok, "R").other is None
    rolled = build({"R": (None, [1] * k), "A": ("R", [9] * k)}, k=k)
    assert cell(rolled, "R").status == SHOWN and cell(rolled, "R").other.value == k
    under = build({"R": (None, [1] * (k - 1)), "A": ("R", [9] * k)}, k=k)
    assert cell(under, "R").status == HIDDEN_REMAINDER


def test_hold_covers_the_group_and_every_group_above_it():
    spec = {"R": (None, []), "A": ("R", [10] * 6), "B": ("R", [10] * 6), "A1": ("A", [])}
    nodes = [Node(n, p) for n, (p, _) in spec.items()]
    ev = [HoldEvent("A1", NOW - timedelta(days=3), "join")]
    assert held_nodes(nodes, ev, NOW, 7) == {"A1", "A", "R"}
    assert held_nodes(nodes, ev, NOW, 2) == set()
    v = build(spec, events=ev)
    assert cell(v, "A").status == HIDDEN_HOLD and cell(v, "R").status == HIDDEN_HOLD
    assert cell(v, "B").status == SHOWN
    assert "someone joined, left or moved" in cell(v, "A").message


def test_archive_counts_for_dominance_but_not_for_people():
    nodes = [Node("R")]
    units = [Unit(i, "R") for i in range(5)] + [Unit("archive", "R", counts=False)]
    usage = [Usage(i, W, 10) for i in range(5)] + [Usage("archive", W, 500)]
    v = publish(nodes, units, usage, DEFAULT_PARAMS, NOW)
    assert v.cell("R", W).status == HIDDEN_DOMINANT
    only_archive_and_four = publish(nodes, units[1:], usage[1:], DEFAULT_PARAMS, NOW)
    assert only_archive_and_four.cell("R", W).status == HIDDEN_FEW


def test_role_cut_shown_hidden_and_merged():
    nodes = [Node("R")]
    units = [Unit(i, "R", "dev") for i in range(6)] + [Unit(10 + i, "R", "ops") for i in range(5)] + [Unit(20, "R", "pm")]
    usage = [Usage(u.unit_id, W, 10) for u in units]
    v = publish(nodes, units, usage, DEFAULT_PARAMS, NOW, cut_node="R")
    t = v.cuts[W]
    assert t.status == SHOWN and [r.label for r in t.rows] == ["dev"]
    # a lone remainder is folded with the smallest shown role instead of being left to subtraction
    assert t.other is not None and t.other.value == 60  # ops (5) folded together with pm (1)
    assert sum(r.value for r in t.rows) + t.other.value == v.cell("R", W).value


def test_rounding_in_small_company_mode():
    v = build({"R": (None, [1234, 1111, 1000])}, params=SMALL_COMPANY_PARAMS)
    assert cell(v, "R").status == SHOWN and cell(v, "R").value == 3300  # 3345 to two significant figures


def test_windows():
    assert window_allowed(PROTECTED_PARAMS, 2)[0] and not window_allowed(PROTECTED_PARAMS, 2, aligned=False)[0]
    assert window_allowed(SMALL_COMPANY_PARAMS, 1)[0] and not window_allowed(SMALL_COMPANY_PARAMS, 2)[0]


def test_bad_input_is_refused():
    with pytest.raises(ValueError):
        publish([Node("a", "missing")], [], [], DEFAULT_PARAMS, NOW)
    with pytest.raises(ValueError):
        publish([Node("a", "b"), Node("b", "a")], [], [], DEFAULT_PARAMS, NOW)
    with pytest.raises(ValueError):
        publish([Node("a")], [Unit(1, "a")], [Usage(1, W, -1)], DEFAULT_PARAMS, NOW)


def test_people_are_only_ever_a_band():
    v = build({"R": (None, [1] * 30), "S": (None, [1] * 3)})
    assert cell(v, "R").people_band == "25+" and cell(v, "S").people_band == "fewer than 5"
    assert v.hidden_people_band == "fewer than 5"
    assert build({"R": (None, [1] * 7)}).cell("R", W).people_band == "5 or more"


BANNED = ("k-anonymity", "anonymity", "suppress", "differencing", "cell ", "dominance", "threshold", "k=")


@pytest.mark.parametrize("k", [3, 5])
def test_every_reason_message_is_plain_words(k):
    from agent_memory.insights import disclosure as d
    for code in (HIDDEN_FEW, HIDDEN_DOMINANT, HIDDEN_HOLD, HIDDEN_REMAINDER, d.CUT_HIDDEN_GROUP, d.CUT_HIDDEN_REMAINDER,
                 d.CUT_HIDDEN_CROSS):
        msg = reason_message(code, k, 7)
        assert not any(b in msg.lower() for b in BANNED), msg
        assert len(msg.split()) < 30


def test_regression_hidden_group_is_never_the_plain_sum_of_shown_children():
    # Found by the subtraction-closure property test: a held group with nobody attached directly, whose children were all shown,
    # was "hidden" but could be added up from its children. Its children must be hidden with it.
    spec = {"R": (None, []), "A": ("R", [10] * 6), "B": ("R", [10] * 6)}
    v = build(spec, events=[HoldEvent("R", NOW - timedelta(days=1), "join")])
    assert {cell(v, n).status for n in "RAB"} == {HIDDEN_HOLD}


def test_regression_hidden_group_is_never_the_rest_of_a_shown_group():
    # P shown = X (shown) + H (hidden, held, no shown children): H would equal P minus X, so P must not show its total.
    spec = {"P": (None, []), "X": ("P", [10] * 6), "H": ("P", [10] * 6)}
    v = build(spec, events=[HoldEvent("H", NOW - timedelta(days=1), "join")])
    assert cell(v, "H").status == HIDDEN_HOLD and cell(v, "P").status == HIDDEN_HOLD  # P is held too, as H is below it
    # same shape caused by dominance rather than a hold: P over a dominated child H and a shown child X
    spec = {"P": (None, []), "X": ("P", [10] * 6), "H": ("P", [500, 1, 1, 1, 1, 1])}
    v = build(spec)
    assert cell(v, "H").status == HIDDEN_DOMINANT and cell(v, "P").value is None and cell(v, "X").status == SHOWN
