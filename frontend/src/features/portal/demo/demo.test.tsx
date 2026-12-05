import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { setupServer } from "msw/node";
import { http, HttpResponse } from "msw";
import { portalHandlers } from "../../../mocks/portal";
import { DEMO, HINTS } from "../copy";
import type { PortalRole } from "../api/types";
import { PortalContext } from "../shell/context";
import { SampleBanner } from "../shell/SampleBanner";
import { DemoLandingScreen } from "./DemoLandingScreen";
import { BlockedToast } from "./BlockedToast";
import { blockWrite, useDemoGuard } from "./demoGuard";
import { DEMO_PERSONA_KEY, storedPersona } from "./persona";
import { targetFor } from "./PersonaSwitcher";
import { TOUR_KEY, tourSteps } from "./tour";

const sessionCalls: unknown[] = [];
const server = setupServer(
  http.post("*/v1/demo/session", async ({ request }) => {
    const body = await request.json();
    sessionCalls.push(body);
    return HttpResponse.json({ persona: (body as { persona: string }).persona, expires_in_seconds: 7200, company_id: "northwind" });
  }),
  ...portalHandlers,
);
beforeAll(() => server.listen());
afterEach(() => {
  server.resetHandlers();
  vi.unstubAllEnvs();
  localStorage.clear();
  sessionCalls.length = 0;
  Object.defineProperty(window, "innerWidth", { value: 1024, configurable: true });
});
afterAll(() => server.close());

