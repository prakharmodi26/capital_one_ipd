import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { makeResult } from "../test/fakeAnalysis";
import { RunResult } from "./RunResult";

const provenance = { guideline_sequence: 1, answer_card_version: "card-meta-4", output_schema_version: "result-2", model_requested: "qwen", model_returned: "qwen" };

function renderResult(facts) {
  const result = makeResult();
  render(<RunResult run={{ result: { ...result, file_facts: { ...result.file_facts, ...facts } }, provenance }} />);
}

describe("the result's file facts", () => {
  it("say whether the photo has camera data and which color profile it has", () => {
    renderResult({ has_camera_data: true, color_space: "sRGB" });

    expect(screen.getByText(/PNG 896 x 683 0\.8 MB · camera data: yes · color profile: sRGB$/)).toBeInTheDocument();
  });

  it("say none when the photo has no camera data and no color profile", () => {
    renderResult({ has_camera_data: false, color_space: null });

    expect(screen.getByText(/PNG 896 x 683 0\.8 MB · camera data: none · color profile: none$/)).toBeInTheDocument();
  });
});

describe("the rule answers", () => {
  it("group each rule's level and justification, with no score anywhere", () => {
    renderResult({});

    const mixed = screen.getByRole("region", { name: "Mixed (1)" });
    expect(within(mixed).getByText("Bright natural light")).toBeInTheDocument();
    expect(within(mixed).getByText(/boats are in hard shadow/)).toBeInTheDocument();
    expect(within(screen.getByRole("region", { name: "Meets (1)" })).getByText("No illustration on the photo")).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: /Misses/ })).not.toBeInTheDocument();
    expect(screen.queryByText(/%|\/ 100|confidence|weight|must pass|brand match/i)).not.toBeInTheDocument();
  });

  it("say why a rule does not apply when the picture-kind check ruled it out", () => {
    renderResult({});

    const na = screen.getByRole("region", { name: "Not applicable (1)" });
    expect(within(na).getByText("Relaxed people")).toBeInTheDocument();
    expect(within(na).getByText("This photo is not one of: photos of people.")).toBeInTheDocument();
  });
});

describe("an older result", () => {
  it("is shown plainly as stored, with a note about the older format", () => {
    const older = { result_version: "result-1", answers: [{ id: "light", name: "Natural light", answer: "75", evidence: "Soft daylight." }] };
    render(<RunResult run={{ result: null, older_result: { ...older, file_facts: null }, provenance: { ...provenance, output_schema_version: "result-1" } }} />);

    expect(screen.getByText(/older format that scored each criterion out of 100/)).toBeInTheDocument();
    const row = screen.getByRole("row", { name: /Natural light/ });
    expect(within(row).getByText("75 of 100")).toBeInTheDocument();
    expect(within(row).getByText("Soft daylight.")).toBeInTheDocument();
  });
});
