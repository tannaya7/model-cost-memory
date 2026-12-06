import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiFetch } from "../../../shared/api/apiFetch";
import type { Period } from "../api/types";
import type { MyTeamAnswer, MyUsage, NoticeAnswer } from "./types";

const org = (id: string) => `/v1/organisations/${encodeURIComponent(id)}`;

export const fetchMyUsage = (orgId: string, period: Period) => apiFetch<MyUsage>(`${org(orgId)}/me/usage?period=${encodeURIComponent(period)}`);
export const fetchMyTeam = (orgId: string) => apiFetch<MyTeamAnswer>(`${org(orgId)}/me/team`);
export const putProjectCount = (orgId: string, projectId: string, count: boolean) =>
  apiFetch<MyTeamAnswer>(`${org(orgId)}/me/projects/${encodeURIComponent(projectId)}/team-count`, { method: "PUT", body: JSON.stringify({ count }) });
export const fetchNotice = (orgId: string) => apiFetch<NoticeAnswer>(`${org(orgId)}/notice`);
export const postLeave = (orgId: string) => apiFetch<null>(`${org(orgId)}/leave`, { method: "POST" });

export const useMyUsage = (orgId: string, period: Period) =>
  useQuery({ queryKey: ["portal", orgId, "me-usage", period], queryFn: () => fetchMyUsage(orgId, period), enabled: Boolean(orgId), retry: false });
export const useMyTeam = (orgId: string) =>
  useQuery({ queryKey: ["portal", orgId, "me-team"], queryFn: () => fetchMyTeam(orgId), enabled: Boolean(orgId), retry: false });
export const useNotice = (orgId: string, enabled: boolean) =>
  useQuery({ queryKey: ["portal", orgId, "notice"], queryFn: () => fetchNotice(orgId), enabled: enabled && Boolean(orgId), retry: false });

/** Turn every personal project on or off for the team's totals, one project at a time. */
export function useSetIncludePersonal(orgId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ projects, count }: { projects: string[]; count: boolean }) => {
      let last: MyTeamAnswer | null = null;
      for (const id of projects) last = await putProjectCount(orgId, id, count);
      return last;
    },
    onSettled: () => void qc.invalidateQueries({ queryKey: ["portal", orgId, "me-team"] }),
  });
}
export const useLeave = (orgId: string) => useMutation({ mutationFn: () => postLeave(orgId) });