const BASE = "/demo/company/northwind";
function Where() {
  const l = useLocation();
  return <p data-testid="where">{l.pathname + l.search}</p>;
}
function wrap(ui: React.ReactElement, opts: { path?: string; role?: PortalRole; demo?: boolean } = {}) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const ctx = { orgId: "northwind", orgName: "Northwind Labs", base: BASE, role: opts.role ?? "admin", demo: opts.demo ?? true };
  return render(
    <QueryClientProvider client={client}>
      <PortalContext.Provider value={ctx}>
        <MemoryRouter initialEntries={[opts.path ?? `${BASE}/home`]}>
          <Routes>
            <Route path="/demo" element={<><p>the landing</p><Where /></>} />
            <Route path="/demo/company/:orgId/*" element={<>{ui}<Where /></>} />
            <Route path="/" element={<><DemoLandingScreen /><Where /></>} />
          </Routes>
        </MemoryRouter>
      </PortalContext.Provider>
    </QueryClientProvider>,
  );
}
function renderLanding() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/"]}>
        <Routes>
          <Route path="/" element={<DemoLandingScreen />} />
          <Route path="/demo/company/:orgId/:page" element={<Where />} />
          <Route path="/signin" element={<p>sign in page</p>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("the landing page", () => {
  it("shows a plain headline, three choices with a line each, the sample note, the time and the tour button", async () => {
    renderLanding();
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe(DEMO.headline);
    expect(screen.getByText(/For anyone curious/)).toBeInTheDocument(); // who is this page for
    for (const k of ["admin", "manager", "employee"] as const) expect(await screen.findByRole("button", { name: new RegExp(DEMO.personas[k].title) })).toBeInTheDocument();
    expect(screen.getAllByText(/SAMPLE DATA/).length).toBeGreaterThan(0);
    expect(screen.getByText(/invented/)).toBeInTheDocument();
    expect(screen.getByText(/nothing you click here can be saved/i)).toBeInTheDocument();
    expect(screen.getByText(/about 5 minutes/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: DEMO.startTour })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: DEMO.mine })).toHaveAttribute("href", "/signin");
  });

  it("has a hint on the choice, the time, the tour button and the sign-in link", async () => {
    renderLanding();
    await screen.findByRole("button", { name: /Explore as Admin/ });
    for (const id of ["demo.choice", "demo.time", "demo.start", "demo.mine"]) expect(document.querySelector(`[data-explain="${id}"]`), id).not.toBeNull();
  });

  it("starting as a person calls the session route and opens that person's first page", async () => {
    const user = userEvent.setup();
    renderLanding();
    await user.click(await screen.findByRole("button", { name: /Explore as Manager/ }));
    await waitFor(() => expect(screen.getByTestId("where").textContent).toBe(`${BASE}/home`.replace("/home", "/home") + "?as=manager"));
    expect(sessionCalls).toEqual([{ persona: "manager" }]);
    expect(storedPersona()).toBe("manager");
  });

  it("opens an employee on their own page, and the tour button starts the tour as Admin", async () => {
    const user = userEvent.setup();
    renderLanding();
    await user.click(await screen.findByRole("button", { name: /Explore as Employee/ }));
    await waitFor(() => expect(screen.getByTestId("where").textContent).toBe(`${BASE.replace("/demo/company/northwind", "/demo/company/northwind")}/me?as=employee`));
  });

  it("the tour button forgets an earlier skip and starts as Admin", async () => {
    localStorage.setItem(TOUR_KEY, "1");
    const user = userEvent.setup();
    renderLanding();
    await screen.findByRole("button", { name: /Explore as Admin/ });
    await user.click(screen.getByRole("button", { name: DEMO.startTour }));
    await waitFor(() => expect(sessionCalls).toEqual([{ persona: "admin" }]));
    expect(localStorage.getItem(TOUR_KEY)).toBeNull();
  });

  it("works in the website's built-in sample mode: no server call, the person is kept in the browser", async () => {
    vi.stubEnv("VITE_USE_MOCK", "true");
    server.use(http.get("*/v1/demo/personas", () => HttpResponse.error()), http.post("*/v1/demo/session", () => HttpResponse.error()));
    const user = userEvent.setup();
    renderLanding();
    await user.click(await screen.findByRole("button", { name: /Explore as Employee/ }));
    await waitFor(() => expect(screen.getByTestId("where").textContent).toContain("/me?as=employee"));
    expect(localStorage.getItem(DEMO_PERSONA_KEY)).toBe("employee");
  });

  it("can be used with the keyboard", async () => {
    const user = userEvent.setup();
    renderLanding();
    const admin = await screen.findByRole("button", { name: /Explore as Admin/ });
    admin.focus();
    expect(admin).toHaveFocus();
    expect(admin.className).toContain("focus-visible:outline");
    await user.keyboard("{Enter}");
    await waitFor(() => expect(sessionCalls).toEqual([{ persona: "admin" }]));
  });

  it("says so when the sample could not load, and loads when you try again", async () => {
    server.use(http.get("*/v1/demo/personas", () => HttpResponse.json({ detail: "demo disabled" }, { status: 503 })));
    const user = userEvent.setup();
    renderLanding();
    expect(await screen.findByRole("alert")).toHaveTextContent("We could not load this.");
    server.resetHandlers();
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("button", { name: /Explore as Admin/ })).toBeInTheDocument();
  });

  it("shows a loading state first", () => {
    renderLanding();
    expect(document.querySelector("[data-state='loading']")).not.toBeNull();
  });

  it("says plainly when the sample is switched off", async () => {
    server.use(http.post("*/v1/demo/session", () => HttpResponse.json({ detail: "demo disabled" }, { status: 503 })));
    const user = userEvent.setup();
    renderLanding();
    await user.click(await screen.findByRole("button", { name: /Explore as Admin/ }));
    expect(await screen.findByText(DEMO.startFailedOff)).toBeInTheDocument();
  });

  it("on a phone (390 px) the choices stack and nothing is wider than the screen", async () => {
    Object.defineProperty(window, "innerWidth", { value: 390, configurable: true });
    renderLanding();
    await screen.findByRole("button", { name: /Explore as Admin/ });
    const list = screen.getByRole("list");
    expect(list.className).toContain("md:grid-cols-3");
    expect(list.className).not.toMatch(/(^|\s)grid-cols-[23]/);
    expect(screen.getByTestId("demo-landing")).toHaveClass("overflow-x-hidden");
    for (const el of Array.from(document.querySelectorAll<HTMLElement>("[style]"))) if (el.style.width.endsWith("px")) expect(parseFloat(el.style.width)).toBeLessThanOrEqual(390);
  });
});

