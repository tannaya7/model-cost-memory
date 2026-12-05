import { apiFetch } from "../../../shared/api/apiFetch";
import type { HomeResponse, Period } from "./types";
import { homeFromReal, type RealHome } from "./real";

const org = (id: string) => `/v1/organisations/${encodeURIComponent(id)}`;

/** One bundled call for the Home screen: tiles, spend by group, next steps and alerts. */
export const fetchHome = (orgId: string, period: Period) => apiFetch<RealHome>(`${org(orgId)}/home?period=${encodeURIComponent(period)}`).then((r) => homeFromReal(r, period)) as Promise<HomeResponse>;
