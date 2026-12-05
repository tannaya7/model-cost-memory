import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it } from "vitest";
import { ProviderFilter, splitProviders } from "./ProviderFilter";

const NAMES = ["ai21", "anthropic", "bedrock", "cerebras", "deepseek", "openai", "zeta"];

function Harness({ used = [] as string[] }) {
  const [sel, setSel] = useState<string[]>([]);
  return (
    <>
      <ProviderFilter names={NAMES} selected={sel} used={used} onChange={setSel} />
      <output data-testid="sel">{sel.join(",")}</output>
    </>
  );
}

describe("splitProviders", () => {
  it("keeps main makers, selected and used ones in the short list", () => {
    const r = splitProviders(NAMES, ["zeta"], ["bedrock"]);
    expect(r.main).toEqual(["anthropic", "bedrock", "deepseek", "openai", "zeta"]);
    expect(r.more).toEqual(["ai21", "cerebras"]);
  });
});

describe("ProviderFilter", () => {
  it("shows only the short list by default", () => {
    render(<Harness />);
    expect(screen.getByRole("button", { name: "anthropic" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "ai21" })).toBeNull();
    expect(screen.getByRole("button", { name: /More providers/ })).toHaveAttribute("aria-expanded", "false");
  });
  it("More providers reveals the rest with a search box", async () => {
    render(<Harness />);
    await userEvent.click(screen.getByRole("button", { name: /More providers/ }));
    expect(screen.getByRole("button", { name: "ai21" })).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Search providers"), "cere");
    expect(screen.queryByRole("button", { name: "ai21" })).toBeNull();
    expect(screen.getByRole("button", { name: "cerebras" })).toBeInTheDocument();
  });
  it("a provider chosen from the hidden list stays selected and visible after closing", async () => {
    render(<Harness />);
    await userEvent.click(screen.getByRole("button", { name: /More providers/ }));
    await userEvent.click(screen.getByRole("button", { name: "ai21" }));
    await userEvent.click(screen.getByRole("button", { name: "Fewer providers" }));
    expect(screen.getByTestId("sel")).toHaveTextContent("ai21");
    expect(screen.getByRole("button", { name: "ai21" })).toHaveAttribute("aria-pressed", "true");
  });
  it("a provider the project already uses is in the short list", () => {
    render(<Harness used={["bedrock"]} />);
    expect(screen.getByRole("button", { name: "bedrock" })).toBeInTheDocument();
  });
});
