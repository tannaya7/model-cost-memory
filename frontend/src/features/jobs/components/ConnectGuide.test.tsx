import { describe, expect, it } from "vitest";
import { screen, within } from "@testing-library/react";
import { renderWithProviders } from "../../../test/render";
import userEvent from "@testing-library/user-event";
import { ConnectGuide, developerMessage, snippetFor, webRequestSnippet } from "./ConnectGuide";

const useHelper = () => userEvent.click(screen.getByRole("tab", { name: "No package (copy a helper)" }));

describe("the guide for connecting an app", () => {
  it("offers the package first, with three steps, the optional naming line and a way on to the groups", async () => {
    renderWithProviders(<ConnectGuide tasks={[]} />);
    const tabs = screen.getAllByRole("tab").map((t) => t.textContent);
    expect(tabs.slice(0, 2)).toEqual(["With the package (recommended)", "No package (copy a helper)"]);
    expect(screen.getByRole("tab", { name: "With the package (recommended)" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByLabelText("Install command").textContent).toBe("pip install tokenheron");
    expect(screen.getByLabelText("Startup line").textContent).toContain("tokenheron.instrument()");
    expect(screen.getByLabelText("Settings").textContent).toContain("TOKENHERON_API_KEY");
    expect(screen.getByText(/You never have to\./)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "AI tasks page" })).toHaveAttribute("href", expect.stringContaining("#new-groups"));
    expect(screen.queryByLabelText("Message for your developer")).toBeNull();
    await userEvent.click(screen.getByRole("tab", { name: "Node" }));
    expect(screen.getByLabelText("Install command").textContent).toBe("npm install tokenheron");
    expect(screen.getByLabelText("Startup line").textContent).toContain("tokenheron/register");
    await userEvent.click(screen.getByRole("tab", { name: "Cloudflare Workers" }));
    expect(screen.getByLabelText("Startup line").textContent).toContain("instrument(env, ctx)");
  });

  it("says plainly who the package works for, who has to place the lines by hand, and who it does not cover", async () => {
    renderWithProviders(<ConnectGuide tasks={[]} />);
    const box = screen.getByTestId("works-with");
    expect(within(box).getByText("Who this works for")).toBeInTheDocument();
    const works = within(screen.getByTestId("works-works")).getByRole("list").textContent ?? "";
    expect(works).toContain("Python apps");
    expect(works).toContain("Node apps");
    expect(works).toContain("CommonJS");
    expect(works).toContain("any module Worker and any way it is written");
    expect(works).toContain("Your own code is not touched");
    expect(works).toContain("Claude Code and Gemini CLI");
    const byHand = within(screen.getByTestId("works-byHand")).getByRole("list").textContent ?? "";
    expect(byHand).toContain("addEventListener");
    expect(byHand).toContain("nodemon");
    expect(byHand).toContain("--entry");
    expect(byHand).toContain("not tested yet"); // no promise about platforms we have not checked
    const no = within(screen.getByTestId("works-notSupported")).getByRole("list").textContent ?? "";
    expect(no).toContain("Browser or mobile apps");
    expect(no).toContain("Go, Java, Ruby or PHP");
    expect(screen.getByText("Works now")).toBeInTheDocument();
    expect(screen.getByText("Not supported")).toBeInTheDocument();
  });

  it("offers the ask-first setup command for the chosen language, and says it asks, can only look, and can undo", async () => {
    renderWithProviders(<ConnectGuide tasks={[]} />);
    expect(screen.getByLabelText("Set up command").textContent).toBe("python -m tokenheron add-to-app");
    expect(screen.getByTestId("init-note").textContent).toMatch(/do not have to write any code/);
    expect(screen.getByTestId("init-note").textContent).toMatch(/asks first/);
    expect(screen.getByTestId("init-note").textContent).toMatch(/--look-only/);
    expect(screen.getByTestId("init-note").textContent).toMatch(/undo/);
    await userEvent.click(screen.getByRole("tab", { name: "Node" }));
    expect(screen.getByLabelText("Set up command").textContent).toBe("npx tokenheron add-to-app");
    await userEvent.click(screen.getByRole("tab", { name: "Cloudflare Workers" }));
    expect(screen.getByLabelText("Set up command").textContent).toBe(`npx tokenheron add-to-app --address ${window.location.origin}`);
  });

  it("every setup step is a terminal command: install, set up, and save the key at a hidden prompt, and the hand-written lines are tucked away", async () => {
    renderWithProviders(<ConnectGuide tasks={[]} />);
    expect(screen.getByText("Set it up with one command")).toBeInTheDocument();
    expect(screen.getByText("Save your address and key")).toBeInTheDocument();
    expect(screen.getByLabelText("Key command").textContent).toBe(`python -m tokenheron login --address ${window.location.origin}`);
    expect(screen.getByTestId("key-note").textContent).toMatch(/typed|type is hidden|hidden/);
    expect(screen.getByTestId("key-note").textContent).toMatch(/never printed or written into your code/);
    await userEvent.click(screen.getByRole("tab", { name: "Node" }));
    expect(screen.getByLabelText("Key command").textContent).toBe(`npx tokenheron login --address ${window.location.origin}`);
    await userEvent.click(screen.getByRole("tab", { name: "Cloudflare Workers" }));
    const key = screen.getByLabelText("Key command").textContent ?? "";
    expect(key).toContain("npx wrangler secret put TOKENHERON_API_KEY");
    expect(key).toContain("npx tokenheron login --for-worker");
    expect(key).not.toMatch(/th_live_/);
    // the lines you could write yourself are still there, but inside a closed "by hand" box
    const byHand = screen.getByTestId("by-hand");
    expect(byHand.tagName).toBe("DETAILS");
    expect(byHand).not.toHaveAttribute("open");
    expect(within(byHand).getByLabelText("Startup line").textContent).toContain("instrument(env, ctx)");
  });

  it("says which setup is for whom, in plain words: per token, a monthly plan, and a company or team", () => {
    renderWithProviders(<ConnectGuide tasks={[]} />);
    const box = screen.getByTestId("setup-by-user");
    expect(box.textContent).toContain("You pay per token");
    expect(box.textContent).toContain("You pay a monthly plan");
    expect(box.textContent).toContain("Claude Code or Gemini CLI");
    expect(box.textContent).toContain("You are in a company or team");
    expect(box.textContent).toMatch(/never anyone's prompts or answers/);
    expect(box.textContent).toMatch(/under five people stays hidden/);
  });

  it("explains why code is needed and who adds it, in plain words", async () => {
    renderWithProviders(<ConnectGuide tasks={["read-invoices"]} />);
    await useHelper();
    expect(screen.getByText("Why does my app need a few lines of code?")).toBeInTheDocument();
    expect(screen.getByText(/cannot see inside your app/)).toBeInTheDocument();
    expect(screen.getByText("Who does this?")).toBeInTheDocument();
    expect(screen.getByText(/to write anything yourself/)).toBeInTheDocument();
    expect(screen.getByText("How will I know it worked?")).toBeInTheDocument();
  });

  it("gives the exact name for each task, and a ready message with the code already filled in", async () => {
    renderWithProviders(<ConnectGuide tasks={["read-invoices", "answer-support-emails"]} projectName="Acme" />);
    await useHelper();
    const names = screen.getByRole("heading", { name: "The name your app uses for each task" }).parentElement as HTMLElement;
    expect(within(names).getByText("read-invoices")).toBeInTheDocument();
    expect(within(names).getByText("answer-support-emails")).toBeInTheDocument();
    const message = screen.getByLabelText("Message for your developer").textContent ?? "";
    expect(message).toContain('job="read-invoices"');
    expect(message).toContain('   - Answer support emails: job="answer-support-emails"');
    expect(message).toContain("project: Acme");
    expect(screen.getByRole("button", { name: "Copy the message for your developer" })).toBeInTheDocument();
  });

  it("never puts a project key into the message and says the call is never changed", () => {
    const message = developerMessage(["t"]);
    expect(message).not.toMatch(/th_live_[A-Za-z0-9_-]{6,}/);
    expect(message).toContain("It never changes the AI's answer");
    expect(message).toContain("if the dashboard is unreachable the app carries on as normal");
  });

  it("tells a developer with many AI calls to write it once in one helper and pass the task name", async () => {
    renderWithProviders(<ConnectGuide tasks={["read-invoices", "sort-tickets"]} />);
    await useHelper();
    expect(screen.getByText("My app asks an AI from many places")).toBeInTheDocument();
    expect(screen.getByText(/gives that function the task name each time/)).toBeInTheDocument();
    const message = screen.getByLabelText("Message for your developer").textContent ?? "";
    expect(message).toContain("do this once in the one function they all use");
    expect(message).toContain("def ask_ai(task, prompt):");
    expect(message).toContain('ask_ai("read-invoices", invoice_text)');
  });

  it("still shows a usable example before any task exists", async () => {
    renderWithProviders(<ConnectGuide tasks={[]} />);
    await useHelper();
    expect(screen.getAllByText("your-task-name").length).toBeGreaterThan(0);
    expect(snippetFor("x")).toContain('record_ai_call("x"');
  });

  it("is not Python only: it asks what the app is written in and offers JavaScript and a plain web request", async () => {
    renderWithProviders(<ConnectGuide tasks={["read-invoices"]} />);
    await useHelper();
    expect(screen.getByText("What is your app written in?")).toBeInTheDocument();
    for (const name of ["Python", "JavaScript / Node", "Any other language"]) expect(screen.getByRole("tab", { name })).toBeInTheDocument();
    expect(screen.getByText(/Every language can send a plain web request/)).toBeInTheDocument();
    const box = () => screen.getByLabelText("Message for your developer").textContent ?? "";
    expect(box()).toContain("Nothing to install: this uses only what Python already includes.");
    expect(box()).toContain("def record_ai_call(");
    expect(box()).not.toContain("tokenheron"); // no package that is not published

    await userEvent.click(screen.getByRole("tab", { name: "JavaScript / Node" }));
    expect(box()).toContain("Nothing to install");
    expect(box()).toContain("export async function recordAiCall");
    expect(box()).toContain("usage.prompt_tokens_details?.cached_tokens");
    expect(box()).toContain('recordAiCall("read-invoices"');
    expect(box()).not.toContain("tokenheron");

    await userEvent.click(screen.getByRole("tab", { name: "Any other language" }));
    expect(box()).toContain('curl -X POST "$TOKENHERON_API_URL/v1/runs"');
    expect(box()).toContain('"job": "read-invoices"');
    expect(box()).toContain("never slows or changes the answer");
    expect(box()).not.toContain("RunRecorder");
  });

  it("the plain web request has exactly the fields the server needs and never a real key", () => {
    const req = webRequestSnippet("t");
    for (const field of ["run_id", "job", "prompt", "model", "model_version", "tokens_in", "tokens_out"]) expect(req).toContain(`"${field}"`);
    expect(req).toContain("$TOKENHERON_API_KEY");
    expect(req).not.toMatch(/th_live_[A-Za-z0-9_-]{6,}/);
    for (const language of ["python", "javascript", "web"] as const) {
      expect(developerMessage(["t"], "P", language)).not.toMatch(/th_live_[A-Za-z0-9_-]{6,}/);
    }
  });
});

import { PACKAGE_STARTUP_WHERE } from "../snippets/package";
describe("which file the startup line goes in", () => {
  it("says so in plain words for each language", () => {
    expect(PACKAGE_STARTUP_WHERE.python).toMatch(/very top of the first file your app runs/);
    expect(PACKAGE_STARTUP_WHERE.python).toMatch(/app\.py|main\.py/);
    expect(PACKAGE_STARTUP_WHERE.node).toMatch(/index\.js|server\.js/);
    expect(PACKAGE_STARTUP_WHERE.edge).toMatch(/wrangler\.toml/);
  });
});
