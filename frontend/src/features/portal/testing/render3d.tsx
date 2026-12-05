/** Test helper for the wizard, People and Join tests: a query client, the portal context, a router and the mock server. */
import { render } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import type { ReactElement } from "react";
import type { PortalRole } from "../api/types";
import { PortalContext } from "../shell/context";

export function renderIn(ui: ReactElement, opts: { orgId?: string; role?: PortalRole; demo?: boolean; path?: string; route?: string } = {}) {
  const { orgId = "northwind", role = "admin", demo = false } = opts;
  const route = opts.route ?? "/company/:orgId/people";
  const path = opts.path ?? `/company/${orgId}/people`;
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const ctx = { orgId, orgName: "Northwind Labs", base: `/company/${orgId}`, role, demo };
  return render(
    <QueryClientProvider client={client}>
      <PortalContext.Provider value={ctx}>
        <MemoryRouter initialEntries={[path]}>
          <Routes>
            <Route path={route} element={ui} />
            <Route path="*" element={<p>somewhere else</p>} />
          </Routes>
        </MemoryRouter>
      </PortalContext.Provider>
    </QueryClientProvider>,
  );
}

/** Make the browser's clipboard accept or refuse a copy, and remember what was copied. */
export function stubClipboard(mode: "ok" | "refuse") {
  const copied: string[] = [];
  Object.defineProperty(navigator, "clipboard", {
    configurable: true,
    value: { writeText: async (t: string) => { if (mode === "refuse") throw new Error("denied"); copied.push(t); } },
  });
  return copied;
}

/** Demo-write tests: remember every message the demo guard shows, and every call that is not a plain read. Call `stop()` when done. */
export function watchDemoWrites(server: { events: { on: (e: "request:start", cb: (a: { request: Request }) => void) => unknown; removeListener: (e: "request:start", cb: (a: { request: Request }) => void) => unknown } }) {
  const blocked: string[] = [];
  const writes: string[] = [];
  const onBlocked = (e: Event) => blocked.push(String((e as CustomEvent).detail));
  const onReq = ({ request }: { request: Request }) => { if (request.method !== "GET") writes.push(`${request.method} ${new URL(request.url).pathname}`); };
  window.addEventListener("th-demo-blocked", onBlocked);
  server.events.on("request:start", onReq);
  return { blocked, writes, stop: () => { window.removeEventListener("th-demo-blocked", onBlocked); server.events.removeListener("request:start", onReq); } };
}
