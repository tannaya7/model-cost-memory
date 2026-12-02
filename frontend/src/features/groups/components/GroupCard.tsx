import { useId, useRef, useState } from "react";
import { ApiError } from "../../../shared/api/apiFetch";
import { Button, Pill } from "../../../ui/primitives";
import { InlineConfirm } from "../../../ui/InlineConfirm";
import { count, shortDate } from "../../../ui/format";
import { jobTitle } from "../../jobs/jobTitle";
import { useJobs } from "../../jobs/hooks/useJobs";
import { codeName } from "../../jobs/taskName";
import { useIgnoreGroup, useNameGroup } from "../hooks/useGroups";
import type { CallGroup } from "../api/types";
import { NameGroupForm } from "./NameGroupForm";

type Mode = "idle" | "name" | "existing" | "ignore";

const message = (e: unknown) => (e instanceof ApiError || e instanceof Error ? e.message : "Something went wrong. Please try again.");

export function GroupCard({ group, onNamed, onIgnored }: { group: CallGroup; onNamed: (jobName: string, routed: number) => void; onIgnored: () => void }) {
  const id = useId();
  const [mode, setMode] = useState<Mode>("idle");
  const [existing, setExisting] = useState("");
  const [error, setError] = useState<string | null>(null);
  const actions = useRef<HTMLDivElement>(null);
  const jobs = useJobs();
  const naming = useNameGroup();
  const ignoring = useIgnoreGroup();

  // Back to the buttons, with focus on the first one so a keyboard user is not lost.
  const close = () => {
    setMode("idle");
    setError(null);
    setTimeout(() => actions.current?.querySelector("button")?.focus(), 0);
  };
  const submit = (body: { name: string; description: string | null } | { existing_job: string }) => {
    setError(null);
    // mutateAsync, not mutate with callbacks: the card is gone once the list refreshes, and the message must still be shown.
    // The server wants the short code name ("read-invoices"), like POST /v1/jobs; the person typed plain words ("Read invoices").
    const payload = "name" in body ? { ...body, name: codeName(body.name) } : body;
    naming.mutateAsync({ groupId: group.group_id, body: payload }).then((r) => onNamed(r.job.name, r.routed_runs), (e) => setError(message(e)));
  };
  const label = group.call_site ?? "Unknown place in your app";

  return (
    <li className="rounded-[12px] border border-rule bg-surface-2/50 p-4" aria-label={`Group of calls from ${label}`}>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <p className="min-w-0 break-all font-mono text-[13px] font-semibold text-ink">{label}</p>
        {group.model && <Pill tone="neutral">{group.model}</Pill>}
        <span className="text-xs text-dim">{count(group.run_count)} {group.run_count === 1 ? "call" : "calls"}</span>
        <span className="text-xs text-muted">First seen {shortDate(group.first_seen)}</span>
      </div>
      {group.sample_preview ? (
        <p className="mt-2 line-clamp-3 rounded-[8px] bg-surface px-3 py-2 text-xs text-dim [overflow-wrap:anywhere]">
          <span className="font-semibold text-ink">Example: </span>{group.sample_preview}
        </p>
      ) : (
        <p className="mt-2 text-xs text-muted">Text is off, so no example is shown</p>
      )}

      {mode === "idle" && (
        <div ref={actions} className="mt-3 flex flex-wrap gap-2">
          <Button size="sm" variant="primary" onClick={() => setMode("name")}>Name this task</Button>
          <Button size="sm" onClick={() => setMode("existing")}>Add to an existing task</Button>
          <Button size="sm" variant="ghost" onClick={() => setMode("ignore")}>Ignore</Button>
        </div>
      )}

      {mode === "name" && <NameGroupForm id={id} busy={naming.isPending} error={error} onSubmit={submit} onCancel={close} />}

      {mode === "existing" && (
        <div className="mt-3 flex flex-col gap-2 rounded-[10px] border border-rule bg-surface-2 p-3">
          <label htmlFor={`${id}-existing`} className="text-sm font-medium text-ink">Which AI task do these calls belong to?</label>
          <select
            id={`${id}-existing`}
            autoFocus
            value={existing}
            onChange={(e) => setExisting(e.target.value)}
            className="rounded-md border border-rule bg-surface px-3 py-2 text-sm text-ink focus:border-accent focus:outline-none"
          >
            <option value="">Choose an AI task</option>
            {(jobs.data ?? []).map((j) => <option key={j.job_id} value={j.name}>{jobTitle(j.name)}</option>)}
          </select>
          {jobs.data?.length === 0 && <p className="text-xs text-muted">You have no AI tasks yet. Use &ldquo;Name this task&rdquo; to make one.</p>}
          {error && <p role="alert" className="text-[13px] text-bad">{error}</p>}
          <div className="flex flex-wrap justify-end gap-2">
            <Button size="sm" variant="ghost" onClick={close} disabled={naming.isPending}>Cancel</Button>
            <Button size="sm" variant="primary" disabled={!existing || naming.isPending} onClick={() => submit({ existing_job: existing })}>
              {naming.isPending ? "Adding…" : "Confirm"}
            </Button>
          </div>
        </div>
      )}

      {mode === "ignore" && (
        <InlineConfirm
          label="Ignore this group"
          confirmLabel="Ignore this group"
          cancelLabel="Keep it"
          busy={ignoring.isPending}
          busyLabel="Ignoring…"
          error={error}
          onCancel={close}
          onConfirm={() => {
            setError(null);
            ignoring.mutateAsync(group.group_id).then(onIgnored, (e) => setError(message(e)));
          }}
        >
          These calls will stop showing up here. Nothing is deleted.
        </InlineConfirm>
      )}
    </li>
  );
}
