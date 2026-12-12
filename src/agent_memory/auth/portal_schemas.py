"""Every request and response shape of the company portal: the CONTRACT FREEZE (docs/company_portal/06_master_plan.md section 4).

Written once, by the foundation lane. Routes not built yet answer 501 "This part is not built yet", so the frontend can build against
these shapes now. Later lanes fill the routes and may edit ONLY the classes in their own marked section, never another lane's.

Hard rules that every model here follows:
- No field carries one person's usage, a user id, an email, a seat project id, prompt text or answer text. A person appears only in the
  routes that return their own data (me/*) or the people list (names, never usage).
- Figures come from the one disclosure function. A group whose figures are hidden carries a `status` and a plain `reason`, never numbers
  and never an exact head count; the only sizes are the bands "fewer than 5" / "5 or more" / "25 or more" (`band`).
- Words are the glossary's: "group", "company layout", "plan", "heads-up". Never "node".

Sections: SHARED, TREE (lane 1A, built), ANALYTICS (2A), ADVISOR AND ACCOUNTS (2B), PRIVACY MODE (2A), MANAGERS (2E),
INVITES AND JOIN (2D), DEMO (2C).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from fastapi import HTTPException
from pydantic import Field

from ..schemas import Model

NOT_BUILT = "This part is not built yet."


def not_built() -> None:
    """The body of every stub route: a plain 501 until the lane that owns the route fills it in."""
    raise HTTPException(501, NOT_BUILT)

# ------------------------------------------------------------------------------------------------------------------------------
# SHARED
# ------------------------------------------------------------------------------------------------------------------------------
PublishStatus = Literal["shown", "hidden_few", "hidden_dominant", "hidden_hold", "rolled_up", "unknown"]
Band = Literal["fewer_than_min", "min_or_more", "25_or_more"]
Confidence = Literal["high", "medium", "low"]


class NotBuilt(Model):
    detail: str = Field(default=NOT_BUILT, description="Plain words: this route exists in the contract but is not built yet")


class Figures(Model):
    """Numbers for one group and period. Only present when the group's status is shown."""

    calls: int
    tokens: int
    cost_usd: float = Field(description="At list price, not an invoice")


class SeriesPoint(Model):
    start: date = Field(description="First day of the day or fixed calendar week this point covers")
    calls: int
    tokens: int
    cost_usd: float


class Published(Model):
    """What a group's numbers are allowed to show. Hidden groups carry a reason and no figures."""

    status: PublishStatus
    reason: str | None = Field(default=None, description="Plain words for why figures are hidden; null when shown")
    band: Band | None = Field(default=None, description="Never an exact head count")
    includes_small_groups: bool = Field(default=False, description="This total also contains small groups not listed on their own")
    figures: Figures | None = None
    series: list[SeriesPoint] = []


# ------------------------------------------------------------------------------------------------------------------------------
# TREE (lane 1A, built)
# ------------------------------------------------------------------------------------------------------------------------------
class TreeCaps(Model):
    max_depth: int = Field(description="How many groups deep the company layout may go")
    max_inside_one_group: int
    max_groups: int


class TreeNodeOut(Model):
    group_id: uuid.UUID
    parent_id: uuid.UUID | None = Field(description="null = directly under the company. A manager never sees the id of the group above their own")
    name: str
    kind: str | None = Field(description="A label: Department, Team, Project, Role, Client or the admin's own word")
    depth: int = Field(description="1 = directly under the company")
    position: int
    plan_name: str | None = Field(description="The plan label the admin typed for this group")
    status: PublishStatus = Field(description="unknown until the figures route is built; never a head count")


class TreeOut(Model):
    groups: list[TreeNodeOut]
    caps: TreeCaps
    your_group_id: uuid.UUID | None = Field(description="Set for a manager: the one group (and the groups inside it) they can see")
    can_edit: bool
    note: str = Field(description="History follows the company layout as it is now")


