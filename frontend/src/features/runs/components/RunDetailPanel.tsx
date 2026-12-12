import { useModalFocus } from "../../../ui/useModalFocus";
import { jobTitle } from "../../jobs/jobTitle";
import { useRunDetail } from "../hooks/useRunDetail";
import { Badge } from "../../../shared/components/Badge";
import { Skeleton } from "../../../shared/components/Skeleton";
import { RunLabelForm } from "./RunLabelForm";
import { HealthFlagPills } from "../../health/HealthFlagPills";
import { healthFlagsOf } from "../../health/types";
import { canAdminister, useMyRole } from "../../../app/useMyRole";
import { useProject } from "../../../app/project";
import { InlineConfirm } from "../../../ui/InlineConfirm";
import { Button } from "../../../ui/primitives";
import { useClearRunText } from "../hooks/useClearRunText";
import { useState } from "react";

function formatDateTime(iso: string): string {
  try {
    const d = new Date(iso);
    return d.toLocaleString(undefined, {
      dateStyle: "medium",
      timeStyle: "medium",
    });
  } catch {
    return iso;
  }
}

function formatOutput(output: string | null): string {
  if (!output) return "";
  try {
    const parsed = JSON.parse(output);
    return JSON.stringify(parsed, null, 2);
  } catch {
    return output;
  }
}

/** Why a call has or has not got a price, in plain words (list prices, not an invoice). */
export function priceStatusText(status: string | null | undefined): string | null {
  if (!status) return null;
  if (status === "PRICED") return "Priced at the list price on the day of the call.";
  if (status === "PARTLY_PRICED") return "Priced, but a price-changing label (such as a priority tier) is not counted, so the real price may differ.";
  if (status === "CALLER_COST") return "The cost was sent by your app. We did not work it out.";
  if (status === "NO_USAGE") return "The provider did not report token counts, so there is no price.";
  if (status.startsWith("UNPRICED")) return "No price: the model is unknown to us, or its price was not in force on that day.";
  return status;
}