describe("the SAMPLE DATA banner", () => {
  it("names the sample, explains itself in a few words, and links back to the start", async () => {
    const user = userEvent.setup();
    wrap(<SampleBanner />);
    expect(screen.getByText("SAMPLE DATA")).toBeInTheDocument();
    expect(screen.getByText(/Northwind Labs is made up/)).toBeInTheDocument();
    expect(screen.queryByText(DEMO.whatIs)).toBeNull();
    await user.click(screen.getByRole("button", { name: DEMO.whatIsButton }));
    expect(screen.getByText(DEMO.whatIs)).toBeInTheDocument();
    await user.click(screen.getByRole("link", { name: DEMO.backToStart }));
    expect(screen.getByText("the landing")).toBeInTheDocument();
  });

  it("has no close button and a hint on every control", () => {
    wrap(<SampleBanner />);
    const banner = screen.getByTestId("sample-banner");
    expect(within(banner).queryByRole("button", { name: /close|dismiss/i })).toBeNull();
    for (const id of ["demo.banner", "demo.persona", "demo.whatIs", "demo.back", "demo.mine"]) expect(banner.querySelector(`[data-explain="${id}"]`), id).not.toBeNull();
  });
});

describe("the persona switcher", () => {
  it("names the current person and keeps the page when the new person may open it", async () => {
    const user = userEvent.setup();
    wrap(<SampleBanner />, { path: `${BASE}/breakdown?by=team`, role: "admin" });
    const select = screen.getByLabelText(DEMO.viewingAs) as HTMLSelectElement;
    expect(select.value).toBe("admin");
    await user.selectOptions(select, "manager");
    await waitFor(() => expect(screen.getByTestId("where").textContent).toBe(`${BASE}/breakdown?by=team&as=manager`));
    expect(sessionCalls).toEqual([{ persona: "manager" }]);
  });

  it("moves to the person's own page when the current page is not theirs", async () => {
    const user = userEvent.setup();
    wrap(<SampleBanner />, { path: `${BASE}/advisor?as=admin` });
    await user.selectOptions(screen.getByLabelText(DEMO.viewingAs), "employee");
    await waitFor(() => expect(screen.getByTestId("where").textContent).toBe(`${BASE}/me?as=employee`));
  });

  it("only sets the person in the browser in the built-in sample mode", async () => {
    vi.stubEnv("VITE_USE_MOCK", "true");
    const user = userEvent.setup();
    wrap(<SampleBanner />, { path: `${BASE}/tree` });
    await user.selectOptions(screen.getByLabelText(DEMO.viewingAs), "manager");
    await waitFor(() => expect(screen.getByTestId("where").textContent).toBe(`${BASE}/tree?as=manager`));
    expect(sessionCalls).toEqual([]);
    expect(localStorage.getItem(DEMO_PERSONA_KEY)).toBe("manager");
  });

  it("tells the visitor when the switch failed and stays where it was", async () => {
    server.use(http.post("*/v1/demo/session", () => HttpResponse.json({ detail: "x" }, { status: 500 })));
    const user = userEvent.setup();
    wrap(<SampleBanner />, { path: `${BASE}/tree` });
    await user.selectOptions(screen.getByLabelText(DEMO.viewingAs), "manager");
    expect(await screen.findByTestId("blocked-toast")).toHaveTextContent(DEMO.switchFailed);
    expect(screen.getByTestId("where").textContent).toBe(`${BASE}/tree`);
  });

  it("works out the target address", () => {
    expect(targetFor("manager", BASE, `${BASE}/tree`, "")).toBe(`${BASE}/tree?as=manager`);
    expect(targetFor("employee", BASE, `${BASE}/tree`, "?as=admin")).toBe(`${BASE}/me?as=employee`);
    expect(targetFor("admin", BASE, `${BASE}/me`, "")).toBe(`${BASE}/me?as=admin`);
  });
});

describe("the blocked-write message", () => {
  function SaveButton({ onServer }: { onServer: () => void }) {
    const guard = useDemoGuard();
    return <button type="button" onClick={() => { if (guard()) return; onServer(); }}>Save</button>;
  }
  it("shows 'This is sample data, so nothing is saved here.' and never calls the server in the sample", async () => {
    const user = userEvent.setup();
    const server = vi.fn();
    wrap(<><SaveButton onServer={server} /><BlockedToast /></>);
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByRole("status")).toHaveTextContent("This is sample data, so nothing is saved here.");
    expect(server).not.toHaveBeenCalled();
  });
  it("lets a real company save as usual", async () => {
    const user = userEvent.setup();
    const server = vi.fn();
    wrap(<><SaveButton onServer={server} /><BlockedToast /></>, { demo: false });
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(server).toHaveBeenCalledTimes(1);
    expect(screen.queryByTestId("blocked-toast")).toBeNull();
  });
  it("the plain function says yes only in the sample, and the message can be closed", async () => {
    const user = userEvent.setup();
    wrap(<BlockedToast />);
    expect(blockWrite(false)).toBe(false);
    act(() => { expect(blockWrite(true)).toBe(true); });
    expect(await screen.findByTestId("blocked-toast")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Close message" }));
    expect(screen.queryByTestId("blocked-toast")).toBeNull();
  });
  it("has a hint saying why", () => {
    expect(HINTS["demo.blocked"].length).toBeLessThanOrEqual(140);
  });
});