class GroupCreate(Model):
    name: str = Field(min_length=1, max_length=60)
    kind: str | None = Field(default=None, max_length=40)
    parent_id: uuid.UUID | None = Field(default=None, description="null = directly under the company")
    plan_name: str | None = Field(default=None, max_length=80)


class GroupPatch(Model):
    """Rename, change the kind, or move. Send parent_id (null = move to the top) only to move."""

    name: str | None = Field(default=None, min_length=1, max_length=60)
    kind: str | None = Field(default=None, max_length=40)
    parent_id: uuid.UUID | None = None
    position: int | None = Field(default=None, ge=0)


class TreeBulkGroup(Model):
    ref: str = Field(min_length=1, max_length=40, description="Your own label for this new group, used by later rows to sit inside it")
    name: str = Field(min_length=1, max_length=60)
    kind: str | None = Field(default=None, max_length=40)
    parent_ref: str | None = Field(default=None, description="The ref of an earlier row to sit inside; null = use parent_id or the top")
    parent_id: uuid.UUID | None = Field(default=None, description="An existing group to sit inside (when parent_ref is empty)")


class TreeBulkIn(Model):
    groups: list[TreeBulkGroup] = Field(min_length=1, max_length=500)


class TreeBulkOut(Model):
    created: dict[str, uuid.UUID] = Field(description="ref -> the new group's id")
    groups: list[TreeNodeOut]


class GroupPlanPut(Model):
    seat_group_id: uuid.UUID | None = None
    account_id: uuid.UUID
    seats: int = Field(ge=0)


# ------------------------------------------------------------------------------------------------------------------------------
# ANALYTICS (lane 2A)
# ------------------------------------------------------------------------------------------------------------------------------
Period = Literal["7d", "30d", "90d", "this_month", "last_month"]


class TrendPoint(Model):
    day: date
    spend_usd: float
    calls: int


class GroupTrend(Model):
    """The last 14 complete days for a group the engine shows, and whether recent use jumped above the group's own usual. Sums only."""

    points: list[TrendPoint] = []
    spike: bool = Field(default=False, description="Use in the last 3 days is at least twice this group's usual and over $10 a day")
    note: str | None = Field(default=None, description="The spike in plain words; null when there is none")


class ChildSummary(Model):
    group_id: uuid.UUID
    name: str
    published: Published
    trend: GroupTrend | None = Field(default=None, description="Only for a group whose figures are shown")


class ModelShare(Model):
    model: str
    share_of_calls: float
    share_of_cost: float


class GroupAnalyticsOut(Model):
    group_id: uuid.UUID
    name: str
    period: str
    published: Published
    models: list[ModelShare] = []
    children: list[ChildSummary] = []
    other_small_groups: Published | None = Field(default=None, description="The merged row for small groups, so totals reconcile")
    limit_status: str | None = Field(default=None, description="Lasts, At risk, Used up or Not stated")
    plan_fit: str | None = None
    trend: GroupTrend | None = Field(default=None, description="Daily use for the last 14 days, only when the figures are shown")
    explain: str = Field(default="", description="One plain sentence about what this page's numbers are")


class HomeTile(Model):
    key: str
    label: str
    value: float | None
    explain: str
    low: float | None = Field(default=None, description="The low end of a range (the saving tile)")
    high: float | None = Field(default=None, description="The high end of a range (the saving tile)")
    tag: str | None = Field(default=None, description="A short label such as Estimate")
    note: str | None = Field(default=None, description="A plain note under the figure")
    text: str | None = Field(default=None, description="Shown instead of a figure when there is none, in plain words")
    depends_on_unseen: float | None = Field(default=None, description="The part of a saving that depends on use we cannot see (the saving tile)")


class HomeOut(Model):
    period: str
    tiles: list[HomeTile]
    by_group: list[ChildSummary] = Field(description="Stacked series by top-level group")
    next_steps: list[str] = []
    alert_count: int = 0
    groups_note: str | None = Field(default=None, description="Plain words when no people or projects are in groups yet, so the by-group part has nothing to show")


