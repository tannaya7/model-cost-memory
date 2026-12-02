import { apiFetch } from "../../../shared/api/apiFetch";
import type { HomeResponse, Period } from "./types";

const org = (id: string) => `/v1/organisations/${encodeURIComponent(id)}`;

/** One bundled call for the Home screen: tiles, spend by group, next steps and alerts. */
export const fetchHome = (orgId: string, period: Period) => apiFetch<HomeResponse>(`${org(orgId)}/home?period=${encodeURIComponent(period)}`);
