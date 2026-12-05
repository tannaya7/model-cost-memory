/** The single biggest calls in a period, across every AI task, so the most expensive ones can be looked at first. */
import { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { useP } from "../../app/project";
import { fetchRuns } from "../../features/runs/api/runsApi";
import { jobTitle } from "../../features/jobs/jobTitle";
import { canAdminister, useMyRole } from "../../app/useMyRole";
import { useProject } from "../../app/project";
import { ExportButton } from "../../features/exports/ExportButton";
import { Segmented } from "../../ui/primitives";
import { count, usd } from "../../ui/format";

type Big = { tokens_in: number; tokens_out: number; cache_read_tokens: number; cache_write_tokens: number; reasoning_tokens?: number | null };

/** What made one call big and what usually helps, from that call's own numbers only. A pointer, not a promise. */
export function whyBig(r: Big): string {
  const input = r.tokens_in + r.cache_read_tokens + r.cache_write_tokens;
  const total = input + r.tokens_out;
  if (total === 0) return "No token counts were reported.";
  if (r.tokens_out / total > 0.5) {
    if (r.reasoning_tokens && r.reasoning_tokens / Math.max(1, r.tokens_out) > 0.6) return "Mostly the AI thinking before it answered. A lower effort setting may help.";
    return "A long answer. Ask for a shorter one, or set a maximum length.";
  }
  if (r.cache_read_tokens / Math.max(1, input) > 0.5) return "Long input, but mostly read back from the cache, which costs less. Keep the start of your instructions the same every time.";
  if (input > 20000 && r.cache_read_tokens === 0) return "A very long input and none of it reused from the cache. Put the fixed instructions first so they can be cached, and send only the text the task needs.";
  return "Mostly input. Send only the text the task needs.";
}

export function HeaviestCallsBody({ days }: { days: number }) {
  const [sort, setSort] = useState<"tokens" | "cost">("tokens");
  const p = useP();
  const role = useMyRole();
  const { mode: scope } = useProject();
  const canExport = scope === "owned" && canAdminister(role);
  const q = useQuery({
    queryKey: ["runs", "heaviest", sort, days],
    queryFn: () => fetchRuns({ sort, days, limit: 10 }),
    staleTime: 60_000,
  });
  const rows = q.data?.items ?? [];
  return (
    <div>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-dim">Look at the biggest ones first: shorter instructions or less repeated text saves the most.</p>
        <Segmented
          label="Biggest by"
          value={sort}
          options={[{ value: "tokens", label: "Tokens" }, { value: "cost", label: "Cost" }]}
          onChange={(v) => setSort(v === "cost" ? "cost" : "tokens")}
        />
      </div>
      {canExport && (
        <div className="mt-3">
          <ExportButton path={`/v1/runs/export.csv?days=${days}`} what={`every call of the last ${days} days`} title={`Download every call of the last ${days} days as a CSV file`}>Download all calls (CSV)</ExportButton>
        </div>
      )}
      {q.isLoading && <p className="mt-3 text-sm text-dim" role="status">Loading…</p>}
      {q.isError && <p className="mt-3 text-sm text-dim" role="alert">We could not load the biggest calls. Try again in a moment.</p>}
      {q.data && rows.length === 0 && <p className="mt-3 text-sm text-dim">No calls in the last {days} days.</p>}
      {rows.length > 0 && (
        <div className="mt-3 overflow-x-auto">
          <table className="w-full min-w-[760px] border-collapse text-left text-sm">
            <thead>
              <tr className="text-xs text-dim">
                <th className="py-1 pr-2 font-semibold">When</th>
                <th className="py-1 pr-2 font-semibold">AI task</th>
                <th className="py-1 pr-2 font-semibold">Model</th>
                <th className="py-1 pr-2 text-right font-semibold">Tokens in / out</th>
                <th className="py-1 pr-2 text-right font-semibold">Cost (list price)</th>
                <th className="py-1 font-semibold">Why it is big</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.run_id} className="border-t border-rule">
                  <td className="whitespace-nowrap py-1.5 pr-2 text-dim">{new Date(r.created_at).toLocaleString("en", { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" })}</td>
                  <td className="py-1.5 pr-2">{r.job ? <Link className="underline" to={p(`/jobs/${encodeURIComponent(r.job)}`)}>{jobTitle(r.job)}</Link> : <span className="text-dim">Unnamed calls</span>}</td>
                  <td className="py-1.5 pr-2 font-mono text-xs">{r.model}</td>
                  <td className="py-1.5 pr-2 text-right font-mono">{count(r.tokens_in)} / {count(r.tokens_out)}</td>
                  <td className="py-1.5 pr-2 text-right font-mono">{r.cost_usd === null ? "no price" : usd(r.cost_usd)}</td>
                  <td className="py-1.5 text-xs text-dim">{whyBig(r)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
