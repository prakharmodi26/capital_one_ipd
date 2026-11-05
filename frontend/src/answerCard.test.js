import { describe, expect, it } from "vitest";
import { cardProblems, newCriterion, sameGuidelineText } from "./answerCard";
import { makeCard } from "./test/fakeBackend";

describe("sameGuidelineText", () => {
  it("ignores line endings and outer whitespace, like the backend hash", () => {
    expect(sameGuidelineText("# Rules\nUse light.\n", "\r\n# Rules\r\nUse light.  \n\n")).toBe(true);
  });

  it("treats any other change as different text", () => {
    expect(sameGuidelineText("# Rules\nUse light.", "# Rules\nUse  light.")).toBe(false);
    expect(sameGuidelineText("# Rules", "# rules")).toBe(false);
  });
});

describe("newCriterion", () => {
  it("picks an id that is not taken and a blank, editable criterion", () => {
    const fields = [{ id: "criterion_2" }, { id: "light" }];
    const field = newCriterion(fields);
    expect(field.id).toBe("criterion_3");
    expect(field).toMatchObject({ weight: "medium", must_pass: false, answer_type: "score5", definition: "" });
    expect(Object.keys(field.anchors).sort()).toEqual(["0", "100", "25", "50", "75"]);
    expect(newCriterion([{ id: "criterion_2" }]).id).toBe("criterion_3");
  });
});

describe("cardProblems", () => {
  it("accepts a generated card", () => {
    expect(cardProblems(makeCard("# Rules"))).toEqual([]);
  });

  it("names what is missing in plain language", () => {
    const card = makeCard("# Rules");
    card.fields[0] = { ...card.fields[0], name: " ", definition: "" };
    card.fields[1] = { ...card.fields[1], anchors: { ...card.fields[1].anchors, 75: "", 0: " " } };
    card.mood_axes[0] = { ...card.mood_axes[0], opposite_word: "" };
    expect(cardProblems(card)).toEqual([
      "Criterion 1: give it a name.",
      "Criterion 1: describe what is judged.",
      '"Relaxed people": describe what a score of 75%, 0% looks like.',
      "Mood word 1: fill in both the word and its opposite.",
    ]);
  });

  it("needs at least one criterion", () => {
    expect(cardProblems({ ...makeCard("# Rules"), fields: [] })).toEqual(["Add at least one criterion."]);
  });
});
