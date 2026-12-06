import { useInfiniteQuery } from "@tanstack/react-query";
import { fetchRuns } from "../api/runsApi";

export interface RunsFiltersState {
  job?: string;
  model?: string;
  outcome?: string;
  recommendation?: string;
  sort?: "newest" | "tokens" | "cost";
  days?: number;
}

export function useRuns(filters: RunsFiltersState) {
  return useInfiniteQuery({
    queryKey: ["runs", filters],
    queryFn: ({ pageParam }) =>
      fetchRuns({
        job: filters.job || undefined,
        model: filters.model || undefined,
        outcome: filters.outcome && filters.outcome !== "ALL" ? filters.outcome : undefined,
        recommendation: filters.recommendation,
        sort: filters.sort,
        days: filters.days,
        limit: 50,
        cursor: pageParam ?? undefined,
      }),
    initialPageParam: null as string | null,
    getNextPageParam: (lastPage) => lastPage.next_cursor ?? undefined,
  });
}
