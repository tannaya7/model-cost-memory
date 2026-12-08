import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router-dom";
import Privacy from "./Privacy";
import Terms from "./Terms";

function open(el: React.ReactNode) {
  render(<RouterProvider router={createMemoryRouter([{ path: "/", element: el }])} />);
}

describe("legal drafts", () => {
  it("privacy shows the draft banner, headings, links and open questions", () => {
    open(<Privacy />);
    expect(screen.getByRole("alert")).toHaveTextContent("Draft: not yet reviewed by a lawyer. Do not rely on this as final.");
    expect(screen.getByRole("heading", { level: 1, name: "Privacy" })).toBeInTheDocument();
    for (const h of ["What we collect", "What we never collect or show", "How long we keep things", "Cookies", "Where it is hosted", "Open questions for the lawyer and the owner"]) {
      expect(screen.getByRole("heading", { name: h })).toBeInTheDocument();
    }
    expect(screen.getByRole("link", { name: "Terms" })).toHaveAttribute("href", "/terms");
    expect(screen.getByText(/to be confirmed by the owner/)).toBeInTheDocument();
  });

  it("terms shows the draft banner, headings and placeholders", () => {
    open(<Terms />);
    expect(screen.getByRole("alert")).toHaveTextContent("Draft: not yet reviewed by a lawyer.");
    expect(screen.getByRole("heading", { level: 1, name: "Terms of use" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Estimates, not guarantees" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Governing law" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Privacy" })).toHaveAttribute("href", "/privacy");
    expect(screen.getByRole("heading", { name: "Open questions for the lawyer and the owner" })).toBeInTheDocument();
  });
});
