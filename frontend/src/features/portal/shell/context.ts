import { createContext, useContext } from "react";
import type { PortalRole } from "../api/types";

/** What every portal screen needs to know about where it is: which company, the address it lives under,
 *  the person's role, and whether this is the sample company. PortalFrame provides it. */
export type PortalContextValue = {
  orgId: string;
  orgName: string;
  /** The address the company's pages live under: "/company/abc" or "/demo/company/abc". */
  base: string;
  role: PortalRole;
  demo: boolean;
};

export const PortalContext = createContext<PortalContextValue>({ orgId: "", orgName: "", base: "", role: "admin", demo: false });
export const usePortal = () => useContext(PortalContext);
