"""A made-up company ("Northwind Labs") for the company-portal demo, tests and local development.

This is a PURE generator: no database, no network, no clock. The same seed (and the same `today`) always gives
exactly the same output, and another seed gives different people, weights and calls.

What it returns is RAW material only: the organisation tree, people, projects, accounts (a pay-per-use account and
seat groups on subscription plans), typed limits, invites, and 90 days of daily usage events. It never works out
a saving, a "plan is too big" flag or a hidden group: the real engines do that later, from these events.
`summary()` lists the planted stories (fixed ids) so a test can check each one is really in the raw data.

Cost. Every event carries `cost_usd` at public list price, computed with the same `costing.compute_cost` and the
same per-model cache factors the product uses. Prices here are the Anthropic list prices from
docs/company_portal/02_plan_advisor.md section 2.2. Nothing is ever inserted into the shared model catalog: the
generator only NAMES models that the real catalog already knows, and the later loader must refuse to run when one
is missing. Modifiers (batch, US region, the Haiku 5.5 long-prompt rule) are not applied: prompts stay short.

Privacy. People are `example.invalid` addresses with a role tag. Events do carry a `person_id` (the engine needs
it to test the "one person dominates" rule), but nothing in `summary()` shows any per-person figure.

Plan fees: Claude Pro $20, Max $100 and Team standard seat $25 per month are the verified list prices
(02_plan_advisor.md 2.1). The weekly allowance of a plan is NOT published by the provider, so each account carries
an allowance labelled "example".
"""

from __future__ import annotations

import copy
import hashlib
import math
import random
import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from ..costing import Price, compute_cost

DEFAULT_SEED = 20261202
DAYS = 90
RECENT_SURGE_GROUP = "g_email_crew"  # 6 people, so it is always a shown group
RECENT_SURGE_DAYS = 3
RECENT_SURGE_PER_PERSON_USD = 7.0  # extra list-price dollars per person per day: about $42 a day for the crew
COMPANY_NAME = "Northwind Labs"
EMAIL_DOMAIN = "example.invalid"

# Public list prices, US dollars per million tokens (input, output). Cache factors come from costing.cache_factors.
MODEL_PRICES: dict[str, tuple[str, str]] = {
    "claude-fable-5-2": ("8", "40"),
    "claude-opus-5-5": ("4", "20"),
    "claude-sonnet-5-5": ("2", "10"),
    "claude-sonnet-4-6": ("3", "15"),
    "claude-haiku-5-5": ("0.10", "0.50"),
}
_PRICES = {name: Price.from_input_output(i, o, model=name) for name, (i, o) in MODEL_PRICES.items()}

# Typical size of ONE call, by kind: uncached input, output, cache read, cache write tokens.
_CALL_SHAPE = {
    "agent": (6000, 1500, 60000, 3000),
    "chat": (2500, 700, 8000, 800),
    "small": (1500, 300, 3000, 300),
    "classify": (1200, 25, 0, 0),
}

WEEKEND_FACTOR = 0.12
WEEKEND_ACTIVE_CHANCE = 0.35
PERSON_SPREAD = 0.35  # how different people in one group are from each other (lognormal sigma)
DAY_NOISE = 0.25

# kind, share of a person's day budget, model, project override (None = one of the person's own projects)
_MIXES: dict[str, list[tuple[str, float, str, str | None]]] = {
    "engineering": [("agent", 0.45, "claude-sonnet-5-5", None), ("agent", 0.30, "claude-opus-5-5", None),
                    ("chat", 0.15, "claude-haiku-5-5", None), ("agent", 0.10, "claude-fable-5-2", None)],
    "product": [("chat", 0.45, "claude-haiku-5-5", None), ("chat", 0.45, "claude-sonnet-5-5", None),
                ("chat", 0.10, "claude-opus-5-5", None)],
    "design": [("chat", 0.45, "claude-haiku-5-5", None), ("chat", 0.45, "claude-sonnet-5-5", None),
               ("chat", 0.10, "claude-opus-5-5", None)],
    "support": [("small", 0.40, "claude-haiku-5-5", None), ("small", 0.35, "claude-sonnet-5-5", None),
                ("classify", 0.25, "claude-opus-5-5", "pr_ticket_sorter")],
    "sales": [("chat", 0.50, "claude-haiku-5-5", None), ("chat", 0.50, "claude-sonnet-5-5", None)],
    "data": [("chat", 0.40, "claude-sonnet-5-5", None), ("chat", 0.25, "claude-sonnet-4-6", "pr_data_helper"),
             ("chat", 0.20, "claude-haiku-5-5", None), ("agent", 0.15, "claude-opus-5-5", None)],
}

