import { useHome } from "../hooks/useHome";
import type { PortalRole } from "../api/types";

/** Small signs for the menu: how many alerts are open, and whether a saving was found. Quiet when it cannot load. */
export function useBadges(orgId: string, role: PortalRole) {
  const sees = role !== "employee";
  const q = useHome(orgId, "30d", sees && Boolean(orgId));
  return { alerts: q.data?.alerts?.open_count ?? 0, saving: q.data?.tiles?.saving?.state === "found" };
}