export function RunDetailPanel({
  runId,
  onClose,
}: {
  runId: string | null;
  onClose: () => void;
}) {
  const dialogRef = useModalFocus<HTMLDivElement>(!!runId, onClose);

  const { data: run, isPending, isError, error } = useRunDetail(runId);

  if (!runId) return null;

  return (
    <div className="fixed inset-0 z-50 flex justify-end">
      {/* Backdrop */}
      <div
        className="fixed inset-0 bg-overlay/50 backdrop-blur-xs transition-opacity"
        onClick={onClose}
        aria-hidden="true"
      />

      {/* Slide-over Drawer */}
      <div
        ref={dialogRef}
        tabIndex={-1}
        role="dialog"
        aria-modal="true"
        aria-labelledby="run-detail-title"
        className="relative z-50 flex h-full w-full max-w-2xl flex-col border-l border-rule bg-surface shadow-2xl overflow-y-auto focus:outline-none"
      >
        {/* Header */}
        <div className="sticky top-0 z-10 flex items-center justify-between border-b border-rule bg-surface px-6 py-4">
          <div>
            <h2 id="run-detail-title" className="text-lg font-bold text-ink">
              Run Details
            </h2>
            <p className="font-mono text-xs text-dim">{runId}</p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close detail panel"
            className="rounded-md p-1.5 text-dim hover:bg-bg hover:text-ink focus:outline-none focus:ring-2 focus:ring-accent"
          >
            <svg
              className="h-5 w-5"
              fill="none"
              stroke="currentColor"
              viewBox="0 0 24 24"
              aria-hidden="true"
            >
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M6 18L18 6M6 6l12 12" />
            </svg>
          </button>
        </div>

        {/* Content */}
        <div className="p-6 space-y-6">
          {isPending && (
            <div className="space-y-4">
              <Skeleton className="h-10 w-full" />
              <Skeleton className="h-28 w-full" />
              <Skeleton className="h-40 w-full" />
              <Skeleton className="h-40 w-full" />
            </div>
          )}

          {isError && (
            <div className="rounded-md border border-bad bg-bad-soft p-4 text-sm text-bad">
              <p className="font-semibold">Failed to load run details.</p>
              <p className="mt-1">
                {error instanceof Error ? error.message : "An error occurred."}
              </p>
            </div>
          )}

          {run && (
            <>
              {/* Outcome Banner */}
              <div className="flex flex-wrap items-center justify-between gap-3 rounded-card border border-rule bg-bg p-4">
                <div className="flex items-center gap-2">
                  <span className="text-sm font-medium text-dim">Outcome:</span>
                  <Badge
                    tone={
                      run.outcome === "PASS"
                        ? "ok"
                        : run.outcome === "FAIL"
                        ? "bad"
                        : "neutral"
                    }
                  >
                    {run.outcome}
                  </Badge>
                </div>
                <div className="text-xs text-dim">
                  Recorded on {formatDateTime(run.created_at)}
                </div>
              </div>

              {/* FAIL Reason Alert */}
              {run.outcome === "FAIL" && run.outcome_reason && (
                <div
                  role="alert"
                  className="rounded-md border border-bad bg-bad-soft p-4 text-sm text-bad"
                >
                  <p className="font-semibold">Failure Reason:</p>
                  <p className="mt-1 font-mono text-xs whitespace-pre-wrap">{run.outcome_reason}</p>
                </div>
              )}

              {healthFlagsOf(run).length > 0 && (
                <div className="flex flex-wrap items-center gap-2 text-xs text-dim">
                  <HealthFlagPills run={run} />
                  <span>Warning signs only. They are not a check on the answer.</span>
                </div>
              )}

              {run.outcome === "UNKNOWN" && <RunLabelForm key={run.run_id} runId={run.run_id} />}

              {/* Metadata Grid */}
              <div className="grid grid-cols-2 gap-4 rounded-card border border-rule p-4 text-sm sm:grid-cols-3">
                <div>
                  <div className="text-xs font-semibold uppercase tracking-wider text-dim">AI task</div>
                  <div className="mt-1 font-medium text-ink" title="Name in your code">
                    {jobTitle(run.job)} <span className="ml-1 rounded-md border border-rule bg-surface-2 px-1.5 py-0.5 font-mono text-[11px] text-dim">{run.job}</span>
                  </div>
                </div>
                <div>
                  <div className="text-xs font-semibold uppercase tracking-wider text-dim">Model</div>
                  <div className="mt-1 font-mono text-xs text-ink">{run.model}</div>
                </div>
                <div>
                  <div className="text-xs font-semibold uppercase tracking-wider text-dim">Model Version</div>
                  <div className="mt-1 font-mono text-xs text-dim">{run.model_version}</div>
                </div>
                <div>
                  <div className="text-xs font-semibold uppercase tracking-wider text-dim">Prompt Version</div>
                  <div className="mt-1 font-mono text-xs text-dim">{run.prompt_version ?? "-"}</div>
                </div>
                <div>
                  <div className="text-xs font-semibold uppercase tracking-wider text-dim">Run Kind</div>
                  <div className="mt-1">
                    <Badge tone="accent">{run.run_kind}</Badge>
                  </div>
                </div>
                <div>
                  <div className="text-xs font-semibold uppercase tracking-wider text-dim">State</div>
                  <div className="mt-1">
                    <Badge tone="neutral">{run.state}</Badge>
                  </div>
                </div>
              </div>

              {/* Metrics: Tokens, Cost, Latency */}
              <div className="grid grid-cols-2 gap-4 rounded-card border border-rule p-4 text-sm sm:grid-cols-4">
                <div>
                  <div className="text-xs font-semibold uppercase tracking-wider text-dim">Cost</div>
                  <div className="mt-1 font-mono text-base font-semibold text-ink">
                    {run.cost_usd !== null ? `$${run.cost_usd.toFixed(4)}` : "no price"}
                  </div>
                </div>
                <div>
                  <div className="text-xs font-semibold uppercase tracking-wider text-dim">Latency</div>
                  <div className="mt-1 font-mono text-base text-ink">
                    {run.latency_ms !== null ? `${run.latency_ms} ms` : "-"}
                  </div>
                </div>
                <div>
                  <div className="text-xs font-semibold uppercase tracking-wider text-dim">Tokens In / Out</div>
                  <div className="mt-1 font-mono text-xs text-ink">
                    {run.tokens_in} in / {run.tokens_out} out
                  </div>
                </div>
                <div>
                  <div className="text-xs font-semibold uppercase tracking-wider text-dim">Cache Tokens</div>
                  <div className="mt-1 font-mono text-xs text-dim">
                    R: {run.cache_read_tokens} / W: {run.cache_write_tokens}
                  </div>
                </div>
              </div>

              {(() => {
                const rows: Array<[string, string]> = [];
                const status = priceStatusText(run.price_status);
                if (status) rows.push(["Price", status]);
                if (run.reasoning_tokens != null) rows.push(["Reasoning tokens", run.reasoning_tokens.toLocaleString("en")]);
                if (run.tool_use_input_tokens != null) rows.push(["Tool-result input tokens (not priced)", run.tool_use_input_tokens.toLocaleString("en")]);
                if (run.effort) rows.push(["Effort setting", run.effort]);
                if (run.tool_call_count != null) rows.push(["Tool calls", String(run.tool_call_count)]);
                if (run.usage_shape === "none") rows.push(["Token counts", "The provider did not send token counts for this call, so we do not know them."]);
                else if (run.usage_shape) rows.push(["How we read the usage", run.usage_shape]);
                if (run.call_site) rows.push(["Where in your code", run.call_site]);
                if (rows.length === 0) return null;
                return (
                  <dl className="grid gap-x-4 gap-y-2 rounded-card border border-rule p-4 text-sm sm:grid-cols-[max-content_1fr]" data-testid="run-more">
                    {rows.map(([k, v]) => (
                      <div key={k} className="contents">
                        <dt className="text-xs font-semibold uppercase tracking-wider text-dim">{k}</dt>
                        <dd className="text-ink">{v}</dd>
                      </div>
                    ))}
                  </dl>
                );
              })()}

              <ClearTextControl runId={run.run_id} hasText={run.prompt != null || run.output != null} />

              {run.content_removed_at && (
                <p className="rounded-md border border-rule bg-bg p-3 text-xs text-dim">
                  The prompt, output and tool calls were removed on{" "}
                  {new Date(run.content_removed_at).toLocaleDateString()} under this project's retention
                  setting. The result, cost and tokens are kept.
                </p>
              )}

              {/* Full Prompt */}
              <div>
                <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-dim">
                  Full Prompt
                </h3>
                <div className="rounded-md border border-rule bg-bg p-3">
                  {run.prompt != null ? (
                    <pre className="font-mono text-xs text-ink whitespace-pre-wrap break-words">
                      {run.prompt}
                    </pre>
                  ) : (
                    <p className="italic text-dim text-xs">Removed under the retention setting</p>
                  )}
                </div>
              </div>

              {/* Full Output */}
              <div>
                <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-dim">
                  Full Output
                </h3>
                <div className="rounded-md border border-rule bg-bg p-3">
                  {run.output ? (
                    <pre className="font-mono text-xs text-ink whitespace-pre-wrap break-words">
                      {formatOutput(run.output)}
                    </pre>
                  ) : (
                    <p className="italic text-dim text-xs">
                      {run.content_removed_at ? "Removed under the retention setting" : "No output recorded"}
                    </p>
                  )}
                </div>
              </div>

              {/* Tool Calls */}
              {run.tool_calls && run.tool_calls.length > 0 && (
                <div>
                  <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-dim">
                    Tool Calls ({run.tool_calls.length})
                  </h3>
                  <div className="space-y-2">
                    {run.tool_calls.map((call, idx) => (
                      <div
                        key={idx}
                        className="rounded-md border border-rule bg-bg p-3 text-xs font-mono"
                      >
                        <pre className="whitespace-pre-wrap break-words">
                          {JSON.stringify(call, null, 2)}
                        </pre>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
}

/** Lets the owner remove this one call's text now instead of waiting for the retention period. Shown only when there is text to remove. */
export function ClearTextControl({ runId, hasText }: { runId: string; hasText: boolean }) {
  const role = useMyRole();
  const { mode } = useProject();
  const [asking, setAsking] = useState(false);
  const clear = useClearRunText(runId);
  if (!hasText || mode !== "owned" || !canAdminister(role)) return null;
  if (!asking) {
    return <div><Button variant="ghost" size="sm" onClick={() => setAsking(true)}>Remove this call's text</Button></div>;
  }
  return (
    <InlineConfirm
      label="Remove this call's text"
      confirmLabel="Remove the text"
      cancelLabel="Keep it"
      danger
      busy={clear.isPending}
      busyLabel="Removing…"
      error={clear.isError ? "We could not remove it. Try again in a moment." : null}
      onCancel={() => setAsking(false)}
      onConfirm={() => clear.mutate(undefined, { onSuccess: () => setAsking(false) })}
    >
      The question, the answer and any tool inputs of this call are removed now and cannot be brought back. The tokens, cost, time and result stay.
    </InlineConfirm>
  );
}
