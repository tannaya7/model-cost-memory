import { Link, NavLink } from "react-router-dom";
import { IconLogo } from "../../../ui/icons";
import { cx } from "../../../ui/primitives";
import { ThemeToggle } from "../../../ui/ThemeToggle";
import { SHARED } from "../copy";
import { Explain } from "../shared/Explain";
import type { NavItem } from "./nav";
import { CompanySwitcher } from "./CompanySwitcher";

export type Badges = { alerts: number; saving: boolean };

/** Desktop (and, as icons only, tablet) navigation. Midnight background, cyan bar on the open page. */
export function Sidebar({ items, orgName, companies, orgId, demo, badges }: { items: NavItem[]; orgName: string; companies: Array<{ id: string; name: string }>; orgId: string; demo: boolean; badges: Badges }) {
  return (
    <aside className="sticky top-0 hidden h-screen w-16 shrink-0 flex-col gap-3 bg-[#07102b] p-2 text-white md:flex lg:w-60 lg:p-3" data-testid="portal-sidebar">
      <div className="flex items-center gap-2 px-1 pt-1">
        <span className="shrink-0 text-white"><IconLogo size={24} /></span>
        <div className="min-w-0 max-lg:sr-only">
          <CompanySwitcher orgName={orgName} companies={companies} orgId={orgId} demo={demo} />
        </div>
      </div>
      <nav aria-label={SHARED.mainNav} className="flex flex-1 flex-col gap-1 overflow-y-auto">
        {items.map((it) => (
          <NavLink
            key={it.key}
            to={it.to}
            end={it.key === "home"}
            title={it.label}
            className={({ isActive }) =>
              cx(
                "relative flex min-h-11 items-center gap-3 rounded-[10px] px-3 py-2 text-sm font-medium text-white/80 transition-colors hover:bg-white/10 hover:text-white focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#4fd0ee]",
                isActive && "bg-white/10 text-white before:absolute before:left-0 before:top-2 before:bottom-2 before:w-1 before:rounded-full before:bg-[#0687ab]",
              )
            }
          >
            <span className="relative shrink-0">
              {it.icon}
              {it.key === "advisor" && badges.saving && <span aria-hidden className="absolute -right-1 -top-1 h-2 w-2 rounded-full bg-accent-2" />}
            </span>
            <span className="max-lg:sr-only">{it.label}</span>
            {it.key === "advisor" && badges.saving && <span className="sr-only">: a saving was found</span>}
            {it.key === "alerts" && badges.alerts > 0 && (
              <span className="ml-auto rounded-full bg-accent-2 px-2 text-[11px] font-bold text-white max-lg:absolute max-lg:right-0 max-lg:top-0 max-lg:px-1.5">
                {badges.alerts}
                <span className="sr-only"> open</span>
              </span>
            )}
          </NavLink>
        ))}
      </nav>
      <div className="flex flex-col gap-2 border-t border-white/15 pt-3 max-lg:items-center">
        <Link to="/projects" className="rounded px-2 py-1 text-[13px] font-semibold text-[#8fe0f5] hover:underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#4fd0ee] max-lg:sr-only">{SHARED.openProjects}</Link>
        <div className="flex items-center gap-2 max-lg:hidden">
          <ThemeToggle />
          {demo && <span className="[&_button]:border-white/40 [&_button]:bg-transparent [&_button]:text-white"><Explain id="shared.sample" about={SHARED.sampleBanner} /></span>}
        </div>
      </div>
    </aside>
  );
}
