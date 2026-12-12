import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { NameGroupForm } from "./NameGroupForm";

describe("naming a group of calls", () => {
  it("says every call is checked automatically from the start, that nothing needs setting up, and that the answer is never sent", () => {
    render(<NameGroupForm id="g1" busy={false} error={null} onSubmit={vi.fn()} onCancel={vi.fn()} />);
    const note = screen.getByTestId("basic-check-note");
    expect(note).toHaveTextContent("checked automatically");
    expect(note).toHaveTextContent("the answer must not be empty");
    expect(note).toHaveTextContent("Nothing for you to set up");
    expect(note).toHaveTextContent("the answer is never sent");
    expect(note).toHaveTextContent("change this on the task page");
  });
});
