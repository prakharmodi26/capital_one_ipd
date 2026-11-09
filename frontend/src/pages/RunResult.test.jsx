import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";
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

describe("the brand match score", () => {
  const score = { score_version: "score-2", score: 82, uncapped_score: 82, capped: false, cap: null, scored_count: 22, not_scored_count: 2, must_pass_misses: [] };
  const renderScore = (brandScore) => render(<RunResult run={{ result: makeResult(), provenance, brand_score: brandScore }} />);

  beforeEach(() => window.localStorage.clear());

  it("shows the weighted score and how many criteria counted", () => {
    renderScore(score);

    expect(screen.getByRole("heading", { name: "Brand match 82%" })).toBeInTheDocument();
    expect(screen.getByText(/22 criteria scored, 2 could not be scored/)).toBeInTheDocument();
  });

  it("lists must-pass criteria below 100 and says the score was capped", () => {
    const low = [{ id: "light", name: "Bright lighting", score: 0 }];
    renderScore({ ...score, score: 40, uncapped_score: 90, capped: true, cap: 40, must_pass_misses: low });

    expect(screen.getByRole("heading", { name: "Brand match 40%" })).toBeInTheDocument();
    expect(screen.getByText(/Bright lighting \(0\)/)).toBeInTheDocument();
    expect(screen.getByText(/capped at 40% because of this \(90% without the cap\)/)).toBeInTheDocument();
  });

  it("shows nothing when there is no score yet", () => {
    renderScore(null);

    expect(screen.queryByLabelText("Brand match score")).not.toBeInTheDocument();
  });

  it("can be hidden and shown again, and remembers the choice", async () => {
    const user = userEvent.setup();
    const { unmount } = renderScore(score);

    await user.click(screen.getByRole("button", { name: "Hide" }));
    expect(screen.queryByLabelText("Brand match score")).not.toBeInTheDocument();
    unmount();

    renderScore(score);
    expect(screen.queryByLabelText("Brand match score")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Show brand match" }));
    expect(screen.getByRole("heading", { name: "Brand match 82%" })).toBeInTheDocument();
  });
});