class BreakdownRow(Model):
    key: str
    label: str
    published: Published


class BreakdownOut(Model):
    by: Literal["team", "department", "role", "account"]
    period: str
    rows: list[BreakdownRow]
    other_small_groups: Published | None = None
    not_linked_to_an_account: Published | None = None
    note: str = ""


class ModelMixRow(Model):
    group_id: uuid.UUID
    group_name: str
    status: PublishStatus
    models: list[ModelShare] = []
    nudge: str | None = Field(default=None, description="A suggestion with the two facts it used")


class ModelMixOut(Model):
    period: str
    rows: list[ModelMixRow]


class MyUsageOut(Model):
    """Your own usage only. Taken from your sign-in; there is no way to ask for anyone else's."""

    period: str
    series: list[SeriesPoint]
    models: list[ModelShare]
    tips: list[str] = []
    group_average_band: str | None = Field(default=None, description="Only when your group shows its numbers")


class PortalAlert(Model):
    kind: str
    group_id: uuid.UUID | None
    message: str
    at: datetime
    title: str | None = Field(default=None, description="The heads-up in a few plain words")
    why: str | None = Field(default=None, description="One line on why it is raised")
    group_name: str | None = Field(default=None, description="The group it is about (only a group that may be shown)")
    severity: str | None = Field(default=None, description="act: worth doing something soon; look: worth a look")


class SnoozedAlert(Model):
    kind: str
    kind_label: str
    group_id: uuid.UUID | None
    group_name: str | None = Field(default=None, description="The group it is about, when there is one")
    until: datetime = Field(description="It comes back after this time")


class MutedKind(Model):
    kind: str
    kind_label: str


class AlertsOut(Model):
    alerts: list[PortalAlert]
    open_count: int = Field(default=0, description="How many heads-ups are open right now (snoozed, muted and switched-off ones are not counted)")
    snoozed: list[SnoozedAlert] = Field(default=[], description="Heads-ups put to sleep for a day or a week; they come back by themselves")
    muted_kinds: list[MutedKind] = Field(default=[], description="Kinds of heads-up the company muted until someone un-mutes them")
    can_manage: bool = Field(default=False, description="True for owners and admins: they may snooze, mute and un-mute")


class NotifyKind(Model):
    kind: str
    label: str
    help: str = Field(description="One plain line on when this heads-up appears")
    on: bool


class NotificationsOut(Model):
    kinds: list[NotifyKind] = Field(description="Every kind of heads-up, and whether it is switched on for the company")
    digest: Literal["off", "daily", "weekly"] = Field(description="A summary of open heads-ups, shown in the app. Nothing is emailed")
    where: str = Field(description="Plain words on where heads-ups show up")
    can_edit: bool = Field(default=False, description="True for owners and admins")


class NotificationsPut(Model):
    kinds: dict[str, bool] | None = Field(default=None, description="Switch heads-up kinds on or off by kind name; kinds left out do not change")
    digest: Literal["off", "daily", "weekly"] | None = None


class SnoozeIn(Model):
    kind: str = Field(min_length=1, max_length=40, pattern=r"^[a-z][a-z0-9_]*$")
    group_id: uuid.UUID | None = Field(default=None, description="The group the heads-up is about; leave out for a company-wide one")
    days: Literal[1, 7] = Field(default=1, description="Sleep for 1 day or 7 days")


class MuteIn(Model):
    kind: str = Field(min_length=1, max_length=40, pattern=r"^[a-z][a-z0-9_]*$")


class UnmuteIn(Model):
    kind: str = Field(min_length=1, max_length=40, pattern=r"^[a-z][a-z0-9_]*$")
    group_id: uuid.UUID | None = Field(default=None, description="With a group: wake that one snoozed heads-up. Without: un-mute the whole kind and wake its snoozed ones")


