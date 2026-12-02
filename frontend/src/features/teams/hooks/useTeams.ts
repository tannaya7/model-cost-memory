import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import * as api from "../api/teamsApi";
import type { DepartureSpace, LimitsBody } from "../types";

const key = (id: string, ...rest: (string | number)[]) => ["workspaces", id, "teams", ...rest] as const;

export const useTeams = (id: string, enabled = true) => useQuery({ queryKey: key(id), queryFn: () => api.fetchTeams(id), enabled, retry: false });
export const useTeamUsage = (id: string, weeks = 4) => useQuery({ queryKey: key(id, "usage", weeks), queryFn: () => api.fetchUsage(id, weeks), retry: false });
export const useSizing = (id: string, teamId: string) => useQuery({ queryKey: key(id, "sizing", teamId), queryFn: () => api.fetchSizing(id, teamId), retry: false });
export const useMyTeam = (id: string) => useQuery({ queryKey: key(id, "mine"), queryFn: () => api.fetchMyTeam(id), retry: false });

export function useTeamActions(id: string) {
  const qc = useQueryClient();
  const refresh = () => void qc.invalidateQueries({ queryKey: ["workspaces", id] });
  return {
    create: useMutation({ mutationFn: (v: { name: string; plan: string | null }) => api.createTeam(id, v.name, v.plan), onSuccess: refresh }),
    rename: useMutation({ mutationFn: (v: { teamId: string; name?: string; plan_name?: string | null }) => api.renameTeam(id, v.teamId, { name: v.name, plan_name: v.plan_name }), onSuccess: refresh }),
    remove: useMutation({ mutationFn: (teamId: string) => api.deleteTeam(id, teamId), onSuccess: refresh }),
    limits: useMutation({ mutationFn: (v: { teamId: string; body: LimitsBody }) => api.putLimits(id, v.teamId, v.body), onSuccess: refresh }),
    place: useMutation({ mutationFn: (v: { userId: string; teamId: string | null }) => api.setMemberTeam(id, v.userId, v.teamId), onSuccess: refresh }),
    depart: useMutation({
      mutationFn: (v: { userId: string; space: DepartureSpace; handoverTo?: string }) => api.depart(id, v.userId, v.space, v.handoverTo),
      onSuccess: () => { refresh(); void qc.invalidateQueries({ queryKey: ["projects"] }); },
    }),
    count: useMutation({ mutationFn: (v: { projectId: string; count: boolean }) => api.countProject(id, v.projectId, v.count), onSuccess: refresh }),
  };
}