# ---------------------------------------------------------------------------------------------------------------
# The organisation (4 levels: company > department > team > project or role group). Everyday words only.

_DEPARTMENTS = [
    ("d_engineering", "Engineering", "engineering"),
    ("d_product", "Product", "product"),
    ("d_design", "Design", "design"),
    ("d_support", "Support", "support"),
    ("d_sales", "Sales", "sales"),
    ("d_data", "Data", "data"),
]

# (team id, team name, department id)
_TEAMS = [
    ("t_web_app", "Web app", "d_engineering"), ("t_platform", "Platform", "d_engineering"),
    ("t_mobile", "Mobile", "d_engineering"),
    ("t_planning", "Planning", "d_product"), ("t_delivery", "Delivery", "d_product"),
    ("t_design_studio", "Design studio", "d_design"),
    ("t_email_help", "Email help", "d_support"), ("t_chat_help", "Chat help", "d_support"),
    ("t_setup_help", "Setup help", "d_support"),
    ("t_outbound", "Outbound", "d_sales"), ("t_accounts", "Accounts", "d_sales"),
    ("t_analytics", "Analytics", "d_data"),
]

# Accounts: id -> (name, kind, plan name, fee per seat per month or None, fee label, weekly allowance example)
_ACCOUNTS = {
    "a_pay_per_use": ("Pay-per-use account", "pay_per_token", "Pay per token", None, "no seat fee", None),
    "a_product_max": ("Product Max seats", "seat_group", "Claude Max", 100, "verified list price", 150),
    "a_eng_pro": ("Engineering Pro seats", "seat_group", "Claude Pro", 20, "verified list price", 30),
    "a_design_pro": ("Design Pro seats", "seat_group", "Claude Pro", 20, "verified list price", 30),
    "a_sales_team": ("Sales Team seats", "seat_group", "Claude Team (standard seat)", 25,
                     "verified list price", 45),
}

# group id, name, team id, number of people, role tag, account id, weekly list dollars per person (example scale),
# the mix, the projects the group works on (first one is the main one)
_GROUPS = [
    ("g_checkout_crew", "Checkout crew", "t_web_app", 6, "engineer", "a_eng_pro", 58, "engineering",
     ["pr_checkout", "pr_code_review"]),
    ("g_web_core_crew", "Web core crew", "t_web_app", 6, "engineer", "a_eng_pro", 58, "engineering",
     ["pr_code_review"]),
    ("g_servers_tools", "Servers and tools", "t_platform", 6, "engineer", "a_eng_pro", 58, "engineering",
     ["pr_code_review", "pr_incident_notes"]),
    ("g_reliability", "Reliability", "t_platform", 4, "engineer", "a_eng_pro", 58, "engineering",
     ["pr_incident_notes"]),
    ("g_mobile_crew", "Mobile crew", "t_mobile", 6, "engineer", "a_pay_per_use", 25, "engineering",
     ["pr_release_helper"]),
    ("g_roadmaps", "Roadmaps", "t_planning", 5, "product_manager", "a_product_max", 8, "product",
     ["pr_roadmap_notes"]),
    ("g_user_research", "User research", "t_planning", 3, "product_manager", "a_product_max", 8, "product",
     ["pr_roadmap_notes"]),
    ("g_delivery_desk", "Delivery desk", "t_delivery", 4, "product_manager", "a_product_max", 8, "product",
     ["pr_roadmap_notes"]),
    ("g_design_crew", "Design crew", "t_design_studio", 6, "designer", "a_design_pro", 6, "design",
     ["pr_design_feedback"]),
    ("g_email_crew", "Email help crew", "t_email_help", 6, "support_agent", "a_pay_per_use", 17, "support",
     ["pr_support_assistant"]),
    ("g_chat_crew", "Chat help crew", "t_chat_help", 5, "support_agent", "a_pay_per_use", 14, "support",
     ["pr_support_assistant"]),
    ("g_setup_crew", "Setup help crew", "t_setup_help", 3, "support_agent", "a_pay_per_use", 14, "support",
     ["pr_support_assistant"]),
    ("g_outbound_north", "Outbound north", "t_outbound", 5, "sales_rep", "a_sales_team", 2.5, "sales",
     ["pr_sales_writer"]),
    ("g_outbound_south", "Outbound south", "t_outbound", 3, "sales_rep", "a_sales_team", 2.5, "sales",
     ["pr_sales_writer"]),
    ("g_account_managers", "Account managers", "t_accounts", 4, "sales_rep", "a_sales_team", 2.5, "sales",
     ["pr_sales_writer"]),
    ("g_reports", "Reports", "t_analytics", 5, "data_analyst", "a_pay_per_use", 12, "data",
     ["pr_data_helper"]),
    ("g_models", "Models", "t_analytics", 3, "data_analyst", "a_pay_per_use", 12, "data", ["pr_data_helper"]),
]
_HEAVY_GROUP = "g_reports"  # one person in this group gets a very large weight, so one source dominates
_HEAVY_WEIGHT = 12.0

