import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { stubApi } from "../test/api";
import JoinCompany from "./JoinCompany";

afterEach(() => vi.unstubAllGlobals());

const reply = (status: number, detail: string) =>
  new Response(JSON.stringify({ detail }), { status, headers: { "content-type": "application/json" } });

async function tryJoin(accept: Response) {
  stubApi({ "/v1/me": { user_id: "u", email: "ana@example.com", name: "Ana" }, "/v1/invites/accept": accept });
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={["/join/abc"]}><Routes><Route path="/join/:token" element={<JoinCompany />} /></Routes></MemoryRouter>
    </QueryClientProvider>,
  );
  await userEvent.click(await screen.findByRole("button", { name: "Join" }));
  return screen.findByRole("alert");
}

describe("join a company", () => {
  it("says an invalid, expired or used link is not valid, with the next step, and hides Join", async () => {
    const alert = await tryJoin(reply(404, "x"));
    expect(alert).toHaveTextContent("This invite link is not valid, has expired, or was already used. Ask your company admin to send you a new one.");
    expect(screen.queryByRole("button", { name: "Join" })).toBeNull();
  });
  it("keeps the different-email message", async () => {
    const alert = await tryJoin(reply(403, "This invite was sent to a different email address than the one you are signed in with. Sign in with that address."));
    expect(alert).toHaveTextContent(/different email address/);
    expect(screen.getByRole("button", { name: "Join" })).toBeInTheDocument();
  });
  it("tells someone already in the company where to go", async () => {
    expect(await tryJoin(reply(409, "x"))).toHaveTextContent(/already part of this company/);
  });
  it("gives a plain message and a next step for any other failure", async () => {
    expect(await tryJoin(reply(500, "boom"))).toHaveTextContent(/try again, or ask your company admin/);
  });
});
