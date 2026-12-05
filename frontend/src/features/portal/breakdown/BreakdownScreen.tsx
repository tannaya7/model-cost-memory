import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { count, usd } from "../../../ui/format";
import { ExportButton } from "../../exports/ExportButton";
import { Button, Panel, Segmented } from "../../../ui/primitives";
import { BREAKDOWN, SHARED } from "../copy";
import { Explain } from "../shared/Explain";
import { HiddenGroup } from "../shared/HiddenGroup";
import { PeriodPicker, usePeriod } from "../shared/PeriodPicker";
import { ScreenHeader } from "../shared/ScreenHeader";
import { wholePct } from "../shared/format";
import { EmptyPanel, ErrorPanel, LoadingPanel, NotAllowedPanel } from "../shared/StatePanels";
import { usePortal } from "../shell/context";
import { isShown } from "../tree/types";
import { AccountDrawer } from "./AccountDrawer";
import { exportPath, useBreakdown, type By, type Measure } from "./api";
import { chartOf, formatter, linesOf, measureWord, shownTotal, valueOf, type Line } from "./model";
import { StackedChart } from "./StackedChart";

const BYS: Array<{ value: By; label: string }> = [
  { value: "team", label: BREAKDOWN.byTeam },
  { value: "department", label: BREAKDOWN.byDepartment },
  { value: "role", label: BREAKDOWN.byRole },
  { value: "account", label: BREAKDOWN.byAccount },
];
const MEASURES: Array<{ value: Measure; label: string }> = [
  { value: "cost", label: BREAKDOWN.measureSpend },
  { value: "calls", label: BREAKDOWN.measureCalls },
  { value: "tokens", label: BREAKDOWN.measureTokens },
];
const FIRST_COLUMN: Record<By, string> = { team: BREAKDOWN.thGroup, department: BREAKDOWN.thGroup, role: BREAKDOWN.thRole, account: BREAKDOWN.thAccount };
const sel = "min-h-11 rounded-[10px] border border-rule-strong bg-surface px-3 text-sm text-ink sm:min-h-9";

function useIsPhone() {
  const [phone, setPhone] = useState(() => typeof window !== "undefined" && window.innerWidth < 768);
  useEffect(() => {
    const on = () => setPhone(window.innerWidth < 768);
    window.addEventListener("resize", on);
    return () => window.removeEventListener("resize", on);
  }, []);
  return phone;
}

const Labelled = ({ label, hint, about, children }: { label: string; hint: "breakdown.by" | "breakdown.measure" | "breakdown.level" | "breakdown.sort"; about: string; children: React.ReactNode }) => (
  <div className="flex flex-wrap items-center gap-2">
    <span className="text-[13px] font-semibold text-dim">{label}</span>
    {children}
    <Explain id={hint} about={about} />
  </div>
);

