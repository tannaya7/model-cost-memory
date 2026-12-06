import { useMemo } from "react";
import { Link } from "react-router-dom";
import { count, usd } from "../../../ui/format";
import { Button, ButtonLink, Panel, Pill } from "../../../ui/primitives";
import type { Period } from "../api/types";
import { STATES, TREE } from "../copy";
import { StackedChart } from "../breakdown/StackedChart";
import { Explain } from "../shared/Explain";
import { EmptyPanel, ErrorPanel, HiddenPanel, LoadingPanel } from "../shared/StatePanels";
import { TrendSpark } from "../shared/TrendSpark";
import { StatTile } from "../shared/StatTile";
import { useGroupAnalytics } from "./hooks";
import { pathTo, type LayoutIndex } from "./model";
import { ChildrenList, LimitStatus, ModelsMix, PlanFit, WithHint } from "./PanelParts";
import { isShown, type GroupAnalytics, type LayoutGroup, type LayoutResponse } from "./types";

export type PanelActions = {
  editing: boolean;
  onAdd: (parent: LayoutGroup | null) => void;
  onRename: (g: LayoutGroup) => void;
  onMove: (g: LayoutGroup) => void;
  onDelete: (g: LayoutGroup) => void;
};

type Common = {
  orgId: string;
  base: string;
  period: Period;
  onPeriod: (p: Period) => void;
  ix: LayoutIndex;
  layout: LayoutResponse;
  /** Managers cannot open the Plan advisor. */
  canSeeAdvisor: boolean;
  actions: PanelActions;
  onSelect: (id: string) => void;
};

/** The edit buttons for one group. Only drawn in edit mode; each says what it does and carries a hint. */
function EditBar({ group, a, layout, ix }: { group: LayoutGroup; a: PanelActions; layout: LayoutResponse; ix: LayoutIndex }) {
  const kids = ix.children.get(group.group_id)?.length ?? 0;
  const tooDeep = group.depth >= layout.caps.max_depth;
  const tooMany = kids >= layout.caps.max_inside_one_group;
  return (
    <div data-part="edit-bar" className="flex flex-wrap items-center gap-x-3 gap-y-2 rounded-[12px] border border-accent/30 bg-accent-soft px-3 py-2">
      <WithHint hint="tree.rename" about={TREE.rename}><Button size="sm" onClick={() => a.onRename(group)}>{TREE.rename}</Button></WithHint>
      <WithHint hint="tree.move" about={TREE.move}><Button size="sm" onClick={() => a.onMove(group)}>{TREE.move}</Button></WithHint>
      <WithHint hint="tree.add" about={TREE.addInside(group.name)}>
        <Button size="sm" disabled={tooDeep || tooMany} onClick={() => a.onAdd(group)}>{TREE.addInside(group.name)}</Button>
      </WithHint>
      <WithHint hint="tree.delete" about={TREE.delete}>
        <Button size="sm" variant="danger" disabled={kids > 0} onClick={() => a.onDelete(group)}>{TREE.delete}</Button>
      </WithHint>
      {tooDeep && <p className="w-full text-[13px] text-dim">{TREE.capDepth}</p>}
      {!tooDeep && tooMany && <p className="w-full text-[13px] text-dim">{TREE.capInside}</p>}
      {kids > 0 && <p className="w-full text-[13px] text-dim">{TREE.deleteBlocked}</p>}
    </div>
  );
}

function Header({ group, ix, rootName, a, hideCrumbRoot, onSelect, layout, subtitle }: { group: LayoutGroup; ix: LayoutIndex; rootName: string | null; a: PanelActions; hideCrumbRoot: boolean; onSelect: (id: string) => void; layout: LayoutResponse; subtitle: string | null }) {
  const trail = pathTo(ix, group.group_id);
  return (
    <header className="flex min-w-0 flex-col gap-2">
      <nav aria-label={TREE.crumbs} className="flex flex-wrap items-center gap-1 text-[13px] text-dim">
        {rootName && !hideCrumbRoot && (
          <>
            <button type="button" onClick={() => onSelect("root")} className="rounded px-1 font-semibold text-accent hover:underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent">{rootName}</button>
            <span aria-hidden>&gt;</span>
          </>
        )}
        {trail.map((g, i) => (
          <span key={g.group_id} className="flex items-center gap-1">
            {i < trail.length - 1 ? (
              <>
                <button type="button" onClick={() => onSelect(g.group_id)} className="rounded px-1 font-semibold text-accent hover:underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent">{g.name}</button>
                <span aria-hidden>&gt;</span>
              </>
            ) : (
              <span aria-current="page" className="px-1 font-semibold text-ink">{g.name}</span>
            )}
          </span>
        ))}
        <Explain id="tree.crumbs" about={TREE.crumbs} />
      </nav>
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="min-w-0 break-words text-xl font-semibold tracking-tight text-ink">{group.name}</h2>
        {group.kind && <Pill tone="info" icon={false}>{group.kind}</Pill>}
        {group.kind && <Explain id="tree.kind" about={group.kind} />}
      </div>
      {subtitle && <p className="text-sm text-dim">{subtitle}</p>}
      {a.editing && <EditBar group={group} a={a} layout={layout} ix={ix} />}
    </header>
  );
}