# project id, name, description, main department
_PROJECTS = [
    ("pr_checkout", "Checkout revamp", "A cross-team project: engineers, a designer, a product manager and an analyst"),
    ("pr_support_assistant", "Support assistant", "Drafts first replies for customer questions"),
    ("pr_ticket_sorter", "Ticket sorter", "Sorts incoming customer messages into topics"),
    ("pr_code_review", "Code review helper", "Reads code changes and leaves notes"),
    ("pr_release_helper", "Release helper", "Writes release notes and checks the mobile build"),
    ("pr_sales_writer", "Sales email writer", "Drafts first versions of sales emails"),
    ("pr_data_helper", "Report helper", "Helps build reports and tidy data"),
    ("pr_design_feedback", "Design feedback helper", "Writes first-pass feedback on screens"),
    ("pr_roadmap_notes", "Roadmap summaries", "Summarises plans and customer interviews"),
    ("pr_incident_notes", "Incident notes", "Writes up what went wrong and what to do next"),
]

_FIRST = ["Ada", "Bram", "Cleo", "Dev", "Elsa", "Finn", "Gia", "Hugo", "Iris", "Jonas", "Kira", "Leo", "Mira",
          "Nico", "Olive", "Pavel", "Quinn", "Rosa", "Sven", "Tara", "Uma", "Vik", "Wren", "Xavi", "Yara",
          "Zane", "Alma", "Bruno", "Cora", "Dara", "Eli", "Faye", "Gus", "Hana", "Ivo", "Jada", "Kai", "Lena",
          "Milo", "Nora", "Otto", "Pia", "Remy", "Sana", "Teo", "Una", "Vera", "Wes", "Yuri", "Zoe"]
_LAST = ["Ashdown", "Brandt", "Castell", "Dunmore", "Ellery", "Farrow", "Garnet", "Hollis", "Ingram", "Jessop",
         "Kestrel", "Lindqvist", "Marlow", "Norquist", "Okafor", "Prentiss", "Quillan", "Rowan", "Sandoval",
         "Thorne", "Underhill", "Voss", "Whitlock", "Yarrow", "Zeller", "Abbott", "Beaumont", "Calloway",
         "Danvers", "Everhart", "Fairweather", "Goodwin", "Hargrove", "Iverson", "Kingsley", "Larkin"]


@dataclass
class DemoCompany:
    seed: int
    today: date
    first_day: date
    last_day: date
    company: dict[str, Any]
    nodes: list[dict[str, Any]]
    people: list[dict[str, Any]]
    former_people: list[dict[str, Any]]
    projects: list[dict[str, Any]]
    accounts: list[dict[str, Any]]
    team_limits: list[dict[str, Any]]
    extra_usage: list[dict[str, Any]]
    invites: list[dict[str, Any]]
    personas: dict[str, dict[str, Any]]
    events: list[dict[str, Any]]
    stories: dict[str, Any] = field(default_factory=dict)
    salt: str | None = None  # None = the one shared sample company. Set by salted(): an independent copy for one account.


def salt_token(salt: str) -> str:
    """A short, readable, project-id-safe token for a salt: its letters and digits (at most 8) plus 4 hex digits of its hash, so two
    different salts never share a token. Lower-case letters, digits and dashes only (a project slug allows nothing else)."""
    words = re.sub(r"[^a-z0-9]+", "-", salt.lower()).strip("-")[:8].strip("-")
    digest = hashlib.sha256(salt.encode("utf8")).hexdigest()[:4]
    return f"{words}-{digest}" if words else digest