/** Screen D: compare groups, roles or AI accounts side by side, over time. */
export function BreakdownScreen() {
  const { orgId, base, role } = usePortal();
  const [period, setPeriod] = usePeriod();
  const [params, setParams] = useSearchParams();
  const phone = useIsPhone();
  const navigate = useNavigate();
  const allowed = role !== "employee";
  const canExport = role === "owner" || role === "admin";

  const rawBy = params.get("by") ?? "";
  const by: By = BYS.some((b) => b.value === rawBy) ? (rawBy as By) : "team";
  const rawM = params.get("metric") ?? "";
  const metric: Measure = MEASURES.some((m) => m.value === rawM) ? (rawM as Measure) : "cost";
  const levelNum = Number(params.get("level") ?? "");
  const level = levelNum >= 1 && levelNum <= 4 ? levelNum : null;
  const setParam = (k: string, v: string | null) =>
    setParams((prev) => {
      const next = new URLSearchParams(prev);
      if (v === null) next.delete(k);
      else next.set(k, v);
      return next;
    }, { replace: true });

  const query = { by, period, metric, level };
  const q = useBreakdown(orgId, query, allowed);
  const d = q.data;
  const lines = useMemo(() => (d ? linesOf(d) : []), [d]);
  const total = shownTotal(lines, metric);
  const [sort, setSort] = useState<"most" | "name">("most");
  const [account, setAccount] = useState<Line | null>(null);

  const ordered = useMemo(() => {
    const shown = lines.filter((l) => isShown(l.published));
    const hidden = lines.filter((l) => !isShown(l.published));
    const fixed = shown.filter((l) => l.kind !== "row");
    const rows = shown.filter((l) => l.kind === "row").sort((a, b) => (sort === "name" ? a.label.localeCompare(b.label) : valueOf(metric, b.published.figures!) - valueOf(metric, a.published.figures!)));
    return [...rows, ...fixed, ...hidden];
  }, [lines, sort, metric]);

  if (!allowed) return <NotAllowedPanel />;

  const anyShown = lines.some((l) => isShown(l.published));
  const noCalls = d && lines.every((l) => !isShown(l.published) && l.published.status === "unknown") && d.rows.length === 0;
  const allHidden = d && d.rows.length > 0 && !anyShown;
  const empty = d && !anyShown && !allHidden;
  const { buckets, series } = chartOf(lines, metric);
  const fmt = formatter(metric);
  const fmtCell = (n: number) => (metric === "cost" ? usd(n) : count(n));
  const weekly = buckets.length > 1 && (Date.parse(buckets[1]) - Date.parse(buckets[0])) / 86_400_000 >= 7;
  const share = (l: Line) => (isShown(l.published) && total > 0 ? valueOf(metric, l.published.figures) / total : null);
  const opens = by === "team" || by === "department";
  const open = (l: Line) => {
    if (by === "account" && l.kind === "row") setAccount(l);
  };
  const fromChart = (key: string) => {
    if (key.startsWith("__")) return;
    const l = lines.find((x) => x.key === key);
    if (!l) return;
    if (by === "account") setAccount(l);
    else if (opens && l.kind === "row") navigate(`${base}/tree?node=${encodeURIComponent(l.key)}`);
  };

  const nameCell = (l: Line) =>
    opens && l.kind === "row" ? (
      <Link to={`${base}/tree?node=${encodeURIComponent(l.key)}`} aria-label={BREAKDOWN.openGroup(l.label)} className="font-semibold text-accent underline-offset-2 hover:underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent">{l.label}</Link>
    ) : by === "account" && l.kind === "row" ? (
      <button type="button" aria-label={BREAKDOWN.openAccount(l.label)} onClick={() => open(l)} className="rounded text-left font-semibold text-accent underline-offset-2 hover:underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent">{l.label}</button>
    ) : (
      <span className="font-semibold text-ink">{l.label}</span>
    );
  const hintOf = (l: Line) => (l.kind === "other" ? "breakdown.other" : l.kind === "notLinked" ? "breakdown.notLinked" : null);

  return (
    <div className="flex min-w-0 flex-col gap-5" data-screen="breakdown" data-phone={phone ? "yes" : "no"}>
      <ScreenHeader
        screen="breakdown"
        actions={
          <>
            <PeriodPicker value={period} onChange={setPeriod} />
            {canExport && (
              <span className="flex items-center gap-1.5" data-part="download">
                <ExportButton path={exportPath(orgId, query)} what={BREAKDOWN.downloadWhat}>{BREAKDOWN.download}</ExportButton>
                <Explain id="breakdown.download" about={BREAKDOWN.download} />
              </span>
            )}
          </>
        }
      />

      <div className="flex flex-wrap items-center gap-x-6 gap-y-3" data-part="controls">
        <Labelled label={BREAKDOWN.by} hint="breakdown.by" about={BREAKDOWN.by}>
          <div className="max-w-full overflow-x-auto"><Segmented<By> label={BREAKDOWN.by} value={by} options={BYS} onChange={(v) => setParam("by", v)} /></div>
        </Labelled>
        <Labelled label={BREAKDOWN.measure} hint="breakdown.measure" about={BREAKDOWN.measure}>
          <select aria-label={BREAKDOWN.measure} className={sel} value={metric} onChange={(e) => setParam("metric", e.target.value)}>
            {MEASURES.map((m) => <option key={m.value} value={m.value}>{m.label}</option>)}
          </select>
        </Labelled>
        {opens && (
          <Labelled label={BREAKDOWN.level} hint="breakdown.level" about={BREAKDOWN.level}>
            <select aria-label={BREAKDOWN.level} className={sel} value={level ?? ""} onChange={(e) => setParam("level", e.target.value || null)}>
              <option value="">{BREAKDOWN.levelAll}</option>
              {[1, 2, 3, 4].map((n) => <option key={n} value={n}>{BREAKDOWN.levelWord(n)}</option>)}
            </select>
          </Labelled>
        )}
      </div>

      {by === "role" && <p className="text-[13px] text-dim">{BREAKDOWN.roleNote}</p>}
      {by === "account" && <p className="text-[13px] text-dim">{BREAKDOWN.accountNote}</p>}

      {q.isPending && <LoadingPanel />}
      {q.isError && <ErrorPanel error={q.error} onRetry={() => void q.refetch()} />}

      {(empty || noCalls) && (
        <div className="flex flex-col gap-3">
          <EmptyPanel title={BREAKDOWN.empty} why={BREAKDOWN.emptyWhy} />
          {period !== "90d" && <div><Button size="sm" onClick={() => setPeriod("90d")}>{BREAKDOWN.tryNinety}</Button></div>}
        </div>
      )}

      {allHidden && (
        <div data-state="all-hidden" className="flex flex-col gap-3">
          <Panel className="p-5">
            <h3 className="text-[15px] font-semibold text-ink">{BREAKDOWN.allHiddenTitle}</h3>
            <p className="mt-1 text-sm text-dim">{BREAKDOWN.allHiddenWhy}</p>
            <div className="mt-3"><Link to={`${base}/home?period=${period}`} className="rounded font-semibold text-accent underline-offset-2 hover:underline">{BREAKDOWN.seeCompany}</Link></div>
          </Panel>
          <div className="grid gap-2">{lines.map((l) => <HiddenGroup key={l.key} name={l.label} variant="row" />)}</div>
        </div>
      )}

      {d && anyShown && (
        <>
          <Panel className="p-4" data-testid="breakdown-chart">
            <StackedChart
              title={BREAKDOWN.chartTitle}
              sentence={BREAKDOWN.chartSentence}
              summary={BREAKDOWN.chartSummary(measureWord(metric))}
              hint="breakdown.chart"
              buckets={buckets}
              series={series}
              format={fmt}
              unit={weekly ? "Week" : "Day"}
              onOpen={fromChart}
            />
          </Panel>

          <Panel className="p-4" aria-label={BREAKDOWN.tableLabel}>
            <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
              <h2 className="text-[15px] font-semibold text-ink">{BREAKDOWN.tableLabel}</h2>
              <Labelled label={BREAKDOWN.sortBy} hint="breakdown.sort" about={BREAKDOWN.sortBy}>
                <select aria-label={BREAKDOWN.sortBy} className={sel} value={sort} onChange={(e) => setSort(e.target.value as "most" | "name")}>
                  <option value="most">{BREAKDOWN.sortSpend}</option>
                  <option value="name">{BREAKDOWN.sortName}</option>
                </select>
              </Labelled>
            </div>

            {phone ? (
              <ul className="flex flex-col gap-2" data-part="cards">
                {ordered.map((l) =>
                  isShown(l.published) ? (
                    <li key={l.key} className="rounded-[12px] border border-rule p-3">
                      <div className="flex items-start justify-between gap-2">
                        <span className="min-w-0 break-words">{nameCell(l)}</span>
                        {hintOf(l) && <Explain id={hintOf(l) as "breakdown.other"} about={l.label} />}
                      </div>
                      <p className="tabular mt-1 text-lg font-semibold text-ink">{fmtCell(valueOf(metric, l.published.figures))}</p>
                      <p className="text-[13px] text-dim">{`${BREAKDOWN.thShare}: ${share(l) === null ? "–" : wholePct(share(l) as number)}`}</p>
                    </li>
                  ) : (
                    <li key={l.key}><HiddenGroup name={l.label} variant="row" /></li>
                  ),
                )}
              </ul>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full border-collapse text-left text-sm">
                  <thead>
                    <tr className="text-[13px] text-dim">
                      <th scope="col" className="py-2 pr-3 font-semibold">{FIRST_COLUMN[by]}</th>
                      <th scope="col" className="py-2 pr-3 font-semibold"><span className="flex items-center gap-1.5">{BREAKDOWN.thSpend}<Explain id="tree.spend" about={BREAKDOWN.thSpend} /></span></th>
                      <th scope="col" className="py-2 pr-3 font-semibold"><span className="flex items-center gap-1.5">{BREAKDOWN.thShare}<Explain id="breakdown.shareShown" about={BREAKDOWN.thShare} /></span></th>
                      <th scope="col" className="py-2 pr-3 font-semibold"><span className="flex items-center gap-1.5">{BREAKDOWN.thCalls}<Explain id="breakdown.calls" about={BREAKDOWN.thCalls} /></span></th>
                      <th scope="col" className="py-2 font-semibold"><span className="flex items-center gap-1.5">{BREAKDOWN.thTokens}<Explain id="breakdown.tokens" about={BREAKDOWN.thTokens} /></span></th>
                    </tr>
                  </thead>
                  <tbody className="tabular">
                    {ordered.map((l) =>
                      isShown(l.published) ? (
                        <tr key={l.key} className="border-t border-rule" data-row={l.key}>
                          <th scope="row" className="py-2 pr-3 text-left font-normal">
                            <span className="flex flex-wrap items-center gap-2">{nameCell(l)}{hintOf(l) && <Explain id={hintOf(l) as "breakdown.other"} about={l.label} />}{l.kind !== "row" && <span className="text-[12px] text-muted">{BREAKDOWN.includesSmallRow}</span>}</span>
                          </th>
                          <td className="py-2 pr-3">{usd(l.published.figures.cost_usd)}</td>
                          <td className="py-2 pr-3">{share(l) === null ? "–" : wholePct(share(l) as number)}</td>
                          <td className="py-2 pr-3">{count(l.published.figures.calls)}</td>
                          <td className="py-2">{count(l.published.figures.tokens)}</td>
                        </tr>
                      ) : (
                        <tr key={l.key} className="border-t border-rule" data-row={l.key}>
                          <td colSpan={5} className="py-2"><HiddenGroup name={l.label} variant="row" /></td>
                        </tr>
                      ),
                    )}
                  </tbody>
                </table>
              </div>
            )}

            <div className="mt-3 border-t border-rule pt-3" data-part="total">
              <p className="flex flex-wrap items-center gap-2 text-sm font-semibold text-ink">
                {BREAKDOWN.shownTotal}
                <span className="tabular">{fmtCell(total)}</span>
                {metric === "cost" && <span className="text-[13px] font-normal text-dim">{SHARED.atListPrice}</span>}
                <Explain id="breakdown.shownTotal" about={BREAKDOWN.shownTotal} />
              </p>
              <p className="mt-1 text-[13px] text-dim">{BREAKDOWN.shownNote}</p>
              {d.note && <p className="mt-1 text-[13px] text-dim" data-part="server-note">{d.note}</p>}
            </div>
          </Panel>
        </>
      )}

      {account && <AccountDrawer line={account} share={share(account)} base={base} period={period} onClose={() => setAccount(null)} />}
    </div>
  );
}
