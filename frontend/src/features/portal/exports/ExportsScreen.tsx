import { useState } from "react";
import { Pill, Panel, Segmented } from "../../../ui/primitives";
import { ExportButton } from "../../exports/ExportButton";
import { EXPORTS, PERIOD_WORDS } from "../copy";
import { Explain } from "../shared/Explain";
import { PeriodPicker, usePeriod } from "../shared/PeriodPicker";
import { ScreenHeader } from "../shared/ScreenHeader";
import { NotAllowedPanel } from "../shared/StatePanels";
import { usePortal } from "../shell/context";

type By = "team" | "department" | "role" | "account";

function Inside() {
  return (
    <div className="mt-3 rounded-[10px] bg-surface-2/60 p-3 text-[13px] text-dim">
      <p className="flex items-center gap-2">{EXPORTS.inside}<Explain id="exports.inside" about={EXPORTS.inside} /></p>
      <p className="mt-1 flex items-center gap-2">{EXPORTS.notInside}<Explain id="exports.noPeople" about={EXPORTS.notInside} /></p>
      <p className="mt-1 flex items-center gap-2">{EXPORTS.hiddenRows}<Explain id="exports.hidden" about={EXPORTS.hiddenRows} /></p>
    </div>
  );
}

/** Screen L3: spreadsheets of totals. Owners and admins only. No person fields in any file. */
export function ExportsScreen() {
  const { orgId, role } = usePortal();
  const [period, setPeriod] = usePeriod();
  const [by, setBy] = useState<By>("team");
  if (role !== "owner" && role !== "admin") return <NotAllowedPanel />;
  const path = `/v1/organisations/${encodeURIComponent(orgId)}/breakdown/export.csv?by=${by}&period=${period}`;
  return (
    <div className="flex min-w-0 flex-col gap-4" data-screen="exports">
      <ScreenHeader screen="exports" actions={<PeriodPicker value={period} onChange={setPeriod} />} />
      <p className="text-sm text-dim">{EXPORTS.intro}</p>
      <p className="flex items-center gap-2 text-sm font-semibold text-ink" data-testid="no-person">{EXPORTS.noPerson}<Explain id="exports.noPeople" about={EXPORTS.noPerson} /></p>
      <ul className="grid gap-4 md:grid-cols-2">
        <li>
          <Panel className="h-full p-4" aria-label={EXPORTS.breakdownTitle} data-export="breakdown">
            <h2 className="flex items-center gap-2 text-[15px] font-semibold text-ink">{EXPORTS.breakdownTitle}<Explain id="exports.breakdown" about={EXPORTS.breakdownTitle} /></h2>
            <p className="mt-1 text-sm text-dim">{EXPORTS.breakdownText}</p>
            <div className="mt-3 flex min-w-0 max-w-full items-center gap-2 overflow-x-auto"><Segmented<By> label={EXPORTS.splitLabel} value={by} onChange={setBy} options={EXPORTS.splits} /></div>
            <p className="mt-2 text-[13px] text-dim">Period: {PERIOD_WORDS[period]}.</p>
            <div className="mt-3 flex flex-wrap items-center gap-2">
              <ExportButton path={path} what={`${EXPORTS.breakdownTitle}, ${PERIOD_WORDS[period]}`}>{EXPORTS.download}</ExportButton>
              <Explain id="exports.logged" about={EXPORTS.download} />
            </div>
            <Inside />
          </Panel>
        </li>
        {EXPORTS.soon.map((c) => (
          <li key={c.id}>
            <Panel className="h-full p-4" aria-label={c.title} data-export={c.id}>
              <h2 className="flex flex-wrap items-center gap-2 text-[15px] font-semibold text-ink">{c.title}<Pill tone="neutral" icon={false}>{EXPORTS.soonPill}</Pill></h2>
              <p className="mt-1 text-sm text-dim">{c.text}</p>
              <p className="mt-2 text-[13px] text-dim">{EXPORTS.soonText}</p>
              <Inside />
            </Panel>
          </li>
        ))}
      </ul>
      <p className="text-[13px] text-dim">{EXPORTS.logged}</p>
    </div>
  );
}