def seat_project_id(dc: DemoCompany, person_id: str) -> str:
    """The id (and slug) of a person's private seat project. The shared sample keeps `northwind-seat-p001`; a salted copy gets
    `northwind-<token>-seat-p001`, so it can never collide with the shared sample or another copy (and does not match the shared
    sample's `northwind-seat-%` pattern). At most 40 characters, as a slug must be."""
    if dc.salt is None:
        return f"northwind-seat-{person_id}"
    return f"northwind-{salt_token(dc.salt)}-seat-{person_id}"


def _salted_address(email: str, salt: str) -> str:
    """ada.ashdown.01@example.invalid -> ada.ashdown.01.<token>@example.invalid (still ends in @example.invalid)."""
    local, _, domain = email.rpartition("@")
    return f"{local}.{salt_token(salt)}@{domain}"


def salted(dc: DemoCompany, salt: str | None) -> DemoCompany:
    """A pure copy of `dc` that can live in the same database as the shared sample (or another copy). `salt=None` returns `dc` as it
    is, so every default path gives the identical company.

    What is persisted and could collide, and how a copy stays apart:
    - Seat project ids and slugs (the primary key and a unique slug): derived from the salt by `seat_project_id`.
    - Every made-up address (people, the person who left, invites): the salt's token is added to the part before the @, and the
      example.invalid ending is kept.
    - Everything else the loader writes is keyed on the organisation id it is loaded under (user ids, `demo:<org>:<person>` login
      keys, task ids, usage-record ids) or is generated by the database (group, account and plan ids), so it differs per company
      already. The short ids inside this object (`p001`, `g_checkout_crew`, `a_eng_pro`, ...) are never stored and stay unchanged, which
      keeps names, stories and every cross-reference (group parents, account links, person -> group -> project, events) consistent.
    Use a different salt for every copy: two copies with the same salt would share seat project ids."""
    if salt is None:
        return dc
    if not salt.strip():
        raise ValueError("salt must not be empty")
    out = copy.deepcopy(dc)
    out.salt = salt
    for person in out.people + out.former_people:
        person["email"] = _salted_address(person["email"], salt)
    for inv in out.invites:
        inv["email"] = _salted_address(inv["email"], salt)
    return out


def _lognormal(rng: random.Random, sigma: float) -> float:
    """A positive number with mean 1."""
    return math.exp(rng.gauss(-sigma * sigma / 2, sigma))


def _monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


def _build_tree(people_per_group: dict[str, int]) -> list[dict[str, Any]]:
    nodes: list[dict[str, Any]] = [
        {"id": "company", "parent_id": None, "level": 0, "kind": "company", "name": COMPANY_NAME}]
    for did, name, _ in _DEPARTMENTS:
        nodes.append({"id": did, "parent_id": "company", "level": 1, "kind": "department", "name": name})
    for tid, name, did in _TEAMS:
        nodes.append({"id": tid, "parent_id": did, "level": 2, "kind": "team", "name": name})
    for gid, name, tid, *_ in _GROUPS:
        nodes.append({"id": gid, "parent_id": tid, "level": 3, "kind": "group", "name": name})
    parent = {n["id"]: n["parent_id"] for n in nodes}
    count = dict.fromkeys(parent, 0)
    for gid, n in people_per_group.items():
        node: str | None = gid
        while node is not None:
            count[node] += n
            node = parent[node]
    for n in nodes:
        n["people_count"] = count[n["id"]]
    return nodes


