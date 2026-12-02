import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { fetchGroups, ignoreGroup, nameGroup } from "../api/groupsApi";
import type { GroupNameRequest } from "../api/types";
import { jobsKey } from "../../jobs/hooks/useJobs";

export const groupsKey = ["groups"] as const;

/** Groups of calls that do not belong to an AI task yet. Checked again every 15 s while there are some. */
export function useGroups() {
  return useQuery({
    queryKey: groupsKey,
    queryFn: () => fetchGroups("candidate"),
    refetchInterval: (query) => ((query.state.data?.length ?? 0) > 0 ? 15_000 : false),
  });
}

function useRefresh() {
  const client = useQueryClient();
  return () => Promise.all([client.invalidateQueries({ queryKey: groupsKey }), client.invalidateQueries({ queryKey: jobsKey })]);
}

export function useNameGroup() {
  const refresh = useRefresh();
  return useMutation({
    mutationFn: ({ groupId, body }: { groupId: string; body: GroupNameRequest }) => nameGroup(groupId, body),
    onSuccess: refresh,
  });
}

export function useIgnoreGroup() {
  const refresh = useRefresh();
  return useMutation({ mutationFn: (groupId: string) => ignoreGroup(groupId), onSuccess: refresh });
}
