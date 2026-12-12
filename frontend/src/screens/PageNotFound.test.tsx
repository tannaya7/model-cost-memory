import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createMemoryRouter, RouterProvider } from "react-router-dom";
import { stubApi } from "../test/api";
import PageNotFound from "./PageNotFound";

afterEach(() => vi.unstubAllGlobals());

function open(url: string, signedIn: boolean) {
  stubApi(signedIn ? { "/v1/me": { user_id: "u1", email: "a@example.com", name: "Ana" } } : {});
  const router = createMemoryRouter(
    [{ path: "/", element: <p>landing here</p> }, { path: "*", element: <PageNotFound /> }],
    { initialEntries: [url] },
  );
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><RouterProvider router={router} /></QueryClientProvider>);
  return router;
}

describe("unknown address", () => {
  it("says the page was not found and keeps the address", async () => {
    const router = open("/no-such-page", false);
    expect(await screen.findByText("We could not find that page")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Go to the home page" })).toHaveAttribute("href", "/");
    expect(router.state.location.pathname).toBe("/no-such-page");
    expect(screen.queryByText("landing here")).toBeNull();
  });

  it("offers the dashboard to a signed-in person", async () => {
    open("/oops", true);
    expect(await screen.findByRole("link", { name: "Go to your dashboard" })).toHaveAttribute("href", "/projects");
  });
});