def build_demo_company(seed: int = DEFAULT_SEED, today: date | None = None, salt: str | None = None) -> DemoCompany:
    """The whole company. `today` only anchors the dates (the last day is yesterday); it does not read the clock
    unless left out, and the loader passes the real today. `salt` (default None = the shared sample, unchanged) makes an independent
    copy that can live in the same database: see `salted`."""
    today = today or date.today()
    last_day = today - timedelta(days=1)
    first_day = last_day - timedelta(days=DAYS - 1)
    days = [first_day + timedelta(days=i) for i in range(DAYS)]

    # ---- people ---------------------------------------------------------------------------------------------
    rng_people = random.Random(f"{seed}:people")
    firsts = [rng_people.choice(_FIRST) for _ in range(90)]
    lasts = [rng_people.choice(_LAST) for _ in range(90)]
    team_dept = {tid: did for tid, _, did in _TEAMS}
    people: list[dict[str, Any]] = []
    weights: dict[str, float] = {}
    for gid, _gname, tid, count, role, account, weekly, mix, projects in _GROUPS:
        raw = [_lognormal(rng_people, PERSON_SPREAD) for _ in range(count)]
        mean = sum(raw) / count
        for k in range(count):
            idx = len(people) + 1
            pid = f"p{idx:03d}"
            weight = raw[k] / mean
            if gid == _HEAVY_GROUP and k == count - 1:
                weight = _HEAVY_WEIGHT
            weights[pid] = weight
            people.append({
                "id": pid,
                "name": f"{firsts[idx - 1]} {lasts[idx - 1]}",
                "email": f"{firsts[idx - 1]}.{lasts[idx - 1]}.{idx:02d}@{EMAIL_DOMAIN}".lower(),
                "role_tag": role,
                "department_id": team_dept[tid],
                "team_id": tid,
                "group_id": gid,
                "account_id": account,
                "project_ids": list(projects),
                "is_manager": False,
                "status": "active",
            })
    # one manager per department (the first person of its first group)
    seen_dept: set[str] = set()
    for p in people:
        if p["department_id"] not in seen_dept:
            seen_dept.add(p["department_id"])
            p["is_manager"] = True
    # the support department's ticket sorter is used by every support person
    for p in people:
        if p["department_id"] == "d_support":
            p["project_ids"].append("pr_ticket_sorter")
    # the one project with four roles: engineers, a designer, a product manager, an analyst
    def first_of(group: str, skip: int = 0) -> dict[str, Any]:
        return [p for p in people if p["group_id"] == group][skip]
    checkout_members = [p for p in people if p["group_id"] == "g_checkout_crew"][:4]
    checkout_members += [first_of("g_design_crew"), first_of("g_roadmaps"), first_of("g_models")]
    for p in checkout_members:
        if "pr_checkout" not in p["project_ids"]:
            p["project_ids"].append("pr_checkout")

    tree = _build_tree({gid: count for gid, _n, _t, count, *_ in _GROUPS})

    # a person who left (their past use stays as anonymous totals; only counted in `former_people`)
    leaver_left_on = last_day - timedelta(days=45)
    leaver = {"id": "x001", "name": "A former colleague", "email": f"former.colleague.01@{EMAIL_DOMAIN}",
              "role_tag": "sales_rep", "department_id": "d_sales", "team_id": "t_outbound",
              "group_id": "g_outbound_north", "account_id": "a_sales_team", "project_ids": ["pr_sales_writer"],
              "is_manager": False, "status": "left", "left_on": leaver_left_on.isoformat()}
    weights["x001"] = 1.0

    # ---- projects, accounts ----------------------------------------------------------------------------------
    projects = []
    for prid, name, what in _PROJECTS:
        members = [p for p in people if prid in p["project_ids"]]
        projects.append({"id": prid, "name": name, "description": what,
                         "member_count": len(members),
                         "roles": sorted({p["role_tag"] for p in members})})
    accounts = []
    for aid, (name, kind, plan, fee, fee_label, allowance) in _ACCOUNTS.items():
        seats = sum(1 for p in people if p["account_id"] == aid) if kind == "seat_group" else 0
        accounts.append({
            "id": aid, "name": name, "kind": kind, "plan_name": plan, "seats": seats,
            "people_count": sum(1 for p in people if p["account_id"] == aid),
            "fee_per_seat_month_usd": fee, "fee_source": fee_label,
            "weekly_allowance_per_seat_usd_example": allowance,
            "allowance_note": "example number: the provider does not publish this" if allowance else None,
        })

    # ---- usage events ----------------------------------------------------------------------------------------
    rng = random.Random(f"{seed}:events")
    weekly_by_group = {g[0]: g[6] for g in _GROUPS}
    mix_by_group = {g[0]: g[7] for g in _GROUPS}
    unit_scale = 1.0 / (5 + 2 * WEEKEND_FACTOR * WEEKEND_ACTIVE_CHANCE)  # weekly dollars -> one weekday's dollars
    dip_day = days[55]  # a quiet midweek day (holiday dip)
    # the planted spike: the Tuesday nearest to 30 days before the last day
    target = last_day - timedelta(days=30)
    spike_day = min((d for d in days if d.weekday() == 1), key=lambda d: abs((d - target).days))
    spike_person = first_of("g_mobile_crew")["id"]

    events: list[dict[str, Any]] = []

    def add_event(d: date, person: dict[str, Any], project_id: str, model: str, kind: str, budget: float) -> None:
        shape = _CALL_SHAPE[kind]
        price = _PRICES[model]
        per_call = float(compute_cost(price, *shape))
        calls = int(budget / per_call + rng.random())
        if calls <= 0:
            return
        jitter = rng.uniform(0.9, 1.1)
        t_in, t_out, t_cr, t_cw = (int(calls * s * jitter) for s in shape)
        cost = compute_cost(price, t_in, t_out, t_cr, t_cw)
        events.append({
            "day": d.isoformat(), "person_id": person["id"], "group_id": person["group_id"],
            "account_id": person["account_id"], "project_id": project_id, "model": model, "kind": kind,
            "calls": calls, "tool_calls": int(calls * rng.uniform(1.5, 3.0)) if kind == "agent" else 0,
            "tokens_in": t_in, "tokens_out": t_out, "cache_read_tokens": t_cr, "cache_write_tokens": t_cw,
            "cost_usd": float(cost),
        })

    everyone = people + [leaver]
    for i, d in enumerate(days):
        weekend = d.weekday() >= 5
        trend = 0.9 + 0.2 * i / (DAYS - 1)
        for person in everyone:
            if person["status"] == "left" and d > leaver_left_on:
                continue
            if weekend and rng.random() > WEEKEND_ACTIVE_CHANCE:
                continue
            factor = WEEKEND_FACTOR if weekend else 1.0
            if d == dip_day:
                factor *= 0.3
            budget = (weekly_by_group[person["group_id"]] * unit_scale * weights[person["id"]] * factor * trend
                      * _lognormal(rng, DAY_NOISE))
            for kind, share, model, forced in _MIXES[mix_by_group[person["group_id"]]]:
                if forced in person["project_ids"]:
                    project = forced
                else:  # the ticket sorter only ever runs its own sorting job
                    project = rng.choice([x for x in person["project_ids"] if x != "pr_ticket_sorter"])
                add_event(d, person, project, model, kind, budget * share)
    # the planted "higher than usual" team: Email help crew's last 3 days cost several times its usual, every person adds a fixed
    # extra budget on each of those days (a separate generator, so nothing above is shifted)
    rng = random.Random(f"{seed}:recent-surge")
    for d in days[-RECENT_SURGE_DAYS:]:
        for person in (p for p in people if p["group_id"] == RECENT_SURGE_GROUP):
            for kind, share, model, forced in _MIXES[mix_by_group[RECENT_SURGE_GROUP]]:
                project = forced if forced in person["project_ids"] else person["project_ids"][0]
                add_event(d, person, project, model, kind, RECENT_SURGE_PER_PERSON_USD * share)
    # the planted spike: a runaway agent loop on a Tuesday (about 8,500 premium calls from one project)
    shape = _CALL_SHAPE["agent"]
    spike_calls = 8500
    spike_cost = compute_cost(_PRICES["claude-opus-5-5"], *(spike_calls * s for s in shape))
    events.append({
        "day": spike_day.isoformat(), "person_id": spike_person, "group_id": "g_mobile_crew",
        "account_id": "a_pay_per_use", "project_id": "pr_release_helper", "model": "claude-opus-5-5",
        "kind": "agent", "calls": spike_calls, "tool_calls": spike_calls * 3,
        "tokens_in": spike_calls * shape[0], "tokens_out": spike_calls * shape[1],
        "cache_read_tokens": spike_calls * shape[2], "cache_write_tokens": spike_calls * shape[3],
        "cost_usd": float(spike_cost),
    })
    events.sort(key=lambda e: (e["day"], e["person_id"], e["project_id"], e["model"], e["kind"]))

    # ---- limits and extra usage (typed by the admin, labelled example) -----------------------------------------
    full_weeks = _full_weeks(first_day, last_day)
    team_of_group = {g[0]: g[2] for g in _GROUPS}
    week_team_cost: dict[tuple[date, str], float] = {}
    week_person_cost: dict[tuple[date, str], float] = {}
    for e in events:
        wk = _monday(date.fromisoformat(e["day"]))
        week_team_cost[(wk, team_of_group[e["group_id"]])] = (
            week_team_cost.get((wk, team_of_group[e["group_id"]]), 0.0) + e["cost_usd"])
        week_person_cost[(wk, e["person_id"])] = week_person_cost.get((wk, e["person_id"]), 0.0) + e["cost_usd"]
    last4 = full_weeks[-4:]
    email_avg = sum(week_team_cost.get((w, "t_email_help"), 0.0) for w in last4) / 4
    team_limits = [{"team_id": "t_email_help", "measure": "usd", "window": "week",
                    "size_usd": round(email_avg / 3.0, 2), "source": "example, typed by an admin"}]
    person_account = {p["id"]: p["account_id"] for p in everyone}
    allowance = {a["id"]: a["weekly_allowance_per_seat_usd_example"] for a in accounts}
    extra_usage = []
    for w in full_weeks:
        over: dict[str, float] = {}
        for (wk, pid), cost in week_person_cost.items():
            acc = person_account[pid]
            if wk == w and acc in allowance and allowance[acc] is not None and acc != "a_pay_per_use":
                over[acc] = over.get(acc, 0.0) + max(0.0, cost - allowance[acc])
        for acc, usd in sorted(over.items()):
            if usd > 0:
                extra_usage.append({"account_id": acc, "week_start": w.isoformat(), "usd": round(usd, 2),
                                    "source": "example, typed by an admin"})

    invites = [
        {"email": f"new.joiner.01@{EMAIL_DOMAIN}", "department_id": "d_sales", "status": "pending"},
        {"email": f"new.joiner.02@{EMAIL_DOMAIN}", "department_id": "d_data", "status": "withdrawn"},
    ]
    manager_support = next(p for p in people if p["department_id"] == "d_support" and p["is_manager"])
    employee = next(p for p in people if p["group_id"] == "g_design_crew" and not p["is_manager"])
    admin = next(p for p in people if p["department_id"] == "d_engineering" and p["is_manager"])
    personas = {
        "admin": {"person_id": admin["id"], "scope_id": "company"},
        "manager": {"person_id": manager_support["id"], "scope_id": "d_support"},
        "employee": {"person_id": employee["id"], "scope_id": employee["group_id"]},
    }

    dc = DemoCompany(
        seed=seed, today=today, first_day=first_day, last_day=last_day,
        company={"id": "company", "name": COMPANY_NAME, "is_synthetic": True, "email_domain": EMAIL_DOMAIN},
        nodes=tree, people=people, former_people=[leaver], projects=projects, accounts=accounts,
        team_limits=team_limits, extra_usage=extra_usage, invites=invites, personas=personas, events=events)
    dc.stories = _stories(dc, spike_day, spike_person)
    return salted(dc, salt)


