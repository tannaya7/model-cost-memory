import { describe, expect, it } from "vitest";
import { screen } from "@testing-library/react";
import { renderWithProviders } from "../test/render";
import { stubApi } from "../test/api";
import { WithProject } from "../app/project";
import Jobs from "./Jobs";

const job = { job_id: "j1", name: "invoice-extract", description: null, check_kind: "ANSWER_KEY", check_config: {}, retest_consent: false, run_count: 12 };

const group = { group_id: "g1", call_site: "app/reply.py:42", model: "gpt-4o-mini", run_count: 7, first_seen: "2026-11-01T10:00:00Z", last_seen: "2026-11-02T10:00:00Z", status: "candidate", job: null, sample_preview: null };

describe("AI tasks list", () => {
  it("shows the friendly title, the code name, and asks for a description when there is none", async () => {
    stubApi({ "/v1/jobs": [job], "/v1/jobs/invoice-extract/recommendation": new Response("{}", { status: 404 }) });
    renderWithProviders(<WithProject id="acme"><Jobs /></WithProject>);
    expect(await screen.findByText("Invoice extract")).toBeInTheDocument();
    expect(screen.getByText("invoice-extract")).toBeInTheDocument();
    expect(screen.getByText(/No description yet/)).toBeInTheDocument();
    expect(screen.getByText(/12 AI calls/)).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 1, name: "AI tasks" })).toBeInTheDocument();
  });

  it("shows the description when there is one", async () => {
    stubApi({ "/v1/jobs": [{ ...job, description: "Pull the total out of an invoice" }], "/v1/jobs/invoice-extract/recommendation": new Response("{}", { status: 404 }) });
    renderWithProviders(<WithProject id="acme"><Jobs /></WithProject>);
    expect(await screen.findByText("Pull the total out of an invoice")).toBeInTheDocument();
    expect(screen.queryByText(/No description yet/)).toBeNull();
  });

  it("explains what a task is when there are none", async () => {
    stubApi({ "/v1/jobs": [], "/v1/jobs/invoice-extract/recommendation": new Response("{}", { status: 404 }) });
    renderWithProviders(<WithProject id="acme"><Jobs /></WithProject>);
    expect(await screen.findByText("No AI tasks yet")).toBeInTheDocument();
    expect(screen.getByText(/You name them, and nothing appears as an AI task until you do/)).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: "How to connect your app" }).length).toBe(2);
    expect(screen.getByRole("button", { name: "Create your first AI task" })).toBeInTheDocument();
  });

  it("shows the inbox of new groups between the header and the filters, and no empty state while groups wait", async () => {
    stubApi({ "/v1/groups": { items: [group] }, "/v1/jobs": [] });
    renderWithProviders(<WithProject id="acme"><Jobs /></WithProject>);
    const inbox = await screen.findByRole("heading", { name: "New groups of AI calls" });
    expect(inbox.closest("#new-groups")).not.toBeNull();
    expect(screen.getByRole("heading", { level: 1 }).compareDocumentPosition(inbox) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(screen.queryByText("No AI tasks yet")).toBeNull();
  });

  it("shows no percentage and no verdict for an AI task with no calls", async () => {
    const rec = { job: "invoice-extract", verdict: "HOLD", current: { model: "acme-large" }, recommended: { model: "acme-large" }, models: [{ model: "acme-large", weighted_pass_rate: 0.96 }], promising: { model: "acme-mini" }, evidence: { n_runs: 5 }, rules: { evidence_floor: 25 }, forecast: null };
    stubApi({ "/v1/jobs": [{ ...job, run_count: 0 }], "/v1/jobs/invoice-extract/recommendation": rec });
    renderWithProviders(<WithProject id="acme"><Jobs /></WithProject>);
    expect(await screen.findByText("No AI calls yet")).toBeInTheDocument();
    expect(screen.queryByText(/96/)).toBeNull();
    expect(screen.queryByText("Promising")).toBeNull();
  });

  it("says when calls are recorded but none is checked yet, and that only checked answers count toward the 25", async () => {
    const rec = { job: "writing-prompts", verdict: "INSUFFICIENT_EVIDENCE", current: { model: "gemini-3.5-flash-lite" }, recommended: null, models: [], promising: null, progress: 0, evidence: { n_runs: 0 }, rules: { evidence_floor: 25 }, forecast: null };
    stubApi({ "/v1/jobs": [{ ...job, name: "writing-prompts", check_kind: "LATE_LABEL", run_count: 17 }], "/v1/jobs/writing-prompts/recommendation": rec });
    renderWithProviders(<WithProject id="acme"><Jobs /></WithProject>);
    expect(await screen.findByText("Still learning: 0 of 25 checked")).toBeInTheDocument();
    const note = screen.getByTestId("none-checked");
    expect(note).toHaveTextContent("17 calls recorded, none checked yet.");
    expect(note).toHaveTextContent("Only checked answers count toward the 25.");
    expect(note).toHaveTextContent("choose a rule check");
  });

  it("shows no such note once some answers are checked, or when there are no calls", async () => {
    const rec = { job: "writing-prompts", verdict: "INSUFFICIENT_EVIDENCE", current: { model: "m" }, recommended: null, models: [], promising: null, progress: 0.4, evidence: { n_runs: 10 }, rules: { evidence_floor: 25 }, forecast: null };
    stubApi({ "/v1/jobs": [{ ...job, name: "writing-prompts", check_kind: "RULES", run_count: 17 }], "/v1/jobs/writing-prompts/recommendation": rec });
    renderWithProviders(<WithProject id="acme"><Jobs /></WithProject>);
    expect(await screen.findByText("Still learning: 10 of 25 checked")).toBeInTheDocument();
    expect(screen.queryByTestId("none-checked")).toBeNull();
  });

  it("uses one short sentence in the header", async () => {
    stubApi({ "/v1/jobs": [job], "/v1/jobs/invoice-extract/recommendation": new Response("{}", { status: 404 }) });
    renderWithProviders(<WithProject id="acme"><Jobs /></WithProject>);
    expect(await screen.findByText("One kind of work your app asks an AI to do.")).toBeInTheDocument();
  });
});
