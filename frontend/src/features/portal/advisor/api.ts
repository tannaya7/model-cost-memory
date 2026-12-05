import { apiFetch } from "../../../shared/api/apiFetch";
import type { Period } from "../api/types";
import type {
  AccountIn, AccountOut, AccountPatch, AdvisorOut, GroupPlanPut, PlanCatalogOut, ScenarioApplyOut, ScenarioIn, ScenarioOut, WhatIfIn, WhatIfOut,
} from "./types";

const org = (id: string) => `/v1/organisations/${encodeURIComponent(id)}`;
const send = (method: string, body?: unknown): RequestInit => ({ method, body: body === undefined ? undefined : JSON.stringify(body) });

export const fetchAdvisor = (orgId: string, period: Period) => apiFetch<AdvisorOut>(`${org(orgId)}/advisor?period=${encodeURIComponent(period)}`);
/** Pure arithmetic: saves nothing. The only POST a sample session may use. */
export const postWhatIf = (orgId: string, body: WhatIfIn) => apiFetch<WhatIfOut>(`${org(orgId)}/advisor/whatif`, send("POST", body));

export const fetchScenarios = (orgId: string) => apiFetch<ScenarioOut[]>(`${org(orgId)}/advisor/scenarios`);
export const createScenario = (orgId: string, body: ScenarioIn) => apiFetch<ScenarioOut>(`${org(orgId)}/advisor/scenarios`, send("POST", body));
export const deleteScenario = (orgId: string, id: string) => apiFetch<null>(`${org(orgId)}/advisor/scenarios/${encodeURIComponent(id)}`, send("DELETE"));
/** Writes TokenHeron's own records only. It never changes a plan at the provider. */
export const applyScenario = (orgId: string, id: string) => apiFetch<ScenarioApplyOut>(`${org(orgId)}/advisor/scenarios/${encodeURIComponent(id)}/apply`, send("POST"));

export const fetchAccounts = (orgId: string) => apiFetch<AccountOut[]>(`${org(orgId)}/accounts`);
export const createAccount = (orgId: string, body: AccountIn) => apiFetch<AccountOut>(`${org(orgId)}/accounts`, send("POST", body));
export const patchAccount = (orgId: string, id: string, body: AccountPatch) => apiFetch<AccountOut>(`${org(orgId)}/accounts/${encodeURIComponent(id)}`, send("PATCH", body));
/** Say which account's seats sit in a group. */
export const putGroupPlan = (orgId: string, groupId: string, body: GroupPlanPut) => apiFetch<AccountOut>(`${org(orgId)}/tree/nodes/${encodeURIComponent(groupId)}/plan`, send("PUT", body));
export const fetchCatalog = () => apiFetch<PlanCatalogOut>("/v1/plans/catalog");

/** A reading: what percent of the plan the provider's usage page shows as used. Uses the existing limits route
 *  (the contract has no readings route of its own), so it needs the group's id to be the team id. */
export const putReading = (orgId: string, groupId: string, percent: number) =>
  apiFetch<unknown>(`${org(orgId)}/teams/${encodeURIComponent(groupId)}/limits`, send("PUT", { week: { measure: "PERCENT", percent } }));