function bandLine(d: GroupAnalytics): string | null {
  if (!isShown(d.published)) return null;
  return d.published.band === "25_or_more" ? TREE.bandMany : d.published.band === "min_or_more" ? TREE.bandMore : null;
}

function Shown({ d, group, c }: { d: GroupAnalytics; group: LayoutGroup; c: Common }) {
  const points = d.published.series;
  const series = useMemo(() => [{ key: group.group_id, name: group.name, values: Object.fromEntries(points.map((p) => [p.start, p.cost_usd])) }], [points, group]);
  const f = d.published.figures;
  if (!f) return null;
  const buckets = points.map((p) => p.start);
  const weekly = d.published.series.length > 1 && (Date.parse(d.published.series[1].start) - Date.parse(d.published.series[0].start)) / 86_400_000 >= 7;
  const projectWithHiddenRoles = /project/i.test(group.kind ?? "") && d.children.length > 0 && d.children.every((x) => !isShown(x.published));
  const advisorTo = c.canSeeAdvisor ? `${c.base}/advisor` : null;

  return (
    <>
      <div data-testid="tree-tiles" className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <StatTile label={TREE.tileSpend} hint="tree.spend" value={usd(f.cost_usd)} includes={d.published.includes_small_groups ? `${TREE.includesAll}. ${TREE.includesSmall}` : TREE.includesAll} />
        <StatTile label={TREE.tileCalls} hint="tree.calls" value={count(f.calls)} includes={TREE.callsIncludes} />
        <StatTile label={TREE.tileGood} hint="tree.goodAnswer" value={TREE.tileGoodNone} includes={TREE.tileGoodWhy} />
        <StatTile label={TREE.tileSaving} hint="tree.saving" tone="save" value={<span className="text-lg">{TREE.tileSavingNone}</span>} includes={TREE.tileSavingWhy}>
          {advisorTo && <Link to={advisorTo} className="text-[13px] font-semibold text-accent-2 underline-offset-2 hover:underline">{TREE.tileSavingLink}</Link>}
        </StatTile>
      </div>
      {d.trend && d.trend.points.length > 1 && (
        <div data-part="group-trend" className="flex flex-col gap-1 rounded-[12px] border border-rule px-3 py-2">
          <span className="text-[13px] font-semibold text-ink">Spend each day, last {d.trend.points.length} days</span>
          <TrendSpark trend={d.trend} showWords />
          {d.trend.spike && <span className="text-[13px] font-semibold text-warn">Higher than usual. {d.trend.note}</span>}
        </div>
      )}
      {d.published.includes_small_groups && (
        <p className="flex items-center gap-2 text-[13px] text-dim" data-part="includes-small">
          <Pill tone="neutral" icon={false}>{TREE.includesSmallPill}</Pill>
          <Explain id="tree.includes" about={TREE.includesSmallPill} />
        </p>
      )}
      <Panel className="p-4">
        <StackedChart
          title={TREE.chartTitle}
          sentence={TREE.chartSentence}
          summary={TREE.chartSummary(group.name)}
          hint="tree.spendChart"
          buckets={buckets}
          series={series}
          format={(n) => usd(n, { compact: true })}
          unit={weekly ? "Week" : "Day"}
        />
      </Panel>
      <div className="grid min-w-0 gap-4 md:grid-cols-2">
        <Panel className="p-4"><ModelsMix models={d.models} /></Panel>
        <Panel className="flex flex-col gap-4 p-4">
          <LimitStatus raw={d.limit_status} />
          <PlanFit raw={d.plan_fit} to={advisorTo} />
          <div data-part="accounts" className="flex flex-col gap-1.5">
            <h3 className="flex items-center gap-2 text-[13px] font-semibold text-dim">{TREE.accountsTitle}<Explain id="tree.accounts" about={TREE.accountsTitle} /></h3>
            <p className="text-sm text-dim">{TREE.accountsText}</p>
            <Link to={`${c.base}/breakdown?by=account&period=${c.period}`} className="w-fit rounded text-sm font-semibold text-accent underline-offset-2 hover:underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent">{TREE.accountsLink}</Link>
          </div>
        </Panel>
      </div>
      <Panel className="p-4">
        <ChildrenList
          items={d.children}
          other={d.other_small_groups}
          onOpen={c.onSelect}
          extra={
            projectWithHiddenRoles ? (
              <p data-part="roles-hidden" className="rounded-[12px] border border-dashed border-rule-strong px-3 py-2 text-sm text-dim">
                {TREE.rolesHidden}{" "}
                <Link to={`${c.base}/breakdown?by=role&period=${c.period}`} className="font-semibold text-accent underline-offset-2 hover:underline">{TREE.rolesLink}</Link>
              </p>
            ) : null
          }
          footer={
            c.actions.editing ? (
              <div>
                <WithHint hint="tree.add" about={TREE.addInside(group.name)}>
                  <Button size="sm" disabled={group.depth >= c.layout.caps.max_depth} onClick={() => c.actions.onAdd(group)}>{TREE.addInside(group.name)}</Button>
                </WithHint>
              </div>
            ) : null
          }
        />
      </Panel>
      <div className="flex flex-wrap items-center gap-3">
        <WithHint hint="tree.open" about={TREE.openBreakdown}>
          <ButtonLink to={`${c.base}/breakdown?by=team&period=${c.period}`} variant="primary" size="sm">{TREE.openBreakdown}</ButtonLink>
        </WithHint>
      </div>
    </>
  );
}

