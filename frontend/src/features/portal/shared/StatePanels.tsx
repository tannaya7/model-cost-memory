import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { ApiError } from "../../../shared/api/apiFetch";
import { Button, ButtonLink, Panel, Skeleton } from "../../../ui/primitives";
import { STATES } from "../copy";
import { usePortal } from "../shell/context";
import { HiddenGroup } from "./HiddenGroup";

/** Loading: grey shapes that match the final layout, so nothing jumps when the numbers arrive. */
export function LoadingPanel({ shape = "page" }: { shape?: "page" | "tiles" | "chart" | "list" }) {
  return (
    <div role="status" aria-label={STATES.loading} className="flex flex-col gap-4" data-state="loading">
      <span className="sr-only">{STATES.loading}</span>
      {(shape === "page" || shape === "tiles") && (
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          {[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-28" />)}
        </div>
      )}
      {(shape === "page" || shape === "chart") && <Skeleton className="h-64 w-full" />}
      {(shape === "page" || shape === "list") && (
        <div className="grid gap-3 lg:grid-cols-2">
          <Skeleton className="h-44" />
          <Skeleton className="h-44" />
        </div>
      )}
    </div>
  );
}

function Shell({ tone, role, state, title, why, children }: { tone?: "bad"; role?: "alert" | "status"; state: string; title: string; why: string; children?: ReactNode }) {
  return (
    <Panel className={tone === "bad" ? "border-bad/40 p-5" : "p-5"} role={role} data-state={state}>
      <h3 className="text-[15px] font-semibold text-ink">{title}</h3>
      <p className="mt-1 max-w-xl text-sm text-dim">{why}</p>
      {children && <div className="mt-3 flex flex-wrap items-center gap-2">{children}</div>}
    </Panel>
  );
}

/** Nothing here yet: say why, and what to do next. */
export function EmptyPanel({ title = STATES.emptyTitle, why = STATES.emptyWhy, next, to }: { title?: string; why?: string; next?: string; to?: string }) {
  return (
    <Shell state="empty" title={title} why={why}>
      {next && to && <ButtonLink to={to} variant="primary">{next}</ButtonLink>}
    </Shell>
  );
}

/** Could not load: nothing was lost; offer to try again. A refusal (403) is shown as "not allowed" instead. */
export function ErrorPanel({ error, onRetry }: { error?: unknown; onRetry?: () => void }) {
  if (error instanceof ApiError && error.status === 403) return <NotAllowedPanel />;
  return (
    <Shell tone="bad" role="alert" state="error" title={STATES.errorTitle} why={STATES.errorWhy}>
      {onRetry && <Button variant="secondary" onClick={onRetry}>{STATES.errorNext}</Button>}
    </Shell>
  );
}

/** A role that does not include this page: say so, and point to a page that works. */
export function NotAllowedPanel({ to }: { to?: string }) {
  const { base } = usePortal();
  return (
    <Shell state="not-allowed" title={STATES.notAllowedTitle} why={STATES.notAllowedWhy}>
      <Link to={to ?? `${base}/me`} className="rounded font-semibold text-accent underline-offset-2 hover:underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent">{STATES.notAllowedNext}</Link>
    </Shell>
  );
}

/** A whole panel whose numbers are hidden (the same words as one hidden group). */
export function HiddenPanel({ name }: { name: string }) {
  return (
    <div data-state="hidden">
      <HiddenGroup name={name} variant="card" />
    </div>
  );
}
