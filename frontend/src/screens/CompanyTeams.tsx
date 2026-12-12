/** /company/:orgId/teams : teams, the plan each uses, and each team's totals. Admins see totals only: never prompts, answers,
 *  tool calls or one person's usage. A team with fewer than five contributing members shows only its name. */
import { useState, type FormEvent } from "react";
import { Link, useParams } from "react-router-dom";
import { ApiError } from "../shared/api/apiFetch";
import { count, pct, usd } from "../ui/format";
import { Button, ErrorState, Panel, Pill, Skeleton } from "../ui/primitives";
import { ThemeToggle } from "../ui/ThemeToggle";
import { useWorkspaces } from "../features/workspaces/hooks/useWorkspaces";
import { useTeamActions, useTeamUsage, useTeams } from "../features/teams/hooks/useTeams";
import type { LimitInput, LimitMeasure, Team, WindowState } from "../features/teams/types";

const say = (e: unknown) => (e instanceof ApiError || e instanceof Error ? e.message : "Something went wrong");
const STATE_WORDS: Record<WindowState, { label: string; tone: "good" | "warn" | "bad" | "neutral" }> = {
  OK: { label: "Lasts", tone: "good" }, AT_RISK: { label: "At risk", tone: "warn" }, EXHAUSTED: { label: "Used up", tone: "bad" }, UNKNOWN: { label: "Not stated", tone: "neutral" },
};
const MEASURES: { value: LimitMeasure; label: string }[] = [
  { value: "PERCENT", label: "Percent the plan page shows" }, { value: "TOKENS", label: "Tokens" }, { value: "REQUESTS", label: "Requests" }, { value: "USD", label: "US dollars" },
];
type Field = { measure: LimitMeasure; amount: string };

function LimitFields({ label, value, onChange }: { label: string; value: Field; onChange: (v: Field) => void }) {
  return (
    <div className="flex flex-wrap items-end gap-2">
      <label className="flex flex-col gap-1 text-sm font-semibold text-dim">{label} limit
        <select value={value.measure} onChange={(e) => onChange({ ...value, measure: e.target.value as LimitMeasure })} className="rounded-[10px] border border-rule bg-surface-2 px-2 py-2 text-sm font-normal text-ink">
          {MEASURES.map((m) => <option key={m.value} value={m.value}>{m.label}</option>)}
        </select>
      </label>
      <label className="flex flex-col gap-1 text-sm font-semibold text-dim">{value.measure === "PERCENT" ? `${label} percent used now` : `${label} size`}
        <input type="number" min={0} step="any" value={value.amount} onChange={(e) => onChange({ ...value, amount: e.target.value })} className="w-32 rounded-[10px] border border-rule bg-surface-2 px-3 py-2 text-sm font-normal text-ink" />
      </label>
    </div>
  );
}

const toInput = (v: Field): LimitInput | undefined => {
  const n = Number(v.amount);
  if (!v.amount || !Number.isFinite(n)) return undefined;
  return v.measure === "PERCENT" ? { measure: "PERCENT", percent: n } : { measure: v.measure, size: n };
};
const fieldOf = (l: Team["week"]): Field => ({ measure: l?.measure ?? "PERCENT", amount: String(l?.size ?? l?.percent ?? "") });

