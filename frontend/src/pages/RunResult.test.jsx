import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { makeResult } from "../test/fakeAnalysis";
import { RunResult } from "./RunResult";

const provenance = { guideline_sequence: 1, answer_card_version: "card-meta-2", output_schema_version: "result-1", model_requested: "qwen", model_returned: "qwen" };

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
