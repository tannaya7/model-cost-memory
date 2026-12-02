import { useQuery } from "@tanstack/react-query";
import { apiFetch } from "../../../shared/api/apiFetch";
import type { components } from "../../../shared/api/generated";

export type LatencyOut = components["schemas"]["LatencyOut"];
export type LatencyRow = components["schemas"]["LatencyRow"];

/** Time to answer per task and per model (GET /v1/insights/latency). Calls that did not report a time are left out. */
export function useLatency(days: number) {
  return useQuery({
    queryKey: ["insights", "latency", days],
    queryFn: () => apiFetch<LatencyOut>(`/v1/insights/latency?days=${days}`),
    staleTime: 60_000,
  });
}
