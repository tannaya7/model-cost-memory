import { apiFetch } from "../../../shared/api/apiFetch";
import type { Period } from "../api/types";
import type { BulkGroup, GroupAnalytics, GroupCreate, GroupPatch, LayoutGroup, LayoutResponse } from "./types";

const org = (id: string) => `/v1/organisations/${encodeURIComponent(id)}`;
const node = (orgId: string, group: string) => `${org(orgId)}/tree/nodes/${encodeURIComponent(group)}`;
const json = (body: unknown): RequestInit => ({ body: JSON.stringify(body) });

export const fetchLayout = (orgId: string) => apiFetch<LayoutResponse>(`${org(orgId)}/tree`);
export const fetchGroupAnalytics = (orgId: string, group: string, period: Period) => apiFetch<GroupAnalytics>(`${node(orgId, group)}/analytics?period=${encodeURIComponent(period)}`);
export const createGroup = (orgId: string, body: GroupCreate) => apiFetch<LayoutGroup>(`${org(orgId)}/tree/nodes`, { method: "POST", ...json(body) });
export const patchGroup = (orgId: string, group: string, body: GroupPatch) => apiFetch<LayoutGroup>(node(orgId, group), { method: "PATCH", ...json(body) });
export const deleteGroup = (orgId: string, group: string) => apiFetch<void>(node(orgId, group), { method: "DELETE" });
/** Make a whole layout at once (the setup wizard calls this with a template's rows). */
export const createLayout = (orgId: string, groups: BulkGroup[]) =>
  apiFetch<{ created: Record<string, string>; groups: LayoutGroup[] }>(`${org(orgId)}/tree`, { method: "POST", ...json({ groups }) });
