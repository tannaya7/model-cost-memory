import { useQuery } from "@tanstack/react-query";
import { apiFetch } from "../../shared/api/apiFetch";
import type { components } from "../../shared/api/generated";

export type PlanFee = components["schemas"]["PlanFeeOut"];
export type PlanFeeItem = components["schemas"]["PlanFeeItem"];

/** The monthly plan fee shared across AI tasks by usage (GET /v1/insights/plan-fee). An allocation, not a metered bill. */
export function usePlanFee(days: number) {
  return useQuery({
    queryKey: ["insights", "plan-fee", days],
    queryFn: () => apiFetch<PlanFee>(`/v1/insights/plan-fee?days=${days}`),
    staleTime: 60_000,
  });
}
