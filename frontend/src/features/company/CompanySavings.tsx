/** "Where the company could save": each AI task whose own checked answers say a cheaper model passes, added up. Totals, model names and task
 *  code names only. An estimate at list prices, never money saved, and nothing is changed by looking. */
import { useQuery } from "@tanstack/react-query";
import { apiFetch } from "../../shared/api/apiFetch";
import type { components } from "../../shared/api/generated";
import { count, usd } from "../../ui/format";
import { Panel } from "../../ui/primitives";

export type CompanySavings = components["schemas"]["CompanySavingsOut"];

export function useCompanySavings(orgId: string) {
  return useQuery({
    queryKey: ["company-savings", orgId],
    queryFn: () => apiFetch<CompanySavings>(`/v1/organisations/${encodeURIComponent(orgId)}/savings`),
    enabled: Boolean(orgId),
    retry: false,
    staleTime: 60_000,
  });
}

export function CompanySavingsPanel({ orgId }: { orgId: string }) {
  const q = useCompanySavings(orgId);
  if (q.isError) return null; // a role that may not see it simply does not get the panel
  const items = q.data?.items ?? [];
  return (
    <Panel className="p-5" aria-label="Where the company could save" data-testid="company-savings">
      <h2 className="text-lg font-semibold">Where the company could save</h2>
      {q.isPending || !q.data || !Array.isArray(q.data.items) ? (
        <p className="mt-2 text-sm text-dim" role="status">Loading…</p>
      ) : items.length === 0 ? (
        <p className="mt-2 text-sm text-dim">
          No AI task has a proven cheaper model yet ({count(q.data.tasks_checked)} {q.data.tasks_checked === 1 ? "task" : "tasks"} looked at in {count(q.data.projects_checked)}{" "}
          {q.data.projects_checked === 1 ? "project" : "projects"}). This fills in when a task&apos;s own checked answers show that a cheaper model passes.
        </p>
      ) : (
        <>
          <p className="mt-2 text-sm text-dim">
            About <span className="font-semibold text-ink">{usd(q.data.total_monthly_saving_usd)} a month</span> across {items.length}{" "}
            {items.length === 1 ? "AI task" : "AI tasks"}, if the last 30 days repeat.
          </p>
          <ul className="mt-3 flex flex-col divide-y divide-rule text-sm">
            {items.map((i) => (
              <li key={`${i.project_id}/${i.task}`} className="flex flex-wrap items-baseline justify-between gap-2 py-2">
                <span>
                  <span className="font-semibold text-ink">{i.project_name}</span> · <span className="font-mono text-xs">{i.task}</span>
                  <span className="block text-xs text-muted">{i.current_model} → {i.recommended_model}, {count(i.calls_per_month)} calls a month</span>
                </span>
                <span className="tabular font-semibold text-ink">{usd(i.monthly_saving_usd)} / month</span>
              </li>
            ))}
          </ul>
        </>
      )}
      {q.data && <p className="mt-3 text-xs text-muted">{q.data.note}</p>}
    </Panel>
  );
}
