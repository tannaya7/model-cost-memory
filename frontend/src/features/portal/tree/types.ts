/** Shapes of the company layout and breakdown answers, written from auth/portal_schemas.py (the frozen contract).
 *  The older hand-written shapes in api/types.ts differ for these routes; these follow the contract.
 *  A group is shown with figures, or hidden with a plain reason and never a head count. */
import type { Period } from "../api/types";

export type PublishStatus = "shown" | "hidden_few" | "hidden_dominant" | "hidden_hold" | "rolled_up" | "unknown";
export type Band = "fewer_than_min" | "min_or_more" | "25_or_more";

export type Figures = { calls: number; tokens: number; cost_usd: number };
export type SeriesPoint = { start: string; calls: number; tokens: number; cost_usd: number };
export type Published = {
  status: PublishStatus;
  reason: string | null;
  band: Band | null;
  includes_small_groups: boolean;
  figures: Figures | null;
  series: SeriesPoint[];
};

// ---- GET /v1/organisations/{id}/tree ---------------------------------------------------------
export type LayoutGroup = {
  group_id: string;
  parent_id: string | null;
  name: string;
  kind: string | null;
  depth: number;
  position: number;
  plan_name: string | null;
  status: PublishStatus;
};
export type LayoutResponse = {
  groups: LayoutGroup[];
  caps: { max_depth: number; max_inside_one_group: number; max_groups: number };
  your_group_id: string | null;
  can_edit: boolean;
  note: string;
};
export type GroupCreate = { name: string; kind?: string | null; parent_id?: string | null; plan_name?: string | null };
export type GroupPatch = { name?: string; kind?: string | null; parent_id?: string | null; position?: number };
/** Rows of POST /tree (the setup wizard's template and edited layout). */
export type BulkGroup = { ref: string; name: string; kind?: string | null; parent_ref?: string | null; parent_id?: string | null };

// ---- GET /v1/organisations/{id}/tree/nodes/{group}/analytics?period= ------------------------
export type GroupTrend = { points: Array<{ day: string; spend_usd: number; calls: number }>; spike: boolean; note: string | null };
export type ChildSummary = { group_id: string; name: string; published: Published; trend?: GroupTrend | null };
export type ModelShare = { model: string; share_of_calls: number; share_of_cost: number };
export type GroupAnalytics = {
  group_id: string;
  name: string;
  period: Period | string;
  published: Published;
  models: ModelShare[];
  children: ChildSummary[];
  other_small_groups: Published | null;
  limit_status: string | null;
  plan_fit: string | null;
  trend?: GroupTrend | null;
  explain: string;
};

export const isShown = (p: Published | null | undefined): p is Published & { figures: Figures } => Boolean(p && p.status === "shown" && p.figures);