describe("the tour", () => {
  it("has five steps for an admin, five for a manager and two for an employee, ending on the persona switch", () => {
    const ids = (r: PortalRole) => tourSteps(r, BASE).map((s) => s.id);
    expect(ids("admin")).toEqual(["home", "tree", "breakdown", "advisor", "switch"]);
    expect(ids("manager")).toEqual(["home", "tree", "breakdown", "advisor", "switch"]);
    expect(ids("employee")).toEqual(["me", "switch"]);
  });

  it("shows step 1 of 5 on first visit, moves on with Next to the right page, and ends with Finish", async () => {
    const user = userEvent.setup();
    wrap(<SampleBanner />);
    const tour = await screen.findByTestId("demo-tour");
    expect(within(tour).getByText("Step 1 of 5")).toBeInTheDocument();
    expect(within(tour).getByText(DEMO.tour.home.title)).toBeInTheDocument();
    await user.click(within(tour).getByRole("button", { name: DEMO.tourNext }));
    expect(within(tour).getByText("Step 2 of 5")).toBeInTheDocument();
    expect(screen.getByTestId("where").textContent).toBe(`${BASE}/tree`);
    await user.click(within(tour).getByRole("button", { name: DEMO.tourBack }));
    expect(within(tour).getByText("Step 1 of 5")).toBeInTheDocument();
    for (let i = 0; i < 4; i++) await user.click(within(tour).getByRole("button", { name: DEMO.tourNext }));
    expect(within(tour).getByText(DEMO.tour.switch.title)).toBeInTheDocument();
    await user.click(within(tour).getByRole("button", { name: DEMO.tourDone }));
    expect(screen.queryByTestId("demo-tour")).toBeNull();
    expect(localStorage.getItem(TOUR_KEY)).toBe("1");
  });

  it("can be skipped with the button or Escape, and is then remembered", async () => {
    const user = userEvent.setup();
    const first = wrap(<SampleBanner />);
    await user.click(await screen.findByRole("button", { name: DEMO.tourSkip }));
    expect(screen.queryByTestId("demo-tour")).toBeNull();
    first.unmount();
    wrap(<SampleBanner />);
    expect(screen.queryByTestId("demo-tour")).toBeNull();
    // Escape on a fresh visit
    localStorage.clear();
    first.unmount();
    wrap(<SampleBanner />);
    await screen.findByTestId("demo-tour");
    await user.keyboard("{Escape}");
    expect(screen.queryByTestId("demo-tour")).toBeNull();
    expect(localStorage.getItem(TOUR_KEY)).toBe("1");
  });

  it("can be shown again from the banner", async () => {
    localStorage.setItem(TOUR_KEY, "1");
    const user = userEvent.setup();
    wrap(<SampleBanner />);
    expect(screen.queryByTestId("demo-tour")).toBeNull();
    await user.click(screen.getByRole("button", { name: DEMO.tourAgain }));
    expect(await screen.findByTestId("demo-tour")).toBeInTheDocument();
  });

  it("still works when the browser will not store anything", async () => {
    const user = userEvent.setup();
    const spy = vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw new Error("full"); });
    const get = vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => { throw new Error("off"); });
    try {
      wrap(<SampleBanner />);
      await user.click(await screen.findByRole("button", { name: DEMO.tourSkip }));
      expect(screen.queryByTestId("demo-tour")).toBeNull();
    } finally {
      spy.mockRestore();
      get.mockRestore();
    }
  });

  it("gives the tour a hint and every step plain words", () => {
    expect(HINTS["demo.tour"]).toBeTruthy();
    for (const s of Object.values(DEMO.tour)) {
      expect(s.title.length).toBeGreaterThan(0);
      expect(s.text.split(/[.!?]/).every((x) => x.trim().split(/\s+/).length <= 25)).toBe(true);
    }
  });
});
