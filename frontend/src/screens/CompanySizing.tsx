/** /company/:orgId/sizing : whether each team's plan looks too small or too big, from its own totals. A suggestion, never a measurement. */
import { Link, useParams } from "react-router-dom";
import { pct } from "../ui/format";
import { ErrorState, Panel, Pill, Skeleton } from "../ui/primitives";
import { ThemeToggle } from "../ui/ThemeToggle";
import { useSizing, useTeams } from "../features/teams/hooks/useTeams";
import type { Sizing } from "../features/teams/types";

const VERDICT: Record<Sizing["verdict"], { label: string; tone: "good" | "warn" | "info" | "neutral" }> = {
  upsize: { label: "Consider a bigger plan", tone: "warn" }, downsize: { label: "A cheaper plan may fit", tone: "info" },
  fits: { label: "Seems to fit", tone: "good" }, unknown: { label: "Not enough data yet", tone: "neutral" },
};

function TeamSizing({ orgId, teamId, name }: { orgId: string; teamId: string; name: string }) {
  const q = useSizing(orgId, teamId);
  if (q.isPending) return <li className="py-3"><Skeleton className="h-12 w-full" /></li>;
  if (q.isError) return <li className="py-3"><ErrorState error={q.error} onRetry={() => q.refetch()} /></li>;
  const s = q.data;
  return (
    <li className="py-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="font-semibold">{name}{s.team.plan_name && <span className="font-normal text-muted"> · {s.team.plan_name}</span>}</p>
        <Pill tone={VERDICT[s.verdict].tone} icon={false}>{VERDICT[s.verdict].label}</Pill>
      </div>
      <p className="mt-1 text-sm text-dim">{s.sentence}</p>
      {s.weeks_observed > 0 && <p className="mt-1 text-xs text-muted">{s.weeks_observed} full weeks looked at · {s.weeks_over_80} of them at 80% or more · average {s.avg_share === null ? "unknown" : pct(s.avg_share, 0)} of the weekly limit</p>}
      <p className="mt-1 text-xs font-semibold text-muted">{s.label}</p>
    </li>
  );
}

export default function CompanySizing() {
  const { orgId = "" } = useParams();
  const teams = useTeams(orgId);
  return (
    <div className="min-h-screen">
      <header className="border-b border-rule">
        <div className="mx-auto flex h-16 max-w-3xl items-center justify-between px-4">
          <Link to={`/company/${orgId}/teams`} className="text-sm font-semibold text-accent hover:underline">Back to teams</Link>
          <ThemeToggle />
        </div>
      </header>
      <main className="mx-auto flex max-w-3xl flex-col gap-6 px-4 py-10">
        <div>
          <h1 className="text-3xl font-semibold tracking-tight">Plan sizes</h1>
          <p className="mt-1 text-sm text-dim">For each team, whether its plan looks too small or too big, worked out from the team&apos;s own totals against the limit you stated. Never from what anyone wrote.</p>
        </div>
        <Panel className="p-5" aria-label="Plan size by team">
          {teams.isPending && <Skeleton className="h-20 w-full" />}
          {teams.isError && <ErrorState error={teams.error} onRetry={() => teams.refetch()} />}
          {teams.data && teams.data.length === 0 && <p className="text-sm text-dim">No teams yet. Create one on the teams page.</p>}
          {teams.data && teams.data.length > 0 && <ul className="divide-y divide-rule">{teams.data.map((t) => <TeamSizing key={t.team_id} orgId={orgId} teamId={t.team_id} name={t.name} />)}</ul>}
          <p className="mt-3 text-xs text-muted">Needs at least 3 full weeks of totals and a team of five or more contributing people. We never name a provider&apos;s plans or prices: check those yourself.</p>
        </Panel>
      </main>
    </div>
  );
}
