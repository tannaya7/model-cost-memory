import { afterAll, afterEach, beforeAll, describe, expect, it } from "vitest";
import { configure, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { portalHandlers } from "../../../mocks/portal";
import { resetSettingsMock } from "../../../mocks/portal/settings";
import { renderIn, watchDemoWrites } from "../testing/render3d";
import { NoticeBanner } from "./NoticeBanner";

configure({ asyncUtilTimeout: 8000 });
const server = setupServer(...portalHandlers);
beforeAll(() => server.listen());
afterEach(() => { server.resetHandlers(); resetSettingsMock(); });
afterAll(() => server.close());
const show = (orgId: string, demo = false) => renderIn(<NoticeBanner />, { orgId, demo, role: "employee", route: "/company/:orgId/me", path: `/company/${orgId}/me` });

describe("the new-notice banner", () => {
  it("shows only when the server says the person must accept", async () => {
    show("mustaccept");
    expect(await screen.findByTestId("notice-banner")).toHaveTextContent("Your company asked to change its privacy rules. Read the new notice and accept it.");
  });
  it("is absent when nothing is asked", async () => {
    show("someco");
    await new Promise((r) => setTimeout(r, 300));
    expect(screen.queryByTestId("notice-banner")).toBeNull();
  });
  it("shows the notice and sends the version the server gave, then goes away", async () => {
    let sent: unknown = null;
    server.use(http.get("*/v1/organisations/:org/notice", () => HttpResponse.json({ version: "company-notice-9-from-server", sections: [{ heading: "What is counted", body: ["Calls."] }] })));
    server.events.on("request:start", async ({ request }) => { if (request.method === "POST" && request.url.endsWith("/notice/ack")) sent = await request.clone().json(); });
    show("mustaccept");
    await userEvent.click(await screen.findByRole("button", { name: "Read and accept the new notice" }));
    expect(await screen.findByText("What is counted")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "I have read it and I accept" }));
    await waitFor(() => expect(screen.queryByTestId("notice-banner")).toBeNull());
    expect(sent).toEqual({ version: "company-notice-9-from-server" });
  });
  it("in the sample company the accept is blocked with the sample message and nothing is sent", async () => {
    const w = watchDemoWrites(server);
    show("mustaccept", true);
    await userEvent.click(await screen.findByRole("button", { name: "Read and accept the new notice" }));
    await screen.findByText("What is counted");
    await userEvent.click(screen.getByRole("button", { name: "I have read it and I accept" }));
    expect(w.blocked).toEqual(["This is sample data, so nothing is saved here."]);
    expect(w.writes).toEqual([]);
    w.stop();
  });
});
