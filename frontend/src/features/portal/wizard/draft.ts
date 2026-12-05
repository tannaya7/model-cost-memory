/** The wizard's draft: kept in this browser so closing the tab loses nothing. Every read and write is wrapped:
 *  storage can be blocked or full, and the wizard must work without it. */
import type { GroupDraft, TemplateId } from "./tree";

export type PlanDraft = { plan: string; otherName: string; seats: string; price: string };
export type Draft = {
  v: 1;
  step: 1 | 2 | 3 | 4 | 5 | 6;
  name: string;
  interests: string[];
  orgId: string | null;
  template: TemplateId | null;
  groups: GroupDraft[];
  treeSaved: boolean;
  created: Record<string, string>;
  plans: Record<string, PlanDraft>;
  plansSaved: boolean;
};

export const DRAFT_KEY = "tokenheron.wizard.draft.v1";
export const emptyDraft = (): Draft => ({ v: 1, step: 1, name: "", interests: [], orgId: null, template: null, groups: [], treeSaved: false, created: {}, plans: {}, plansSaved: false });

export function loadDraft(): Draft | null {
  try {
    const raw = localStorage.getItem(DRAFT_KEY);
    if (!raw) return null;
    const d = JSON.parse(raw) as Draft;
    if (!d || d.v !== 1 || typeof d.name !== "string" || !Array.isArray(d.groups)) return null;
    return { ...emptyDraft(), ...d };
  } catch {
    return null;
  }
}
export function saveDraft(d: Draft) {
  try { localStorage.setItem(DRAFT_KEY, JSON.stringify(d)); } catch { /* storage unavailable: the wizard still works */ }
}
export function clearDraft() {
  try { localStorage.removeItem(DRAFT_KEY); } catch { /* nothing to clear */ }
}
