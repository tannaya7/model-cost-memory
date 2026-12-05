/** "Getting started": what to do after the first calls arrive, in the order that unlocks the most. Each step says WHY it helps and links to
 *  the place to do it. It reads real data (is a task named, is a check chosen, is a limit set, is an alert address set), ticks itself, and
 *  disappears when everything is done or the owner hides it. Only the owner (or a company admin) of a project sees it. */
import { useState } from "react";
import { Link } from "react-router-dom";
import { useP, useProject as useScope } from "../../app/project";
import { canAdminister, useMyRole } from "../../app/useMyRole";
import { useGroups } from "../groups/hooks/useGroups";
import { useJobs } from "../jobs/hooks/useJobs";
import { useLimits } from "../limits/hooks/useLimits";
import { useProject } from "../projects/hooks/useProjects";
import { Button, Panel, PanelHeader } from "../../ui/primitives";

export interface Step {
  id: string;
  title: string;
  why: string;
  done: boolean;
  to: string;
  go: string;
}

/** The steps for a project, from what is already true about it. Pure, so it can be tested without a screen. */
export function stepsFor(a: {
  p: (path: string) => string;
  callsSeen: boolean;
  unnamedGroups: number;
  jobCount: number;
  hasAutomaticCheck: boolean;
  hasLimit: boolean;
  hasAlertAddress: boolean;
  hasPlanLimit?: boolean;
  billing: "per_use" | "subscription" | "both";
  firstJob?: string;
}): Step[] {
  const { p } = a;
  const flat = a.billing === "subscription";
  const out: Step[] = [
    {
      id: "name",
      title: a.unnamedGroups > 0 ? `Name your ${a.unnamedGroups === 1 ? "group" : "groups"} of calls` : "Name your groups of calls",
      why: "Your calls arrive in groups. You name each group once, and from then on its calls are sorted into that AI task by themselves.",
      done: a.jobCount > 0 && a.unnamedGroups === 0,
      to: `${p("/jobs")}#new-groups`,
      go: "Open AI tasks",
    },
    {
      id: "check",
      title: "Tell us how to check the answers",
      why: "Without a check we can show cost and speed, but not whether a cheaper model would answer as well. A check is what lets us suggest one safely.",
      done: a.hasAutomaticCheck,
      to: a.firstJob ? p(`/jobs/${encodeURIComponent(a.firstJob)}`) : p("/jobs"),
      go: "Choose a check",
    },
  ];
  if (flat) out.splice(out.findIndex((x) => x.id === "check"), 1);
  if (a.billing !== "subscription") {
    out.push({
      id: "limit",
      title: "Set a monthly limit",
      why: "Tell us the most you want to spend a month. We show how long it lasts at your current pace and warn you before you reach it. It never stops your app.",
      done: a.hasLimit,
      to: `${p("/settings")}#budget`,
      go: "Set a limit",
    });
  }
  if (a.billing !== "per_use") {
    out.push({
      id: "plan-limit",
      title: "Tell us your plan's weekly allowance",
      why: "Enter how much of your plan's weekly allowance you have used, as your plan page shows it. We then tell you how long it lasts at your pace, and warn you before it runs out, so you do not use it all in the first days.",
      done: Boolean(a.hasPlanLimit),
      to: `${p("/settings")}#limits`,
      go: "Add your allowance",
    });
  }
  out.push({
    id: "alerts",
    title: "Get alerts in Slack or Discord",
    why: "We warn you when tokens suddenly jump, for example an agent stuck in a loop, so you can stop it before it costs you money. Without an address, alerts only show on this site.",
    done: a.hasAlertAddress,
    to: `${p("/settings")}#alerts`,
    go: "Add an alert address",
  });
  return out;
}

const dismissedKey = (projectId: string) => `mcm:getting-started:hidden:${projectId}`;
function wasHidden(projectId: string): boolean {
  try { return window.localStorage.getItem(dismissedKey(projectId)) === "1"; } catch { return false; }
}

export function GettingStarted() {
  const scope = useScope();
  const role = useMyRole();
  const p = useP();
  const owned = scope.mode === "owned" ? scope.id : "";
  const project = useProject(owned || undefined);
  const jobs = useJobs();
  const groups = useGroups();
  const limits = useLimits();
  const [hidden, setHidden] = useState(() => (owned ? wasHidden(owned) : false));
  if (!owned || !canAdminister(role) || hidden || !project.data || !jobs.data || !groups.data) return null;

  const list = jobs.data;
  const unnamed = groups.data.length;
  const callsSeen = unnamed > 0 || list.some((j) => j.run_count > 0);
  if (!callsSeen) return null; // before the first call the "waiting for your first call" panel is the guide
  const detail = project.data as { monthly_budget_usd?: number | null; webhook_url?: string | null; billing_mode?: string };
  const billing = detail.billing_mode === "subscription" || detail.billing_mode === "both" ? detail.billing_mode : "per_use";
  const steps = stepsFor({
    p, callsSeen, unnamedGroups: unnamed, jobCount: list.length,
    hasAutomaticCheck: list.some((j) => j.check_kind !== "LATE_LABEL"),
    hasLimit: detail.monthly_budget_usd != null,
    hasAlertAddress: Boolean(detail.webhook_url),
    hasPlanLimit: (limits.data?.length ?? 0) > 0,
    billing, firstJob: list.find((j) => j.check_kind === "LATE_LABEL")?.name ?? list[0]?.name,
  });
  const done = steps.filter((s) => s.done).length;
  if (done === steps.length) return null;

  return (
    <Panel className="p-5 md:p-6" data-testid="getting-started">
      <PanelHeader title="Getting started" hint={`${done} of ${steps.length} done. Each step makes the advice on this site better.`} />
      <ol className="mt-3 flex flex-col divide-y divide-rule">
        {steps.map((s) => (
          <li key={s.id} className="flex flex-wrap items-start justify-between gap-3 py-3 text-sm" data-done={s.done}>
            <div className="flex min-w-0 max-w-3xl items-start gap-3">
              <span aria-hidden="true" className={s.done ? "mt-0.5 font-bold text-good" : "mt-0.5 text-muted"}>{s.done ? "✓" : "○"}</span>
              <div>
                <p className={s.done ? "font-semibold text-dim line-through" : "font-semibold text-ink"}>{s.title}<span className="sr-only">{s.done ? " (done)" : " (not done yet)"}</span></p>
                {!s.done && <p className="mt-0.5 text-dim">{s.why}</p>}
              </div>
            </div>
            {!s.done && <Link to={s.to} className="shrink-0 font-semibold text-accent-ink hover:underline">{s.go} →</Link>}
          </li>
        ))}
      </ol>
      <div className="mt-2 flex justify-end">
        <Button
          variant="ghost" size="sm"
          onClick={() => { try { window.localStorage.setItem(dismissedKey(owned), "1"); } catch { /* the choice just is not remembered */ } setHidden(true); }}
        >Hide this</Button>
      </div>
    </Panel>
  );
}
