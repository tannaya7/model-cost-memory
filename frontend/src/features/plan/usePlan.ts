import { useProject as useScope } from "../../app/project";
import { useProject } from "../projects/hooks/useProjects";
import type { Plan, PlanFeature, ProjectPlanFields } from "./notOnPlan";

/**
 * The plan of the project being viewed. Until it is known (loading, a project key, the public demo) every feature counts as
 * available: the server is what enforces a plan, and a page must never hide something on a guess.
 */
export function usePlan(): { plan: Plan | null; has: (feature: PlanFeature) => boolean; canSwitch: boolean; ready: boolean } {
  const scope = useScope();
  const owned = scope.mode === "owned" ? scope.id : "";
  const query = useProject(owned || undefined);
  const data = query.data as (ProjectPlanFields & object) | undefined;
  const plan = data?.plan ?? null;
  const has = (feature: PlanFeature) => data?.entitlements?.[feature] ?? true;
  return { plan, has, canSwitch: Boolean(data?.can_switch_plan), ready: !owned || !query.isPending };
}
