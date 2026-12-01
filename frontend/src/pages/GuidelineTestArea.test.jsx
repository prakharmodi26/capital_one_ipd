import { useState } from "react";
import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, it, vi } from "vitest";
import { runGuidelineTest, sendTestMessage } from "../api/guidelineTests";
import { makeCard } from "../test/fakeBackend";
import { GuidelineTestArea } from "./GuidelineTestArea";

vi.mock("../api/guidelineTests", () => ({ runGuidelineTest: vi.fn(), sendTestMessage: vi.fn() }));

const preview = {
  context: "signed-test-context",
  analysis: {
    result: {
      mode: "answer_card",
      photo_summary: {
        content_description: "A bright room with a window.",
        vibe_and_mood: "Calm and airy.",
        sentiment: { label: "neutral", analysis: "An everyday scene." },
        mood_words: ["calm", "airy", "plain"],
        response_to_user: null,
      },
      answers: [
        { id: "light", name: "Bright natural light", applies_to: null, level: "meets", justification: "A naturally lit scene.", decided_by: "model" },
      ],
    },
    provenance: { guideline: "Unsaved candidate", schema_version: "card-meta-4", returned_model: "fake-qwen" },
  },
};
const image = () => new File(["fake-image"], "scene.png", { type: "image/png" });

const CARD = makeCard();

function Harness({ initialCard = CARD }) {
  const [open, setOpen] = useState(true);
  const [draft, setDraft] = useState("Prefer natural light.");
  const [card, setCard] = useState(initialCard);
  return <>
    <button onClick={() => setOpen(true)}>Open test</button>
    <button onClick={() => setDraft("Prefer warm colors.")}>Edit draft</button>
    <button onClick={() => setCard({ ...CARD, rules: CARD.rules.slice(1) })}>Edit card</button>
    {open && <GuidelineTestArea markdown={draft} card={card} onClose={() => setOpen(false)} />}
  </>;
}

beforeEach(() => {
  vi.resetAllMocks();
  runGuidelineTest.mockResolvedValue(preview);
  sendTestMessage.mockResolvedValue({ answer: "The table shows soft, natural light." });
});

async function run(user) {
  await user.upload(screen.getByLabelText(/Test image/), image());
  await user.click(screen.getByRole("button", { name: "Run test analysis" }));
  await screen.findByRole("heading", { name: "Temporary analysis result" });
}

it("tests the unsaved candidate, chats with pinned context, and discards everything on close", async () => {
  const user = userEvent.setup();
  render(<Harness />);
  await run(user);
  expect(runGuidelineTest.mock.calls[0][0]).toBe("Prefer natural light.");
  expect(runGuidelineTest.mock.calls[0][1]).toBe(CARD);
  expect(screen.getByText("A naturally lit scene.")).toBeInTheDocument();
  expect(screen.getByText(/Suggestions only/)).toBeInTheDocument();
  expect(screen.getByText("A bright room with a window.")).toBeInTheDocument();
  expect(screen.getByText("Calm and airy.")).toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "Edit draft" }));
  expect(screen.getByText(/The guideline or its rules have changed/)).toBeInTheDocument();
  for (const question of ["Why this lighting?", "What could improve?"]) {
    await user.type(screen.getByRole("textbox", { name: "Question about the test" }), question);
    await user.click(screen.getByRole("button", { name: "Send message" }));
    await screen.findByText(question);
  }
  expect(sendTestMessage.mock.calls[1][0]).toBe(preview.context);
  expect(sendTestMessage.mock.calls[1][2]).toHaveLength(3);
  expect(within(screen.getByRole("list", { name: "Temporary test conversation" })).getAllByRole("listitem")).toHaveLength(4);
  await user.click(screen.getByRole("button", { name: "Close test" }));
  await user.click(screen.getByRole("button", { name: "Open test" }));
  expect(screen.queryByText("A naturally lit scene.")).not.toBeInTheDocument();
  expect(screen.queryByText("Why this lighting?")).not.toBeInTheDocument();
  expect(screen.getByLabelText(/Test image/).files).toHaveLength(0);
  expect(screen.getByRole("button", { name: "Run test analysis" })).toBeDisabled();
});

it("tests rules that come without guideline text, as an analysis of them would", async () => {
  const user = userEvent.setup();
  render(<GuidelineTestArea markdown="" card={CARD} onClose={() => {}} />);
  await run(user);
  expect(runGuidelineTest.mock.calls[0][0]).toBe("");
  expect(runGuidelineTest.mock.calls[0][1]).toBe(CARD);
  expect(screen.getByText("A naturally lit scene.")).toBeInTheDocument();
});

it("aborts an in-flight request on close and ignores late results on reopening", async () => {
  let finish;
  runGuidelineTest.mockReturnValue(new Promise((resolve) => { finish = resolve; }));
  const user = userEvent.setup();
  render(<Harness />);
  await user.upload(screen.getByLabelText(/Test image/), image());
  await user.click(screen.getByRole("button", { name: "Run test analysis" }));
  const signal = runGuidelineTest.mock.calls[0][3];
  await user.click(screen.getByRole("button", { name: "Close test" }));
  expect(signal.aborted).toBe(true);
  await user.click(screen.getByRole("button", { name: "Open test" }));
  await act(async () => finish(preview));
  expect(screen.queryByRole("heading", { name: "Temporary analysis result" })).not.toBeInTheDocument();
});

