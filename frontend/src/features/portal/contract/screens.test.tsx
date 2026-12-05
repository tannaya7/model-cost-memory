import { afterAll, afterEach, beforeAll, describe, expect, it } from "vitest";
import { waitFor } from "@testing-library/react";
import { setupServer } from "msw/node";
import { http, HttpResponse } from "msw";
import type { ReactElement } from "react";
import { renderIn } from "../testing/render3d";
import type { PortalRole } from "../api/types";
import { HomeScreen } from "../home/HomeScreen";
import { TreeScreen } from "../tree/TreeScreen";
import { BreakdownScreen } from "../breakdown/BreakdownScreen";
import { AdvisorScreen } from "../advisor/AdvisorScreen";
import { ModelsScreen } from "../models/ModelsScreen";
import { PeopleScreen } from "../people/PeopleScreen";
import { SettingsScreen } from "../settings/SettingsScreen";
import { AlertsScreen } from "../alerts/AlertsScreen";
import { MeScreen } from "../me/MeScreen";
import { homeFromReal, type RealHome } from "../api/real";
import { isRefusal, PERSONAS, REAL, ROUTES, type Persona } from "./samples";

/** The CONTRACT test. Every screen is drawn from the REAL server answers captured for each demo persona (not from the sample
 *  site's own data), so a screen that cannot read the server's real shapes fails here instead of in somebody's browser. */
const server = setupServer();
beforeAll(() => server.listen());
afterEach(() => server.resetHandlers());
afterAll(() => server.close());

const ROLE: Record<Persona, PortalRole> = { admin: "admin", manager: "manager", employee: "employee" };

/** Serve every captured answer of one persona, with the status the real server gave. */
function serveAs(p: Persona) {
  for (const [stem, path] of Object.entries(ROUTES)) {
    const body = REAL[stem]?.[p];
    if (body === undefined) continue;
    const status = isRefusal(body) ? (stem === "notifications" ? 501 : 403) : 200;
    server.use(http.get(`*/v1/organisations/:org/${path}`, () => HttpResponse.json(body as object, { status })));
  }
  server.use(http.get("*/v1/organisations/:org/rollups", () => HttpResponse.json({})), http.get("*/v1/organisations/:org/events", () => HttpResponse.json([])));
}

const CRASH = /Unexpected Application Error|Cannot read properties|is not a function|We could not load this|something went wrong/i;
async function draw(ui: ReactElement, p: Persona, expectText: RegExp | null) {
  serveAs(p);
  const r = renderIn(ui, { role: ROLE[p], orgId: "774fdc3e-229b-5592-91f0-e342b29b4400", route: "*", path: "/company/774fdc3e-229b-5592-91f0-e342b29b4400/x" });
  if (expectText) await waitFor(() => expect(r.container.textContent ?? "").toMatch(expectText), { timeout: 8000 });
  else await new Promise((res) => setTimeout(res, 600));
  const text = r.container.textContent ?? "";
  expect(text).not.toMatch(CRASH);
  expect(text.length).toBeGreaterThan(60);
  return r;
}

