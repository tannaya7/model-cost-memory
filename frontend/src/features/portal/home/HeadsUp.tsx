import { Link } from "react-router-dom";
import { Panel, PanelHeader, Pill } from "../../../ui/primitives";
import type { HomeResponse } from "../api/types";
import { HOME } from "../copy";
import { Explain } from "../shared/Explain";
import { usePortal } from "../shell/context";

/** The top three alerts, one line each. (The screen is named "Alerts"; the file keeps the plan's name.) */
export function HeadsUp({ alerts }: { alerts: HomeResponse["alerts"] }) {
  const { base } = usePortal();
  return (
    <Panel className="p-4" aria-label={HOME.alerts.title}>
      <PanelHeader
        title={<span className="flex items-center gap-2">{HOME.alerts.title}<Explain id="home.alerts" about={HOME.alerts.title} /></span>}
        actions={alerts.open_count > 0 ? <Pill tone="warn" icon={false}>{HOME.alerts.open(alerts.open_count)}</Pill> : undefined}
      />
      {alerts.items.length === 0 ? (
        <p className="mt-3 text-sm text-dim">{alerts.open_count > 0 ? "Open the list to see what needs a look." : HOME.alerts.none}</p>
      ) : (
        <ul className="mt-3 flex flex-col gap-2">
          {alerts.items.slice(0, 3).map((a) => (
            <li key={a.id} className="text-sm text-ink">
              <Link to={`${base}${a.to}`} className="rounded hover:underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent">{a.text}</Link>
            </li>
          ))}
        </ul>
      )}
      <div className="mt-3"><Link to={`${base}/alerts`} className="rounded text-sm font-semibold text-accent hover:underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent">{HOME.alerts.all}</Link></div>
    </Panel>
  );
}
