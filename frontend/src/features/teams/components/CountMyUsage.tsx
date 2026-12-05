/** An employee's own switch: count the totals of a personal project toward their team. Off until chosen, off again any time. Totals only. */
import { Button, Panel, Skeleton } from "../../../ui/primitives";
import { useMyTeam, useTeamActions } from "../hooks/useTeams";

export function CountMyUsage({ orgId }: { orgId: string }) {
  const mine = useMyTeam(orgId);
  const act = useTeamActions(orgId);
  if (mine.isPending) return <Skeleton className="h-16 w-full" />;
  if (!mine.data) return null;
  const m = mine.data;
  const counted = m.projects.filter((p) => p.counted).length;
  return (
    <Panel className="p-5" aria-label="Count my usage toward my team">
      <h2 className="text-lg font-semibold">Count my usage toward my team</h2>
      {m.team_id === null ? (
        <p className="mt-1 text-sm text-dim">You are not in a team yet. An admin can put you in one. Your personal projects stay private either way.</p>
      ) : (
        <>
          <p className="mt-1 text-sm font-semibold" data-testid="count-status">
            {counted === 0 ? `None of your projects count toward ${m.team_name} yet.` : `${counted} of ${m.projects.length} of your projects count toward ${m.team_name}.`}
          </p>
          <p className="mt-1 text-sm text-dim">
            Optional, and off until you switch it on. Only totals are counted, never text. Admins never see your usage on its own: only the team&apos;s total, once the team has five or more contributing people.
          </p>
          {m.projects.length === 0 ? <p className="mt-2 text-sm text-dim">You have no personal projects.</p> : (
            <ul className="mt-3 divide-y divide-rule">
              {m.projects.map((p) => (
                <li key={p.project_id} className="flex items-center justify-between gap-3 py-2 text-sm">
                  <span>{p.name ?? p.project_id}</span>
                  <Button size="sm" variant={p.counted ? "ghost" : "primary"} role="switch" aria-checked={p.counted} disabled={act.count.isPending}
                    aria-label={`Count ${p.name ?? p.project_id} toward ${m.team_name}`}
                    onClick={() => act.count.mutate({ projectId: p.project_id, count: !p.counted })}>
                    {p.counted ? "Stop counting" : "Count my usage"}
                  </Button>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </Panel>
  );
}
