import type { ReactNode } from "react";
import { IconBell, IconChart, IconDollar, IconDownload, IconModels, IconOverview, IconSettings, IconSpark, IconUser, IconWidgets } from "../../../ui/icons";
import type { PortalRole } from "../api/types";
import { NAV_ACCESS, NAV_LABELS, NAV_ORDER, PHONE_MAIN, type NavKey } from "../copy";

export type NavItem = { key: NavKey; label: string; to: string; icon: ReactNode };

const ICONS: Record<NavKey, ReactNode> = {
  home: <IconOverview size={18} />,
  tree: <IconWidgets size={18} />,
  breakdown: <IconChart size={18} />,
  models: <IconModels size={18} />,
  advisor: <IconDollar size={18} />,
  alerts: <IconBell size={18} />,
  exports: <IconDownload size={18} />,
  people: <IconUser size={18} />,
  settings: <IconSettings size={18} />,
  me: <IconSpark size={18} />,
};
/** The page each item opens, under the company's address. */
const PATH: Record<NavKey, string> = { home: "home", tree: "tree", breakdown: "breakdown", models: "models", advisor: "advisor", alerts: "alerts", exports: "exports", people: "people", settings: "settings", me: "me" };

/** The items this role may open, in the order of the sidebar. */
export function navFor(role: PortalRole, base: string): NavItem[] {
  return NAV_ORDER.filter((k) => NAV_ACCESS[k].includes(role)).map((k) => ({ key: k, label: NAV_LABELS[k], to: `${base}/${PATH[k]}`, icon: ICONS[k] }));
}

/** The phone's bottom bar: up to four main places, and the rest go under "More". */
export function phoneSplit(items: NavItem[]): { main: NavItem[]; more: NavItem[] } {
  if (items.length <= 5) return { main: items, more: [] };
  const main = items.filter((i) => PHONE_MAIN.includes(i.key));
  const more = items.filter((i) => !PHONE_MAIN.includes(i.key));
  return { main, more };
}
