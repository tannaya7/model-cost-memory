import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiFetch } from "../../../shared/api/apiFetch";
import type { PlanCatalogOut, PlanRow } from "../advisor/types";

const org = (id: string) => `/v1/organisations/${encodeURIComponent(id)}`;
const send = (method: string, body: unknown): RequestInit => ({ method, body: JSON.stringify(body) });

/** Shapes from auth/portal_schemas.py (PRIVACY MODE, ANALYTICS). */
export type PrivacyAnswer = { mode: "protected" | "small"; min_group: number; notice_version: string; reaccept_needed: boolean; activated_at: string | null };
export type NotifyAnswer = { email_alerts: boolean; weekly_summary: boolean; limit_warnings: boolean };
/** One line of History. The detail is never shown: only the label, who, when and what it was about. */
export type HistoryEvent = { event_id: string; action: string; actor: string | null; at: string; target: string | null; detail: Record<string, unknown> };

const key = (orgId: string, name: string) => ["portal", orgId, "settings", name] as const;
const on = (orgId: string) => Boolean(orgId);

export const usePrivacy = (orgId: string) => useQuery({ queryKey: key(orgId, "privacy"), queryFn: () => apiFetch<PrivacyAnswer>(`${org(orgId)}/privacy`), enabled: on(orgId), retry: false });
export const useNotify = (orgId: string) => useQuery({ queryKey: key(orgId, "notify"), queryFn: () => apiFetch<NotifyAnswer>(`${org(orgId)}/notifications`), enabled: on(orgId), retry: false });
export const useHistory = (orgId: string) => useQuery({ queryKey: key(orgId, "history"), queryFn: () => apiFetch<HistoryEvent[]>(`${org(orgId)}/events`), enabled: on(orgId), retry: false });
export const usePlans = () => useQuery({ queryKey: ["portal", "settings", "plans"], queryFn: () => apiFetch<PlanCatalogOut>("/v1/plans/catalog"), retry: false });

export function useSetPrivacy(orgId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (mode: "protected" | "small") => apiFetch<PrivacyAnswer>(`${org(orgId)}/privacy`, send("PUT", mode === "small" ? { mode, min_group: 3 } : { mode })),
    onSuccess: (d) => qc.setQueryData(key(orgId, "privacy"), d),
  });
}
export function useSetNotify(orgId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (patch: Partial<NotifyAnswer>) => apiFetch<NotifyAnswer>(`${org(orgId)}/notifications`, send("PUT", patch)),
    onSuccess: (d) => qc.setQueryData(key(orgId, "notify"), d),
  });
}
export function useSetPrice() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ plan, price }: { plan: PlanRow; price: number }) =>
      apiFetch<PlanRow>("/v1/plans/catalog", send("PUT", { plan_key: plan.plan_key, provider: plan.provider, name: plan.name, seat_kind: plan.seat_kind, fee_usd_month: price })),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["portal", "settings", "plans"] }),
  });
}
