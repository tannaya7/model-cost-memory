/** Shapes of the plan advisor, accounts and plan catalog answers. Written to match
 *  src/agent_memory/auth/portal_schemas.py (section ADVISOR AND ACCOUNTS), which is the contract.
 *  Ids are strings; dates are "YYYY-MM-DD" or ISO stamps. */
import type { Period } from "../api/types";

export type PublishStatus = "shown" | "hidden_few" | "hidden_dominant" | "hidden_hold" | "rolled_up" | "unknown";
export type Confidence = "high" | "medium" | "low";

export type AdvisorRow = {
  group_id: string;
  group_name: string;
  status: PublishStatus;
  advice: string | null;
  cost_now_usd: number | null;
  cost_then_usd: number | null;
  saving_low_usd: number | null;
  saving_base_usd: number | null;
  saving_high_usd: number | null;
  confidence: Confidence | null;
  why: string[];
  /** "change", "keep" (already the right plan, or not worth moving) or "wait" (use is rising: check again in 2 weeks). */
  verdict?: "change" | "keep" | "wait" | null;
  verdict_text?: string | null;
  breakdown?: AdvisorBreakdown | null;
  next_best?: NextBestPlan | null;
  trend?: TrendCheck | null;
};

export type AdvisorBreakdown = {
  people: number;
  seats: number;
  weekly_use_per_person_usd: number;
  allowance_per_seat_week_usd: number;
  typical_share_of_allowance: number;
  busiest_share_of_allowance: number;
  weeks_hit_limit: number;
  weeks_observed: number;
  saving_low_usd: number | null;
  saving_base_usd: number | null;
  saving_high_usd: number | null;
  confidence: Confidence | null;
  confidence_notes: string[];
  lines: string[];
  label: string;
};
export type NextBestPlan = { plan: string; cost_month_usd: number; difference_month_usd: number; fit_status: string; text: string };
export type TrendCheck = {
  state: string;
  which?: string | null;
  recent_daily_usd?: number | null;
  usual_daily_usd?: number | null;
  ratio?: number | null;
  recheck_in_days?: number | null;
  note?: string | null;
};
export type AdvisorSummary = {
  saving_low_usd: number;
  saving_base_usd: number;
  saving_high_usd: number;
  groups_change: number;
  groups_keep: number;
  groups_wait: number;
  groups_hidden: number;
  groups_unknown: number;
  sentence: string;
  label: string;
};

export type AdvisorOut = {
  period: Period | string;
  rows: AdvisorRow[];
  summary?: AdvisorSummary | null;
  saving_low_usd: number | null;
  saving_high_usd: number | null;
  depends_on_unseen_use_usd: number | null;
  label: string;
};

export type WhatIfChoice = { group_id: string; plan_id: string; seats?: number | null };
export type WhatIfIn = { choices: WhatIfChoice[] };
export type WhatIfOut = {
  cost_now_usd: number | null;
  cost_then_usd: number | null;
  saving_low_usd: number | null;
  saving_high_usd: number | null;
  confidence: Confidence | null;
  notes: string[];
  label: string;
};

export type ScenarioIn = { name: string; choices: WhatIfChoice[] };
export type ScenarioOut = { scenario_id: string; name: string; choices: WhatIfChoice[]; created_at: string; applied: boolean };
export type ScenarioApplyOut = { applied_to: number; message: string };

export type AllowanceSource = "published" | "typed" | "calibrated" | "unknown";
export type PlanRow = {
  plan_id: string;
  plan_key: string;
  provider: string;
  name: string;
  seat_kind: string;
  /** null = we have not checked this price: the admin types it. */
  fee_usd_month: number | null;
  fee_note: string | null;
  allowance_source: AllowanceSource;
  source_label: string | null;
  source_url: string | null;
  as_of: string | null;
  label: string | null;
  is_default: boolean;
};
export type PlanCatalogOut = { plans: PlanRow[]; note: string };

export type SeatGroupRow = { seat_group_id: string; group_id: string; seats: number; effective_from: string; effective_to: string | null };
export type AccountKind = "api_key" | "seat_group" | "other";
export type AccountOut = {
  account_id: string;
  name: string;
  provider: string;
  kind: AccountKind | string;
  plan_id: string | null;
  seats: number | null;
  fee_usd_month_override: number | null;
  billing_cadence: "monthly" | "annual" | string;
  renewal_date: string | null;
  home_group_id: string | null;
  archived: boolean;
  seat_groups: SeatGroupRow[];
};
export type AccountIn = {
  name: string;
  provider: string;
  kind: AccountKind;
  plan_id?: string | null;
  seats?: number | null;
  fee_usd_month_override?: number | null;
  billing_cadence?: "monthly" | "annual";
  renewal_date?: string | null;
  home_group_id?: string | null;
};
export type AccountPatch = Partial<Pick<AccountIn, "name" | "plan_id" | "seats" | "fee_usd_month_override" | "billing_cadence" | "renewal_date" | "home_group_id">>;
export type GroupPlanPut = { seat_group_id?: string | null; account_id: string; seats: number };
