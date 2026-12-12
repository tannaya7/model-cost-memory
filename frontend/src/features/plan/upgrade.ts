/** Asking for Pro. Nothing is paid in the app: the person asks, pays the service owner outside it, and the owner switches the project. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError, apiFetch } from "../../shared/api/apiFetch";
import type { components } from "../../shared/api/generated";
import { projectDetailKey, projectsKey } from "../projects/hooks/useProjects";

export type PlanRequest = components["schemas"]["PlanRequestOut"];
export type WaitingRequest = components["schemas"]["AdminPlanRequestOut"];

const base = (projectId: string) => `/v1/projects/${encodeURIComponent(projectId)}`;
const requestKey = (projectId: string) => ["plan-request", projectId] as const;

export function usePlanRequest(projectId: string, enabled = true) {
  return useQuery({ queryKey: requestKey(projectId), queryFn: () => apiFetch<PlanRequest>(`${base(projectId)}/plan-request`), enabled: enabled && Boolean(projectId) });
}

export function useAskForPro(projectId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => apiFetch<PlanRequest>(`${base(projectId)}/plan-request`, { method: "POST" }),
    onSuccess: (data) => qc.setQueryData(requestKey(projectId), data),
  });
}

export function useWithdrawRequest(projectId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => apiFetch<unknown>(`${base(projectId)}/plan-request`, { method: "DELETE" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: requestKey(projectId) }),
  });
}

export function useDismissPlanNotice(projectId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => apiFetch<unknown>(`${base(projectId)}/plan-notice`, { method: "DELETE" }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: projectDetailKey(projectId) });
      void qc.invalidateQueries({ queryKey: projectsKey });
    },
  });
}

/** The waiting list, for the server owner only. Anyone else gets a refusal, which simply means "not the owner", not an error to show. */
export function useWaitingRequests() {
  return useQuery({
    queryKey: ["admin", "plan-requests"],
    queryFn: async () => {
      try {
        return { owner: true as const, items: await apiFetch<WaitingRequest[]>("/v1/admin/plan-requests") };
      } catch (e) {
        if (e instanceof ApiError && (e.status === 403 || e.status === 401)) return { owner: false as const, items: [] as WaitingRequest[] };
        throw e;
      }
    },
    retry: false,
    staleTime: 30_000,
  });
}

export function useSwitchToPro() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (projectId: string) => apiFetch<unknown>(`${base(projectId)}/plan`, { method: "PATCH", body: JSON.stringify({ plan: "pro" }) }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["admin", "plan-requests"] });
      void qc.invalidateQueries({ queryKey: projectsKey });
    },
  });
}
