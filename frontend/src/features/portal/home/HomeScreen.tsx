import { Navigate } from "react-router-dom";
import { ButtonLink, Panel, PanelHeader } from "../../../ui/primitives";
import { timeAgo } from "../../../ui/format";
import { HOME, STATES, type SubtitleKey } from "../copy";
import { useHome } from "../hooks/useHome";
import { Explain } from "../shared/Explain";
import { EmptyPanel, ErrorPanel, LoadingPanel } from "../shared/StatePanels";
import { PeriodPicker, usePeriod } from "../shared/PeriodPicker";
import { ScreenHeader } from "../shared/ScreenHeader";
import { nameList } from "../shared/format";
import { usePortal } from "../shell/context";
import { BiggestGroups } from "./BiggestGroups";
import { HeadsUp } from "./HeadsUp";
import { NextSteps } from "./NextSteps";
import { SpendOverTime } from "./SpendOverTime";
import { Tiles } from "./Tiles";

/** Screen B: how much is spent, whether it is rising, what could be saved, and the one thing to do next. */
export function HomeScreen() {
  const { orgId, orgName, base, role } = usePortal();
  const [period, setPeriod] = usePeriod();
  const q = useHome(orgId, period, role !== "employee");
  if (role === "employee") return <Navigate to={`${base}/me`} replace />;

  const screen: SubtitleKey = role === "viewer" ? "homeViewer" : role === "manager" ? "manager" : "home";
  const canChange = role === "owner" || role === "admin";
  const d = q.data;

  return (
    <div className="flex min-w-0 flex-col gap-5" data-screen="home">
      <ScreenHeader
        screen={screen}
        title={orgName || "Home"}
        actions={
          <>
            <PeriodPicker value={period} onChange={setPeriod} />
            {canChange && (
              <span className="flex items-center gap-1.5">
                <ButtonLink to={`${base}/exports`} size="sm">{HOME.download}</ButtonLink>
                <Explain id="home.download" about={HOME.download} />
              </span>
            )}
          </>
        }
      />

      {q.isPending && <LoadingPanel />}
      {q.isError && <ErrorPanel error={q.error} onRetry={() => void q.refetch()} />}

      {d && d.state === "empty" && <EmptyPanel next={STATES.emptyNext} to={`${base}/me`} />}

      {d && d.state === "ok" && (
        <>
          {d.not_started_groups.length > 0 && (
            <p role="note" className="rounded-[12px] border border-warn/40 bg-warn-soft px-4 py-2 text-sm text-ink">{HOME.partial(nameList(d.not_started_groups))}</p>
          )}
          <Tiles tiles={d.tiles} canSeeAdvisor={role !== "manager"} />
          <div className="grid min-w-0 gap-4 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
            <div className="flex min-w-0 flex-col gap-4">
              <Panel className="p-4">
                {d.series.points.length === 0 ? (
                  <p role="note" className="text-sm text-dim" data-testid="no-series">{d.groups_note ?? "There is no spend to draw for this period yet."}</p>
                ) : <SpendOverTime series={d.series} />}
              </Panel>
              <div className="grid min-w-0 gap-4 md:grid-cols-2">
                <BiggestGroups groups={d.biggest_groups} smallerUsd={d.smaller_groups_usd} />
                <HeadsUp alerts={d.alerts} />
              </div>
            </div>
            <div className="flex min-w-0 flex-col gap-4 max-lg:order-first">
              {canChange && <NextSteps steps={d.next_steps} />}
              <Panel className="p-4" aria-label={HOME.models.title}>
                <PanelHeader title={<span className="flex items-center gap-2">{HOME.models.title}<Explain id="home.models" about={HOME.models.title} /></span>} />
                {d.models_in_use !== null && <p className="mt-2 text-2xl font-semibold text-ink">{HOME.models.inUse(d.models_in_use)}</p>}
                <div className="mt-3"><ButtonLink to={`${base}/models`} size="sm">{HOME.models.open}</ButtonLink></div>
              </Panel>
            </div>
          </div>
          {d.data_through && <p className="text-[12px] text-muted">{HOME.dataThrough(timeAgo(d.data_through))}</p>}
        </>
      )}
    </div>
  );
}
