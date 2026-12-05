/** Pure helpers for the company layout: who sits inside whom, what is visible, how to move around. No screen code here. */
import type { LayoutGroup, PublishStatus } from "./types";

/** The company itself is not a group in the answer; the screen adds it as this stand-in at the top. */
export const ROOT_ID = "root";

export type Row = {
  id: string;
  name: string;
  kind: string | null;
  level: number;
  parentId: string | null;
  status: PublishStatus;
  hasChildren: boolean;
  setSize: number;
  position: number;
  plan: string | null;
};

export type LayoutIndex = {
  byId: Map<string, LayoutGroup>;
  children: Map<string, LayoutGroup[]>;
  /** The groups at the top: the company's own groups, or a manager's group. */
  tops: LayoutGroup[];
};

export function indexLayout(groups: LayoutGroup[]): LayoutIndex {
  const byId = new Map(groups.map((g) => [g.group_id, g]));
  const children = new Map<string, LayoutGroup[]>();
  const tops: LayoutGroup[] = [];
  const order = (a: LayoutGroup, b: LayoutGroup) => a.position - b.position || a.name.localeCompare(b.name);
  for (const g of groups) {
    if (g.parent_id && byId.has(g.parent_id)) children.set(g.parent_id, [...(children.get(g.parent_id) ?? []), g]);
    else tops.push(g);
  }
  for (const list of children.values()) list.sort(order);
  tops.sort(order);
  return { byId, children, tops };
}

export const isLocked = (status: PublishStatus) => status !== "shown" && status !== "unknown";

/** Every row on the screen now, top to bottom, given which groups are open. `rootName` adds the company at the top. */
export function visibleRows(ix: LayoutIndex, open: Set<string>, rootName: string | null, filter = ""): Row[] {
  const q = filter.trim().toLowerCase();
  const matches = new Set<string>();
  if (q) {
    const walk = (g: LayoutGroup): boolean => {
      let hit = g.name.toLowerCase().includes(q);
      for (const c of ix.children.get(g.group_id) ?? []) if (walk(c)) hit = true;
      if (hit) matches.add(g.group_id);
      return hit;
    };
    ix.tops.forEach(walk);
  }
  const rows: Row[] = [];
  const base = rootName ? 2 : 1;
  const emit = (g: LayoutGroup, level: number, position: number, setSize: number) => {
    if (q && !matches.has(g.group_id)) return;
    const kids = ix.children.get(g.group_id) ?? [];
    rows.push({ id: g.group_id, name: g.name, kind: g.kind, level, parentId: level === base ? (rootName ? ROOT_ID : null) : g.parent_id, status: g.status, hasChildren: kids.length > 0, setSize, position, plan: g.plan_name });
    if (kids.length && (q || open.has(g.group_id))) kids.forEach((c, i) => emit(c, level + 1, i + 1, kids.length));
  };
  if (rootName) rows.push({ id: ROOT_ID, name: rootName, kind: "Company", level: 1, parentId: null, status: "shown", hasChildren: ix.tops.length > 0, setSize: 1, position: 1, plan: null });
  if (!rootName || open.has(ROOT_ID) || q) ix.tops.forEach((g, i) => emit(g, base, i + 1, ix.tops.length));
  return rows;
}

/** From the top down to the group, for the breadcrumb. */
export function pathTo(ix: LayoutIndex, id: string): LayoutGroup[] {
  const out: LayoutGroup[] = [];
  let cur = ix.byId.get(id);
  const seen = new Set<string>();
  while (cur && !seen.has(cur.group_id)) {
    seen.add(cur.group_id);
    out.unshift(cur);
    cur = cur.parent_id ? ix.byId.get(cur.parent_id) : undefined;
  }
  return out;
}

/** Everything inside a group, at any depth. */
export function descendants(ix: LayoutIndex, id: string): LayoutGroup[] {
  const out: LayoutGroup[] = [];
  const walk = (g: string) => {
    for (const c of ix.children.get(g) ?? []) {
      out.push(c);
      walk(c.group_id);
    }
  };
  walk(id);
  return out;
}

/** How many layers a group and everything inside it take up (1 = just the group). */
export function height(ix: LayoutIndex, id: string): number {
  const kids = ix.children.get(id) ?? [];
  return 1 + Math.max(0, ...kids.map((k) => height(ix, k.group_id)));
}

export type MoveTarget = { id: string | null; name: string; depth: number };

/** Where a group could move to: not itself, not inside itself, and not so deep that the layout gets too tall. */
export function moveTargets(ix: LayoutIndex, id: string, maxDepth: number): MoveTarget[] {
  const blocked = new Set([id, ...descendants(ix, id).map((d) => d.group_id)]);
  const h = height(ix, id);
  const out: MoveTarget[] = [];
  const walk = (list: LayoutGroup[], depth: number) => {
    for (const g of list) {
      if (blocked.has(g.group_id)) continue;
      if (depth + h <= maxDepth) out.push({ id: g.group_id, name: g.name, depth });
      walk(ix.children.get(g.group_id) ?? [], depth + 1);
    }
  };
  walk(ix.tops, 1);
  return out;
}

/** Type-ahead: the next row (after `from`, wrapping) whose name starts with what was typed. */
export function typeAhead(rows: Row[], from: number, typed: string): number {
  const t = typed.toLowerCase();
  if (!t) return -1;
  const n = rows.length;
  const skip = t.length === 1 ? 1 : 0;
  for (let i = 0; i < n; i++) {
    const at = (from + skip + i) % n;
    if (rows[at].name.toLowerCase().startsWith(t)) return at;
  }
  return -1;
}