/** The right-hand panel: the same layout for a group at any level. */
export function NodePanel({ group, rootName, c }: { group: LayoutGroup; rootName: string | null; c: Common }) {
  const q = useGroupAnalytics(c.orgId, group.group_id, c.period);
  const d = q.data;
  const subtitle = d ? bandLine(d) : null;
  return (
    <div className="flex min-w-0 flex-col gap-4" data-panel={group.group_id} data-testid="group-panel">
      <Header group={group} ix={c.ix} rootName={rootName} a={c.actions} hideCrumbRoot={rootName === null} onSelect={c.onSelect} layout={c.layout} subtitle={subtitle} />
      {q.isPending && <LoadingPanel shape="page" />}
      {q.isError && <ErrorPanel error={q.error} onRetry={() => void q.refetch()} />}
      {d && isShown(d.published) && d.published.figures && d.published.figures.calls === 0 && (
        <EmptyPanel title={TREE.empty} why={TREE.emptyWhy} next={STATES.emptyNext} to={`${c.base}/me`} />
      )}
      {d && isShown(d.published) && d.published.figures && d.published.figures.calls > 0 && <Shown d={d} group={group} c={c} />}
      {d && !isShown(d.published) && d.published.status !== "unknown" && (
        <div className="flex flex-col gap-3">
          <HiddenPanel name={group.name} />
          {d.published.reason && d.published.status !== "hidden_few" && <p role="note" className="rounded-[12px] border border-rule px-4 py-2 text-sm text-dim">{d.published.reason}</p>}
          <div className="flex flex-wrap items-center gap-3 text-sm text-dim">
            {c.period !== "90d" && (
              <WithHint hint="tree.tryPeriod" about={TREE.tryNinety}><Button size="sm" variant="ghost" onClick={() => c.onPeriod("90d")}>{TREE.tryNinety}</Button></WithHint>
            )}
            {c.actions.editing && <span>{TREE.hiddenKeep}</span>}
          </div>
        </div>
      )}
      {d && !isShown(d.published) && d.published.status === "unknown" && <EmptyPanel title={TREE.unknownTitle} why={TREE.unknownWhy} />}
    </div>
  );
}

/** The company at the top of the tree: it has no figures of its own here (the company total lives on Home). */
export function CompanyPanel({ name, c, tops, editing, onAdd }: { name: string; c: Common; tops: LayoutGroup[]; editing: boolean; onAdd: () => void }) {
  return (
    <div className="flex min-w-0 flex-col gap-4" data-testid="company-panel">
      <header className="flex flex-col gap-2">
        <h2 className="min-w-0 break-words text-xl font-semibold tracking-tight text-ink">{name}</h2>
        <p className="text-sm text-dim">{TREE.companyWhy}</p>
        <div className="flex flex-wrap items-center gap-3">
          <WithHint hint="tree.homeTotal" about={TREE.companyHome}><ButtonLink to={`${c.base}/home?period=${c.period}`} size="sm">{TREE.companyHome}</ButtonLink></WithHint>
          {editing && (
            <WithHint hint="tree.add" about={TREE.addGroup}>
              <Button size="sm" onClick={onAdd}>{TREE.addGroup}</Button>
            </WithHint>
          )}
        </div>
      </header>
      <ul className="flex flex-wrap gap-2" aria-label={TREE.childrenTitle}>
        {tops.map((g) => (
          <li key={g.group_id}>
            <button type="button" onClick={() => c.onSelect(g.group_id)} className="min-h-11 rounded-full border border-rule px-3 text-sm text-dim hover:bg-surface-2 hover:text-ink focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent sm:min-h-9">
              {g.name}
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}
