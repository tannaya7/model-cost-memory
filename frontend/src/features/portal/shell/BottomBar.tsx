import { useEffect, useId, useState } from "react";
import { NavLink, useLocation } from "react-router-dom";
import { IconMore } from "../../../ui/icons";
import { cx } from "../../../ui/primitives";
import { NAV_LABELS, SHARED } from "../copy";
import { phoneSplit, type NavItem } from "./nav";

const slot = (isActive: boolean) =>
  cx(
    "flex min-h-14 min-w-0 flex-1 flex-col items-center justify-center gap-0.5 px-1 text-[11px] font-medium focus-visible:outline focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent",
    isActive ? "text-accent" : "text-dim",
  );

/** Phone navigation: the main places in a bar, the rest in a list that opens above it. */
export function BottomBar({ items }: { items: NavItem[] }) {
  const { main, more } = phoneSplit(items);
  const [open, setOpen] = useState(false);
  const id = useId();
  const { pathname } = useLocation();
  useEffect(() => setOpen(false), [pathname]);
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open]);
  return (
    <div className="fixed inset-x-0 bottom-0 z-40 md:hidden" data-testid="portal-bottom-bar">
      {open && (
        <ul id={id} aria-label={SHARED.menuMore} className="mx-2 mb-2 flex flex-col rounded-[14px] border border-rule bg-surface p-1 shadow-2xl">
          {more.map((it) => (
            <li key={it.key}>
              <NavLink to={it.to} className={({ isActive }) => cx("flex min-h-11 items-center gap-3 rounded-[10px] px-3 text-sm font-medium focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent", isActive ? "bg-accent-soft text-accent" : "text-ink")}>
                {it.icon}
                {it.label}
              </NavLink>
            </li>
          ))}
        </ul>
      )}
      <nav aria-label={SHARED.phoneNav} className="flex border-t border-rule bg-surface">
        {main.map((it) => (
          <NavLink key={it.key} to={it.to} end={it.key === "home"} className={({ isActive }) => slot(isActive)}>
            {it.icon}
            <span className="max-w-full truncate">{it.label}</span>
          </NavLink>
        ))}
        {more.length > 0 && (
          <button type="button" aria-label={open ? SHARED.closeMore : SHARED.menuMore} aria-expanded={open} aria-controls={open ? id : undefined} onClick={() => setOpen((o) => !o)} className={slot(open)}>
            <IconMore size={18} />
            <span>{NAV_LABELS.more}</span>
          </button>
        )}
      </nav>
    </div>
  );
}
