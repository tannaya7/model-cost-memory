import { Panel } from "../../../ui/primitives";
import { usd, count } from "../../../ui/format";
import { ME, PERIOD_WORDS, SHARED } from "../copy";
import { ChartWithTable } from "../shared/ChartWithTable";
import { Explain } from "../shared/Explain";
import { PeriodPicker, usePeriod } from "../shared/PeriodPicker";
import { ScreenHeader } from "../shared/ScreenHeader";
import { dayLabel, wholePct } from "../shared/format";
import { ErrorPanel, LoadingPanel } from "../shared/StatePanels";
import { StatTile } from "../shared/StatTile";
import { usePortal } from "../shell/context";
import { useMyTeam, useMyUsage } from "./api";
import { bandOf, totalsOf } from "./derive";
import { CanSee } from "./CanSee";
import { DayBars } from "./DayBars";
import { IncludeSwitch } from "./IncludeSwitch";
import { LeaveCompany } from "./LeaveCompany";
import { SetupCard } from "./SetupCard";

const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

/** Screen H: your own AI use, how you compare with your team (only when it is safe), tips, setup, and your choices.
 *  Everything here is about the signed-in person. It never shows another person's numbers. */
export function MeScreen() {
  const { orgId, demo } = usePortal();
  const [period, setPeriod] = usePeriod();
  const usage = useMyUsage(orgId, period);
  const team = useMyTeam(orgId);

  const u = usage.data;
  const t = u ? totalsOf(u) : null;
  const received = Boolean(t && t.calls > 0);
  const band = u ? bandOf(u) : null;
  const teamName = team.data?.team_name ?? null;
  const inGroup = team.data ? team.data.team_id !== null : true;

  return (
    <div className="flex min-w-0 flex-col gap-5" data-screen="me">
      <ScreenHeader screen="me" actions={<PeriodPicker value={period} onChange={setPeriod} />} />

      <SetupCard orgId={orgId} received={received} />

      {usage.isPending && <LoadingPanel shape="tiles" />}
      {usage.isError && <ErrorPanel error={usage.error} onRetry={() => void usage.refetch()} />}

      {u && t && (
        <>
          <h2 className="text-[15px] font-semibold text-ink">{ME.periodLine(cap(PERIOD_WORDS[period]))}</h2>
          <div className="grid gap-3 sm:grid-cols-3">
            <StatTile label={ME.spendLabel} hint="me.spend" value={received ? usd(t.spend) : ME.noCalls} includes={SHARED.atListPrice} />
            <StatTile label={ME.callsLabel} hint="me.calls" value={received ? count(t.calls) : ME.noCalls} />
            <StatTile label={ME.topLabel} hint="me.topModel" value={t.topModel ? `${t.topModel}${t.topShare !== null ? ` (${wholePct(t.topShare)})` : ""}` : ME.noCallsTop} />
          </div>

          {received && (
            <Panel className="p-4">
              <ChartWithTable
                title={ME.chartTitle}
                sentence={ME.chartSentence}
                summary={ME.chartSummary(u.series.length, t.calls)}
                hint="me.chart"
                table={{ columns: [...ME.columns], rows: u.series.map((p) => [dayLabel(p.start), count(p.calls), usd(p.cost_usd)]) }}
              >
                <DayBars bars={u.series.map((p) => ({ day: p.start, spend: p.cost_usd, calls: p.calls }))} />
              </ChartWithTable>
            </Panel>
          )}

          <Panel className="p-4" aria-label={ME.bandTitle} data-testid="band-card">
            <h2 className="flex items-center gap-2 text-[15px] font-semibold text-ink">{ME.bandTitle}<Explain id="me.teamAverage" about={ME.bandTitle} /></h2>
            {!inGroup ? (
              <p className="mt-2 text-sm text-dim" data-testid="no-group">{ME.noGroup}</p>
            ) : band ? (
              <div className="mt-2" data-testid="band-shown">
                <p className="text-sm text-dim">{ME.bandShown(teamName ?? "your team")}</p>
                <p className="mt-1 text-base font-semibold text-ink">{ME.bandSentence(band)}</p>
              </div>
            ) : (
              <p className="mt-2 text-sm text-dim" data-testid="band-hidden">{ME.bandHidden}</p>
            )}
          </Panel>

          <Panel className="p-4" aria-label={ME.tipsTitle} data-testid="tips-card">
            <h2 className="flex items-center gap-2 text-[15px] font-semibold text-ink">{ME.tipsTitle}<Explain id="me.tips" about={ME.tipsTitle} /></h2>
            {u.tips.length === 0 ? (
              <p className="mt-2 text-sm text-dim">{ME.tipsNone}</p>
            ) : (
              <ul className="mt-3 grid gap-3 md:grid-cols-2">
                {u.tips.map((tip) => <li key={tip} className="rounded-[12px] border border-rule bg-surface-2/50 p-3 text-sm text-ink">{tip}</li>)}
              </ul>
            )}
            <p className="mt-3 text-[13px] text-dim">{ME.tipsBasis}</p>
          </Panel>
        </>
      )}

      <IncludeSwitch orgId={orgId} demo={demo} />
      <CanSee orgId={orgId} />
      <LeaveCompany orgId={orgId} demo={demo} />
    </div>
  );
}
