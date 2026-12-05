import { useState } from "react";
import { Button, Panel, PanelHeader } from "../../../ui/primitives";
import { ADVISOR } from "../copy";
import { Explain } from "../shared/Explain";
import { useDemoGuard } from "../demo/demoGuard";
import { useAdvisorWrites } from "./hooks";

/** "What percent of the plan did this group use?" A reading from the provider's usage page helps us judge the size of the limit. */
export function ReadingsForm({ orgId, groups }: { orgId: string; groups: Array<{ id: string; name: string }> }) {
  const writes = useAdvisorWrites(orgId);
  const guard = useDemoGuard();
  const [groupId, setGroupId] = useState("");
  const [percent, setPercent] = useState("");
  const [note, setNote] = useState<{ text: string; bad: boolean } | null>(null);

  const save = () => {
    if (guard()) return;
    const n = Number(percent);
    if (!groupId) return setNote({ text: ADVISOR.readings.pick, bad: true });
    if (percent.trim() === "" || !Number.isFinite(n) || n < 0 || n > 100) return setNote({ text: ADVISOR.readings.bad, bad: true });
    writes.saveReading.mutate({ groupId, percent: n }, {
      onSuccess: () => { setPercent(""); setNote({ text: ADVISOR.readings.saved, bad: false }); },
      onError: () => setNote({ text: ADVISOR.readings.fail, bad: true }),
    });
  };
  const field = "min-h-11 min-w-0 rounded-[10px] border border-rule bg-surface px-3 text-sm text-ink sm:min-h-9";
  return (
    <Panel className="p-4" aria-label={ADVISOR.readings.title} data-testid="readings">
      <PanelHeader title={<span className="flex items-center gap-2">{ADVISOR.readings.title}<Explain id="advisor.reading" about={ADVISOR.readings.title} /></span>} />
      <p className="mt-1 text-[13px] text-dim">{ADVISOR.readings.sentence}</p>
      <div className="mt-3 flex flex-wrap items-end gap-2">
        <label className="flex min-w-0 flex-col gap-1 text-[13px] text-dim">
          {ADVISOR.readings.group}
          <select value={groupId} onChange={(e) => setGroupId(e.target.value)} className={field}>
            <option value="">{ADVISOR.readings.pick}</option>
            {groups.map((g) => <option key={g.id} value={g.id}>{g.name}</option>)}
          </select>
        </label>
        <label className="flex min-w-0 flex-col gap-1 text-[13px] text-dim">
          {ADVISOR.readings.percent}
          <input inputMode="decimal" value={percent} onChange={(e) => setPercent(e.target.value)} className={`${field} w-28`} />
        </label>
        <span className="flex items-center gap-1.5">
          <Button size="sm" onClick={save} disabled={writes.saveReading.isPending}>{ADVISOR.readings.save}</Button>
          <Explain id="advisor.reading" about={ADVISOR.readings.save} />
        </span>
      </div>
      {note && <p role={note.bad ? "alert" : "status"} className={note.bad ? "mt-2 text-[13px] text-bad" : "mt-2 text-[13px] text-dim"}>{note.text}</p>}
    </Panel>
  );
}
