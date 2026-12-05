import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { stubApi } from "../../../test/api";
import { fromRules, reasonText, toRules, EMPTY_STATE } from "../rules/presets";
import { EvidenceBadge } from "./EvidenceBadge";
import { HowAnswersAreJudged, NO_CHECK_MESSAGE, SHAPE_NOT_RIGHT } from "./HowAnswersAreJudged";

const base = { job_id: "j1", name: "invoice-extract", description: null, retest_consent: false, run_count: 3 };
const noCheck = { ...base, check_kind: "LATE_LABEL", check_config: {} } as never;
const ruled = { ...base, check_kind: "RULES", check_config: { rules: [{ type: "json_valid" }, { type: "required_keys", keys: ["total"] }, { type: "length", max: 500 }] } } as never;

function show(job: never) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <HowAnswersAreJudged job={job} />
    </QueryClientProvider>,
  );
}

describe("How answers are judged", () => {
  it("says exactly what a task with no check can and cannot show", () => {
    show(noCheck);
    expect(screen.getByText("Without a check, we can show cost and speed but not quality.")).toBeInTheDocument();
    expect(NO_CHECK_MESSAGE).toBe("Without a check, we can show cost and speed but not quality.");
    expect(screen.getByText("This checks the shape of answers, not whether they are right.")).toBeInTheDocument();
    expect(screen.queryByTestId("evidence-badge")).not.toBeInTheDocument();
  });

  it("a rule-checked task shows the badge, the shape-not-right line and no no-check message", () => {
    show(ruled);
    expect(screen.getByTestId("evidence-badge")).toHaveTextContent("Rule check (format and basic quality, not correctness)");
    expect(screen.getByText(SHAPE_NOT_RIGHT)).toBeInTheDocument();
    expect(screen.queryByText(NO_CHECK_MESSAGE)).not.toBeInTheDocument();
    expect(screen.getByText(/3 rules set/)).toBeInTheDocument();
  });

  it("other kinds of check show nothing here", () => {
    show({ ...base, check_kind: "ANSWER_KEY", check_config: { fields: ["total"] } } as never);
    expect(screen.queryByTestId("how-judged")).not.toBeInTheDocument();
  });

  it("the editor starts from the saved rules and saves the presets as rules", async () => {
    const calls = stubApi({ "/v1/jobs/invoice-extract": { ...(ruled as object) } });
    show(ruled);
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Edit the rules" }));
    expect(screen.getByLabelText("Field names")).toHaveValue("total");
    expect(screen.getByLabelText(/Max length/)).toHaveValue("500");
    await user.type(screen.getByLabelText(/Must not contain/), "as an AI");
    await user.click(screen.getByRole("button", { name: "Save rules" }));
    await waitFor(() => expect(calls.some((c) => c.startsWith("PATCH /v1/jobs/invoice-extract"))).toBe(true));
    const sent = JSON.parse((vi.mocked(fetch).mock.calls.find((c) => (c[1] as RequestInit | undefined)?.method === "PATCH")![1] as RequestInit).body as string);
    expect(sent.check_kind).toBe("RULES");
    expect(sent.check_config.rules).toEqual([
      { type: "json_valid" }, { type: "required_keys", keys: ["total"] }, { type: "length", max: 500 }, { type: "forbidden", strings: ["as an AI"] },
    ]);
  });

  it("one click turns on the basic check for a task with no check: not empty, saved as a rule, nothing to type", async () => {
    const calls = stubApi({ "/v1/jobs/invoice-extract": { ...(noCheck as object), check_kind: "RULES", check_config: { rules: [{ type: "non_empty" }] } } });
    show(noCheck);
    expect(screen.getByTestId("basic-check-explain")).toHaveTextContent("not empty");
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Use the basic check" }));
    await waitFor(() => expect(calls.some((c) => c.startsWith("PATCH /v1/jobs/invoice-extract"))).toBe(true));
    const sent = JSON.parse((vi.mocked(fetch).mock.calls.find((c) => (c[1] as RequestInit | undefined)?.method === "PATCH")![1] as RequestInit).body as string);
    expect(sent.check_kind).toBe("RULES");
    expect(sent.check_config.rules).toEqual([{ type: "non_empty" }]);
  });

  it("a task that is already rule-checked has no basic-check button", () => {
    show(ruled);
    expect(screen.queryByRole("button", { name: "Use the basic check" })).not.toBeInTheDocument();
    expect(screen.queryByTestId("basic-check-explain")).not.toBeInTheDocument();
  });

  it("refuses an empty editor and a broken schema in plain words, without calling the server", async () => {
    const calls = stubApi({});
    show(noCheck);
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Set up a check" }));
    await user.click(screen.getByRole("button", { name: "Save rules" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Pick at least one rule.");
    await user.type(screen.getByLabelText("JSON Schema"), "{{not json");
    await user.click(screen.getByRole("button", { name: "Save rules" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("not valid JSON");
    expect(calls).toEqual([]);
  });

  it("the sample tester sends the unsaved rules and shows pass or fail with plain reasons", async () => {
    const calls = stubApi({ "/v1/jobs/invoice-extract/check-preview": { passed: false, reasons: ["not_json", "missing_key:total"] } });
    show(noCheck);
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Set up a check" }));
    await user.click(screen.getByLabelText("Must be valid JSON with these fields"));
    await user.type(screen.getByLabelText("Field names"), "total");
    await user.type(screen.getByLabelText("Try it on a sample answer"), "plain words");
    await user.click(screen.getByRole("button", { name: "Try it" }));
    expect(await screen.findByText("Fails these rules")).toBeInTheDocument();
    expect(screen.getByText("The answer is not valid JSON.")).toBeInTheDocument();
    expect(screen.getByText('The field "total" is missing.')).toBeInTheDocument();
    expect(calls).toEqual(["POST /v1/jobs/invoice-extract/check-preview"]);
    const body = JSON.parse((vi.mocked(fetch).mock.calls[0][1] as RequestInit).body as string);
    expect(body.check_config.rules).toEqual([{ type: "json_valid" }, { type: "required_keys", keys: ["total"] }]);
  });
});

describe("rule presets", () => {
  it("round-trip, and keep rules the editor has no field for", () => {
    const rules = [{ type: "non_empty" }, { type: "length", min: 2, max: 9 }, { type: "regex", pattern: "^a", must: "not_match" }] as never;
    const { state, rest } = fromRules(rules);
    expect(state.notEmpty).toBe(true);
    expect(state.pattern).toBe("^a");
    expect(rest).toEqual([{ type: "length", min: 2, max: 9 }]);
    expect(toRules({ ...EMPTY_STATE, maxLength: "-1" })).toEqual({ error: "Max length must be a whole number of characters." });
  });

  it("reason codes become plain sentences and never echo content", () => {
    expect(reasonText("schema_type:a.b")).toBe('"a.b" has the wrong kind of value.');
    expect(reasonText("forbidden:0")).toMatch(/number 1/);
    expect(reasonText("something_new")).toBe("something_new");
  });

  it("the badge shows only for rule checks", () => {
    const { container } = render(<EvidenceBadge kind="ANSWER_KEY" />);
    expect(container).toBeEmptyDOMElement();
  });
});