# ------------------------------------------------------------------------------------------------------------------------------
# ADVISOR AND ACCOUNTS (lane 2B)
# ------------------------------------------------------------------------------------------------------------------------------
class PlanRow(Model):
    plan_id: uuid.UUID
    plan_key: str
    provider: str
    name: str
    seat_kind: str
    fee_usd_month: float | None = Field(description="null = not checked by us: type the price")
    fee_note: str | None
    allowance_source: Literal["published", "typed", "calibrated", "unknown"]
    source_label: str | None
    source_url: str | None
    as_of: date | None
    label: str | None
    is_default: bool = Field(description="true = our dated default row; false = this company's own")


class PlanCatalogOut(Model):
    plans: list[PlanRow]
    note: str = Field(default="Prices are as of the date shown. Check the provider's page before you buy.")


class PlanCatalogPut(Model):
    plan_key: str = Field(min_length=1, max_length=60)
    provider: str = Field(min_length=1, max_length=60)
    name: str = Field(min_length=1, max_length=80)
    seat_kind: Literal["individual", "team_standard", "team_premium", "enterprise", "api"]
    fee_usd_month: float | None = Field(default=None, ge=0)
    fee_note: str | None = None
    allowance_usd_week: float | None = Field(default=None, ge=0)


class AccountIn(Model):
    name: str = Field(min_length=1, max_length=80)
    provider: str = Field(min_length=1, max_length=60)
    kind: Literal["api_key", "seat_group", "other"]
    plan_id: uuid.UUID | None = None
    seats: int | None = Field(default=None, ge=0)
    fee_usd_month_override: float | None = Field(default=None, ge=0)
    billing_cadence: Literal["monthly", "annual"] = "monthly"
    renewal_date: date | None = None
    home_group_id: uuid.UUID | None = None


class AccountPatch(Model):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    plan_id: uuid.UUID | None = None
    seats: int | None = Field(default=None, ge=0)
    fee_usd_month_override: float | None = Field(default=None, ge=0)
    billing_cadence: Literal["monthly", "annual"] | None = None
    renewal_date: date | None = None
    home_group_id: uuid.UUID | None = None


class SeatGroupRow(Model):
    seat_group_id: uuid.UUID
    group_id: uuid.UUID
    seats: int = Field(description="A number you typed; never tied to named people")
    effective_from: date
    effective_to: date | None


class AccountOut(Model):
    account_id: uuid.UUID
    name: str
    provider: str
    kind: str
    plan_id: uuid.UUID | None
    seats: int | None
    fee_usd_month_override: float | None
    billing_cadence: str
    renewal_date: date | None
    home_group_id: uuid.UUID | None
    archived: bool
    seat_groups: list[SeatGroupRow] = []


class AccountNodesPut(Model):
    seat_groups: list[GroupPlanPut]


class AdvisorBreakdown(Model):
    """The plain numbers behind one piece of advice. Group totals only; always an estimate."""
    people: int
    seats: int
    weekly_use_per_person_usd: float
    allowance_per_seat_week_usd: float
    typical_share_of_allowance: float = Field(description="0 to 1 and more: a typical week against the plan's allowance")
    busiest_share_of_allowance: float
    weeks_hit_limit: int = Field(description="Weeks (of the ones looked at) the group reached its allowance")
    weeks_observed: int
    saving_low_usd: float | None = None
    saving_base_usd: float | None = None
    saving_high_usd: float | None = None
    confidence: Confidence | None = None
    confidence_notes: list[str] = []
    lines: list[str] = Field(default=[], description="The same breakdown in plain words")
    label: str = "Estimate"


class NextBestPlan(Model):
    plan: str
    cost_month_usd: float
    difference_month_usd: float = Field(description="Positive: costs more per month than the advised plan")
    fit_status: str = Field(description="fits, tight or extra_usage")
    text: str


class TrendCheck(Model):
    state: str = Field(description="rising or steady")
    which: str | None = Field(default=None, description="3_days or 2_weeks when rising")
    recent_daily_usd: float | None = None
    usual_daily_usd: float | None = None
    ratio: float | None = None
    recheck_in_days: int | None = None
    note: str | None = None


