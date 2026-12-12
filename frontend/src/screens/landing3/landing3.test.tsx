/** The landing page: links, the sample company start, the light/dark switch, the calm (reduced motion) version and the choices on the page. */
import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { stubApi } from "../../test/api";
import { DemoLandingScreen } from "../../features/portal/demo/DemoLandingScreen";
import { resetMotionSession } from "../../shared/motion/useMotion";
import Landing from "../Landing";

afterEach(() => {
  vi.unstubAllGlobals();
  resetMotionSession();
  document.documentElement.setAttribute("data-theme", "light");
});

function Where() {
  const l = useLocation();
  return <p data-testid="where">{l.pathname + l.search}</p>;
}

function open(extra: Record<string, unknown> = {}, config: Record<string, unknown> = {}) {
  stubApi({
    "/v1/me": new Response(JSON.stringify({ detail: "Sign in first" }), { status: 401 }),
    "/auth/config": { google: true, dev_login: false, demo_project_id: null, ...config },
    ...extra,
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/"]}>
        <Routes>
          <Route path="/" element={<Landing />} />
          <Route path="/demo" element={<><DemoLandingScreen /><Where /></>} />
          <Route path="*" element={<Where />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("landing page links", () => {
  it("shows the seven stops and links to sign in, privacy and terms", () => {
    open();
    expect(screen.getAllByRole("heading", { level: 2 })).toHaveLength(7);
    expect(screen.getByRole("link", { name: "Privacy" })).toHaveAttribute("href", "/privacy");
    expect(screen.getByRole("link", { name: "Terms" })).toHaveAttribute("href", "/terms");
    for (const link of screen.getAllByRole("link", { name: "Sign in" })) expect(link).toHaveAttribute("href", "/signin");
    for (const link of screen.getAllByRole("link", { name: /Try the sample company/ })) expect(link).toHaveAttribute("href", "/demo");
    expect(screen.getByRole("link", { name: "Skip to the story" })).toHaveAttribute("href", "#c1");
    expect(screen.queryByRole("link", { name: "Live demo" })).toBeNull();
  });

  it("offers Sign in when signed out, and no Sign out", () => {
    open();
    expect(screen.queryByRole("button", { name: "Sign out" })).toBeNull();
  });

  it("lets a signed-in person sign out, after asking, and then shows Sign in again", async () => {
    let signedIn = true;
    open({
      "/v1/me": () => (signedIn ? new Response(JSON.stringify({ email: "a@example.com" }), { status: 200 }) : new Response("{}", { status: 401 })),
      "/auth/logout": () => {
        signedIn = false;
        return new Response(null, { status: 204 });
      },
    });
    await userEvent.click(await screen.findByRole("button", { name: "Sign out" }));
    expect(signedIn).toBe(true); // nothing is sent until the person confirms
    await userEvent.click(screen.getByRole("button", { name: "Sign out" }));
    await waitFor(() => expect(screen.getAllByRole("link", { name: "Sign in" }).length).toBeGreaterThan(0));
    expect(screen.queryByRole("button", { name: "Sign out" })).toBeNull();
  });

  it("keeps the link to the sample project when the server offers one", async () => {
    open({}, { demo_project_id: "demo-123" });
    expect(await screen.findByRole("link", { name: "Live demo" })).toHaveAttribute("href", "/p/demo");
  });

  it("says the numbers are samples and the savings an estimate", () => {
    open();
    expect(screen.getByText(/Every number on this page is made up/)).toBeInTheDocument();
    expect(screen.getByRole("group", { name: /Sample AI calls/ })).toBeInTheDocument();
    expect(screen.getAllByText("Estimate").length).toBeGreaterThan(0);
  });

  it("starts the sample company: the button opens the sample start page, and choosing a person opens their first page", async () => {
    const user = userEvent.setup();
    open({
      "/v1/demo/personas": { company_name: "Northwind Labs", note: "invented", personas: [{ persona: "admin", title: "Explore as Admin", what_you_see: "Everything" }] },
      "/v1/demo/session": { persona: "admin", expires_in_seconds: 7200, company_id: "northwind" },
    });
    await user.click(screen.getAllByRole("link", { name: /Try the sample company/ })[0]);
    expect(screen.getByTestId("where")).toHaveTextContent("/demo");
    await user.click(await screen.findByRole("button", { name: /Explore as Admin/ }));
    await waitFor(() => expect(screen.getByTestId("where")).toHaveTextContent("/demo/company/northwind/home?as=admin"));
  });
});

describe("landing page choices", () => {
  it("switches light and dark with the app's own saved choice", async () => {
    const user = userEvent.setup();
    open();
    const toggle = screen.getByRole("button", { name: "Switch between light and dark" });
    expect(toggle).toHaveAttribute("aria-pressed", "false");
    await user.click(toggle);
    expect(document.documentElement.getAttribute("data-theme")).toBe("dark");
    expect(localStorage.getItem("mcm_theme")).toBe("dark");
    expect(toggle).toHaveAttribute("aria-pressed", "true");
    await user.click(toggle);
    expect(localStorage.getItem("mcm_theme")).toBeNull();
  });

  it("calm motion shows the finished picture at once", async () => {
    localStorage.setItem("mcm-motion", "calm");
    const { container } = open();
    expect(container.querySelector(".th3")).toHaveClass("rm");
    const items = container.querySelectorAll(".rv");
    expect(items.length).toBeGreaterThan(20);
    items.forEach((el) => expect(el).toHaveClass("in"));
    expect(container.querySelector("#vd")).toHaveTextContent("Your plan fits.");
    expect(screen.getByRole("button", { name: "Animations: off" })).toHaveAttribute("aria-pressed", "true");
  });

  it("can turn animations off from the foot of the page", async () => {
    const user = userEvent.setup();
    const { container } = open();
    expect(container.querySelector(".th3")).not.toHaveClass("rm");
    await user.click(screen.getByRole("button", { name: "Animations: on" }));
    expect(container.querySelector(".th3")).toHaveClass("rm");
  });

  it("lets the reader switch the receipt, the week and who is looking at the company", async () => {
    const user = userEvent.setup();
    localStorage.setItem("mcm-motion", "calm");
    open();
    await user.click(screen.getByRole("button", { name: "What you never see" }));
    expect(screen.getByText(/never reads them and never keeps them/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Busy week" }));
    expect(screen.getByText(/you ran out on Wednesday/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Manager of Support" }));
    expect(screen.getByText(/sees only the Support branch/)).toBeInTheDocument();
  });
});
