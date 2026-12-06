/** The owner's plan switch. Shown only when the API says this account may use it (`can_switch_plan`); nothing else in the app changes a plan. */
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { apiFetch } from "../../shared/api/apiFetch";
import { Button, Panel, PanelHeader } from "../../ui/primitives";
import { projectDetailKey, projectsKey } from "../projects/hooks/useProjects";
import type { Plan, ProjectPlanFields } from "./notOnPlan";

export function PlanSwitch({ project }: { project: { project_id: string } & ProjectPlanFields }) {
  const qc = useQueryClient();
  const change = useMutation({
    mutationFn: (plan: Plan) =>
      apiFetch(`/v1/projects/${encodeURIComponent(project.project_id)}/plan`, { method: "PATCH", body: JSON.stringify({ plan }) }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: projectsKey });
      void qc.invalidateQueries({ queryKey: projectDetailKey(project.project_id) });
    },
  });
  if (!project.can_switch_plan) return null;
  const plan: Plan = project.plan ?? "free";
  const other: Plan = plan === "pro" ? "free" : "pro";
  return (
    <Panel id="plan" className="scroll-mt-24 p-5 md:p-6" data-testid="plan-switch">
      <PanelHeader title="Plan (owner only)" hint="Which features this project has. Only server owners see this." />
      <p className="mt-3 text-sm text-dim">This project is on the <span className="font-semibold text-ink">{plan === "pro" ? "Pro" : "Free"}</span> plan.</p>
      <div className="mt-3">
        <Button variant="secondary" size="sm" disabled={change.isPending} onClick={() => change.mutate(other)}>
          Move to {other === "pro" ? "Pro" : "Free"}
        </Button>
      </div>
      {change.isError && <p role="alert" className="mt-2 text-sm text-bad">{change.error instanceof Error ? change.error.message : "Could not change the plan"}</p>}
    </Panel>
  );
}
