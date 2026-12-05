import { apiFetch } from "../../../shared/api/apiFetch";
import type { Departure, DepartureSpace, LimitsBody, MyTeam, Sizing, Team, TeamUsage } from "../types";

const org = (id: string) => `/v1/organisations/${encodeURIComponent(id)}`;
const send = (method: string, body: unknown): RequestInit => ({ method, body: JSON.stringify(body) });

export const fetchTeams = (id: string) => apiFetch<Team[]>(`${org(id)}/teams`);
export const createTeam = (id: string, name: string, plan_name: string | null) => apiFetch<Team>(`${org(id)}/teams`, send("POST", { name, plan_name }));
export const renameTeam = (id: string, teamId: string, body: { name?: string; plan_name?: string | null }) =>
  apiFetch<Team>(`${org(id)}/teams/${encodeURIComponent(teamId)}`, send("PATCH", body));
export const deleteTeam = (id: string, teamId: string) => apiFetch<null>(`${org(id)}/teams/${encodeURIComponent(teamId)}`, { method: "DELETE" });
export const putLimits = (id: string, teamId: string, body: LimitsBody) => apiFetch<Team>(`${org(id)}/teams/${encodeURIComponent(teamId)}/limits`, send("PUT", body));
export const setMemberTeam = (id: string, userId: string, teamId: string | null) =>
  apiFetch<unknown>(`${org(id)}/members/${encodeURIComponent(userId)}/team`, send("PUT", { team_id: teamId }));
export const fetchUsage = (id: string, weeks: number) => apiFetch<TeamUsage>(`${org(id)}/teams/usage?weeks=${weeks}`);
export const fetchSizing = (id: string, teamId: string) => apiFetch<Sizing>(`${org(id)}/teams/${encodeURIComponent(teamId)}/sizing`);
export const depart = (id: string, userId: string, space: DepartureSpace, handoverTo?: string) =>
  apiFetch<Departure>(`${org(id)}/members/${encodeURIComponent(userId)}/departure`, send("POST", { space, rotate_keys: true, handover_to: handoverTo ?? null }));
export const fetchMyTeam = (id: string) => apiFetch<MyTeam>(`${org(id)}/me/team`);
export const countProject = (id: string, projectId: string, count: boolean) =>
  apiFetch<MyTeam>(`${org(id)}/me/projects/${encodeURIComponent(projectId)}/team-count`, send("PUT", { count }));
