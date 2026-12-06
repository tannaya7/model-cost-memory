import { useQuery } from "@tanstack/react-query";
import { apiFetch } from "../../../shared/api/apiFetch";
import type { Period } from "../api/types";
import type { Published } from "../tree/types";

export type By = "team" | "department" | "role" | "account";
export type Measure = "cost" | "calls" | "tokens";
/** From auth/portal_schemas.py BreakdownOut. */
export type BreakdownRow = { key: string; label: string; published: Published };
export type BreakdownResponse = {
  by: By;
  period: string;
  rows: BreakdownRow[];
  other_small_groups: Published | null;
  not_linked_to_an_account: Published | null;
  note: string;
};
export type BreakdownQuery = { by: By; period: Period; metric: Measure; level: number | null };

const org = (id: string) => `/v1/organisations/${encodeURIComponent(id)}`;
export const breakdownQs = (q: BreakdownQuery) => {
  const p = new URLSearchParams({ by: q.by, period: q.period, metric: q.metric });
  if (q.level && (q.by === "team" || q.by === "department")) p.set("level", String(q.level));
  return p.toString();
};
export const fetchBreakdown = (orgId: string, q: BreakdownQuery) => apiFetch<BreakdownResponse>(`${org(orgId)}/breakdown?${breakdownQs(q)}`);
export const exportPath = (orgId: string, q: BreakdownQuery) => `${org(orgId)}/breakdown/export.csv?by=${q.by}&period=${q.period}`;

export const breakdownKey = (orgId: string, q: BreakdownQuery) => ["portal", orgId, "breakdown", q.by, q.period, q.metric, q.level] as const;
export function useBreakdown(orgId: string, q: BreakdownQuery, enabled = true) {
  return useQuery({ queryKey: breakdownKey(orgId, q), queryFn: () => fetchBreakdown(orgId, q), enabled: enabled && Boolean(orgId), retry: false });
}
