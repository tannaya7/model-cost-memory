import { ButtonLink } from "../../../ui/primitives";
import { usd } from "../../../ui/format";
import type { HomeResponse } from "../api/types";
import { HOME, SHARED } from "../copy";
import { Explain } from "../shared/Explain";
import { StatTile } from "../shared/StatTile";
import { usdRange, wholePct } from "../shared/format";
import { usePortal } from "../shell/context";

/** The four headline numbers of the Home screen. */
export function Tiles({ tiles, canSeeAdvisor }: { tiles: HomeResponse["tiles"]; canSeeAdvisor: boolean }) {
  const { base } = usePortal();
  const { spend, vs_previous: vs, saving, calls } = tiles;
  return (
    <div className="grid grid-cols-2 gap-3 lg:grid-cols-4" data-testid="home-tiles">
      <StatTile label={HOME.tiles.spent} value={spend.usd === null && spend.text ? <span className="text-sm font-medium text-dim">{spend.text}</span> : usd(spend.usd)} includes={SHARED.atListPrice} hint="home.spent">
        {spend.includes_personal_usd ? (
          <p className="flex items-start gap-1 text-[12px] text-dim">
            <span>{HOME.tiles.personal(usd(spend.includes_personal_usd))}</span>
            <Explain id="home.personal" about="personal projects" />
          </p>
        ) : null}
      </StatTile>

      <StatTile
        label={HOME.tiles.vsLast}
        value={vs.state === "ok" ? <Trend pct={vs.pct} /> : <span className="text-base font-medium text-dim">{HOME.tiles.vsLastNone}</span>}
        includes={vs.state === "ok" ? "spend, compared with the period before" : undefined}
        hint="home.vsLast"
      />

      <StatTile
        tone="save"
        label={HOME.tiles.save}
        value={saving.state === "found" ? `${usdRange(saving.low_usd, saving.high_usd)} a month` : <span className="text-base font-medium">{saving.state === "none" && saving.text ? saving.text : HOME.tiles.saveNone}</span>}
        includes={saving.state === "found" ? `${saving.tag ?? "Estimate"}. ${HOME.tiles.saveSub}` : undefined}
        hint="home.save"
      >
        {saving.state === "found" && (
          <div className="flex flex-col gap-2">
            {saving.depends_on_unseen_usd > 0 && (
              <p className="flex items-start gap-1 text-[12px] text-dim">
                <span>{HOME.tiles.saveUnseen(usd(saving.depends_on_unseen_usd))}</span>
                <Explain id="home.saveUnseen" about="the part that depends on use we cannot see" />
              </p>
            )}
            {canSeeAdvisor && <ButtonLink to={`${base}/advisor`} size="sm" variant="secondary">{HOME.tiles.saveButton}</ButtonLink>}
          </div>
        )}
      </StatTile>

      <StatTile label={HOME.tiles.calls} value={calls.count === null ? (calls.text ? <span className="text-sm font-medium text-dim">{calls.text}</span> : "–") : calls.count.toLocaleString("en")} includes={calls.priced_share === null ? undefined : HOME.tiles.callsPriced(wholePct(calls.priced_share))} hint="home.calls" />
    </div>
  );
}

function Trend({ pct }: { pct: number }) {
  const n = Math.round(Math.abs(pct) * 100);
  if (n === 0) return <span>{HOME.trend.flat}</span>;
  const up = pct > 0;
  return (
    <span>
      <span aria-hidden>{up ? "▲ " : "▼ "}</span>
      {up ? HOME.trend.up(`${n}%`) : HOME.trend.down(`${n}%`)}
    </span>
  );
}

