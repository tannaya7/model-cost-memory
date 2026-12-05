import { describe, expect, it } from "vitest";
import { NORTHWIND, toLayout } from "../../../mocks/portal/tree";
import { LAYOUT_TEMPLATES } from "./templates";
import { ROOT_ID, descendants, height, indexLayout, moveTargets, pathTo, typeAhead, visibleRows } from "./model";

const groups = NORTHWIND.map((g, i) => toLayout(g, 1, i));
const ix = indexLayout(groups);

describe("layout model", () => {
  it("finds the way down to a group four layers deep", () => {
    expect(pathTo(ix, "g-search").map((g) => g.name)).toEqual(["Engineering", "Platform", "Core API", "Search"]);
    expect(height(ix, "g-eng")).toBe(4);
  });

  it("shows only open groups, with the company on top", () => {
    const closed = visibleRows(ix, new Set([ROOT_ID]), "Northwind Labs");
    expect(closed[0]).toMatchObject({ id: ROOT_ID, level: 1 });
    expect(closed.slice(1).every((r) => r.level === 2)).toBe(true);
    const open = visibleRows(ix, new Set([ROOT_ID, "g-eng"]), "Northwind Labs");
    expect(open.map((r) => r.name)).toContain("Platform");
    expect(open.find((r) => r.name === "Platform")?.level).toBe(3);
  });

  it("a search keeps matches and the groups that hold them", () => {
    const names = visibleRows(ix, new Set([ROOT_ID]), "Northwind Labs", "search").map((r) => r.name);
    expect(names).toEqual(["Northwind Labs", "Engineering", "Platform", "Core API", "Search"]);
  });

  it("never offers a move into itself or inside itself, and respects the depth limit", () => {
    const names = moveTargets(ix, "g-platform", 6).map((t) => t.name);
    expect(names).not.toContain("Platform");
    expect(names).not.toContain("Core API");
    expect(names).toContain("Support");
    expect(moveTargets(ix, "g-platform", 4).map((t) => t.name)).not.toContain("Infra");
    expect(descendants(ix, "g-web").length).toBe(4);
  });

  it("type-ahead finds the next name that starts with the letters", () => {
    const rows = visibleRows(ix, new Set([ROOT_ID]), "Northwind Labs");
    const at = typeAhead(rows, 0, "s");
    expect(rows[at].name.toLowerCase().startsWith("s")).toBe(true);
    expect(typeAhead(rows, 0, "zzz")).toBe(-1);
  });

  it("has wizard templates that only point at earlier rows", () => {
    for (const t of LAYOUT_TEMPLATES) {
      const seen = new Set<string>();
      for (const r of t.rows) {
        if (r.parent_ref) expect(seen.has(r.parent_ref)).toBe(true);
        seen.add(r.ref);
      }
    }
    expect(LAYOUT_TEMPLATES.map((t) => t.id)).toEqual(["startup", "agency", "enterprise", "blank"]);
  });
});
