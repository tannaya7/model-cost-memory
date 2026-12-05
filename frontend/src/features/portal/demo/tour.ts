import { DEMO } from "../copy";
import type { PortalRole } from "../api/types";
import { navFor } from "../shell/nav";

export const TOUR_KEY = "th_demo_tour_done";

export function tourDone(): boolean {
  try {
    return localStorage.getItem(TOUR_KEY) === "1";
  } catch {
    return false;
  }
}
export function rememberTourDone(): void {
  try {
    localStorage.setItem(TOUR_KEY, "1");
  } catch {
    /* storage is off: the tour may show again next visit */
  }
}
export function forgetTourDone(): void {
  try {
    localStorage.removeItem(TOUR_KEY);
  } catch {
    /* nothing to forget */
  }
}

export type TourStep = { id: keyof typeof DEMO.tour; title: string; text: string; to: string | null };

/** The steps for this person, following the click script. Pages their role cannot open are left out; the last step is always the persona switch. */
export function tourSteps(role: PortalRole, base: string): TourStep[] {
  const open = new Set(navFor(role, base).map((i) => i.to));
  const order: Array<keyof typeof DEMO.tour> = ["home", "tree", "breakdown", "advisor", "me", "switch"];
  const steps: TourStep[] = [];
  for (const id of order) {
    const s = DEMO.tour[id];
    const to = s.page ? `${base}/${s.page}` : null;
    if (to && !open.has(to)) continue;
    // Employees get their own page only; the others skip it to keep the tour at five steps.
    if (id === "me" && role !== "employee") continue;
    steps.push({ id, title: s.title, text: s.text, to });
  }
  return steps;
}
