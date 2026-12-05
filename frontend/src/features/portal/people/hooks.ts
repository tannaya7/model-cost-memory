import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import * as api from "./api";
import { setMemberTeam, depart } from "../../teams/api/teamsApi";
import { changeRole, withdrawInvite } from "../../workspaces/api/workspacesApi";
import type { CompanyRole } from "../../../shared/api/types";
import type { DepartureSpace } from "../../teams/types";
import { groupOptions, type BulkRowIn } from "./types";

const key = (orgId: string, ...rest: string[]) => ["portal", orgId, "people", ...rest] as const;

export const useGroups = (orgId: string, enabled = true) =>
  useQuery({
    queryKey: key(orgId, "tree"),
    queryFn: async () => {
      const t = await api.fetchTree(orgId);
      return { ...t, options: groupOptions(t.groups ?? []) };
    },
    enabled: enabled && Boolean(orgId),
    retry: false,
  });
export const usePeople = (orgId: string, enabled = true) =>
  useQuery({ queryKey: key(orgId, "members"), queryFn: () => api.fetchPeople(orgId), enabled: enabled && Boolean(orgId), retry: false });
export const useInviteRows = (orgId: string, enabled = true) =>
  useQuery({ queryKey: key(orgId, "invites"), queryFn: () => api.fetchInviteRows(orgId), enabled: enabled && Boolean(orgId), retry: false });
export const useManagers = (orgId: string, enabled = true) =>
  useQuery({ queryKey: key(orgId, "managers"), queryFn: () => api.fetchManagers(orgId), enabled: enabled && Boolean(orgId), retry: false });
export const useKeysToReview = (orgId: string, enabled = true) =>
  useQuery({ queryKey: key(orgId, "keys"), queryFn: () => api.fetchKeysToReview(orgId), enabled: enabled && Boolean(orgId), retry: false });
export const useOnboarding = (orgId: string, enabled = true, every: number | false = 10_000) =>
  useQuery({ queryKey: key(orgId, "onboarding"), queryFn: () => api.fetchOnboarding(orgId), enabled: enabled && Boolean(orgId), retry: false, refetchInterval: every });

/** Anything that changes who is here or what they may do refetches the lists, so a screen never shows a stale role. */
export function usePeopleActions(orgId: string) {
  const qc = useQueryClient();
  const refresh = () => {
    void qc.invalidateQueries({ queryKey: ["portal", orgId, "people"] });
    void qc.invalidateQueries({ queryKey: ["workspaces"] });
  };
  return {
    refresh,
    makeManager: useMutation({
      mutationFn: (v: { userId: string; groupId: string; already: boolean }) => (v.already ? api.moveManager(orgId, v.userId, v.groupId) : api.makeManager(orgId, v.userId, v.groupId)),
      onSuccess: refresh,
    }),
    dropManager: useMutation({ mutationFn: (userId: string) => api.dropManager(orgId, userId), onSuccess: refresh }),
    bulk: useMutation({
      mutationFn: (v: { rows: BulkRowIn[]; dryRun: boolean }) => api.bulkInvite(orgId, v.rows, v.dryRun),
      onSuccess: (_d, v) => { if (!v.dryRun) refresh(); },
    }),
    place: useMutation({ mutationFn: (v: { userId: string; teamId: string | null }) => setMemberTeam(orgId, v.userId, v.teamId), onSuccess: refresh }),
    role: useMutation({ mutationFn: (v: { userId: string; role: CompanyRole }) => changeRole(orgId, v.userId, v.role), onSuccess: refresh }),
    depart: useMutation({ mutationFn: (v: { userId: string; space: DepartureSpace }) => depart(orgId, v.userId, v.space), onSuccess: refresh }),
    withdraw: useMutation({ mutationFn: (inviteId: string) => withdrawInvite(orgId, inviteId), onSuccess: refresh }),
    refreshInvite: useMutation({ mutationFn: (inviteId: string) => api.refreshInvite(orgId, inviteId), onSuccess: refresh }),
  };
}