def _full_weeks(first: date, last: date) -> list[date]:
    """Mondays of the calendar weeks that lie completely inside the period."""
    out = []
    w = _monday(first)
    if w < first:
        w += timedelta(days=7)
    while w + timedelta(days=6) <= last:
        out.append(w)
        w += timedelta(days=7)
    return out


def _stories(dc: DemoCompany, spike_day: date, spike_person: str) -> dict[str, Any]:
    """The planted stories with their fixed ids. Numbers here are plain arithmetic on the raw events."""
    weeks = 52 / 12
    full = _full_weeks(dc.first_day, dc.last_day)
    last4 = full[-4:]
    account_events: dict[str, float] = {}
    for e in dc.events:
        if date.fromisoformat(e["day"]) in _span(last4):
            account_events[e["account_id"]] = account_events.get(e["account_id"], 0.0) + e["cost_usd"]
    acc = {a["id"]: a for a in dc.accounts}

    def api_equivalent_month(account_id: str) -> float:
        return round(account_events.get(account_id, 0.0) / 4 * weeks, 2)

    def fee_month(account_id: str) -> float:
        return float(acc[account_id]["fee_per_seat_month_usd"] * acc[account_id]["seats"])

    # savings opportunities: same tokens, a cheaper model, list prices (the real engine decides later)
    def swap_saving(old: str, new: str, project: str | None = None) -> float:
        old_cost = new_cost = 0.0
        for e in dc.events:
            if e["model"] == old and (project is None or e["project_id"] == project):
                old_cost += e["cost_usd"]
                new_cost += float(compute_cost(_PRICES[new], e["tokens_in"], e["tokens_out"],
                                               e["cache_read_tokens"], e["cache_write_tokens"]))
        return round((old_cost - new_cost) / DAYS * 30, 2)

    hidden = [n["id"] for n in dc.nodes if n["kind"] in ("team", "group") and n["people_count"] < 5]
    return {
        "team_over_limit": {"team_id": "t_email_help", "window": "week"},
        "plan_too_big": {"account_id": "a_product_max", "team_id": "t_planning", "department_id": "d_product",
                         "fee_per_month_usd": fee_month("a_product_max"),
                         "api_equivalent_per_month_usd": api_equivalent_month("a_product_max")},
        "plan_too_small": {"account_id": "a_eng_pro", "department_id": "d_engineering",
                           "fee_per_month_usd": fee_month("a_eng_pro"),
                           "api_equivalent_per_month_usd": api_equivalent_month("a_eng_pro")},
        "spike": {"day": spike_day.isoformat(), "project_id": "pr_release_helper", "group_id": "g_mobile_crew",
                  "model": "claude-opus-5-5"},
        "heavy_user_group": {"group_id": _HEAVY_GROUP, "one_source_over_60_percent": True},
        "hidden_groups": hidden,
        "hidden_child_in_shown_parent": {"parent_id": "t_platform", "hidden_child_id": "g_reliability",
                                         "shown_sibling_id": "g_servers_tools"},
        "manager_department": {"department_id": "d_support", "shown_children": ["t_email_help", "t_chat_help"],
                               "hidden_children": ["t_setup_help"]},
        "subscription_saving": {"account_id": "a_sales_team", "fee_per_month_usd": fee_month("a_sales_team"),
                                "api_equivalent_per_month_usd": api_equivalent_month("a_sales_team")},
        "savings": [
            {"id": "sav_ticket_sorter", "project_id": "pr_ticket_sorter", "from_model": "claude-opus-5-5",
             "to_model": "claude-haiku-5-5", "list_price_saving_per_30_days_usd":
                 swap_saving("claude-opus-5-5", "claude-haiku-5-5", "pr_ticket_sorter")},
            {"id": "sav_report_helper", "project_id": "pr_data_helper", "from_model": "claude-sonnet-4-6",
             "to_model": "claude-sonnet-5-5", "list_price_saving_per_30_days_usd":
                 swap_saving("claude-sonnet-4-6", "claude-sonnet-5-5")},
        ],
        "four_role_project": {"project_id": "pr_checkout"},
        "_spike_person": spike_person,  # for the generator's own tests only; summary() drops it
    }


