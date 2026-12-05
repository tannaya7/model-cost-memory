"""Differencing attacks, written as scripts: each tries to dig a small group's figure out of what is shown, and must fail.

The honest limit (see docs/company_portal/disclosure_red_team.md): these show the engine hides figures below a minimum and stops
subtraction between figures shown in one call, plus a hold after changes. They do not make anything "anonymous".
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta

from agent_memory.insights.disclosure import (
    CUT_HIDDEN_CROSS, HIDDEN_DOMINANT, HIDDEN_FEW, HIDDEN_HOLD, HIDDEN_REMAINDER, SHOWN, HoldEvent, Node, Unit, Usage,
    held_nodes, move_events, publish, window_allowed)
from agent_memory.insights.disclosure_params import PROTECTED_PARAMS, SMALL_COMPANY_PARAMS

NOW = datetime(2026, 12, 1, 12, 0)
W1, W2 = "2026-W47", "2026-W48"


def people(node, n, start, value, label=None, week=(W1, W2)):
    us = [Unit(f"{node}{start + i}", node, label) for i in range(n)]
    return us, [Usage(u.unit_id, w, value) for u in us for w in week]


def company(layout, **kw):
    """layout: {node: (parent, count, value)}"""
    nodes, units, usage = [], [], []
    for n, (p, c, v) in layout.items():
        nodes.append(Node(n, p))
        u, r = people(n, c, 0, v)
        units += u
        usage += r
    return nodes, units, usage


def test_attack_1_sibling_subtraction():
    # Region 1000 = A 600 + B 300 + C 100 (C is two people). Subtraction would give C exactly.
    nodes, units, usage = company({"R": (None, 0, 0), "A": ("R", 6, 100), "B": ("R", 6, 50), "C": ("R", 2, 50)})
    v = publish(nodes, units, usage, PROTECTED_PARAMS, NOW)
    assert v.cell("R", W2).status == HIDDEN_REMAINDER and v.cell("R", W2).value is None
    assert v.cell("C", W2).status == HIDDEN_FEW
    # the same with a hidden child next to people attached directly: only the merged remainder (5 people) is shown
    nodes, units, usage = company({"R": (None, 3, 10), "A": ("R", 6, 100), "C": ("R", 2, 50)})
    v = publish(nodes, units, usage, PROTECTED_PARAMS, NOW)
    r = v.cell("R", W2)
    assert r.status == SHOWN and r.other.value == 130 and v.cell("C", W2).value is None  # 130 is C (100) plus the 3 direct people


def test_attack_2_week_over_week_with_a_join_is_held():
    nodes, units, usage = company({"R": (None, 0, 0), "A": ("R", 6, 100), "B": ("R", 6, 50)})
    joined = [HoldEvent("A", NOW - timedelta(days=2), "join")]
    v = publish(nodes, units, usage, PROTECTED_PARAMS, NOW, joined)
    for w in (W1, W2):  # both weeks, both the group and every group above it
        assert v.cell("A", w).status == HIDDEN_HOLD and v.cell("R", w).status == HIDDEN_HOLD
        assert v.cell("B", w).status == SHOWN
    # a leave and a join in the same week cannot cancel each other out: each one is its own event
    both = joined + [HoldEvent("A", NOW - timedelta(days=2), "leave")]
    assert publish(nodes, units, usage, PROTECTED_PARAMS, NOW, both).cell("A", W2).status == HIDDEN_HOLD
    # even when the head count did not change, an old leave keeps the group held until its own hold ends
    old_leave_new_join = [HoldEvent("A", NOW - timedelta(days=8), "leave"), HoldEvent("A", NOW - timedelta(days=1), "join")]
    assert publish(nodes, units, usage, PROTECTED_PARAMS, NOW, old_leave_new_join).cell("A", W2).status == HIDDEN_HOLD
    assert publish(nodes, units, usage, PROTECTED_PARAMS, NOW, old_leave_new_join[:1]).cell("A", W2).status == SHOWN
    # small company mode holds for 14 days
    small = replace(SMALL_COMPANY_PARAMS, round_sig=None)
    ev = [HoldEvent("A", NOW - timedelta(days=10), "join")]
    assert publish(nodes, units, usage, small, NOW, ev).cell("A", W2).status == HIDDEN_HOLD
    assert publish(nodes, units, usage, PROTECTED_PARAMS, NOW, ev).cell("A", W2).status == SHOWN


def test_attack_3_overlapping_windows_are_refused_for_small_groups():
    ok7, _ = window_allowed(SMALL_COMPANY_PARAMS, 1)
    ok14, why = window_allowed(SMALL_COMPANY_PARAMS, 2)
    assert ok7 and not ok14 and "one calendar week" in why
    assert not window_allowed(PROTECTED_PARAMS, 1, aligned=False)[0]   # a 7-day window that is not a calendar week
    # and the engine itself only produces per-week figures: there is no 14-day figure to subtract a 7-day one from
    nodes, units, usage = company({"A": (None, 6, 100)})
    v = publish(nodes, units, usage, PROTECTED_PARAMS, NOW)
    assert {w for (_, w) in v.cells} == {W1, W2}


def test_attack_4_role_by_department_cross_cut():
    # roles alone look fine (dev 6, ops 10) and so do both departments, but C2 holds a single developer:
    # "dev at the company" minus "C1 total" etc. would point at that one person.
    nodes = [Node("R"), Node("C1", "R"), Node("C2", "R")]
    units, usage = [], []
    for node, role, n in (("C1", "dev", 5), ("C1", "ops", 5), ("C2", "dev", 1), ("C2", "ops", 5)):
        for i in range(n):
            u = Unit(f"{node}{role}{i}", node, role)
            units.append(u)
            usage.append(Usage(u.unit_id, W2, 10 + i))
    v = publish(nodes, units, usage, PROTECTED_PARAMS, NOW, cut_node="R")
    assert v.cell("C1", W2).status == SHOWN and v.cell("C2", W2).status == SHOWN
    assert v.cuts[W2].status == CUT_HIDDEN_CROSS and v.cuts[W2].rows == ()
    assert "Hidden to protect privacy" in v.cuts[W2].message
    # when no department is shown, one role split of the whole company is fine
    flat_units = [Unit(u.unit_id, "R", u.label) for u in units]
    flat = publish([Node("R")], flat_units, usage, PROTECTED_PARAMS, NOW, cut_node="R")
    assert flat.cuts[W2].status == SHOWN and [r.label for r in flat.cuts[W2].rows] == ["dev", "ops"]


def test_attack_5_node_move_holds_both_chains():
    nodes = [Node("R"), Node("P1", "R"), Node("P2", "R"), Node("A", "P1"), Node("X", "P1"), Node("Y", "P2")]
    ev = move_events("A", old_parent="P1", new_parent="P2", at=NOW - timedelta(days=1))
    assert held_nodes(nodes, ev, NOW, 7) == {"A", "P1", "P2", "R"}
    assert "X" not in held_nodes(nodes, ev, NOW, 7) and "Y" not in held_nodes(nodes, ev, NOW, 7)
    assert held_nodes(nodes, ev, NOW + timedelta(days=7), 7) == set()


def test_attack_6_opt_in_flip_is_a_hold_event():
    nodes, units, usage = company({"R": (None, 0, 0), "A": ("R", 6, 100), "B": ("R", 6, 50)})
    ev = [HoldEvent("B", NOW - timedelta(days=1), "opt_in_flip")]
    v = publish(nodes, units, usage, PROTECTED_PARAMS, NOW, ev)
    assert v.cell("B", W2).status == HIDDEN_HOLD and v.cell("R", W2).status == HIDDEN_HOLD and v.cell("A", W2).status == SHOWN


def test_attack_7_heavy_user_leaves_and_the_archive_does_not_recreate_dominance():
    nodes = [Node("A")]
    five = [Unit(f"p{i}", "A") for i in range(5)]
    base = [Usage(u.unit_id, W2, 10) for u in five]
    before = publish(nodes, five + [Unit("heavy", "A")], base + [Usage("heavy", W2, 500)], PROTECTED_PARAMS, NOW)
    assert before.cell("A", W2).status == HIDDEN_DOMINANT
    # heavy user leaves: their past use now sits in the anonymous archive, which counts as one more unit in dominance
    after = publish(nodes, five + [Unit("archive", "A", counts=False)], base + [Usage("archive", W2, 500)], PROTECTED_PARAMS, NOW,
                    [HoldEvent("A", NOW - timedelta(days=8), "leave")])
    assert after.cell("A", W2).status == HIDDEN_DOMINANT   # hold is over, but the figure is still hidden
    # and had the archive been left out of the check, the total would have been shown (this is what we prevent)
    leaked = publish(nodes, five, base, PROTECTED_PARAMS, NOW)
    assert leaked.cell("A", W2).status == SHOWN and leaked.cell("A", W2).value == 50


def test_attack_8_small_mode_figures_are_rounded():
    nodes = [Node("A")]
    units = [Unit(i, "A") for i in range(3)]
    usage = [Usage(0, W2, 1234), Usage(1, W2, 1111), Usage(2, W2, 1000)]
    v = publish(nodes, units, usage, SMALL_COMPANY_PARAMS, NOW)
    assert v.cell("A", W2).status == SHOWN and v.cell("A", W2).value == 3300
    # the exact figure never leaves the engine, so 3345 cannot be recovered; removing one person still would not match
    assert publish(nodes, units, usage, replace(PROTECTED_PARAMS, k=3), NOW).cell("A", W2).value == 3345
