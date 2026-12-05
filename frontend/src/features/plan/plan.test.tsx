/** Plan messages: MissingData, NotOnYourPlan, the 403 parser, usePlan, and the screens that explain a missing feature. */
import { afterEach, describe, expect, it, vi } from "vitest";
import { screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { render } from "@testing-library/react";
import { renderWithProviders } from "../../test/render";
import { WithProject } from "../../app/project";
import { ApiError } from "../../shared/api/apiFetch";
import { MissingData } from "../../ui/MissingData";
import { NotOnYourPlan } from "../../ui/NotOnYourPlan";
import { NoneChecked } from "../../ui/NotEnoughData";
import { FlatPlanNote } from "../../ui/FlatPlanNote";
import { ErrorState } from "../../ui/primitives";
import { PlanFeePanel } from "../costs/PlanFeePanel";
import { PlanSwitch } from "./PlanSwitch";
import { MISSING_TEXT, notOnPlan } from "./notOnPlan";
import { usePlan } from "./usePlan";
import { RetestStart } from "../../screens/Retest";

afterEach(() => vi.unstubAllGlobals());

const json = (b: unknown, status = 200) => new Response(JSON.stringify(b), { status, headers: { "content-type": "application/json" } });
const stub = (project: Record<string, unknown>) =>
  vi.stubGlobal("fetch", vi.fn(async (url: string) => (url.startsWith("/v1/projects/acme") ? json({ project_id: "acme", name: "Acme", billing_mode: "subscription", ...project }) : json({}))));
const free = { plan: "free", entitlements: { retest: false, plan_fee: false } };
const forbidden = new ApiError(403, "m", { detail: { error: "not_on_plan", feature: "retest", plan: "free", required_plan: "pro", missing: ["Re-tests are on the Pro plan."], message: "Re-tests are on the Pro plan." } });

describe("messages", () => {
  it("MissingData shows what, why and how", () => {
    render(<MissingData what="No key" why="Because." how="Do this." />);
    expect(screen.getByText("No key")).toBeInTheDocument();
    expect(screen.getByText("Because.")).toBeInTheDocument();
    expect(screen.getByText("Do this.")).toBeInTheDocument();
  });
  it("NotOnYourPlan lists what is missing and mentions no payment", () => {
    render(<MemoryRouter><NotOnYourPlan what="Not here" why="Free plan." missing={["Thing A", "Thing B"]} /></MemoryRouter>);
    expect(screen.getByText("You are missing:")).toBeInTheDocument();
    expect(screen.getByText("Thing A")).toBeInTheDocument();
    expect(screen.getByTestId("not-on-your-plan").textContent).not.toMatch(/pay|price|\$|upgrade|buy/i);
  });
  it("a flat-plan user is told why money is missing, in the agreed words", () => {
    render(<FlatPlanNote />);
    const t = screen.getByTestId("flat-plan-note").textContent ?? "";
    expect(t).toContain("No per-token bill");
    expect(t).toContain("Your plan charges a flat fee, so we only know token use and list price.");
    expect(t).toContain("enter your monthly fee in Settings, Billing");
    expect(t).toContain("pay-per-token API key");
  });
  it("a call with no answer key says so and what to add", () => {
    render(<MemoryRouter><NoneChecked /></MemoryRouter>);
    expect(screen.getByText("No answer key, so we cannot say if answers are correct.")).toBeInTheDocument();
    expect(screen.getByText("Add a check on the task page: a rule, a labelled sample, or a judge model.")).toBeInTheDocument();
  });
});

describe("the 403", () => {
  it("is recognised only when it is not_on_plan", () => {
    expect(notOnPlan(forbidden)?.missing).toEqual(["Re-tests are on the Pro plan."]);
    expect(notOnPlan(new ApiError(403, "m", { detail: "Only an admin" }))).toBeNull();
    expect(notOnPlan(new ApiError(409, "m", forbidden.body))).toBeNull();
    expect(notOnPlan(new Error("x"))).toBeNull();
  });
  it("renders NotOnYourPlan instead of an error box", () => {
    render(<MemoryRouter><ErrorState error={forbidden} /></MemoryRouter>);
    expect(screen.getByTestId("not-on-your-plan")).toHaveTextContent("Re-tests are on the Pro plan.");
    expect(screen.queryByRole("alert")).toBeNull();
  });
});

function Probe() {
  const { plan, has, ready } = usePlan();
  return <p>{ready ? `${plan}|${has("retest")}|${has("plan_fee")}` : "loading"}</p>;
}

describe("usePlan", () => {
  it("reads the plan and entitlements of the project", async () => {
    stub(free);
    renderWithProviders(<WithProject id="acme"><Probe /></WithProject>);
    expect(await screen.findByText("free|false|false")).toBeInTheDocument();
  });
  it("counts everything as available when the server sent no plan", async () => {
    stub({});
    renderWithProviders(<WithProject id="acme"><Probe /></WithProject>);
    expect(await screen.findByText("null|true|true")).toBeInTheDocument();
  });
});

describe("screens", () => {
  it("the re-test page on a free project explains it instead of showing the form", async () => {
    stub(free);
    renderWithProviders(<WithProject id="acme"><RetestStart /></WithProject>);
    expect(await screen.findByTestId("not-on-your-plan")).toHaveTextContent(MISSING_TEXT.retest);
    expect(screen.getByText("You are missing:")).toBeInTheDocument();
  });
  it("the plan-fee panel on a free project says what is missing", async () => {
    stub(free);
    renderWithProviders(<WithProject id="acme"><PlanFeePanel days={30} /></WithProject>);
    expect(await screen.findByTestId("not-on-your-plan")).toHaveTextContent(MISSING_TEXT.plan_fee);
  });
  it("the owner's plan switch shows only when the API allows it", () => {
    const off = renderWithProviders(<PlanSwitch project={{ project_id: "acme", plan: "free", can_switch_plan: false }} />);
    expect(off.container.textContent).toBe("");
    off.unmount();
    renderWithProviders(<PlanSwitch project={{ project_id: "acme", plan: "free", can_switch_plan: true }} />);
    expect(screen.getByRole("button", { name: "Move to Pro" })).toBeInTheDocument();
  });
});
