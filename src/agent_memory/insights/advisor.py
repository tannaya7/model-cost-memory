"""The plan advisor: is each group's seat plan the right size, and what would a better fit cost?

PURE. No database, no clock, no network. The caller (a thin adapter in another module) hands in aggregates per group and gets advice
back. Method: docs/company_portal/02_plan_advisor.md sections 4.2 to 4.5, unchanged.

What it is: a what-if with a stated allowance, not a measurement. No provider publishes how much work a seat plan allows (GitHub
Copilot is the one exception), so every answer rests on a limit the admin typed, a published dollar figure, or readings the admin took
from the provider's own usage page. Answers are ranges and are labelled "Estimate".

Privacy: the engine only ever sees group totals and a single "skew factor" (how much heavier the heaviest person is than the average).
It never receives a per-person value, and a hidden group gets no numbers at all.

Prices: a plan with no price returns the "type the price" state. No price is ever made up here.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from statistics import mean
from typing import Any

WEEKS_PER_MONTH = 4.333  # 52 / 12, as written in 02 section 4.3
MIN_GROUP = 5  # same privacy minimum as auth/sizing.py
MIN_WEEKS = 3
LOOKBACK_WEEKS = 4
LIMIT_HIT_SHARE = 0.95
FIT_PEAK, FIT_HEAVY = 0.80, 1.00  # fits: busiest week at most 80% of the allowance, heaviest person at most 100%
TIGHT_PEAK, TIGHT_HEAVY = 0.95, 1.30
GROWTH_TIGHT = 0.90
DEFAULT_SKEW, DEFAULT_GROWTH_PCT, DEFAULT_EXTRA_PRICE = 1.6, 25.0, 1.0
MIN_SAVING_USD, MIN_SAVING_SHARE = 50.0, 0.10
API_BEATS_SEATS = 0.80
COVERAGE_OK = 0.60
SINGLE_READING_WIDEN, SMALL_READING_WIDEN, SMALL_READING_SHARE = 0.25, 0.40, 0.10
TYPED_WIDEN = 0.25
# Rising-use guard (reads the group's daily totals, nothing finer): the last 3 days against the 14 days before them, and the last 14
# days against the 28 days before those. Either one well above the usual means "do not downgrade yet".
RISE_RECENT_DAYS, RISE_BASE_DAYS = 3, 14
RISE_2W_DAYS, RISE_2W_BASE_DAYS = 14, 28
RISE_RATIO_3D, RISE_RATIO_2W = 1.5, 1.3
RISE_FLOOR_USD = 5.0  # per day, so a tiny group's small numbers never trip it
RISE_MIN_BASE_USE_DAYS_3D, RISE_MIN_BASE_USE_DAYS_2W = 5, 10

# States a group can be in.
ADVICE, STAY, HIDDEN, NOT_ENOUGH_DATA, NEED_LIMIT, TYPE_PRICE = "advice", "stay", "hidden", "not_enough_data", "need_limit", "type_price"

LABEL_ESTIMATE = "Estimate"
LABEL_UNSEEN = "depends on use we cannot see"
TYPE_THE_PRICE = "type the price"
PAY_PER_TOKEN = "pay per token"
CONFIDENCE = ("low", "medium", "high")


# ---------------------------------------------------------------- inputs

@dataclass(frozen=True)
class Plan:
    """One entry of the organisation's plan catalog. Numbers are the admin's or dated defaults, never invented here."""

    plan_id: str
    name: str
    fee_usd_month: float | None  # per seat; None means "type the price"
    multiple_of_reference: float | None = None  # size relative to the reference plan (Pro = 1); None = unknown
    allowance_usd_week: float | None = None  # per seat, only when published or typed
    min_seats: int = 1
    max_seats: int | None = None

    @classmethod
    def from_seed(cls, row: dict[str, Any]) -> Plan:
        month = row.get("allowance_usd_month")
        week = row.get("allowance_usd_week")
        if week is None and month is not None:
            week = round(float(month) / WEEKS_PER_MONTH, 2)
        return cls(row["plan_id"], row["name"], row.get("fee_usd_month"), row.get("multiple_of_reference"), week,
                   int(row.get("min_seats") or 1), row.get("max_seats"))


@dataclass(frozen=True)
class Reading:
    """One 'percent used' reading the admin took from the provider's usage page.

    usd_recorded: list-price dollars we recorded for the whole group in the window up to the reading.
    share_used: the share the provider showed, 0 to 1 (60% is 0.6). seats: seats counted in that window (default: the group's seats)."""

    usd_recorded: float
    share_used: float
    seats: int | None = None


@dataclass(frozen=True)
class TypedAllowance:
    """The admin typed how big the reference plan's weekly allowance is, per seat, in list-price dollars. low/high are optional."""

    base: float
    low: float | None = None
    high: float | None = None


@dataclass
class GroupInput:
    name: str
    visible: bool  # the caller's privacy decision (5 or more contributors, no recent change). False: no advice at all
    contributors: int  # people whose use is counted
    seats: int  # paid seats
    current_plan: Plan
    weekly_usd: list[float]  # list-price dollars per completed week, oldest first (the last 4 are used)
    weekly_tokens: list[float] = field(default_factory=list)
    readings: list[Reading] = field(default_factory=list)
    typed: TypedAllowance | None = None
    skew_k: float = DEFAULT_SKEW  # a number, never a person's value
    growth_pct: float = DEFAULT_GROWTH_PCT
    extra_usage_usd_month: float | None = None  # typed, optional
    extra_price_vs_list: float = DEFAULT_EXTRA_PRICE
    weeks_hit_limit: int | None = None  # optional: weeks (of the last 4) the group reached its limit or used extra usage
    all_use_tracked_confirmed: bool = False
    recent_membership_change: bool = False
    hidden_reason: str | None = None  # why the caller says not visible, shown in plain words if given
    daily_usd: list[float] = field(default_factory=list)  # group list-price dollars per complete day, oldest first, last item = yesterday


# ---------------------------------------------------------------- outputs

@dataclass
class GroupAdvice:
    name: str
    state: str
    sentence: str
    reasons: list[str] = field(default_factory=list)
    labels: list[str] = field(default_factory=list)
    current_plan: str | None = None
    recommended_plan: str | None = None
    direction: str | None = None  # "downgrade", "upgrade", "stay" (advice states only)
    fit_status: str | None = None  # of the recommended plan: fits, tight, extra_usage
    cost_now: float | None = None
    cost_recommended: float | None = None
    saving_low: float | None = None  # positive = saving, negative = extra cost
    saving_base: float | None = None
    saving_high: float | None = None
    confidence: str | None = None
    headroom: float | None = None  # share of the recommended allowance left in the busiest week
    overflow_cost_month: float | None = None  # extra-usage cost estimated on the recommended plan
    overflow_cost_now: float | None = None
    api_equivalent_month: float | None = None
    weekly_usd_mean: float | None = None
    weekly_usd_per_person: float | None = None
    weekly_tokens_mean: float | None = None
    fit_avg: float | None = None
    fit_peak: float | None = None
    fit_heavy: float | None = None
    growth: dict[str, Any] | None = None
    weeks_observed: int = 0
    weeks_hit_limit: int = 0
    allowance_source: str | None = None
    depends_on_unseen: bool = False
    in_headline: bool = False  # medium or better, counted in the company headline
    verdict: str | None = None  # "change", "keep" (current plan is right or the change is not worth it) or "wait" (use is rising)
    verdict_text: str | None = None
    breakdown: dict[str, Any] | None = None  # the plain "why this advice" numbers
    next_best: dict[str, Any] | None = None  # the second-best plan and what it costs against the advice
    trend: dict[str, Any] | None = None  # the rising-use check


@dataclass
class RollUp:
    groups_advised: int = 0
    groups_hidden: int = 0
    cost_now: float = 0.0  # groups with computed costs, headline groups at their recommended plan, others unchanged
    cost_recommended: float = 0.0
    saving_base: float = 0.0
    saving_low: float = 0.0
    saving_high: float = 0.0
    saving_from_downgrades: float = 0.0
    saving_from_upgrades: float = 0.0  # negative when upgrades cost more
    extra_cost_for_groups_needing_more: float = 0.0
    possible_saving: float = 0.0  # low confidence, kept out of the headline
    possible_groups: int = 0
    groups_change: int = 0  # advice says move
    groups_keep: int = 0  # advice says stay as they are
    groups_wait: int = 0  # use is rising: check again in 2 weeks
    groups_unknown: int = 0  # not enough data, no limit, or no price yet
    depends_on_unseen: float = 0.0
    sentence: str = ""


# ---------------------------------------------------------------- arithmetic

def _round(x: float | None) -> float | None:
    return None if x is None else round(x, 2)


def reference_range(g: GroupInput) -> tuple[tuple[float, float, float] | None, str, int]:
    """(low, base, high) weekly allowance of the reference plan (Pro = 1x) per seat, where it came from, and how many readings it used."""
    if g.typed is not None and g.typed.base > 0:
        t = g.typed
        return (t.low or t.base * (1 - TYPED_WIDEN), t.base, t.high or t.base * (1 + TYPED_WIDEN)), "typed", 0
    mult = g.current_plan.multiple_of_reference
    rs = [r for r in g.readings if r.share_used > 0 and r.usd_recorded > 0]
    if not rs or not mult:
        return None, "unknown", 0
    est = [(r.usd_recorded / r.share_used) / ((r.seats or g.seats) * mult) for r in rs]
    smallest = min(r.share_used for r in rs)
    if len(est) == 1:
        w = SMALL_READING_WIDEN if smallest < SMALL_READING_SHARE else SINGLE_READING_WIDEN
        return (est[0] * (1 - w), est[0], est[0] * (1 + w)), "readings", 1
    lo, base, hi = min(est), mean(est), max(est)
    if smallest < SMALL_READING_SHARE:
        lo, hi = lo * (1 - SMALL_READING_WIDEN), hi * (1 + SMALL_READING_WIDEN)
    return (lo, base, hi), "readings", len(est)


def _allowance(plan: Plan, ref: float | None) -> float | None:
    if plan.allowance_usd_week is not None:
        return plan.allowance_usd_week
    if plan.multiple_of_reference is not None and ref is not None:
        return plan.multiple_of_reference * ref
    return None


def _status(u: list[float], allowance: float, k: float) -> tuple[str, float, float, float]:
    peak, avg = max(u) / allowance, mean(u) / allowance
    heavy = k * max(u) / allowance
    if peak <= FIT_PEAK and heavy <= FIT_HEAVY:
        return "fits", avg, peak, heavy
    if peak <= TIGHT_PEAK and heavy <= TIGHT_HEAVY:
        return "tight", avg, peak, heavy
    return "extra_usage", avg, peak, heavy


def _overflow(u: list[float], allowance: float, seats: int, e: float) -> float:
    return WEEKS_PER_MONTH * seats * mean(max(0.0, x - allowance) for x in u) * e


def _billed(plan: Plan, seats: int) -> int:
    return max(seats, plan.min_seats)


def _cost(plan: Plan, seats: int, u: list[float], allowance: float, e: float) -> float:
    return plan.fee_usd_month * _billed(plan, seats) + _overflow(u, allowance, seats, e)


@dataclass
class _Cand:
    plan: Plan | None  # None = pay per token
    allowance: float
    status: str
    cost: float
    avg: float
    peak: float
    heavy: float
    is_current: bool = False


def _candidates(g: GroupInput, catalog: list[Plan], u: list[float], ref: float | None, api_month: float) -> list[_Cand]:
    out: list[_Cand] = []
    seen: set[str] = set()
    for p in [g.current_plan, *catalog]:
        if p.plan_id in seen or p.fee_usd_month is None:
            continue  # no price: never a candidate, never invented
        seen.add(p.plan_id)
        if p.max_seats is not None and g.seats > p.max_seats:
            continue
        a = _allowance(p, ref)
        if a is None or a <= 0:
            continue
        st, avg, peak, heavy = _status(u, a, g.skew_k)
        out.append(_Cand(p, a, st, _cost(p, g.seats, u, a, g.extra_price_vs_list), avg, peak, heavy, p.plan_id == g.current_plan.plan_id))
    fitting = [c for c in out if c.status == "fits"]
    if fitting and api_month < API_BEATS_SEATS * min(c.cost for c in fitting):
        out.append(_Cand(None, float("inf"), "fits", api_month, 0.0, 0.0, 0.0))
    return out


def _choose(cands: list[_Cand]) -> _Cand | None:
    for status in ("fits", "tight", "extra_usage"):
        pool = [c for c in cands if c.status == status]
        if pool:
            return min(pool, key=lambda c: (c.cost, not c.is_current, c.plan is None))
    return None


def _cname(c: _Cand) -> str:
    return PAY_PER_TOKEN if c.plan is None else c.plan.name


def _same(a: _Cand | None, b: _Cand | None) -> bool:
    return a is not None and b is not None and _cname(a) == _cname(b)


def check_trend(daily: list[float]) -> dict[str, Any] | None:
    """Is use rising? Pure, on one group's daily totals (oldest first, last item = yesterday). None when there is too little history.
    state: "rising" when the last 3 days or the last 2 weeks are well above the group's usual, else "steady"."""
    d = [max(float(x), 0.0) for x in daily]
    need3 = RISE_RECENT_DAYS + RISE_BASE_DAYS
    if len(d) < need3:
        return None
    recent3, base3 = d[-RISE_RECENT_DAYS:], d[-need3:-RISE_RECENT_DAYS]
    r3, u3 = mean(recent3), mean(base3)
    rising3 = (sum(1 for x in base3 if x > 0) >= RISE_MIN_BASE_USE_DAYS_3D and u3 > 0 and r3 >= RISE_FLOOR_USD and r3 >= RISE_RATIO_3D * u3)
    need2 = RISE_2W_DAYS + RISE_2W_BASE_DAYS
    r2 = u2 = None
    rising2 = False
    if len(d) >= need2:
        recent2, base2 = d[-RISE_2W_DAYS:], d[-need2:-RISE_2W_DAYS]
        r2, u2 = mean(recent2), mean(base2)
        rising2 = (sum(1 for x in base2 if x > 0) >= RISE_MIN_BASE_USE_DAYS_2W and u2 > 0 and r2 >= RISE_FLOOR_USD and r2 >= RISE_RATIO_2W * u2)
    which = "3_days" if rising3 else "2_weeks" if rising2 else None
    out: dict[str, Any] = {"state": "rising" if which else "steady", "which": which, "recent_daily_usd": _round(r3), "usual_daily_usd": _round(u3),
                           "ratio": _round(r3 / u3) if u3 > 0 else None, "recheck_in_days": 14 if which else None}
    if r2 is not None:
        out.update(two_week_daily_usd=_round(r2), two_week_usual_daily_usd=_round(u2))
    if which == "3_days":
        out["note"] = (f"Use is rising: the last 3 days cost about {money(r3)} a day, about {r3 / u3:.1f} times this group's usual {money(u3)} a day. "
                       "Check again in 2 weeks.")
    elif which == "2_weeks":
        out["note"] = (f"Use is rising: the last 2 weeks cost about {money(r2)} a day, about {r2 / u2:.1f} times the 4 weeks before "
                       f"({money(u2)} a day). Check again in 2 weeks.")
    return out


# ---------------------------------------------------------------- the engine

def advise_group(g: GroupInput, catalog: list[Plan]) -> GroupAdvice:
    cur = g.current_plan
    base = GroupAdvice(g.name, STAY, "", current_plan=cur.name, labels=[LABEL_ESTIMATE])

    # Privacy first: a hidden group gets no numbers and no advice, only a plain explanation.
    if not g.visible or g.contributors < MIN_GROUP or g.recent_membership_change:
        base.state, base.labels = HIDDEN, []
        base.sentence = _hidden_sentence(g)
        base.reasons = [base.sentence]
        return base
    if cur.fee_usd_month is None:
        base.state = TYPE_PRICE
        base.sentence = f"{g.name}: we have no price for {cur.name}. Type the price you pay per seat each month, and we will compare plans."
        base.reasons = [f"Price for {cur.name}: {TYPE_THE_PRICE}."]
        return base

    u_all = [float(x) for x in g.weekly_usd[-LOOKBACK_WEEKS:] if x is not None and x > 0]
    toks = [float(x) for x in g.weekly_tokens[-LOOKBACK_WEEKS:] if x is not None and x > 0]
    base.weeks_observed = len(u_all)
    if len(u_all) < MIN_WEEKS:
        base.state = NOT_ENOUGH_DATA
        base.sentence = (f"{g.name}: not enough data yet. We need at least {MIN_WEEKS} full weeks of recorded use and have {len(u_all)}. "
                         "Come back next week.")
        base.reasons = [base.sentence]
        return base

    rng, source, n_readings = reference_range(g)
    if cur.allowance_usd_week is not None and rng is None:
        source = "published"
    base.allowance_source = source
    if rng is None and cur.allowance_usd_week is None:
        base.state = NEED_LIMIT
        base.sentence = (f"{g.name}: we need the size of the limit to judge {cur.name}. Open the usage page on your provider's site, read how "
                         "much percent is used, and type it here. Two readings on different days give a better answer.")
        base.reasons = ["No readings and no typed limit yet."]
        return base
    r_low, r_base, r_high = rng if rng else (None, None, None)

    seats, c = g.seats, max(g.contributors, 1)
    u = [x / c for x in u_all]  # per person per week
    mean_u, peak_u = mean(u), max(u)
    api_month = WEEKS_PER_MONTH * mean(u_all)
    scen = {name: _candidates(g, catalog, u, r, api_month) for name, r in (("low", r_low), ("base", r_base), ("high", r_high))}
    choice = {k: _choose(v) for k, v in scen.items()}
    now = {k: next((x for x in v if x.is_current), None) for k, v in scen.items()}
    if choice["base"] is None or now["base"] is None:
        base.state = NEED_LIMIT
        base.sentence = f"{g.name}: we cannot size {cur.name} yet. Tell us how big its limit is, or type its relative size."
        base.reasons = ["The plan's size is unknown."]
        return base

    rec, cur_c = choice["base"], now["base"]
    a_cur = cur_c.allowance
    weeks_hit = sum(1 for x in u if x >= LIMIT_HIT_SHARE * a_cur)
    if g.weeks_hit_limit is not None:
        weeks_hit = max(weeks_hit, min(g.weeks_hit_limit, LOOKBACK_WEEKS))
    base.weeks_hit_limit = weeks_hit

    def cost_now(k: str) -> float:
        c0 = now[k] if now[k] is not None else cur_c
        fees = cur.fee_usd_month * _billed(cur, seats)
        if g.extra_usage_usd_month is not None:
            return fees + g.extra_usage_usd_month
        return c0.cost

    est_extra = cur_c.cost - cur.fee_usd_month * _billed(cur, seats)
    typed_off = g.extra_usage_usd_month is not None and abs(g.extra_usage_usd_month - est_extra) > 0.30 * max(est_extra, g.extra_usage_usd_month, 1e-9)

    # Guard rails 1, 2, 7: decide whether to move at all.
    direction, why_stay = "stay", None
    trend = check_trend(g.daily_usd)
    waiting = False
    if not _same(rec, cur_c):
        direction = "downgrade" if rec.plan is None or rec.allowance <= a_cur else "upgrade"
        cost_cur, saving = cost_now("base"), cost_now("base") - rec.cost
        if direction == "downgrade":
            enough = n_readings >= 2 or source in ("typed", "published") or g.all_use_tracked_confirmed
            if trend and trend["state"] == "rising":
                why_stay, waiting = trend["note"], True
            elif weeks_hit >= 2:
                why_stay = (f"This group reached its limit in {weeks_hit} of the last {LOOKBACK_WEEKS} weeks, so a smaller plan is not safe.")
            elif not enough:
                why_stay = ("A cheaper plan might fit, but we need two readings from your provider's usage page, or a limit you type, "
                            "before we say so.")
            elif not (_same(choice["low"], rec) and _same(choice["high"], rec)
                      and _fits(scen["low"], rec) and _fits(scen["high"], rec)):
                why_stay = ("A cheaper plan fits only if the real allowance is on the bigger side. We cannot tell which, so we do not advise it.")
            elif saving < max(MIN_SAVING_USD, MIN_SAVING_SHARE * cost_cur):
                why_stay = "The saving would be small, so it is not worth the change."
        elif rec.cost <= cost_cur and saving < max(MIN_SAVING_USD, MIN_SAVING_SHARE * cost_cur):
            why_stay = "The change would not pay off enough to be worth it."
        if why_stay:
            direction = "stay"

    final = rec if direction != "stay" else cur_c

    # Money, as a range over the three allowance guesses: the same recommended plan priced under each guess.
    sav = {}
    for k in ("low", "base", "high"):
        if direction == "stay":
            sav[k] = 0.0
            continue
        same = next((x for x in scen[k] if _cname(x) == _cname(rec)), None)
        sav[k] = cost_now(k) - (same.cost if same is not None else rec.cost)
    lo, hi = min(sav.values()), max(sav.values())

    # Confidence (02 section 4.4).
    level = 2
    conf_why: list[str] = []
    if len(u_all) < LOOKBACK_WEEKS:
        level -= 1
        conf_why.append(f"we have only {len(u_all)} full weeks of use, not {LOOKBACK_WEEKS}")
    if source in ("typed", "readings") and n_readings < 2:
        level -= 1
        conf_why.append("the plan allowance rests on one typed number or one reading, not two readings")
    if g.contributors / max(seats, 1) < COVERAGE_OK:
        level -= 1
        conf_why.append("fewer than 6 in 10 paid seats have recorded use")
    if not (_same(choice["low"], choice["base"]) and _same(choice["high"], choice["base"])):
        level -= 1
        conf_why.append("the best plan changes if the real allowance is smaller or bigger than we assumed")
    if typed_off:
        level -= 1
        conf_why.append("the extra usage you typed differs from what the recorded use suggests")
    level = max(level, 0)

    # Growth what-if.
    growth = _growth(g, catalog, final, u, r_base, seats)

    in_headline = level >= 1
    fcost = final.cost if direction != "stay" else cost_now("base")
    base.state = ADVICE if direction != "stay" else STAY
    base.direction = direction
    base.recommended_plan = _cname(final)
    base.fit_status = final.status
    base.cost_now = _round(cost_now("base"))
    base.cost_recommended = _round(fcost)
    base.saving_low, base.saving_base, base.saving_high = _round(lo), _round(sav["base"]), _round(hi)
    base.confidence = CONFIDENCE[level]
    base.headroom = _round(max(0.0, 1 - final.peak)) if final.plan is not None else None
    ov = (_overflow(u, final.allowance, seats, g.extra_price_vs_list) if final.plan is not None else 0.0)
    base.overflow_cost_month = _round(ov)
    base.overflow_cost_now = _round(g.extra_usage_usd_month if g.extra_usage_usd_month is not None else est_extra)
    base.api_equivalent_month = _round(api_month)
    base.weekly_usd_mean = _round(mean(u_all))
    base.weekly_usd_per_person = _round(mean_u)
    base.weekly_tokens_mean = _round(mean(toks)) if toks else None
    base.fit_avg, base.fit_peak, base.fit_heavy = ((_round(final.avg), _round(final.peak), _round(final.heavy))
                                                   if final.plan is not None else (None, None, None))
    base.growth = growth
    base.depends_on_unseen = direction == "downgrade"
    base.in_headline = in_headline and direction != "stay"
    if base.depends_on_unseen:
        base.labels.append(LABEL_UNSEEN)
    base.reasons = _reasons(base, g, cur_c, why_stay, mean_u, peak_u)
    base.sentence = recommendation_sentence(base, g, why_stay, cur_c)
    base.trend = trend
    if trend and trend["state"] == "rising" and not waiting:
        base.reasons = (base.reasons + [trend["note"]])[:3] if direction == "stay" else base.reasons
    right = direction == "stay" and not why_stay
    base.verdict = "wait" if waiting else "change" if direction != "stay" else "keep"
    base.verdict_text = _verdict_text(base, right, waiting, why_stay)
    base.next_best = _next_best(scen["base"], final, final.cost)
    base.breakdown = _breakdown(base, g, cur_c, c, seats, mean_u, weeks_hit, conf_why, source)
    return base


def _verdict_text(a: GroupAdvice, right: bool, waiting: bool, why_stay: str | None) -> str:
    if waiting:
        return f"Wait: use is rising. Check again in 2 weeks before moving {a.current_plan} to a smaller plan."
    if a.direction == "stay":
        if right:
            return f"Keep {a.current_plan}. It is already the right plan for this group."
        return f"Keep {a.current_plan} for now. {why_stay}" if why_stay else f"Keep {a.current_plan} for now."
    if a.direction == "downgrade":
        return f"Move to {a.recommended_plan}: a smaller plan fits."
    return f"Move to {a.recommended_plan}: {a.current_plan} is too small for this group."


def _fit_words(c: _Cand) -> str:
    if c.plan is None:
        return "no seat limits, you pay for each use"
    if c.status == "fits":
        return "fits this group"
    if c.status == "tight":
        return "would be tight for this group"
    return "is probably too small, so extra usage is likely"


def _next_best(cands: list[_Cand], final: _Cand, final_cost: float) -> dict[str, Any] | None:
    """The best other plan under the same arithmetic, and the monthly cost difference against the advised one."""
    alt = _choose([c for c in cands if _cname(c) != _cname(final)])
    if alt is None:
        return None
    diff = alt.cost - final_cost
    cmp = (f"about {money(diff)} a month more than {_cname(final)}" if diff > 0.5 else
           f"about {money(diff)} a month less than {_cname(final)}" if diff < -0.5 else f"about the same as {_cname(final)}")
    return {"plan": _cname(alt), "cost_month": _round(alt.cost), "difference_month": _round(diff), "fit_status": alt.status,
            "text": f"Next best: {_cname(alt)}. It {_fit_words(alt)}, at about {money(alt.cost)} a month, {cmp}. Estimate."}


def _breakdown(a: GroupAdvice, g: GroupInput, cur: _Cand, people: int, seats: int, mean_u: float, weeks_hit: int,
               conf_why: list[str], source: str) -> dict[str, Any]:
    """The plain numbers behind one piece of advice. Group totals only: nobody's own figure is in here."""
    n = a.weeks_observed
    lines = [
        f"{people} {'person' if people == 1 else 'people'} used AI here, on {seats} paid {a.current_plan} seat{'s' if seats != 1 else ''}.",
        f"A typical person used about {money(mean_u)} a week at list price. One {a.current_plan} seat covers about {money(cur.allowance)} a week, "
        f"so a typical week is about {pct(cur.avg)} percent of the allowance (the busiest week about {pct(cur.peak)} percent).",
        (f"The group reached its allowance in {weeks_hit} of the last {n} weeks." if weeks_hit else
         f"The group did not reach its allowance in any of the last {n} weeks."),
    ]
    if a.direction in ("downgrade", "upgrade") and a.saving_base is not None:
        word = "save" if (a.saving_base or 0) >= 0 else "cost"
        lo, hi = sorted((a.saving_low or 0.0, a.saving_high or 0.0))
        if (a.saving_base or 0) < 0:
            lo, hi = -hi, -lo
        spread = f", between {money(lo)} and {money(hi)}" if money(lo) != money(hi) else ""  # never "between $5 and $5"
        lines.append(f"Moving would {word} about {money(abs(a.saving_base))} a month{spread}.")
    elif a.direction == "stay":
        lines.append("Staying costs the same as today, so there is nothing to save by moving.")
    lines.append(f"Confidence: {a.confidence}" + (f", because {'; '.join(conf_why)}." if conf_why else ", all the checks agree."))
    lines.append("Estimate: " + {"readings": "the allowance comes from your readings.", "typed": "the allowance is the one you typed.",
                                  "published": "the allowance is the one the provider publishes."}.get(source, "the allowance is a guess.")
                 + " Work outside the apps we record is not counted.")
    return {"people": people, "seats": seats, "weekly_use_per_person_usd": _round(mean_u), "allowance_per_seat_week_usd": _round(cur.allowance),
            "typical_share_of_allowance": _round(cur.avg), "busiest_share_of_allowance": _round(cur.peak), "weeks_hit_limit": weeks_hit,
            "weeks_observed": n, "saving_low_usd": a.saving_low, "saving_base_usd": a.saving_base, "saving_high_usd": a.saving_high,
            "confidence": a.confidence, "confidence_notes": conf_why, "lines": lines, "label": LABEL_ESTIMATE}


def _fits(cands: list[_Cand], rec: _Cand) -> bool:
    c = next((x for x in cands if _cname(x) == _cname(rec)), None)
    return c is not None and c.status == "fits"


def _growth(g: GroupInput, catalog: list[Plan], final: _Cand, u: list[float], r_base: float | None, seats: int) -> dict[str, Any]:
    f = 1 + g.growth_pct / 100
    ug = [x * f for x in u]
    out: dict[str, Any] = {"growth_pct": g.growth_pct}
    if final.plan is None:
        out.update(status="fits", next_plan=None, cost_change_month=_round((f - 1) * final.cost), heavy_share=None)
        return out
    st, _a, _p, heavy = _status(ug, final.allowance, g.skew_k)
    cost_g = _cost(final.plan, seats, ug, final.allowance, g.extra_price_vs_list)
    if st == "fits":
        out.update(status="tight" if heavy >= GROWTH_TIGHT else "fits", next_plan=None, heavy_share=_round(heavy))
        out["cost_change_month"] = _round(cost_g - final.cost)
        return out
    nxt = [c for c in _candidates(g, catalog, ug, r_base, 0.0) if c.plan is not None and c.allowance > final.allowance
           and c.status in ("fits", "tight")]
    pick = min(nxt, key=lambda c: c.cost) if nxt else None
    out.update(status="needs_bigger" if pick else "needs_more", next_plan=pick.plan.name if pick else None, heavy_share=_round(heavy))
    out["cost_change_month"] = _round((pick.cost if pick else cost_g) - final.cost)
    return out


# ---------------------------------------------------------------- the whole company

def advise(groups: list[GroupInput], catalog: list[Plan]) -> tuple[list[GroupAdvice], RollUp]:
    results = [advise_group(g, catalog) for g in groups]
    return results, roll_up(results)


def roll_up(results: list[GroupAdvice]) -> RollUp:
    r = RollUp()
    for a in results:
        if a.state == HIDDEN:
            r.groups_hidden += 1
            continue
        if a.cost_now is None:
            r.groups_unknown += 1
            continue
        r.groups_advised += 1
        if a.verdict == "wait":
            r.groups_wait += 1
        elif a.direction in ("downgrade", "upgrade"):
            r.groups_change += 1
        else:
            r.groups_keep += 1
        if a.direction == "stay" or a.direction is None:
            r.cost_now += a.cost_now
            r.cost_recommended += a.cost_now
            continue
        if not a.in_headline:
            r.cost_now += a.cost_now
            r.cost_recommended += a.cost_now
            r.possible_groups += 1
            r.possible_saving += max(a.saving_base or 0.0, 0.0)
            continue
        r.cost_now += a.cost_now
        r.cost_recommended += a.cost_recommended
        r.saving_base += a.saving_base
        r.saving_low += a.saving_low
        r.saving_high += a.saving_high
        if a.direction == "downgrade":
            r.saving_from_downgrades += a.saving_base
            r.depends_on_unseen += a.saving_base
        else:
            r.saving_from_upgrades += a.saving_base
        if a.saving_base < 0:
            r.extra_cost_for_groups_needing_more += -a.saving_base
    for f in ("cost_now", "cost_recommended", "saving_base", "saving_low", "saving_high", "saving_from_downgrades", "saving_from_upgrades",
              "extra_cost_for_groups_needing_more", "possible_saving", "depends_on_unseen"):
        setattr(r, f, round(getattr(r, f), 2))
    r.sentence = rollup_sentence(r)
    return r


# ---------------------------------------------------------------- wording (plain everyday words)

ESTIMATE_TAIL = ("Work done outside the apps we record, such as on the chat website, is not counted. Check the usage page on the "
                 "provider's site before you change anything.")


def estimate_line(a: GroupAdvice | None = None) -> str:
    used = {"readings": "your readings", "published": "the limit the provider publishes"}.get(a.allowance_source if a else "", "the limit you gave us")
    if a is not None and a.allowance_source == "published":
        return f"Estimate, from {used}. {ESTIMATE_TAIL}"
    return f"Estimate: the provider does not publish its limits, so we used {used}. {ESTIMATE_TAIL}"


def money(x: float) -> str:
    """Whole dollars, in tens once above $100 (a guess should not look exact)."""
    v = abs(x)
    v = int(v / 10 + 0.5) * 10 if v >= 100 else int(v + 0.5)
    return f"${int(v):,}"


def pct(x: float) -> str:
    """Percent to the nearest 5, as words."""
    v = int(round(x * 100 / 5)) * 5
    return "under 5" if v < 5 else str(v)


def _growth_phrase(a: GroupAdvice, plan: str) -> str:
    gr = a.growth or {}
    g = float(gr.get("growth_pct", 25))
    by = "by a quarter" if g == 25 else f"by {g:g} percent"
    st = gr.get("status")
    if st == "fits":
        return f"If use grows {by}, {plan} still fits."
    if st == "tight":
        h = gr.get("heavy_share")
        extra = f" (about {pct(h)} percent for the heaviest person)" if h else ""
        return f"If use grows {by}, it gets tight{extra}."
    if st == "needs_bigger":
        return f"If use grows {by}, you would need {gr.get('next_plan')}."
    return f"If use grows {by}, you would need more than {plan}."


def _hidden_sentence(g: GroupInput) -> str:
    if g.recent_membership_change and g.visible:
        return (f"{g.name}: no advice for now. Someone joined or left in the last 7 days, so we wait before showing anything. "
                "You can still try plans by hand.")
    return (f"{g.name}: no advice for this group. Fewer than {MIN_GROUP} people used AI here, so we show nothing about it. "
            "You can still try plans by hand.")


def _confidence_line(a: GroupAdvice) -> str:
    return f"Confidence: {a.confidence}."


def _reasons(a: GroupAdvice, g: GroupInput, cur: _Cand, why_stay: str | None, mean_u: float, peak_u: float) -> list[str]:
    out: list[str] = []
    if why_stay:
        out.append(why_stay)
    if a.direction == "downgrade":
        out.append(f"In your busiest week the average person used about {pct(a.fit_peak or 0)} percent of a {a.recommended_plan} allowance.")
        out.append(f"{LABEL_UNSEEN.capitalize()}: work outside the apps we record is not counted.")
    elif a.direction == "upgrade":
        out.append(f"{a.current_plan} is too small for this group's busiest weeks, so you are likely paying for extra usage.")
    elif a.direction == "stay" and not why_stay:
        out.append(f"{a.current_plan} looks about right for this group.")
    return out[:3]


def recommendation_sentence(a: GroupAdvice, g: GroupInput, why_stay: str | None, cur: _Cand) -> str:
    EST = estimate_line(a)
    n, head = a.weeks_observed, f"{g.name}: {g.contributors} people."
    wk, pp = a.weekly_usd_mean or 0.0, a.weekly_usd_per_person or 0.0
    now_p, rec_p = a.current_plan, a.recommended_plan
    use = f"Your last {n} weeks of recorded use were worth about {money(wk)} a week at list price, or {money(pp)} a week per person."
    if a.direction == "stay":
        if why_stay:
            return f"{head} Stay on {now_p} for now. {why_stay} {EST}"
        return (f"{head} {use} {now_p} looks about right: in your busiest week the average person used about "
                f"{pct(cur.peak)} percent of its allowance. {_growth_phrase(a, now_p)} {_confidence_line(a)} {EST}")
    sav = a.saving_base or 0.0
    lo, hi = a.saving_low or 0.0, a.saving_high or 0.0
    if a.direction == "downgrade":
        room = "with plenty of room" if (a.fit_peak or 1) <= 0.5 else "with some room"
        if rec_p == PAY_PER_TOKEN:
            return (f"{head} {use} Paying per token would cost about {money(a.cost_recommended or 0)} a month for the same use, instead of "
                    f"{money(a.cost_now or 0)} on {now_p}. That would save about {money(sav)} a month. {_confidence_line(a)} "
                    f"Part of this {LABEL_UNSEEN}. {EST}")
        fit = (f"{rec_p} fits that {room}: in your busiest week the average person used about {pct(a.fit_peak or 0)} percent of a {rec_p} "
               f"allowance, and the heaviest person we would expect about {pct(a.fit_heavy or 0)} percent.")
        spread = (f" (between {money(lo)} and {money(hi)}, depending on how big a {rec_p} allowance really is)"
                  if money(lo) != money(hi) else "")
        move = f"Moving from {now_p} to {rec_p} would save about {money(sav)} a month{spread}."
        api = a.api_equivalent_month or 0.0
        keep = (f" Paying per token would cost about {money(api)} a month for the same use, so seats still make sense."
                if api > (a.cost_recommended or 0) else "")
        return f"{head} {use} {fit} {move}{keep} {_growth_phrase(a, rec_p)} {_confidence_line(a)} {EST}"
    # upgrade
    ratio = (mean(g.weekly_usd[-LOOKBACK_WEEKS:]) / max(g.contributors, 1)) / cur.allowance if cur.allowance else 0.0
    times = "about twice" if round(ratio * 2) / 2 == 2 else f"about {round(ratio * 2) / 2:g} times"
    over = ""
    if (a.overflow_cost_now or 0) > 0:
        fees = (g.current_plan.fee_usd_month or 0) * _billed(g.current_plan, g.seats)
        over = (f" You are paying for the overflow as extra usage, about {money(a.overflow_cost_now or 0)} a month on top of "
                f"{money(fees)} in fees.")
    diff = (f"That is about {money(sav)} a month less than today" if sav >= 0 else f"That is about {money(sav)} a month more than today")
    return (f"{head} This team used about {money(wk)} a week at list price, {money(pp)} a week per person: {times} what one {now_p} "
            f"allowance covers.{over} A bigger plan ({rec_p}) would cover your busiest week at about {pct(a.fit_peak or 0)} percent of the "
            f"allowance and the heaviest person at about {pct(a.fit_heavy or 0)} percent, for {money(a.cost_recommended or 0)} a month in "
            f"total. {diff}, and people would stop running into limits. {_growth_phrase(a, rec_p)} {_confidence_line(a)} {EST}")


def rollup_sentence(r: RollUp) -> str:
    if r.groups_advised == 0:
        return "No advice yet. Add your plans and give us a few weeks of use."
    parts = []
    if r.saving_base >= 0:
        spread = f" (between {money(r.saving_low)} and {money(r.saving_high)})" if money(r.saving_low) != money(r.saving_high) else ""
        parts.append(f"If you apply every medium or better suggestion, you would save about {money(r.saving_base)} a month{spread}.")
    else:
        parts.append(f"If you apply every medium or better suggestion, you would pay about {money(r.saving_base)} a month more.")
    if r.extra_cost_for_groups_needing_more:
        parts.append(f"Groups that need a bigger plan would cost about {money(r.extra_cost_for_groups_needing_more)} more.")
    if r.depends_on_unseen:
        parts.append(f"About {money(r.depends_on_unseen)} of that {LABEL_UNSEEN}.")
    if r.possible_groups:
        parts.append(f"Possible, but we are not sure: about {money(r.possible_saving)} more in {r.possible_groups} "
                     f"group{'s' if r.possible_groups != 1 else ''}.")
    if r.groups_hidden:
        parts.append(f"Some groups are hidden because fewer than {MIN_GROUP} people used AI there.")
    parts.append(f"{LABEL_ESTIMATE}.")
    return " ".join(parts)
