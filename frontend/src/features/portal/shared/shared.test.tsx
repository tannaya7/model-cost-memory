import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderWithProviders } from "../../../test/render";
import { ApiError } from "../../../shared/api/apiFetch";
import { HINTS } from "../copy";
import { ChartWithTable } from "./ChartWithTable";
import { Explain } from "./Explain";
import { HiddenGroup } from "./HiddenGroup";
import { PeriodPicker } from "./PeriodPicker";
import { ErrorPanel, EmptyPanel, HiddenPanel, LoadingPanel, NotAllowedPanel } from "./StatePanels";
import { StatTile } from "./StatTile";

describe("Explain", () => {
  it("opens on hover, closes on leaving, and takes its words from the dictionary", async () => {
    const user = userEvent.setup();
    render(<Explain id="home.spent" about="We spent" />);
    const button = screen.getByRole("button", { name: "What does this mean? We spent" });
    expect(screen.queryByRole("tooltip")).toBeNull();
    await user.hover(button);
    expect(screen.getByRole("tooltip")).toHaveTextContent(HINTS["home.spent"]);
    await user.unhover(button);
    expect(screen.queryByRole("tooltip")).toBeNull();
  });

  it("opens by keyboard (focus) and closes with Escape", async () => {
    const user = userEvent.setup();
    render(<Explain id="home.calls" about="AI calls" />);
    await user.tab();
    expect(screen.getByRole("button")).toHaveFocus();
    expect(screen.getByRole("tooltip")).toHaveTextContent(HINTS["home.calls"]);
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("tooltip")).toBeNull();
  });

  it("opens on a tap and stays open until the next tap", async () => {
    const user = userEvent.setup();
    render(<Explain id="home.save" about="We could save" />);
    const button = screen.getByRole("button");
    await user.click(button);
    await user.unhover(button);
    expect(button).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByRole("tooltip")).toBeInTheDocument();
    await user.click(button);
    await user.unhover(button);
    fireEvent.blur(button);
    expect(screen.queryByRole("tooltip")).toBeNull();
  });

  it("opens only one hint at a time", async () => {
    const user = userEvent.setup();
    render(<><Explain id="home.spent" about="one" /><Explain id="home.calls" about="two" /></>);
    await user.click(screen.getByRole("button", { name: /one/ }));
    await user.click(screen.getByRole("button", { name: /two/ }));
    expect(screen.getAllByRole("tooltip")).toHaveLength(1);
    expect(screen.getByRole("tooltip")).toHaveTextContent(HINTS["home.calls"]);
  });
});

describe("StatTile", () => {
  it("shows the label, the number, what it includes and a hint", () => {
    render(<StatTile label="We spent" value="$4,820" includes="at list price, not an invoice" hint="home.spent" />);
    expect(screen.getByRole("heading", { name: "We spent" })).toBeInTheDocument();
    expect(screen.getByText("$4,820")).toBeInTheDocument();
    expect(screen.getByText("at list price, not an invoice")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "What does this mean? We spent" })).toBeInTheDocument();
  });
});

describe("HiddenGroup", () => {
  it("gives the plain reason, never a count, and explains itself on 'Why?'", async () => {
    const user = userEvent.setup();
    render(<HiddenGroup name="Design" variant="row" />);
    expect(screen.getByText("Design")).toBeInTheDocument();
    expect(screen.getByText("Hidden for privacy")).toBeInTheDocument();
    const group = document.querySelector("[data-hidden-group]") as HTMLElement;
    expect(group.textContent).toContain("Hidden to protect privacy: fewer than 5 people.");
    expect(group.textContent).not.toMatch(/\$|\d+ of \d+|[0-46-9]\d* people/);
    await user.click(within(group).getByRole("button", { name: "Why?" }));
    expect(group).toHaveTextContent("We only count heads, never say who.");
    expect(group).toHaveTextContent("Their use is still counted in the company total.");
  });

  it("is the same words as a block", () => {
    render(<HiddenPanel name="Sales" />);
    expect(screen.getByText("Hidden to protect privacy: fewer than 5 people.", { exact: false })).toBeInTheDocument();
  });
});

describe("ChartWithTable", () => {
  it("says what the chart shows, and swaps to a table of the same numbers", async () => {
    const user = userEvent.setup();
    render(
      <ChartWithTable title="Spend over time" sentence="Each bar is one day." summary="Spend per day." hint="home.spendChart" table={{ columns: ["Day", "Total"], rows: [["1 Dec", "$10"], ["2 Dec", "$12"]] }}>
        <svg data-testid="the-chart" />
      </ChartWithTable>,
    );
    expect(screen.getByText("Each bar is one day.")).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "Spend per day." })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "What does this mean? Spend over time" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Show as a table" }));
    expect(screen.queryByTestId("the-chart")).toBeNull();
    const table = screen.getByRole("table", { name: "Spend per day." });
    expect(within(table).getByText("$12")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Show as a chart" }));
    expect(screen.getByTestId("the-chart")).toBeInTheDocument();
  });
});

describe("state panels", () => {
  it("loading is announced and matches the layout", () => {
    render(<LoadingPanel />);
    expect(screen.getByRole("status")).toHaveTextContent("Loading your numbers.");
  });

  it("empty says why and offers the next step", () => {
    renderWithProviders(<EmptyPanel next="Show the setup line" to="/company/x/me" />);
    expect(screen.getByText("No AI calls yet")).toBeInTheDocument();
    expect(screen.getByText(/numbers show up here within a minute/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Show the setup line" })).toHaveAttribute("href", "/company/x/me");
  });

  it("an error says nothing was lost and retries", async () => {
    const retry = vi.fn();
    render(<ErrorPanel error={new Error("x")} onRetry={retry} />);
    expect(screen.getByRole("alert")).toHaveTextContent("We could not load this.");
    expect(screen.getByRole("alert")).toHaveTextContent("Nothing was lost.");
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(retry).toHaveBeenCalled();
  });

  it("a refusal is 'not allowed', not an error, with a next step", () => {
    renderWithProviders(<ErrorPanel error={new ApiError(403, "no", null)} />);
    expect(screen.getByText("You cannot open this page")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Go to your own view" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
  });

  it("not allowed stands alone too", () => {
    renderWithProviders(<NotAllowedPanel to="/company/x/me" />);
    expect(screen.getByRole("link", { name: "Go to your own view" })).toHaveAttribute("href", "/company/x/me");
  });
});

describe("PeriodPicker", () => {
  it("offers the five periods and tells the screen which was chosen", async () => {
    const user = userEvent.setup();
    const change = vi.fn();
    render(<PeriodPicker value="30d" onChange={change} />);
    const tabs = screen.getAllByRole("tab").map((t) => t.textContent);
    expect(tabs).toEqual(["7 days", "30 days", "90 days", "This month", "Last month"]);
    expect(screen.getByRole("tab", { name: "30 days" })).toHaveAttribute("aria-selected", "true");
    await user.click(screen.getByRole("tab", { name: "Last month" }));
    expect(change).toHaveBeenCalledWith("last_month");
    expect(screen.getByRole("button", { name: "What does this mean? Period" })).toBeInTheDocument();
  });
});
