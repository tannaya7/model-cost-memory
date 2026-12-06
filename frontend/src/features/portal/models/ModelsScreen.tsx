import { useState } from "react";
import { Panel, Segmented } from "../../../ui/primitives";
import { MODELS } from "../copy";
import { Explain } from "../shared/Explain";
import { ChartWithTable } from "../shared/ChartWithTable";
import { PeriodPicker, usePeriod } from "../shared/PeriodPicker";
import { ScreenHeader } from "../shared/ScreenHeader";
import { EmptyPanel, ErrorPanel, LoadingPanel, NotAllowedPanel } from "../shared/StatePanels";
import { usePortal } from "../shell/context";
import { averageMix, pctText, savingIn, shareOf, type Measure } from "./derive";
import { useModelMix } from "./hooks";
import { MixBar, toBar } from "./MixBar";
import { MixTable } from "./MixTable";
import { NudgeCard } from "./NudgeCard";
import type { ModelMixRow } from "./types";

const topModel = (r: ModelMixRow) => [...r.models].filter((x) => x.model !== "Other").sort((a, b) => b.share_of_calls - a.share_of_calls)[0]?.model ?? null;

/** Screen F: which models each group uses, and where a smaller model may do the same job. Counts and models only, never text. */
export function ModelsScreen() {
  const { orgId, base, role } = usePortal();
  const allowed = role !== "employee";
  const [period, setPeriod] = usePeriod();
  const [measure, setMeasure] = useState<Measure>("calls");
  const q = useModelMix(orgId, period, allowed);
  if (!allowed) return <NotAllowedPanel />;

  const rows = q.data?.rows ?? [];
  const shown = rows.filter((r) => r.status === "shown" && r.models.length);
  const company = averageMix(rows, measure);
  const nudges = shown
    .filter((r) => r.nudge)
    .map((r) => ({ r, usd: savingIn(r.nudge ?? "").usd ?? 0 }))
    .sort((a, b) => b.usd - a.usd)
    .slice(0, 3);

  return (
    <div className="flex min-w-0 flex-col gap-5" data-screen="models">
      <ScreenHeader screen="models" actions={<PeriodPicker value={period} onChange={setPeriod} />} />
      <p className="text-sm text-dim">{MODELS.sentence}</p>

      {q.isPending && <LoadingPanel shape="list" />}
      {q.isError && <ErrorPanel error={q.error} onRetry={() => void q.refetch()} />}
      {q.data && rows.length === 0 && <EmptyPanel title={MODELS.empty.title} why={MODELS.empty.why} next="Show the setup line" to={`${base}/me`} />}

      {q.data && rows.length > 0 && (
        <>
          <div className="flex flex-wrap items-center gap-2">
            <Segmented<Measure> label={MODELS.toggleLabel} value={measure} onChange={setMeasure} options={[{ value: "calls", label: MODELS.calls }, { value: "spend", label: MODELS.spend }]} />
            <Explain id="models.bySpend" about={MODELS.toggleLabel} />
            <span className="text-[13px] text-dim">{measure === "calls" ? MODELS.callsIncludes : MODELS.spendIncludes}</span>
          </div>

          {company.length > 0 && (
            <Panel className="p-4">
              <ChartWithTable
                title={MODELS.company.title}
                sentence={`${MODELS.company.sentence} ${MODELS.company.includes}`}
                summary={MODELS.company.summary}
                hint="models.company"
                table={{
                  columns: [MODELS.cols.group, ...company.map((c) => c.model)],
                  rows: shown.map((r) => [r.group_name, ...company.map((c) => pctText(shareOf(r.models.find((m) => m.model === c.model) ?? { model: c.model, share_of_calls: 0, share_of_cost: 0 }, measure)))]),
                }}
              >
                <div className="flex flex-col gap-3">
                  {shown.map((r) => (
                    <div key={r.group_id}>
                      <p className="mb-1 text-[13px] font-semibold text-ink">{r.group_name}</p>
                      <MixBar shares={toBar(r.models, (m) => shareOf(m, measure))} label={r.group_name} measure={measure} />
                    </div>
                  ))}
                </div>
              </ChartWithTable>
            </Panel>
          )}

          <Panel className="p-4">
            <MixTable rows={rows} measure={measure} />
          </Panel>

          <section aria-label={MODELS.nudges.title} className="flex flex-col gap-3" data-testid="nudges">
            <div>
              <h2 className="text-[15px] font-semibold text-ink">{MODELS.nudges.title}</h2>
              <p className="text-[13px] text-dim">{MODELS.nudges.sentence}</p>
            </div>
            {nudges.length === 0 ? (
              <p className="rounded-[12px] border border-rule bg-surface-2 px-4 py-3 text-sm text-dim">{MODELS.matchedAll}</p>
            ) : (
              <div className="grid gap-3 lg:grid-cols-2">
                {nudges.map(({ r }) => <NudgeCard key={r.group_id} group={r.group_name} nudge={r.nudge ?? ""} topModel={topModel(r)} canTry={role === "owner" || role === "admin"} retestHref="/retest" />)}
              </div>
            )}
          </section>
          <p className="text-[12px] text-muted">{MODELS.basis} {MODELS.groupLevel}</p>
        </>
      )}
    </div>
  );
}
