/** Health signals: warning signs read from a call's own record (a tool step failed, the provider returned an error, the model declined).
 *  They are never a check that an answer is right and never change a verdict. The response shape comes from the generated contract. */
import type { components } from "../../shared/api/generated";

export type HealthFlag = "TOOL_FAILED" | "API_ERROR" | "REFUSED";
export type JobHealth = components["schemas"]["JobHealthOut"];

export const HEALTH_FLAG_TEXT: Record<HealthFlag, string> = {
  TOOL_FAILED: "A tool step failed",
  API_ERROR: "The provider returned an error",
  REFUSED: "The model declined to answer",
};

export const HEALTH_NOT_A_CHECK = "These are warning signs, not a check that answers are right. They never change the verdict.";

/** The flags on a run (RunOut.health_flags; an older server sends none). Unknown flags are ignored. */
export function healthFlagsOf(run: { health_flags?: string[] } | object | null | undefined): HealthFlag[] {
  const raw = (run as { health_flags?: string[] } | null | undefined)?.health_flags;
  return Array.isArray(raw) ? (raw.filter((f) => f in HEALTH_FLAG_TEXT) as HealthFlag[]) : [];
}
