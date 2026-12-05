import { afterEach, describe, expect, it, vi } from "vitest";
import { screen } from "@testing-library/react";
import { renderWithProviders } from "../../test/render";
import { stubApi } from "../../test/api";
import { JobHealthCard } from "./JobHealthCard";
import { HealthFlagPills } from "./HealthFlagPills";

afterEach(() => vi.unstubAllGlobals());
const base = { days: 30, api_errors_without_run: 0, label: "Health signal, not a correctness check" };

describe("health signals", () => {
  it("shows the count, the split and the not-a-check sentence when calls had warning signs", async () => {
    stubApi({ "/v1/jobs/t/health": { ...base, calls: 150, flagged: 6, by_flag: { TOOL_FAILED: 4, REFUSED: 2 } } });
    renderWithProviders(<JobHealthCard job="t" />);
    expect(await screen.findByText("6 of 150 calls had a warning sign in the last 30 days.")).toBeInTheDocument();
    expect(screen.getByText("A tool step failed: 4")).toBeInTheDocument();
    expect(screen.getByText("The model declined to answer: 2")).toBeInTheDocument();
    expect(screen.getByText("These are warning signs, not a check that answers are right. They never change the verdict.")).toBeInTheDocument();
    expect(screen.getByTestId("job-health").textContent).not.toMatch(/passed|failed answers/i);
  });

  it("says plainly when there are none, and still carries the sentence", async () => {
    stubApi({ "/v1/jobs/t/health": { ...base, calls: 40, flagged: 0, by_flag: {} } });
    renderWithProviders(<JobHealthCard job="t" />);
    expect(await screen.findByText("No warning signs in the last 30 days.")).toBeInTheDocument();
    expect(screen.getByText(/never change the verdict/)).toBeInTheDocument();
  });

  it("renders a neutral pill per flag on a run, and nothing without flags", () => {
    const a = renderWithProviders(<HealthFlagPills run={{ health_flags: ["API_ERROR", "TOOL_FAILED"] }} />);
    expect(screen.getByText("The provider returned an error")).toBeInTheDocument();
    expect(screen.getByText("A tool step failed")).toBeInTheDocument();
    a.unmount();
    renderWithProviders(<HealthFlagPills run={{}} />);
    expect(screen.queryByTestId("health-flags")).toBeNull();
  });
});