class AdvisorSummary(Model):
    """The company in one glance: what moving could save per month, and how many groups to change."""
    saving_low_usd: float
    saving_base_usd: float
    saving_high_usd: float
    groups_change: int
    groups_keep: int
    groups_wait: int = Field(description="Use is rising: check again in 2 weeks")
    groups_hidden: int
    groups_unknown: int = Field(description="Not enough data, no limit or no price yet")
    sentence: str
    label: str = "Estimate"


class AdvisorRow(Model):
    group_id: uuid.UUID
    group_name: str
    status: PublishStatus
    advice: str | None = Field(default=None, description="Plain words. An estimate")
    cost_now_usd: float | None = None
    cost_then_usd: float | None = None
    saving_low_usd: float | None = None
    saving_base_usd: float | None = None
    saving_high_usd: float | None = None
    confidence: Confidence | None = None
    why: list[str] = []
    verdict: str | None = Field(default=None, description="change, keep or wait")
    verdict_text: str | None = None
    breakdown: AdvisorBreakdown | None = None
    next_best: NextBestPlan | None = None
    trend: TrendCheck | None = None


class AdvisorOut(Model):
    period: str
    rows: list[AdvisorRow]
    summary: AdvisorSummary | None = None
    saving_low_usd: float | None = None
    saving_high_usd: float | None = None
    depends_on_unseen_use_usd: float | None = Field(default=None, description="Part of the saving that rests on use we cannot see")
    label: str = "Estimate"


class WhatIfChoice(Model):
    group_id: uuid.UUID
    plan_id: uuid.UUID
    seats: int | None = Field(default=None, ge=0)


class WhatIfIn(Model):
    choices: list[WhatIfChoice] = Field(max_length=500)


class WhatIfOut(Model):
    cost_now_usd: float | None
    cost_then_usd: float | None
    saving_low_usd: float | None
    saving_high_usd: float | None
    confidence: Confidence | None
    notes: list[str] = []
    label: str = "Estimate"


class ScenarioIn(Model):
    name: str = Field(min_length=1, max_length=80)
    choices: list[WhatIfChoice] = Field(max_length=500)


class ScenarioOut(Model):
    scenario_id: uuid.UUID
    name: str
    choices: list[WhatIfChoice]
    created_at: datetime
    applied: bool = False


class ScenarioApplyOut(Model):
    applied_to: int = Field(description="How many groups' records were updated. Your real plan at the provider is not changed")
    message: str


# ------------------------------------------------------------------------------------------------------------------------------
# PRIVACY MODE (lane 2A)
# ------------------------------------------------------------------------------------------------------------------------------
class PrivacyOut(Model):
    mode: Literal["protected", "small"] = Field(description="Protected groups, or Small company mode")
    min_group: int = Field(description="The smallest group whose numbers show")
    notice_version: str
    reaccept_needed: bool
    activated_at: datetime | None = None
    # added in lane 5A (all optional, so older readers keep working)
    pending_mode: Literal["protected", "small"] | None = Field(default=None, description="The mode waiting for people to accept the new notice")
    pending_min_group: int | None = None
    still_to_accept: int | None = Field(default=None, description="Owner and admin only: how many active members still have to accept. A count, never names")
    grace_days: int = Field(default=0, description="Days the owner lets the wait run before Small company mode starts anyway. 0 means everyone must accept")
    starts_by: datetime | None = Field(default=None, description="The latest day a waiting change starts, when grace days are set")
    explanation: str = Field(default="", description="What the current mode means, in plain words")
    pending_note: str | None = None


class PrivacyPut(Model):
    mode: Literal["protected", "small"]
    min_group: int | None = Field(default=None, ge=3, le=5)
    grace_days: int | None = Field(default=None, ge=0, le=14, description="Optional. 0 means everyone must accept the new notice first")


# ------------------------------------------------------------------------------------------------------------------------------
# MANAGERS (lane 2E)
# ------------------------------------------------------------------------------------------------------------------------------
class ManagerOut(Model):
    user_id: uuid.UUID
    name: str | None
    group_id: uuid.UUID
    group_name: str