function TeamEditor({ orgId, team }: { orgId: string; team: Team }) {
  const act = useTeamActions(orgId);
  const [plan, setPlan] = useState(team.plan_name ?? "");
  const [week, setWeek] = useState<Field>(fieldOf(team.week));
  const [session, setSession] = useState<Field>(fieldOf(team.session));
  const [msg, setMsg] = useState<string | null>(null);
  const [askDelete, setAskDelete] = useState(false);
  const save = async (e: FormEvent) => {
    e.preventDefault();
    setMsg(null);
    try {
      await act.limits.mutateAsync({ teamId: team.team_id, body: { plan_name: plan.trim() || null, week: toInput(week), session: toInput(session) } });
      setMsg("Saved.");
    } catch (err) {
      setMsg(say(err));
    }
  };
  return (
    <li className="py-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm font-semibold">{team.name}</p>
        <span className="text-xs text-muted">{team.member_count} {team.member_count === 1 ? "person" : "people"} in this team</span>
      </div>
      <form onSubmit={save} className="mt-2 flex flex-col gap-3" aria-label={`Plan for ${team.name}`}>
        <label className="flex max-w-sm flex-col gap-1 text-sm font-semibold text-dim">Plan this team uses (your own words)
          <input value={plan} onChange={(e) => setPlan(e.target.value)} maxLength={80} className="rounded-[10px] border border-rule bg-surface-2 px-3 py-2 text-sm font-normal text-ink" />
        </label>
        <LimitFields label="Weekly" value={week} onChange={setWeek} />
        <LimitFields label="Session" value={session} onChange={setSession} />
        <p className="text-xs text-muted">Type the limits as your provider shows them. Nothing here is looked up or priced for you.</p>
        <div className="flex flex-wrap items-center gap-2">
          <Button type="submit" size="sm" variant="primary" disabled={act.limits.isPending}>Save plan</Button>
          <Button type="button" size="sm" variant="ghost" onClick={() => setAskDelete(true)}>Delete team</Button>
          {msg && <span role="status" className="text-sm text-dim">{msg}</span>}
        </div>
      </form>
      {askDelete && (
        <div role="group" aria-label={`Delete ${team.name}`} className="mt-3 rounded-[10px] border border-rule bg-surface-2 p-3 text-sm">
          <p className="text-dim">The team goes away. Its people stay in the company with no team, and its projects stay. Its plan limits and kept totals are deleted.</p>
          <div className="mt-2 flex justify-end gap-2">
            <Button size="sm" variant="ghost" onClick={() => setAskDelete(false)}>Keep it</Button>
            <Button size="sm" variant="danger" onClick={() => void act.remove.mutateAsync(team.team_id).then(() => setAskDelete(false))}>Delete this team</Button>
          </div>
        </div>
      )}
    </li>
  );
}

