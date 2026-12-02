import { Link } from "react-router-dom";
import { Panel } from "../../../ui/primitives";
import { PEOPLE } from "../copy";
import { Explain } from "../shared/Explain";
import { useKeysToReview } from "./hooks";

/** Project keys that a person who left could have seen. Names of projects only, never a key. Shown to admins and owners. */
export function KeysBanner({ orgId, enabled }: { orgId: string; enabled: boolean }) {
  const q = useKeysToReview(orgId, enabled);
  const items = Array.isArray(q.data) ? q.data : [];
  if (!enabled || items.length === 0) return null;
  const K = PEOPLE.keys;
  return (
    <Panel className="border-warn/40 bg-warn-soft p-4" role="note" aria-label={K.heading} data-testid="keys-banner">
      <div className="flex items-center gap-2">
        <h2 className="text-[15px] font-semibold text-ink">{K.heading} ({items.length})</h2>
        <Explain id="people.keys" about={K.heading} />
      </div>
      <p className="mt-1 text-sm text-dim">{K.text}</p>
      <ul className="mt-2 flex flex-col gap-1 text-sm">
        {items.map((e) => (
          <li key={e.event_id}><strong>{e.person ?? K.unnamed}</strong>: {e.projects.map((p) => p.name ?? "A project").join(", ")}</li>
        ))}
      </ul>
      <p className="mt-2 text-[13px] text-dim">{K.never}</p>
      <Link to="/projects" className="mt-2 inline-block text-sm font-semibold text-accent underline-offset-2 hover:underline">{K.open}</Link>
    </Panel>
  );
}
