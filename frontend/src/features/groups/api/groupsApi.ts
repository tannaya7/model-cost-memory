import { apiFetch } from "../../../shared/api/apiFetch";
import type { CallGroup, GroupList, GroupNameRequest, GroupNameResult } from "./types";

/** The single place that unwraps the list: change it here if the server's wrapper changes. */
const unwrap = (r: GroupList | CallGroup[]): CallGroup[] => (Array.isArray(r) ? r : r.items);

export const fetchGroups = async (status: string = "candidate") =>
  unwrap(await apiFetch<GroupList>(`/v1/groups?status=${encodeURIComponent(status)}`));

export const nameGroup = (groupId: string, body: GroupNameRequest) =>
  apiFetch<GroupNameResult>(`/v1/groups/${encodeURIComponent(groupId)}/name`, { method: "POST", body: JSON.stringify(body) });

export const ignoreGroup = (groupId: string) =>
  apiFetch<null>(`/v1/groups/${encodeURIComponent(groupId)}/ignore`, { method: "POST" });
