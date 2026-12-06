import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiFetch } from "../../../shared/api/apiFetch";
import type { PlanCatalogOut, PlanRow } from "../advisor/types";

const org = (id: string) => `/v1/organisations/${encodeURIComponent(id)}`;
const send = (method: string, body: unknown): RequestInit => ({ method, body: JSON.stringify(body) });

/** Shapes from auth/portal_schemas.py (PRIVACY MODE, ANALYTICS). */
export type PrivacyAnswer = { mode: "protected" | "small"; min_group: number; notice_version: string; reaccept_needed: boolean; activated_at: string | null;
  /** Added by the Small company mode request: all optional, so an older server still reads. */
  pending_mode?: "protected" | "small" | null; pending_min_group?: number | null; still_to_accept?: number | null;
  grace_days?: number; starts_by?: string | null; explanation?: string; pending_note?: string | null };
export type PrivacyChange = { mode: "protected" | "small"; min_group?: number; grace_days?: number };
export type NotifyKind = { kind: string; label: string; help: string; on: boolean };
export type Digest = "off" | "daily" | "weekly";
export type NotifyAnswer = { kinds: NotifyKind[]; digest: Digest; where: string; can_edit: boolean };
export type NotifyChange = { kinds?: Record<string, boolean>; digest?: Digest };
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
    mutationFn: (change: PrivacyChange) => apiFetch<PrivacyAnswer>(`${org(orgId)}/privacy`, send("PUT", change)),
    onSuccess: (d) => {
      qc.setQueryData(key(orgId, "privacy"), d);
      void qc.invalidateQueries({ queryKey: ["portal", orgId, "ack-status"] });
    },
  });
}
export function useSetNotify(orgId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (patch: NotifyChange) => apiFetch<NotifyAnswer>(`${org(orgId)}/notifications`, send("PUT", patch)),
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
