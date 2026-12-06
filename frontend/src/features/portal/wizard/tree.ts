/** The wizard's company layout, as a plain list of groups the person edits before anything is saved.
 *  `parent` is the ref of the group it sits inside, or null for a group directly under the company. Pure functions. */
import type { GroupOption } from "../people/types";

export type GroupDraft = { ref: string; parent: string | null; name: string; kind: string | null };
export type TemplateId = "startup" | "agency" | "enterprise" | "blank";
export const MAX_GROUPS = 500;

let counter = 0;
export const newRef = () => `g${Date.now().toString(36)}${(counter++).toString(36)}`;

const g = (ref: string, name: string, kind: string | null, parent: string | null = null): GroupDraft => ({ ref, parent, name, kind });

/** The four starting layouts of the UX spec (A2). */
export function template(id: TemplateId): GroupDraft[] {
  if (id === "startup") return ["Tech", "Product", "Design", "Sales", "Operations"].map((n) => g(`s-${n.toLowerCase()}`, n, "Department"));
  if (id === "agency") {
    return [
      g("a-clients", "Clients", "Department"), g("a-ca", "Client A", "Client", "a-clients"), g("a-cb", "Client B", "Client", "a-clients"),
      g("a-studio", "Studio", "Department"), g("a-design", "Design", "Team", "a-studio"), g("a-dev", "Dev", "Team", "a-studio"), g("a-strategy", "Strategy", "Team", "a-studio"),
    ];
  }
  if (id === "enterprise") return [g("e-div", "Division", "Department"), g("e-dep", "Department", "Department", "e-div"), g("e-team", "Team", "Team", "e-dep"), g("e-proj", "Project", "Project", "e-team")];
  return [];
}

export const childrenOf = (groups: GroupDraft[], parent: string | null) => groups.filter((x) => x.parent === parent);

/** Depth-first order, parents before children (the server needs that), with each group's depth. */
export function ordered(groups: GroupDraft[]): Array<GroupDraft & { depth: number }> {
  const out: Array<GroupDraft & { depth: number }> = [];
  const walk = (parent: string | null, depth: number) => {
    for (const x of childrenOf(groups, parent)) {
      out.push({ ...x, depth });
      walk(x.ref, depth + 1);
    }
  };
  walk(null, 0);
  return out;
}

export const addGroup = (groups: GroupDraft[], parent: string | null, name: string): GroupDraft[] => [...groups, { ref: newRef(), parent, name, kind: null }];
export const renameGroup = (groups: GroupDraft[], ref: string, name: string) => groups.map((x) => (x.ref === ref ? { ...x, name } : x));
export const setKind = (groups: GroupDraft[], ref: string, kind: string | null) => groups.map((x) => (x.ref === ref ? { ...x, kind } : x));
/** Remove a group and every group inside it. */
export function removeGroup(groups: GroupDraft[], ref: string): GroupDraft[] {
  const gone = new Set<string>([ref]);
  let grew = true;
  while (grew) {
    grew = false;
    for (const x of groups) if (x.parent && gone.has(x.parent) && !gone.has(x.ref)) { gone.add(x.ref); grew = true; }
  }
  return groups.filter((x) => !gone.has(x.ref));
}

/** A plain-words problem, or null. */
export function problem(groups: GroupDraft[], words: { emptyName: string; sameName: string; tooMany: string }): string | null {
  if (groups.length > MAX_GROUPS) return words.tooMany;
  if (groups.some((x) => x.name.trim() === "")) return words.emptyName;
  const seen = new Set<string>();
  for (const x of groups) {
    const k = `${x.parent ?? ""}|${x.name.trim().toLowerCase()}`;
    if (seen.has(k)) return words.sameName;
    seen.add(k);
  }
  return null;
}

/** The body of POST tree (TreeBulkIn): parents come before the groups inside them. */
export const toBulk = (groups: GroupDraft[]) =>
  ordered(groups).map((x) => ({ ref: x.ref, name: x.name.trim(), kind: x.kind, parent_ref: x.parent }));

/** Options for a group drop-down, from the draft (before the server has made the groups) or from the made ids. */
export function optionsFrom(groups: GroupDraft[], ids: Record<string, string> = {}): GroupOption[] {
  const path = new Map<string, string>();
  return ordered(groups).map((x) => {
    const p = x.parent && path.get(x.parent) ? `${path.get(x.parent)} > ${x.name}` : x.name;
    path.set(x.ref, p);
    return { id: ids[x.ref] ?? x.ref, name: x.name, path: p, depth: x.depth + 1 };
  });
}
