import { useMemo } from "react";
import { useLocation, useParams, useSearchParams } from "react-router-dom";
import { useWorkspaces } from "../../workspaces/hooks/useWorkspaces";
import type { PortalRole } from "../api/types";
import type { PortalContextValue } from "./context";
import { storedPersona } from "../demo/persona";

const ROLES = new Set<string>(["owner", "admin", "manager", "viewer", "employee"]);
export const DEMO_ORG_ID = "northwind";

/** Works out the company, role and base address for the frame.
 *  Signed in: the role comes from the person's company membership ("member" is an employee here);
 *  the page /manager shows the manager's own view. Sample company: the role comes from ?as=. */
export function usePortalContext(): { value: PortalContextValue; ready: boolean; companies: Array<{ id: string; name: string }> } {
  const { orgId = "" } = useParams();
  const { pathname } = useLocation();
  const [params] = useSearchParams();
  const demo = pathname.startsWith("/demo/");
  const spaces = useWorkspaces(!demo);
  const companies = useMemo(() => (spaces.data ?? []).filter((w) => w.kind === "company" && w.org_id).map((w) => ({ id: w.org_id as string, name: w.name })), [spaces.data]);
  const mine = (spaces.data ?? []).find((w) => w.org_id === orgId);

  let role: PortalRole = "admin";
  if (demo) {
    const as = params.get("as") ?? storedPersona() ?? "";
    role = ROLES.has(as) ? (as as PortalRole) : "admin";
  } else if (mine) {
    role = mine.role === "member" ? "employee" : (mine.role as PortalRole);
    if (pathname.endsWith("/manager")) role = "manager";
  }
  const base = demo ? `/demo/company/${orgId}` : `/company/${orgId}`;
  const orgName = demo ? "Northwind Labs" : mine?.name ?? "Your company";
  return { value: { orgId, orgName, base, role, demo }, ready: demo || !spaces.isPending, companies };
}
