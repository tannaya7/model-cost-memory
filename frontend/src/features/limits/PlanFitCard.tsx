/** "Is your plan the right size?" From the last finished periods of each usage limit: mostly used, barely used, or about right. Only the
 *  person's own recorded use and the allowance they entered; it never names another company's plan, and it says what it cannot see. */
import { useQuery } from "@tanstack/react-query";
import { apiFetch } from "../../shared/api/apiFetch";
import type { components } from "../../shared/api/generated";
import { Panel, PanelHeader } from "../../ui/primitives";

export type LimitFit = components["schemas"]["LimitFitOut"];

const HEADLINE: Record<LimitFit["state"], string> = {
  UNKNOWN: "Not enough to judge yet",
  UNDER_USED: "You may not need this much",
  ABOUT_RIGHT: "This looks like a fit",
  TIGHT: "You are close to the edge",
};

export function useLimitFit(enabled = true) {
  return useQuery({ queryKey: ["limits", "fit"], queryFn: () => apiFetch<LimitFit[]>("/v1/limits/fit"), enabled, staleTime: 60_000 });
}

export function PlanFitCard() {
  const q = useLimitFit();
  if (!q.data || q.data.length === 0) return null;
  return (
    <Panel className="p-5 md:p-6" data-testid="plan-fit">
      <PanelHeader title="Is your plan the right size?" hint="From the last finished periods of each allowance you entered. We never name another company's plan." />
      <ul className="mt-3 flex flex-col gap-4">
        {q.data.map((f) => (
          <li key={f.limit_id} className="text-sm">
            <p className="font-semibold text-ink">{f.name}: {HEADLINE[f.state]}</p>
            <p className="mt-0.5 text-dim">{f.message}</p>
            {f.windows.length > 0 && (
              <ul className="mt-2 flex flex-col gap-1" aria-label={`Share of ${f.name} used in each finished period`}>
                {f.windows.map((w) => (
                  <li key={w.start} className="flex items-center gap-2 text-xs text-muted">
                    <span className="w-28 shrink-0">Week of {new Date(w.start).toLocaleDateString("en", { month: "short", day: "numeric" })}</span>
                    <span className="h-2 flex-1 overflow-hidden rounded-full bg-surface-2" aria-hidden="true"><span className="block h-full bg-accent" style={{ width: `${Math.min(100, Math.round(w.share_used * 100))}%` }} /></span>
                    <span className="tabular w-10 text-right text-ink">{Math.round(w.share_used * 100)}%</span>
                  </li>
                ))}
              </ul>
            )}
          </li>
        ))}
      </ul>
    </Panel>
  );
}
