import { useQuery } from "@tanstack/react-query";
import { apiFetch } from "../../shared/api/apiFetch";
import type { JobHealth } from "./types";

export function useJobHealth(job: string, days = 30) {
  return useQuery({
    queryKey: ["jobs", "health", job, days],
    queryFn: () => apiFetch<JobHealth>(`/v1/jobs/${encodeURIComponent(job)}/health?days=${days}`),
    enabled: Boolean(job),
    staleTime: 60_000,
  });
}