describe("Home reads the real answer", () => {
  for (const p of ["admin", "manager"] as Persona[]) {
    it(`${p}: the mapper turns the real answer into something drawable`, () => {
      const h = homeFromReal(REAL.home[p] as RealHome, "30d");
      expect(h.tiles.calls).toBeDefined();
      expect(h.alerts.open_count).toBe((REAL.home[p] as RealHome).alert_count);
      expect(Array.isArray(h.series.points)).toBe(true);
      expect(h.biggest_groups.length).toBeGreaterThan(0);
      for (const g of h.biggest_groups) if (g.status === "hidden") expect(JSON.stringify(g)).not.toMatch(/spend_usd|share/);
    });
    it(`${p}: the screen shows the real group names`, async () => {
      await draw(<HomeScreen />, p, p === "admin" ? /Web app/ : /Email help/);
    });
  }
  it("the admin's save tile carries a figure with its range and the Estimate label; a manager with nothing to advise gets plain words", () => {
    const a = homeFromReal(REAL.home.admin as RealHome, "30d").tiles.saving;
    expect(a.state).toBe("found");
    if (a.state === "found") { expect(a.low_usd).toBeGreaterThan(0); expect(a.high_usd).toBeGreaterThanOrEqual(a.low_usd); expect(a.tag).toBe("Estimate"); }
    const m = homeFromReal(REAL.home.manager as RealHome, "30d").tiles.saving;
    expect(m).toEqual({ state: "none", text: "Not enough information yet" });
  });
  it("the real alerts carry a title, a one-line why, a group and a severity", () => {
    const rows = (REAL.alerts.admin as { alerts: Array<Record<string, unknown>> }).alerts;
    expect(rows.length).toBeGreaterThanOrEqual(3);
    for (const r of rows) for (const k of ["title", "why", "group_name", "severity"]) expect(r[k], k).toBeTruthy();
    for (const k of ["over_weekly_limit", "plan_too_big", "spend_spike"]) expect(rows.some((r) => r.kind === k), k).toBe(true);
  });
  it("a missing or odd answer never crashes the mapper", () => {
    for (const odd of [null, undefined, {}, { tiles: [{ key: "spent" }], by_group: [{ name: "X" }, { published: {} }], next_steps: [3] }]) {
      expect(() => homeFromReal(odd as RealHome, "30d")).not.toThrow();
    }
  });
});

describe("every other company screen draws from the real answers", () => {
  const cases: Array<[string, ReactElement, Persona, RegExp]> = [
    ["tree", <TreeScreen />, "admin", /Company layout/],
    ["tree", <TreeScreen />, "manager", /Company layout/],
    ["breakdown", <BreakdownScreen />, "admin", /Breakdown/],
    ["breakdown", <BreakdownScreen />, "manager", /Breakdown/],
    ["advisor", <AdvisorScreen />, "admin", /Plan advisor/],
    ["advisor", <AdvisorScreen />, "manager", /Plan advisor/],
    ["models", <ModelsScreen />, "admin", /claude-haiku/],
    ["models", <ModelsScreen />, "manager", /claude-haiku/],
    ["people", <PeopleScreen />, "admin", /Dev Ellery/],
    ["people", <PeopleScreen />, "manager", /Hana Thorne/],
    ["settings", <SettingsScreen />, "admin", /Privacy mode/],
    ["alerts", <AlertsScreen />, "admin", /went over its weekly plan limit/],
    ["alerts", <AlertsScreen />, "manager", /Alerts/],
    ["me", <MeScreen />, "admin", /Your own view/],
    ["me", <MeScreen />, "employee", /Your own view/],
  ];
  for (const [name, ui, p, text] of cases) it(`${name} as ${p}`, async () => { await draw(ui, p, text); });

  it("the employee gets the plain 'cannot open' panel on admin pages, not a crash", async () => {
    for (const ui of [<TreeScreen />, <BreakdownScreen />, <AdvisorScreen />, <ModelsScreen />, <PeopleScreen />, <SettingsScreen />, <AlertsScreen />]) {
      const r = await draw(ui, "employee", /cannot open this page/i);
      r.unmount();
    }
  });

  it("the manager's People list shows names and places and no email address", async () => {
    const r = await draw(<PeopleScreen />, "manager", /Hana Thorne/);
    expect(r.container.textContent ?? "").not.toMatch(/@/);
    r.unmount();
  });

  it("the manager's People screen never asks for the invite list (the server refuses it by design)", async () => {
    const asked: string[] = [];
    server.events.on("request:start", ({ request }) => asked.push(new URL(request.url).pathname));
    const r = await draw(<PeopleScreen />, "manager", /Hana Thorne/);
    r.unmount();
    server.events.removeAllListeners();
    expect(asked.filter((u) => u.endsWith("/invites"))).toEqual([]);
  });
});

describe("the captured answers cover every persona", () => {
  it("has all three personas for the main routes", () => {
    for (const stem of ["home", "tree", "breakdown", "advisor", "models_mix", "members", "me"]) for (const p of PERSONAS) expect(REAL[stem]?.[p], `${stem}.${p}`).toBeDefined();
  });
});