def _span(week_starts: list[date]) -> set[date]:
    return {w + timedelta(days=i) for w in week_starts for i in range(7)}


def summary(dc: DemoCompany) -> dict[str, Any]:
    """Counts and the planted-story ids. No person is named and no per-person figure appears anywhere."""
    kinds = {"department": 0, "team": 0, "group": 0}
    for n in dc.nodes:
        if n["kind"] in kinds:
            kinds[n["kind"]] += 1
    by_dept: dict[str, float] = {}
    dept_of_group = {p["group_id"]: p["department_id"] for p in dc.people}
    for e in dc.events:
        d = dept_of_group[e["group_id"]]
        by_dept[d] = by_dept.get(d, 0.0) + e["cost_usd"]
    names = {n["id"]: n["name"] for n in dc.nodes}
    stories = {k: v for k, v in dc.stories.items() if not k.startswith("_")}
    return {
        "company": dc.company["name"],
        "first_day": dc.first_day.isoformat(), "last_day": dc.last_day.isoformat(), "days": DAYS,
        "people": len(dc.people), "departments": kinds["department"], "teams": kinds["team"],
        "groups": kinds["group"], "projects": len(dc.projects), "accounts": len(dc.accounts),
        "events": len(dc.events), "total_list_cost_usd": round(sum(e["cost_usd"] for e in dc.events), 2),
        "list_cost_by_department_usd": {names[d]: round(v, 2) for d, v in sorted(by_dept.items())},
        "stories": stories,
    }
