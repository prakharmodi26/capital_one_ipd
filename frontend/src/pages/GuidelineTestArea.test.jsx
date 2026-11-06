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
      photo_summary: { content_description: "A naturally lit scene.", vibe_and_mood: "Calm." },
      answers: [
        { id: "light", name: "Bright natural light", weight: "high", must_pass: true, answer: "100", score: 100, confidence: null, evidence: "Soft light on the table." },
      ],
      mood: [],
    },
    provenance: { guideline: "Unsaved candidate", schema_version: "card-meta-2", returned_model: "fake-qwen" },
  },
};
const image = () => new File(["fake-image"], "scene.png", { type: "image/png" });

const CARD = makeCard("Prefer natural light.");

function Harness({ initialCard = CARD }) {
  const [open, setOpen] = useState(true);
  const [draft, setDraft] = useState("Prefer natural light.");
  const [card, setCard] = useState(initialCard);
  return <>
    <button onClick={() => setOpen(true)}>Open test</button>
    <button onClick={() => setDraft("Prefer warm colors.")}>Edit draft</button>
    <button onClick={() => setCard({ ...CARD, fields: CARD.fields.slice(1) })}>Edit card</button>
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
  expect(screen.getByText(/Suggestion only/)).toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "Edit draft" }));
  expect(screen.getByText(/The draft or its answer card has changed/)).toBeInTheDocument();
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

it("shows each answer-card criterion with its score and confidence, and no overall verdict", async () => {
  runGuidelineTest.mockResolvedValue({
    context: "signed-card-context",
    analysis: {
      result: {
        mode: "answer_card",
        photo_summary: { content_description: "A person reads by a window.", vibe_and_mood: "Calm and bright." },
        answers: [
          { id: "light", name: "Bright natural light", weight: "high", must_pass: true, answer: "75", score: 75, confidence: 0.82, evidence: "Daylight from the left." },
          { id: "people", name: "Relaxed people", weight: "medium", must_pass: false, answer: "not_applicable", score: null, confidence: null, evidence: "No people." },
        ],
        mood: [{ id: "bright_vs_dark", positive_word: "bright", opposite_word: "dark", answer: "present" }],
      },
      computed_verdict: null,
      provenance: { guideline: "Version 3", schema_version: "card-meta-2", returned_model: "fake-qwen" },
    },
  });
  const user = userEvent.setup();
  render(<Harness />);
  await run(user);
  const rows = within(screen.getByRole("list", { name: "Guideline scores" })).getAllByRole("listitem");
  expect(rows).toHaveLength(2);
  expect(rows[0]).toHaveTextContent("Bright natural light");
  expect(rows[0]).toHaveTextContent("75 / 100");
  expect(rows[0]).toHaveTextContent("confidence 82%");
  expect(rows[0]).toHaveTextContent("high weight · must pass");
  expect(rows[1]).toHaveTextContent("N/A");
  expect(rows[1]).not.toHaveTextContent("confidence");
  expect(screen.getByText("A person reads by a window.")).toBeInTheDocument();
  expect(screen.getByText(/Suggestion only/)).toBeInTheDocument();
  expect(screen.getByText(/Version 3 · card-meta-2/)).toBeInTheDocument();
});
it("runs only with an answer card, and says when the tested card has changed", async () => {
  const user = userEvent.setup();
  const { unmount } = render(<Harness initialCard={null} />);
  await user.upload(screen.getByLabelText(/Test image/), image());
  expect(screen.getByRole("button", { name: "Run test analysis" })).toBeDisabled();
  expect(screen.getByText(/Tests use the answer card/)).toBeInTheDocument();
  unmount();

  render(<Harness />);
  await run(user);
  expect(screen.queryByText(/has changed/)).not.toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "Edit card" }));
  expect(screen.getByText(/The draft or its answer card has changed/)).toBeInTheDocument();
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
