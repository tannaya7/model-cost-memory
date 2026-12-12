/** Time to answer: the average and the slowest 5 in 100 calls, per task and per model. Only calls that reported a time are counted. */
import { useLatency, type LatencyRow } from "../../features/insights/api/latencyApi";
import { jobTitle } from "../../features/jobs/jobTitle";
import { count } from "../../ui/format";

function ms(v: number): string {
  return v >= 1000 ? `${(v / 1000).toFixed(1)} s` : `${Math.round(v)} ms`;
}

function Table({ title, rows, asTask }: { title: string; rows: LatencyRow[]; asTask?: boolean }) {
  return (
    <div className="min-w-0">
      <h3 className="text-sm font-semibold">{title}</h3>
      <table className="mt-2 w-full border-collapse text-left text-sm">
        <thead>
          <tr className="text-xs text-dim">
            <th className="py-1 pr-2 font-semibold">{asTask ? "AI task" : "Model"}</th>
            <th className="py-1 pr-2 text-right font-semibold">Calls</th>
            <th className="py-1 pr-2 text-right font-semibold">Average</th>
            <th className="py-1 text-right font-semibold" title="95 out of 100 calls answered at least this fast">Slowest 5 in 100</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.name} className="border-t border-rule">
              <td className="py-1.5 pr-2">{asTask ? jobTitle(r.name) : <span className="font-mono text-xs">{r.name}</span>}</td>
              <td className="py-1.5 pr-2 text-right text-dim">{count(r.calls)}</td>
              <td className="py-1.5 pr-2 text-right font-mono">{ms(r.avg_ms)}</td>
              <td className="py-1.5 text-right font-mono">{ms(r.p95_ms)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function LatencyBody({ days }: { days: number }) {
  const q = useLatency(days);
  if (q.isLoading) return <p className="text-sm text-dim" role="status">Loading…</p>;
  if (q.isError || !q.data) return <p className="text-sm text-dim" role="alert">We could not load the time to answer. Try again in a moment.</p>;
  if (q.data.by_task.length === 0 && q.data.by_model.length === 0) {
    return <p className="text-sm text-dim">No call in the last {days} days reported how long it took to answer.</p>;
  }
  return (
    <div className="grid gap-6 md:grid-cols-2">
      <Table title="By AI task" rows={q.data.by_task} asTask />
      <Table title="By model" rows={q.data.by_model} />
    </div>
  );
}
