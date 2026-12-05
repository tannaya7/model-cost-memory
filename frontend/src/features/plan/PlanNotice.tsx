/** Shown once, at the top of a project's pages, after the server owner changed its plan. Dismissing it clears it for good. */
import { useProject as useScope } from "../../app/project";
import { Button } from "../../ui/primitives";
import { useProject } from "../projects/hooks/useProjects";
import { useDismissPlanNotice } from "./upgrade";

export function PlanNotice() {
  const scope = useScope();
  const owned = scope.mode === "owned" ? scope.id : "";
  const project = useProject(owned || undefined);
  const dismiss = useDismissPlanNotice(owned);
  const notice = (project.data as { plan_notice?: "pro" | "free" | null } | undefined)?.plan_notice;
  if (!owned || !notice) return null;
  return (
    <div role="status" data-testid="plan-notice" className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-[12px] border border-accent/40 bg-accent/10 p-4 text-sm">
      <p className="max-w-3xl text-ink">
        {notice === "pro"
          ? <><strong>You are on Pro now.</strong> You can start trials on other models, and a flat plan fee can be shared across your AI tasks as real dollars.</>
          : <><strong>Your project is on the Free plan now.</strong> Trials on other models and plan-fee sharing are switched off. Everything we recorded is still here.</>}
      </p>
      <Button size="sm" variant="primary" disabled={dismiss.isPending} onClick={() => dismiss.mutate()}>Got it</Button>
    </div>
  );
}