export default function CompanyTeams() {
  const { orgId = "" } = useParams();
  const spaces = useWorkspaces();
  const myRole = spaces.data?.find((w) => w.org_id === orgId)?.role;
  // Only a role we know to be member or viewer hides the controls; the server still checks every request.
  const canManage = myRole !== "member" && myRole !== "viewer";
  const teams = useTeams(orgId, canManage);
  const usage = useTeamUsage(orgId, 4);
  const act = useTeamActions(orgId);
  const [name, setName] = useState("");
  const [plan, setPlan] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const create = async (e: FormEvent) => {
    e.preventDefault();
    setMsg(null);
    try {
      await act.create.mutateAsync({ name: name.trim(), plan: plan.trim() || null });
      setName("");
      setPlan("");
    } catch (err) {
      setMsg(say(err));
    }
  };
  return (
    <div className="min-h-screen">
      <header className="border-b border-rule">
        <div className="mx-auto flex h-16 max-w-4xl items-center justify-between px-4">
          <Link to={`/company/${orgId}`} className="text-sm font-semibold text-accent hover:underline">Back to the company</Link>
          <ThemeToggle />
        </div>
      </header>
      <main className="mx-auto flex max-w-4xl flex-col gap-6 px-4 py-10">
        <div>
          <h1 className="text-3xl font-semibold tracking-tight">Teams</h1>
          <p className="mt-1 text-sm text-dim">Group people, say which plan each team uses, and see each team&apos;s totals. Totals only: never prompts, answers, tool calls or one person&apos;s usage.</p>
          <Link to={`/company/${orgId}/sizing`} className="mt-2 inline-block text-sm font-semibold text-accent hover:underline">Does each team have the right plan size?</Link>
        </div>

        <Panel className="p-5" aria-label="Team totals">
          <h2 className="text-lg font-semibold">Team totals, last 4 weeks</h2>
          {usage.isPending && <Skeleton className="mt-3 h-20 w-full" />}
          {usage.isError && !canManage && <p className="mt-3 text-sm text-dim">Only company admins can change this.</p>}
          {usage.isError && canManage && <ErrorState error={usage.error} onRetry={() => usage.refetch()} />}
          {usage.data && (
            <>
              <p className="mt-1 text-sm text-dim">A team&apos;s totals appear when {usage.data.min_group} or more of its people count their usage toward it, and stay hidden for a week after anyone joins, leaves or changes team. Cost is at list price, not an invoice.</p>
              {usage.data.teams.length === 0 && usage.data.hidden.length === 0 && <p className="mt-3 text-sm text-dim">No teams yet. Create one below.</p>}
              <ul className="mt-3 grid gap-3 sm:grid-cols-2">
                {usage.data.teams.map((t) => (
                  <li key={t.team_id} className="panel p-4">
                    <div className="flex items-center justify-between gap-2"><p className="font-semibold">{t.name}</p><Pill tone="neutral" icon={false}>{t.members_band} people</Pill></div>
                    {t.plan_name && <p className="text-xs text-muted">Plan: {t.plan_name}</p>}
                    <dl className="mt-2 grid grid-cols-3 gap-2 text-sm">
                      <div><dt className="text-xs text-muted">Requests</dt><dd className="tabular font-semibold">{count(t.requests)}</dd></div>
                      <div><dt className="text-xs text-muted">Tokens</dt><dd className="tabular font-semibold">{count(t.tokens)}</dd></div>
                      <div><dt className="text-xs text-muted">List-price cost</dt><dd className="tabular font-semibold">{usd(t.cost_usd)}</dd></div>
                    </dl>
                    <p className="mt-2 text-sm text-dim">
                      Weekly limit: {t.week.share_used === null ? "not stated" : `${pct(t.week.share_used, 0)} used`} <Pill tone={STATE_WORDS[t.week.state].tone} icon={false}>{STATE_WORDS[t.week.state].label}</Pill>
                    </p>
                    <p className="text-sm text-dim">
                      Session limit: {t.session.share_used === null ? "not stated" : `${pct(t.session.share_used, 0)} used`} <Pill tone={STATE_WORDS[t.session.state].tone} icon={false}>{STATE_WORDS[t.session.state].label}</Pill>
                    </p>
                  </li>
                ))}
                {usage.data.hidden.map((h) => (
                  <li key={h.team_id} className="panel p-4">
                    <p className="font-semibold">{h.name}</p>
                    {h.plan_name && <p className="text-xs text-muted">Plan: {h.plan_name}</p>}
                    <p className="mt-2 text-sm text-dim">{h.reason.charAt(0).toUpperCase() + h.reason.slice(1)}.</p>
                  </li>
                ))}
              </ul>
            </>
          )}
        </Panel>

        {!canManage ? (
          <Panel className="p-5" aria-label="Manage teams">
            <h2 className="text-lg font-semibold">Manage teams</h2>
            <p className="mt-2 text-sm text-dim">Only company admins can change this.</p>
          </Panel>
        ) : (
        <Panel className="p-5" aria-label="Manage teams">
          <h2 className="text-lg font-semibold">Manage teams</h2>
          <form onSubmit={create} className="mt-3 flex flex-wrap items-end gap-2">
            <label className="flex min-w-48 flex-1 flex-col gap-1 text-sm font-semibold text-dim">Team name
              <input required maxLength={60} value={name} onChange={(e) => setName(e.target.value)} className="rounded-[10px] border border-rule bg-surface-2 px-3 py-2 text-sm font-normal text-ink" />
            </label>
            <label className="flex min-w-48 flex-1 flex-col gap-1 text-sm font-semibold text-dim">Plan (optional)
              <input maxLength={80} value={plan} onChange={(e) => setPlan(e.target.value)} className="rounded-[10px] border border-rule bg-surface-2 px-3 py-2 text-sm font-normal text-ink" />
            </label>
            <Button type="submit" variant="primary" disabled={act.create.isPending}>Add team</Button>
          </form>
          {msg && <p role="status" className="mt-2 text-sm text-dim">{msg}</p>}
          <p className="mt-3 text-sm text-dim">Put people in a team from the people list on the company page, or choose a team when you invite them.</p>
          {teams.isError && <ErrorState error={teams.error} onRetry={() => teams.refetch()} />}
          {teams.data && <ul className="mt-2 divide-y divide-rule">{teams.data.map((t) => <TeamEditor key={t.team_id} orgId={orgId} team={t} />)}</ul>}
        </Panel>
        )}
      </main>
    </div>
  );
}
