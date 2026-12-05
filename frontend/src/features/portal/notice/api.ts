import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiFetch } from "../../../shared/api/apiFetch";

const org = (id: string) => `/v1/organisations/${encodeURIComponent(id)}`;

/** Shapes from auth/privacy_mode.py (AckStatusOut) and the notice routes. */
export type AckStatus = { must_accept: boolean; notice_version: string; change_pending: boolean; message: string; starts_by?: string | null };
export type NoticeFull = { version: string; sections: Array<{ heading: string; body: string[] }>; acknowledged?: boolean };

export const useAckStatus = (orgId: string) =>
  useQuery({ queryKey: ["portal", orgId, "ack-status"], queryFn: () => apiFetch<AckStatus>(`${org(orgId)}/privacy/acknowledgement-status`), enabled: Boolean(orgId), retry: false, staleTime: 30_000 });

export const useNoticeToAccept = (orgId: string, enabled: boolean) =>
  useQuery({ queryKey: ["portal", orgId, "notice-to-accept"], queryFn: () => apiFetch<NoticeFull>(`${org(orgId)}/notice`), enabled: enabled && Boolean(orgId), retry: false });

/** Sends the version the server gave, never a fixed one. */
export function useAcceptNotice(orgId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (version: string) => apiFetch<unknown>(`${org(orgId)}/notice/ack`, { method: "POST", body: JSON.stringify({ version }) }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["portal", orgId, "ack-status"] });
      void qc.invalidateQueries({ queryKey: ["portal", orgId, "notice-to-accept"] });
      void qc.invalidateQueries({ queryKey: ["portal", orgId, "settings", "privacy"] });
    },
  });
}
