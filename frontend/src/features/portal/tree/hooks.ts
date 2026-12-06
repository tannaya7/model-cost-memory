import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { Period } from "../api/types";
import { createGroup, createLayout, deleteGroup, fetchGroupAnalytics, fetchLayout, patchGroup } from "./api";
import type { BulkGroup, GroupCreate, GroupPatch } from "./types";

export const layoutKey = (orgId: string) => ["portal", orgId, "tree"] as const;
export const groupKey = (orgId: string, group: string, period: Period) => ["portal", orgId, "group", group, period] as const;

export function useLayout(orgId: string, enabled = true) {
  return useQuery({ queryKey: layoutKey(orgId), queryFn: () => fetchLayout(orgId), enabled: enabled && Boolean(orgId), retry: false });
}

export function useGroupAnalytics(orgId: string, group: string | null, period: Period) {
  return useQuery({ queryKey: groupKey(orgId, group ?? "", period), queryFn: () => fetchGroupAnalytics(orgId, group as string, period), enabled: Boolean(orgId && group), retry: false });
}

/** Every change to the layout refreshes the layout and the group figures, because history follows the layout as it is now. */
function useLayoutChange<V, R = unknown>(orgId: string, run: (v: V) => Promise<R>) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: run,
    onSuccess: () => Promise.all([client.invalidateQueries({ queryKey: layoutKey(orgId) }), client.invalidateQueries({ queryKey: ["portal", orgId, "group"] }), client.invalidateQueries({ queryKey: ["portal", orgId, "breakdown"] })]),
  });
}

export const useAddGroup = (orgId: string) => useLayoutChange(orgId, (body: GroupCreate) => createGroup(orgId, body));
export const useChangeGroup = (orgId: string) => useLayoutChange(orgId, (v: { id: string; body: GroupPatch }) => patchGroup(orgId, v.id, v.body));
export const useDeleteGroup = (orgId: string) => useLayoutChange(orgId, (id: string) => deleteGroup(orgId, id));
/** For the setup wizard: make a whole layout from a template's rows. */
export const useMakeLayout = (orgId: string) => useLayoutChange(orgId, (rows: BulkGroup[]) => createLayout(orgId, rows));