it("unmounting the editor discards the preview and chat", async () => {
  const user = userEvent.setup();
  const mounted = render(<Harness />);
  await run(user);
  mounted.unmount();
  render(<Harness />);
  expect(screen.queryByText("A naturally lit scene.")).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Run test analysis" })).toBeDisabled();
});

it("discards the area when the browser hides the page, including back-cache navigation", async () => {
  const user = userEvent.setup();
  render(<Harness />);
  await run(user);
  act(() => window.dispatchEvent(new Event("pagehide")));
  expect(screen.queryByText("A naturally lit scene.")).not.toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "Open test" }));
  expect(screen.getByRole("button", { name: "Run test analysis" })).toBeDisabled();
});

it("shows a safe model error, permits retry, and retains a failed chat question", async () => {
  runGuidelineTest.mockRejectedValueOnce({ status: 502 });
  const user = userEvent.setup();
  render(<Harness />);
  await user.upload(screen.getByLabelText(/Test image/), image());
  await user.click(screen.getByRole("button", { name: "Run test analysis" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("We couldn't complete the test");
  await user.click(screen.getByRole("button", { name: "Run test analysis" }));
  await screen.findByText("A naturally lit scene.");
  sendTestMessage.mockRejectedValueOnce({ status: 400, code: "MODEL_INPUT_TOO_LONG", message: "Shorten the guideline." });
  await user.type(screen.getByRole("textbox", { name: "Question about the test" }), "Why?");
  await user.click(screen.getByRole("button", { name: "Send message" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Shorten the guideline.");
  expect(screen.getByRole("textbox", { name: "Question about the test" })).toHaveValue("Why?");
  expect(screen.getByText("A naturally lit scene.")).toBeInTheDocument();
});

it("shows each rule's level and justification, grouped, with no score or verdict", async () => {
  runGuidelineTest.mockResolvedValue({
    context: "signed-card-context",
    analysis: {
      result: {
        mode: "answer_card",
        answers: [
          { id: "light", name: "Bright natural light", applies_to: null, level: "misses", justification: "Hard shadows cross the face.", decided_by: "model" },
          { id: "people", name: "Relaxed people", applies_to: "photos of people", level: "not_applicable", justification: null, decided_by: "picture_kind_check" },
          { id: "blur", name: "Readable background", applies_to: null, level: "cannot_assess", justification: "The photo is too small to tell.", decided_by: "model" },
        ],
      },
      provenance: { guideline: "Version 3", schema_version: "card-meta-4", returned_model: "fake-qwen" },
    },
  });
  const user = userEvent.setup();
  render(<Harness />);
  await run(user);
  expect(within(screen.getByRole("region", { name: "Misses (1)" })).getByText("Hard shadows cross the face.")).toBeInTheDocument();
  expect(within(screen.getByRole("region", { name: "Not applicable (1)" })).getByText("This photo is not one of: photos of people.")).toBeInTheDocument();
  expect(within(screen.getByRole("region", { name: "Can't assess (1)" })).getByText("Readable background")).toBeInTheDocument();
  expect(screen.queryByText(/%|\/ 100|confidence|weight|must pass/i)).not.toBeInTheDocument();
  expect(screen.getByText(/Version 3 · card-meta-4/)).toBeInTheDocument();
});
it("runs only with valid rules, and says when the tested rules have changed", async () => {
  const user = userEvent.setup();
  const { unmount } = render(<Harness initialCard={null} />);
  await user.upload(screen.getByLabelText(/Test image/), image());
  expect(screen.getByRole("button", { name: "Run test analysis" })).toBeDisabled();
  expect(screen.getByText(/Tests use the rules/)).toBeInTheDocument();
  unmount();

  render(<Harness />);
  await run(user);
  expect(screen.queryByText(/has changed/)).not.toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "Edit card" }));
  expect(screen.getByText(/The guideline or its rules have changed/)).toBeInTheDocument();
});

it("says when the model is busy, for the test and for a chat question", async () => {
  const busy = { status: 503, code: "MODEL_BUSY", message: "Busy." };
  runGuidelineTest.mockRejectedValueOnce(busy);
  const user = userEvent.setup();
  render(<Harness />);
  await user.upload(screen.getByLabelText(/Test image/), image());
  await user.click(screen.getByRole("button", { name: "Run test analysis" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("The model is busy right now. Try again in a moment.");

  await user.click(screen.getByRole("button", { name: "Run test analysis" }));
  await screen.findByText("A naturally lit scene.");
  sendTestMessage.mockRejectedValueOnce(busy);
  await user.type(screen.getByRole("textbox", { name: "Question about the test" }), "Why?");
  await user.click(screen.getByRole("button", { name: "Send message" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("The model is busy right now.");
});
