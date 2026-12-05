import { afterAll, beforeAll, describe, expect, it } from "vitest";
import { setupServer } from "msw/node";
import { handlers } from "../../../mocks/handlers";
import { shapeDiff } from "./shape";
import { isRefusal, REAL, ROUTES } from "./samples";

const server = setupServer(...handlers);
beforeAll(() => server.listen());
afterAll(() => server.close());

/** The browser-only sample site and the real server must answer in the SAME shapes. */
describe("the sample site answers in the real server's shapes", () => {
  // Notifications are not built on the server yet (501): there is no real shape to copy.
  for (const [name, path] of Object.entries(ROUTES).filter(([n]) => n !== "notifications")) {
    it(`${name}`, async () => {
      const res = await fetch(`http://localhost/v1/organisations/northwind/${path}${name === "home" || name === "advisor" || name === "models_mix" || name === "me_usage" ? "?period=30d" : name === "breakdown" ? "?by=team" : ""}`);
      expect(res.status, `${path} is not answered by the sample site`).toBe(200);
      const mock = await res.json();
      const real = [REAL[name].admin, REAL[name].manager, REAL[name].employee].find((b) => b !== undefined && !isRefusal(b));
      const diffs = shapeDiff(real, mock);
      expect(diffs).toEqual([]);
    });
  }
});
