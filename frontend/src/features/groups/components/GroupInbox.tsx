import { useEffect, useRef, useState } from "react";
import { useLocation } from "react-router-dom";
import { ErrorState, Panel, PanelHeader, Skeleton } from "../../../ui/primitives";
import { jobTitle } from "../../jobs/jobTitle";
import { useGroups } from "../hooks/useGroups";
import { GroupCard } from "./GroupCard";

/** The groups of calls that belong to no AI task yet, for the owner to name. Shows nothing when there are none. */
/** `quietErrors`: the screen already shows an error for the same cause, so this one is not repeated. */
export function GroupInbox({ quietErrors = false }: { quietErrors?: boolean }) {
  const groups = useGroups();
  const [notice, setNotice] = useState<string | null>(null);
  const noticeRef = useRef<HTMLParagraphElement>(null);
  // A named card disappears, so focus goes to the message that says what happened.
  useEffect(() => {
    if (notice) noticeRef.current?.focus();
  }, [notice]);

  const items = groups.data ?? [];
  // A link such as "3 new groups need a name" lands here once the list has arrived.
  const { hash } = useLocation();
  const ready = items.length > 0;
  useEffect(() => {
    if (ready && hash === "#new-groups") document.getElementById("new-groups")?.scrollIntoView?.({ block: "start" });
  }, [ready, hash]);
  if (groups.isError && !groups.data) return quietErrors ? null : <section id="new-groups"><ErrorState error={groups.error} onRetry={() => groups.refetch()} /></section>;
  if (groups.isPending) return <section id="new-groups" role="status" aria-label="Loading new groups of AI calls"><Skeleton className="h-24" /></section>;
  if (items.length === 0 && !notice) return null;

  return (
    <Panel id="new-groups" className="p-5">
      <PanelHeader title="New groups of AI calls" hint="These are calls from your app that do not belong to an AI task yet." />
      {notice && (
        <p ref={noticeRef} tabIndex={-1} role="status" className="mt-3 rounded-[12px] border border-ok/30 bg-ok-soft px-4 py-2.5 text-sm text-ok focus:outline-none">
          {notice}
        </p>
      )}
      {items.length > 0 && (
        <ul className="mt-3 flex flex-col gap-3">
          {items.map((g) => (
            <GroupCard
              key={g.group_id}
              group={g}
              onNamed={(job, routed) =>
                setNotice(`Named “${jobTitle(job)}”. Future calls like these now go to it automatically. ${routed} earlier ${routed === 1 ? "call was" : "calls were"} added.`)
              }
              onIgnored={() => setNotice("Ignored. These calls will not be listed here any more.")}
            />
          ))}
        </ul>
      )}
    </Panel>
  );
}
