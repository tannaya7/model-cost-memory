import { apiFetch } from "../../../shared/api/apiFetch";
import type { Job } from "../../../shared/api/types";
import type { CheckPreview, Rule } from "./types";

/** Save the rules for a task (every edit raises the task's rules version on the server), or turn rule checking off with null. */
export const saveRules = (name: string, rules: Rule[] | null) =>
  apiFetch<Job>(`/v1/jobs/${encodeURIComponent(name)}`, {
    method: "PATCH",
    body: JSON.stringify(rules ? { check_kind: "RULES", check_config: { rules } } : { check_kind: "LATE_LABEL", check_config: {} }),
  });

/** Try rules (the unsaved ones in the editor) on a sample answer. The sample is judged and thrown away by the server. */
export const previewRules = (name: string, sample: string, rules: Rule[]) =>
  apiFetch<CheckPreview>(`/v1/jobs/${encodeURIComponent(name)}/check-preview`, {
    method: "POST",
    body: JSON.stringify({ sample_output: sample, check_config: { rules } }),
  });
