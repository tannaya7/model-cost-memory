/** Ready-made company layouts for the setup wizard (screen A2). The wizard shows these cards and sends `rows` to useMakeLayout.
 *  They are only starting points: every group can be renamed, moved or removed afterwards. */
import type { BulkGroup } from "./types";

export type LayoutTemplate = { id: "startup" | "agency" | "enterprise" | "blank"; name: string; blurb: string; rows: BulkGroup[] };

const dept = (ref: string, name: string, kind = "Department"): BulkGroup => ({ ref, name, kind });
const inside = (ref: string, name: string, parent_ref: string, kind = "Team"): BulkGroup => ({ ref, name, kind, parent_ref });

export const LAYOUT_TEMPLATES: LayoutTemplate[] = [
  {
    id: "startup",
    name: "Startup",
    blurb: "Tech, Product, Design, Sales and Operations.",
    rows: [dept("tech", "Tech"), dept("product", "Product"), dept("design", "Design"), dept("sales", "Sales"), dept("ops", "Operations")],
  },
  {
    id: "agency",
    name: "Agency",
    blurb: "Clients on one side, your studio on the other.",
    rows: [
      dept("clients", "Clients", "Department"),
      inside("a", "Client A", "clients", "Client"),
      inside("b", "Client B", "clients", "Client"),
      dept("studio", "Studio"),
      inside("design", "Design", "studio"),
      inside("dev", "Dev", "studio"),
      inside("strategy", "Strategy", "studio"),
    ],
  },
  {
    id: "enterprise",
    name: "Enterprise",
    blurb: "Division, then department, then team, then project.",
    rows: [dept("div", "Division", "Division"), inside("dept", "Department", "div", "Department"), inside("team", "Team", "dept", "Team"), inside("project", "Project", "team", "Project")],
  },
  { id: "blank", name: "Blank", blurb: "Only the company. You add every group yourself.", rows: [] },
];

export const templateById = (id: LayoutTemplate["id"]) => LAYOUT_TEMPLATES.find((t) => t.id === id);
