import { useMutation, useQuery } from "@tanstack/react-query";
import { apiFetch } from "../../../shared/api/apiFetch";

const org = (id: string) => `/v1/organisations/${encodeURIComponent(id)}`;

/** Shapes from auth/portal_schemas.py (INVITES AND JOIN). */
export type InviteCheck = { ok: boolean; company_name: string | null; group_name: string | null; message: string };
export type JoinCode = { code: string; command: string; expires_at: string };
export type ConnectLine = { command: string; note: string };

export const checkInvite = (token: string) => apiFetch<InviteCheck>(`/v1/invites/${encodeURIComponent(token)}/check`);
export const makeJoinCode = (orgId: string) => apiFetch<JoinCode>(`${org(orgId)}/join/code`, { method: "POST" });
export const fetchConnectLine = (orgId: string) => apiFetch<ConnectLine>(`${org(orgId)}/connect-line`);

/** Is this invite link good? Anything odd in the answer (a failure, or not the shape we expect) is "unknown", never a block. */
export function useInviteCheck(token: string) {
  return useQuery({
    queryKey: ["portal", "invite-check", token],
    queryFn: async (): Promise<InviteCheck | null> => {
      try {
        const r = await checkInvite(token);
        return r && typeof r === "object" && typeof (r as InviteCheck).ok === "boolean" ? r : null;
      } catch {
        return null;
      }
    },
    enabled: Boolean(token),
    retry: false,
    staleTime: 60_000,
  });
}

export const useJoinCode = () => useMutation({ mutationFn: (orgId: string) => makeJoinCode(orgId) });
export const useConnectLine = (orgId: string, enabled = true) =>
  useQuery({ queryKey: ["portal", orgId, "connect-line"], queryFn: () => fetchConnectLine(orgId), enabled: enabled && Boolean(orgId), retry: false });
