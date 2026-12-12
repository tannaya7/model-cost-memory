import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useProject } from "../../../app/project";
import { clearRunText } from "../api/runsApi";

export function useClearRunText(runId: string) {
  const queryClient = useQueryClient();
  const { id: projectId } = useProject();
  return useMutation({
    mutationFn: () => clearRunText(projectId, runId),
    // The call's text is gone from its detail, and any list that showed a preview of it is out of date.
    onSettled: () => queryClient.invalidateQueries({ queryKey: ["runs"] }),
  });
}
