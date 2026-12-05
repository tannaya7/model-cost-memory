import { useQuery } from "@tanstack/react-query";
import { apiFetch } from "../../../shared/api/apiFetch";

const org = (id: string) => `/v1/organisations/${encodeURIComponent(id)}`;
const send = (method: string, body: unknown): RequestInit => ({ method, body: JSON.stringify(body) });

/** Shapes from auth/portal_schemas.py (TREE, ADVISOR AND ACCOUNTS). */
export type BulkGroupIn = { ref: string; name: string; kind: string | null; parent_ref: string | null };
export type TreeBulkOut = { created: Record<string, string> };
export type CatalogPlan = { plan_id: string; plan_key: string; provider: string; name: string; seat_kind: string; fee_usd_month: number | null; fee_note: string | null };
export type Catalog = { plans: CatalogPlan[]; note: string };
export type AccountBody = { name: string; provider: string; kind: "api_key" | "seat_group" | "other"; plan_id?: string | null; seats?: number | null; fee_usd_month_override?: number | null };

export const createTree = (orgId: string, groups: BulkGroupIn[]) => apiFetch<TreeBulkOut>(`${org(orgId)}/tree`, send("POST", { groups }));
export const fetchCatalog = () => apiFetch<Catalog>("/v1/plans/catalog");
export const createAccount = (orgId: string, body: AccountBody) => apiFetch<{ account_id: string }>(`${org(orgId)}/accounts`, send("POST", body));
export const putGroupPlan = (orgId: string, groupId: string, accountId: string, seats: number) =>
  apiFetch<unknown>(`${org(orgId)}/tree/nodes/${encodeURIComponent(groupId)}/plan`, send("PUT", { account_id: accountId, seats }));

export const useCatalog = (enabled = true) => useQuery({ queryKey: ["portal", "plan-catalog"], queryFn: fetchCatalog, enabled, retry: false, staleTime: 5 * 60_000 });
