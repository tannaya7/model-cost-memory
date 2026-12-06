import type { TrendPoints } from "../shared/TrendSpark";
/** Shapes of the company portal's answers, written by hand from the plan (section 4).
 *  A later step regenerates these from the contract. Rules every answer follows:
 *  - A group is either shown with its numbers or hidden with a reason, never both.
 *  - A hidden group never carries a head count or a figure.
 *  - Nothing here names a person. */

export type PortalRole = "owner" | "admin" | "manager" | "viewer" | "employee";
export type Period = "7d" | "30d" | "90d" | "this_month" | "last_month";

/** Either the numbers, or the plain reason they are not shown. */
export type Hidable<T> = (T & { status: "shown" }) | { status: "hidden"; reason: string };
export type GroupRef = { id: string; name: string };

// ---- GET /v1/organisations/{id}/home?period= -------------------------------------------------
export type SpendTile = { usd: number | null; includes_personal_usd: number | null; text?: string };
export type VsPreviousTile = { state: "ok"; pct: number } | { state: "no_earlier" };
export type SavingTile =
  | { state: "found"; low_usd: number; high_usd: number; depends_on_unseen_usd: number; per: "month"; tag?: string }
  | { state: "none"; text?: string };
export type CallsTile = { count: number | null; priced_share: number | null; text?: string };

export type SeriesGroup = { key: string; name: string };
export type SeriesPoint = { date: string; values: Record<string, number> };
export type SpendSeries = {
  granularity: "day" | "week";
  /** Up to five groups plus "Other". A hidden group is never a line of its own. */
  groups: SeriesGroup[];
  points: SeriesPoint[];
};

export type BiggestGroupShown = GroupRef & { spend_usd: number; share: number; includes_smaller_groups: boolean; spike_note?: string | null; trend?: TrendPoints | null };
export type BiggestGroup = GroupRef & Hidable<Omit<BiggestGroupShown, "id" | "name">>;

export type NextStepKind = "invites_not_joined" | "plan_too_small" | "plan_too_big" | "no_cap" | "group_not_connected" | "notice_not_read";
export type NextStep = { id: string; kind: NextStepKind; text: string; action_label: string; to: string }; // an empty label means no button

export type AlertKind = "limit_near" | "spend_jump" | "model_retiring" | "group_not_connected" | "quality_drop";
export type AlertLine = { id: string; kind: AlertKind; text: string; to: string };

export type HomeResponse = {
  company_name: string;
  period: Period;
  /** "empty" means no AI call has arrived yet. */
  state: "ok" | "empty";
  data_through: string | null;
  groups_note?: string | null;
  tiles: { spend: SpendTile; vs_previous: VsPreviousTile; saving: SavingTile; calls: CallsTile };
  series: SpendSeries;
  biggest_groups: BiggestGroup[];
  /** Present only when the merged small groups hold 5 or more people. */
  smaller_groups_usd: number | null;
  next_steps: NextStep[];
  alerts: { open_count: number; items: AlertLine[] };
  models_in_use: number | null;
  /** Names of groups that have not made a call yet (the yellow strip). */
  not_started_groups: string[];
};

// ---- Tree and group figures ------------------------------------------------------------------
export type TreeNode = { id: string; parent_id: string | null; name: string; kind: "company" | "department" | "team" | "project" | "role"; status: "shown" | "hidden"; plan_summary: string | null };
export type TreeResponse = { nodes: TreeNode[] };
export type LimitStatus = "lasts" | "at_risk" | "used_up" | "not_stated";
export type PlanFit = "seems_to_fit" | "bigger_plan" | "cheaper_plan" | "not_enough_data";
export type NodeAnalytics = Hidable<{
  spend_usd: number; calls: number; cost_per_good_answer_usd: number | null; saving_usd: number | null;
  series: SpendSeries; model_mix: Array<{ model: string; share: number }>; limit: LimitStatus; plan_fit: PlanFit;
  children: BiggestGroup[];
}>;

// ---- Breakdown, models, advisor, accounts ----------------------------------------------------
export type BreakdownBy = "team" | "department" | "role" | "account";
export type BreakdownRow = GroupRef & Hidable<{ spend_usd: number; calls: number; share: number; change_pct: number | null; plan_fit: PlanFit }>;
export type BreakdownResponse = { by: BreakdownBy; period: Period; rows: BreakdownRow[]; company_total_usd: number; smaller_groups_usd: number | null };
export type ModelMixRow = GroupRef & Hidable<{ shares: Array<{ model: string; share: number }>; cheaper_model_share: number | null; nudge: { text: string; saving_usd: number } | null }>;
export type ModelMixResponse = { period: Period; rows: ModelMixRow[] };
export type Confidence = "low" | "medium" | "high";
export type AdvisorRow = GroupRef & Hidable<{ plan_name: string; seats: number; usage_class: "heavy" | "medium" | "light"; advice: string; confidence: Confidence; saving_low_usd: number; saving_high_usd: number }>;
export type AdvisorResponse = { period: Period; today_monthly_usd: number; rows: AdvisorRow[]; saving_low_usd: number; saving_high_usd: number; depends_on_unseen_usd: number };
export type WhatIfRequest = { choices: Array<{ group_id: string; plan_id: string }> };
export type WhatIfResponse = { new_monthly_usd: number; saving_monthly_usd: number; saving_yearly_usd: number };
export type Scenario = { id: string; name: string; choices: WhatIfRequest["choices"]; created_at: string };
export type Account = { id: string; name: string; kind: "pay_per_use" | "flat_plan"; plan_id: string | null; seats: number | null; group_ids: string[] };

// ---- People, privacy, managers ---------------------------------------------------------------
export type PrivacyMode = "protected" | "small_company";
export type PrivacySettings = { mode: PrivacyMode; min_group_size: number; notice_version: string };
export type ManagerAssignment = { user_id: string; group_id: string };
export type BulkInviteRow = { email: string; role: "employee" | "viewer" | "admin"; group_id: string | null };
export type BulkInviteResult = { row: number; result: "ok" | "duplicate" | "bad_address" | "not_allowed"; message: string };
export type OnboardingStatus = { groups: Array<GroupRef & { invited: boolean | number; joined: boolean | number; connected: boolean | number }> };

// ---- Your own view, alerts, demo -------------------------------------------------------------
export type MeUsage = { spend_usd: number; calls: number; top_model: string | null; series: SpendSeries; team_average_band: string | null; tips: string[] };
export type PortalAlert = AlertLine & { group: GroupRef | null; opened_at: string; snoozed_until: string | null };
export type AlertsResponse = { items: PortalAlert[] };
export type DemoStartResponse = { org_id: string; role: PortalRole };
