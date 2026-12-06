import { apiFetch } from "../../../shared/api/apiFetch";
import type { ApiTree, BulkOut, BulkRowIn, InviteLink, InviteRow, KeysToReview, ManagerRow, Member, OnboardingOut } from "./types";

const org = (id: string) => `/v1/organisations/${encodeURIComponent(id)}`;
const send = (method: string, body?: unknown): RequestInit => (body === undefined ? { method } : { method, body: JSON.stringify(body) });

export const fetchTree = (orgId: string) => apiFetch<ApiTree>(`${org(orgId)}/tree`);
export const fetchPeople = (orgId: string) => apiFetch<Member[]>(`${org(orgId)}/members`);
export const fetchInviteRows = (orgId: string) => apiFetch<InviteRow[]>(`${org(orgId)}/invites`);
export const fetchManagers = (orgId: string) => apiFetch<ManagerRow[]>(`${org(orgId)}/managers`);
export const makeManager = (orgId: string, userId: string, groupId: string) => apiFetch<ManagerRow>(`${org(orgId)}/managers`, send("POST", { user_id: userId, group_id: groupId }));
export const moveManager = (orgId: string, userId: string, groupId: string) => apiFetch<ManagerRow>(`${org(orgId)}/managers/${encodeURIComponent(userId)}`, send("PUT", { group_id: groupId }));
export const dropManager = (orgId: string, userId: string) => apiFetch<null>(`${org(orgId)}/managers/${encodeURIComponent(userId)}`, send("DELETE"));
export const fetchKeysToReview = (orgId: string) => apiFetch<KeysToReview[]>(`${org(orgId)}/keys-to-review`);

export const bulkInvite = (orgId: string, rows: BulkRowIn[], dryRun: boolean) =>
  apiFetch<BulkOut>(`${org(orgId)}/invites/bulk${dryRun ? "?dry_run=true" : ""}`, send("POST", { rows }));
export const fetchInviteLink = (orgId: string, inviteId: string) => apiFetch<InviteLink>(`${org(orgId)}/invites/${encodeURIComponent(inviteId)}/link`);
export const refreshInvite = (orgId: string, inviteId: string) => apiFetch<InviteLink>(`${org(orgId)}/invites/${encodeURIComponent(inviteId)}/refresh`, send("POST"));
export const fetchOnboarding = (orgId: string) => apiFetch<OnboardingOut>(`${org(orgId)}/onboarding/status`);
