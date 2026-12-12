import { useQuery } from "@tanstack/react-query";
import { fetchHome } from "../api/portalApi";
import type { Period } from "../api/types";

export const homeKey = (orgId: string, period: Period) => ["portal", orgId, "home", period] as const;

export function useHome(orgId: string, period: Period, enabled = true) {
  return useQuery({ queryKey: homeKey(orgId, period), queryFn: () => fetchHome(orgId, period), enabled: enabled && Boolean(orgId), retry: false });
}
