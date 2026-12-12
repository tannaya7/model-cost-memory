/** The plan a project is on and what each plan-gated feature says when it is missing.
 *  TODO(integrator): once `npm run gen:types` runs, `plan`, `entitlements` and `can_switch_plan` come from ProjectOut; drop the hand types. */
import { ApiError } from "../../shared/api/apiFetch";

export type Plan = "free" | "pro";
export type PlanFeature = "retest" | "plan_fee";

export interface ProjectPlanFields {
  plan?: Plan;
  entitlements?: Partial<Record<PlanFeature, boolean>>;
  can_switch_plan?: boolean;
}

/** The server's table is the truth; these are the same sentences, for pages that explain before any request is made. */
export const MISSING_TEXT: Record<PlanFeature, string> = {
  retest: "Trials are on the Pro plan. They let you run the same prompts on another model to check quality and cost before you switch.",
  plan_fee: "Real dollar cost from your plan fee is on the Pro plan. Free shows token use and list price.",
};

export interface NotOnPlanInfo {
  feature: string;
  plan: string;
  requiredPlan: string;
  missing: string[];
  message: string;
}

/** A 403 `{error: "not_on_plan", ...}` from the API (FastAPI wraps it in `detail`), or null for any other error. */
export function notOnPlan(err: unknown): NotOnPlanInfo | null {
  if (!(err instanceof ApiError) || err.status !== 403) return null;
  const raw = err.body as { detail?: unknown; error?: unknown } | null;
  const d = (raw && typeof raw === "object" && "detail" in raw ? raw.detail : raw) as Record<string, unknown> | null;
  if (!d || typeof d !== "object" || d.error !== "not_on_plan") return null;
  const missing = Array.isArray(d.missing) ? d.missing.map(String) : [];
  return {
    feature: String(d.feature ?? ""),
    plan: String(d.plan ?? "free"),
    requiredPlan: String(d.required_plan ?? "pro"),
    missing,
    message: String(d.message ?? missing[0] ?? ""),
  };
}