class ManagerPut(Model):
    group_id: uuid.UUID


class ManagerIn(Model):
    user_id: uuid.UUID
    group_id: uuid.UUID


# ------------------------------------------------------------------------------------------------------------------------------
# INVITES AND JOIN (lane 2D)
# ------------------------------------------------------------------------------------------------------------------------------
class BulkInviteRow(Model):
    email: str = Field(max_length=254)
    role: Literal["member", "viewer", "admin"] = "member"
    group_id: uuid.UUID | None = None


class BulkInviteIn(Model):
    rows: list[BulkInviteRow] = Field(min_length=1, max_length=200)


class BulkInviteResult(Model):
    row: int = Field(description="The row number in the list you sent, starting at 1")
    result: Literal["invited", "already_invited", "already_member", "bad_email", "not_allowed", "no_such_group", "limit_reached"]
    message: str
    invite_id: uuid.UUID | None = Field(default=None, description="Set when an invite was made (not in a dry run): use it to fetch the link")


class BulkInviteOut(Model):
    dry_run: bool
    results: list[BulkInviteResult]


class InviteLinkOut(Model):
    link: str | None = Field(description="null when this older invite's link can no longer be shown: make a new link")
    expires_at: datetime | None = None


class InviteCheckOut(Model):
    ok: bool
    company_name: str | None = None
    group_name: str | None = None
    message: str


class JoinCodeIn(Model):
    """Leave everything out to make a code for yourself. An admin (or a manager, for their own part) may name another member."""

    user_id: uuid.UUID | None = Field(default=None, description="The member the code is for. Leave out for yourself")
    group_id: uuid.UUID | None = Field(default=None, description="The group their AI calls will count toward. Leave out to keep their current group")


class JoinCodeOut(Model):
    code: str = Field(description="Shown once. Valid for 7 days. One use. Making a new one replaces the old one")
    command: str = Field(description="The one line to paste in a terminal")
    expires_at: datetime


class JoinCheckIn(Model):
    code: str = Field(min_length=4, max_length=32)


class JoinCheckOut(Model):
    """What the terminal shows before the person agrees. Never an email, a user id or a project id."""

    company_name: str
    made_by_name: str | None = None
    for_name: str | None = None
    min_group: int = Field(description="The smallest group size the company shows figures for")


class JoinDevice(Model):
    platform: str | None = Field(default=None, max_length=40)
    tools: list[str] = Field(default_factory=list, max_length=10)


class JoinExchangeIn(Model):
    code: str = Field(min_length=4, max_length=32)
    device: JoinDevice | None = None


class JoinExchangeOut(Model):
    """Returned once, to the terminal that used the code. `key` and `project_key` are the same value (`key` is the frozen name,
    `project_key` is the name the command line reads)."""

    key: str = Field(description="Shown once to the command line, never to an admin")
    group_name: str | None
    consent_text: str
    company_name: str
    person_name: str
    email: str = Field(description="Only to this terminal, for the line 'signed in as ...'")
    project_key: str
    notice_version: str
    privacy_url: str


class ConnectLineOut(Model):
    command: str
    note: str


class OnboardingGroup(Model):
    group_id: uuid.UUID
    group_name: str
    invited: Literal["none", "some", "all"]
    joined: Literal["none", "some", "all"]
    connected: Literal["none", "some", "all"]


class OnboardingOut(Model):
    groups: list[OnboardingGroup]


# ------------------------------------------------------------------------------------------------------------------------------
# DEMO (lane 2C)
# ------------------------------------------------------------------------------------------------------------------------------
class DemoStartOut(Model):
    persona: Literal["admin", "manager", "employee"]
    expires_in_seconds: int
    company_id: uuid.UUID


class DemoCompanyOut(Model):
    company_id: uuid.UUID
    name: str
    persona: Literal["admin", "manager", "employee"]
    banner: str = "SAMPLE DATA. Changes are turned off."
