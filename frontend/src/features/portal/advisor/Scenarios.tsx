import { useState } from "react";
import { Button, Panel, PanelHeader } from "../../../ui/primitives";
import { ADVISOR } from "../copy";
import { Explain } from "../shared/Explain";
import { useDemoGuard } from "../demo/demoGuard";
import { useAdvisorWrites, useScenarios } from "./hooks";
import type { ScenarioOut, WhatIfChoice } from "./types";

/** Save the plans you are trying under a name, load one back into the table, or delete it. Saving changes no plan and no record of what you pay. */
export function Scenarios({ orgId, choices, canEdit, onLoad }: { orgId: string; choices: WhatIfChoice[]; canEdit: boolean; onLoad: (s: ScenarioOut) => void }) {
  const list = useScenarios(orgId);
  const writes = useAdvisorWrites(orgId);
  const guard = useDemoGuard();
  const [name, setName] = useState("");
  const [note, setNote] = useState<string | null>(null);

  const save = () => {
    if (guard()) return;
    setNote(null);
    if (!name.trim()) return setNote(ADVISOR.scenarios.nameRequired);
    if (!choices.length) return setNote(ADVISOR.scenarios.nothingToSave);
    writes.saveScenario.mutate({ name: name.trim(), choices }, {
      onSuccess: () => { setName(""); setNote(ADVISOR.scenarios.saved); },
      onError: () => setNote(ADVISOR.scenarios.saveFail),
    });
  };

  return (
    <Panel className="p-4" aria-label={ADVISOR.scenarios.title} data-testid="scenarios">
      <PanelHeader title={<span className="flex items-center gap-2">{ADVISOR.scenarios.title}<Explain id="advisor.scenarios" about={ADVISOR.scenarios.title} /></span>} />
      {canEdit && (
        <div className="mt-3 flex flex-wrap items-end gap-2">
          <label className="flex min-w-0 flex-1 flex-col gap-1 text-[13px] text-dim">
            {ADVISOR.scenarios.name}
            <input value={name} onChange={(e) => setName(e.target.value)} maxLength={80} className="min-h-11 min-w-0 rounded-[10px] border border-rule bg-surface px-3 text-sm text-ink sm:min-h-9" />
          </label>
          <span className="flex items-center gap-1.5">
            <Button size="sm" onClick={save} disabled={writes.saveScenario.isPending}>{ADVISOR.save}</Button>
            <Explain id="advisor.keep" about={ADVISOR.save} />
          </span>
        </div>
      )}
      {note && <p role="status" className="mt-2 text-[13px] text-dim">{note}</p>}
      {list.data && list.data.length === 0 && <p className="mt-3 text-sm text-dim">{ADVISOR.scenarios.none}</p>}
      <ul className="mt-3 flex flex-col gap-2">
        {(list.data ?? []).map((s) => (
          <li key={s.scenario_id} className="flex flex-wrap items-center justify-between gap-2 rounded-[10px] border border-rule px-3 py-2" data-scenario={s.name}>
            <span className="min-w-0 break-words text-sm font-semibold text-ink">{s.name}</span>
            <span className="flex flex-wrap items-center gap-2">
              <span className="flex items-center gap-1.5">
                <Button size="sm" onClick={() => onLoad(s)} aria-label={`${ADVISOR.scenarios.load} ${s.name}`}>{ADVISOR.scenarios.load}</Button>
                <Explain id="advisor.load" about={`${ADVISOR.scenarios.load} ${s.name}`} />
              </span>
              {canEdit && (
                <span className="flex items-center gap-1.5">
                  <Button size="sm" variant="ghost" onClick={() => { if (guard()) return; writes.removeScenario.mutate(s.scenario_id); }} aria-label={`${ADVISOR.scenarios.remove} ${s.name}`}>{ADVISOR.scenarios.remove}</Button>
                  <Explain id="advisor.delete" about={`${ADVISOR.scenarios.remove} ${s.name}`} />
                </span>
              )}
            </span>
          </li>
        ))}
      </ul>
    </Panel>
  );
}
