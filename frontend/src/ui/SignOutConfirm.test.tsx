import { afterEach, describe, expect, it, vi } from "vitest";
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import { stubApi } from "../test/api";
import { renderWithProviders } from "../test/render";
import { SIGN_OUT_DETAIL, SignOutConfirm } from "./SignOutConfirm";

afterEach(() => vi.unstubAllGlobals());

const app = (props: Parameters<typeof SignOutConfirm>[0] = {}) =>
  renderWithProviders(
    <Routes>
      <Route path="/" element={<><p>start page</p><SignOutConfirm {...props} /></>} />
      <Route path="/bye" element={<p>signed-out page</p>} />
      <Route path="/signin" element={<p>sign-in page</p>} />
    </Routes>,
  );

describe("signing out always asks first", () => {
  it("one click on Sign out signs nobody out: it asks, in plain words, and nothing is sent", async () => {
    const calls = stubApi({ "/auth/logout": {} });
    app();
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Sign out" }));
    const box = screen.getByRole("group", { name: "Confirm signing out" });
    expect(box).toHaveTextContent("Sign out of TokenHeron?");
    expect(box).toHaveTextContent(SIGN_OUT_DETAIL);
    expect(box).toHaveTextContent("every device");
    expect(box).toHaveTextContent("stay saved");
    expect(calls.filter((c) => c.includes("/auth/logout"))).toEqual([]);
    expect(screen.getByText("start page")).toBeInTheDocument();
  });

  it("the safe button comes first and has the focus, and 'Stay signed in' closes the question without signing out", async () => {
    const calls = stubApi({ "/auth/logout": {} });
    app();
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Sign out" }));
    const stay = screen.getByRole("button", { name: "Stay signed in" });
    expect(stay).toHaveFocus();
    await user.click(stay);
    expect(screen.queryByRole("group", { name: "Confirm signing out" })).toBeNull();
    expect(screen.getByRole("button", { name: "Sign out" })).toBeInTheDocument();
    expect(calls.filter((c) => c.includes("/auth/logout"))).toEqual([]);
  });

  it("only the confirming button signs you out, once, and then leaves for the page you chose", async () => {
    const calls = stubApi({ "/auth/logout": {} });
    app({ to: "/bye" });
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Sign out" }));
    const group = screen.getByRole("group", { name: "Confirm signing out" });
    await user.click(within(group).getByRole("button", { name: "Sign out" }));
    expect(await screen.findByText("signed-out page")).toBeInTheDocument();
    await waitFor(() => expect(calls.filter((c) => c.startsWith("POST /auth/logout"))).toHaveLength(1));
  });

  it("the 'use another account' version asks its own question and ends on the sign-in page", async () => {
    stubApi({ "/auth/logout": {} });
    app({ to: "/signin", triggerLabel: "Not you? Use another account", question: "Sign out to use another account?" });
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Not you? Use another account" }));
    expect(screen.getByRole("group", { name: "Confirm signing out" })).toHaveTextContent("Sign out to use another account?");
    await user.click(within(screen.getByRole("group", { name: "Confirm signing out" })).getByRole("button", { name: "Sign out" }));
    expect(await screen.findByText("sign-in page")).toBeInTheDocument();
  });
});

