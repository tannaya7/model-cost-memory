import { useMutation, useQueryClient } from "@tanstack/react-query";
import { jobsKey } from "../hooks/useJobs";
import { previewRules, saveRules } from "./rulesApi";
import type { Rule } from "./types";

export function useSaveRules(name: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (rules: Rule[] | null) => saveRules(name, rules),
    onSuccess: () => client.invalidateQueries({ queryKey: jobsKey }),
  });
}

export function usePreviewRules(name: string) {
  return useMutation({ mutationFn: ({ sample, rules }: { sample: string; rules: Rule[] }) => previewRules(name, sample, rules) });
}
