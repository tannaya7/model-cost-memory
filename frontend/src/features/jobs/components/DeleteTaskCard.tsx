/** Delete this one AI task and every call recorded under it, guarded by typing its name. Shown at the bottom of the task's own page,
 *  only to the owner (or a company admin). Other tasks, and the history of the project as a whole, are not touched. */
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useP, useProject } from "../../../app/project";
import { canAdminister, useMyRole } from "../../../app/useMyRole";
import { ApiError, apiFetch } from "../../../shared/api/apiFetch";
import type { components } from "../../../shared/api/generated";
import { jobTitle } from "../jobTitle";

type Deleted = components["schemas"]["JobDeleted"];

export function useDeleteTask(jobName: string) {
  const qc = useQueryClient();
  const { id: projectId } = useProject();
  return useMutation({
    mutationFn: () =>
      apiFetch<Deleted>(`/v1/projects/${encodeURIComponent(projectId)}/jobs/${encodeURIComponent(jobName)}?confirm=${encodeURIComponent(jobName)}`, { method: "DELETE" }),
    // The task's calls were part of every total on every page, so everything cached for this project is out of date.
    onSuccess: () => qc.invalidateQueries(),
  });
}

export function DeleteTaskCard({ jobName }: { jobName: string }) {
  const role = useMyRole();
  const { mode } = useProject();
  const p = useP();
  const navigate = useNavigate();
  const del = useDeleteTask(jobName);
  const [open, setOpen] = useState(false);
  const [typed, setTyped] = useState("");
  const [error, setError] = useState<string | null>(null);
  if (mode !== "owned" || !canAdminister(role)) return null;
  const matches = typed.trim() === jobName;

  const remove = async () => {
    setError(null);
    try {
      await del.mutateAsync();
      navigate(p("/jobs"), { replace: true });
    } catch (err: unknown) {
      setError(err instanceof ApiError || err instanceof Error ? err.message : "The AI task could not be deleted");
    }
  };

  return (
    <section className="mt-8 min-w-0 space-y-3 rounded-card border border-bad/40 p-5" data-testid="delete-task">
      <div>
        <h2 className="text-base font-semibold text-ink">Delete this AI task</h2>
        <p className="mt-0.5 text-xs text-dim [overflow-wrap:anywhere]">
          Removes {jobTitle(jobName)} and every call recorded under it, with its recommendations, alerts and trials. The spending shown on every page goes down by what it
          used. Your other AI tasks are not touched. This cannot be undone. If your code still sends calls under this name, they are refused until you add the task
          again.
        </p>
      </div>
      {!open ? (
        <button type="button" onClick={() => setOpen(true)} className="rounded-md border border-bad/40 bg-surface px-4 py-2 text-xs font-semibold text-bad transition-colors hover:bg-bad-soft">
          Delete this AI task…
        </button>
      ) : (
        <div role="alert" className="space-y-3 rounded-card border border-bad/40 bg-bad-soft p-4">
          <label htmlFor="delete-task-confirm" className="block text-sm font-semibold text-ink [overflow-wrap:anywhere]">
            Type <span className="break-all font-mono">{jobName}</span> to confirm
          </label>
          <input
            id="delete-task-confirm"
            type="text"
            autoComplete="off"
            value={typed}
            onChange={(e) => setTyped(e.target.value)}
            className="w-full rounded-md border border-rule bg-surface px-3 py-2 font-mono text-sm text-ink focus:border-bad focus:outline-none focus:ring-1 focus:ring-bad"
          />
          {error && <p className="text-xs text-bad">{error}</p>}
          <div className="flex items-center gap-2">
            <button type="button" onClick={remove} disabled={!matches || del.isPending} className="rounded-md bg-bad px-3.5 py-1.5 text-xs font-semibold text-on-accent hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-50">
              {del.isPending ? "Deleting…" : "Delete the AI task and its calls"}
            </button>
            <button type="button" onClick={() => { setOpen(false); setTyped(""); setError(null); }} className="rounded-md border border-rule bg-surface px-3.5 py-1.5 text-xs font-semibold text-ink hover:bg-bg">
              Cancel
            </button>
          </div>
        </div>
      )}
    </section>
  );
}
