import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, onTestFinished, vi } from "vitest";
import { AppRoutes } from "../App";
import { cardTiming } from "../answerCard";
import { AuthProvider } from "../auth/AuthProvider";
import { GUIDELINE_TEMPLATE } from "../guidelineTemplate";
import { GUIDELINE_V1, guidelineHash, installFakeBackend } from "../test/fakeBackend";

function openGuidelines() {
  render(
    <MemoryRouter initialEntries={["/guidelines"]}>
      <AuthProvider>
        <AppRoutes />
      </AuthProvider>
    </MemoryRouter>,
  );
}

const history = () => screen.getByRole("list", { name: "Guideline versions" });
const criteria = () => screen.getByRole("table", { name: "Criteria" });

/** Generate a card for the current editor text and wait until it is shown. */
async function generateCard(user) {
  const button = screen.getByRole("button", { name: /Generate (answer card|a new card)/ });
  await user.click(button);
  await waitFor(() => expect(screen.queryByText(/Generating…/)).not.toBeInTheDocument());
  await screen.findByRole("table", { name: "Criteria" });
}

/** The JSON body of the last guideline save the page sent. */
function lastSave(fetchMock) {
  const call = fetchMock.mock.calls.filter(([url, init]) => String(url).endsWith("/guidelines/versions") && init?.method === "POST").at(-1);
  return JSON.parse(call[1].body);
}

const SAVE_DISABLED_STALE = "The guideline changed after the card was generated. Generate a new card before saving or testing.";

// Generation finishes in milliseconds in tests instead of minutes.
beforeEach(() => {
  cardTiming.pollMs = 5;
});
afterEach(() => vi.unstubAllGlobals());

describe("as a regular user", () => {
  it("shows the active guideline and its history, read-only", async () => {
    installFakeBackend({ signedInAs: "user" });
    openGuidelines();

    expect(await screen.findByRole("heading", { name: "Active guideline · version 1" })).toBeInTheDocument();
    expect(screen.getByText(/Prefer bright, natural light/)).toBeInTheDocument();
    expect(within(history()).getByRole("button", { name: /Version 1/ })).toBeInTheDocument();
    expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Save and use" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Test guideline" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Generate/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("table", { name: "Criteria" })).not.toBeInTheDocument();
  });

  it("explains that no guideline exists yet instead of showing a load error", async () => {
    installFakeBackend({ signedInAs: "user", guidelineVersions: [] });
    openGuidelines();

    expect(await screen.findByText(/No guideline has been saved yet/)).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
  });
});

describe("as an admin", () => {
  it("edits the guideline, saves it as a new active version, and can still read the old one", async () => {
    installFakeBackend({ signedInAs: "admin" });
    const user = userEvent.setup();
    openGuidelines();

    const editor = await screen.findByRole("textbox", { name: "Guideline (Markdown)" });
    expect(editor).toHaveValue(GUIDELINE_V1.markdown);

    await user.type(editor, "Avoid harsh shadows.");
    expect(screen.getByRole("button", { name: "Save and use" })).toBeDisabled();
    await generateCard(user);
    await user.click(screen.getByRole("button", { name: "Save and use" }));

    const newest = await within(history()).findByRole("button", { name: /Version 2/ });
    expect(newest).toHaveTextContent("Active");
    expect(within(history()).getByRole("button", { name: /Version 1/ })).not.toHaveTextContent("Active");
    expect(screen.getByRole("textbox", { name: "Guideline (Markdown)" })).toHaveValue(
      `${GUIDELINE_V1.markdown}Avoid harsh shadows.`,
    );

    await user.click(within(history()).getByRole("button", { name: /Version 1/ }));
    const oldView = await screen.findByRole("heading", { name: "Version 1" });
    expect(oldView.closest(".panel")).toHaveTextContent("Prefer bright, natural light.");
    expect(oldView.closest(".panel")).not.toHaveTextContent("Avoid harsh shadows.");
  });

  it("creates the first version when no guideline has been saved yet", async () => {
    installFakeBackend({ signedInAs: "admin", guidelineVersions: [] });
    const user = userEvent.setup();
    openGuidelines();

    const editor = await screen.findByRole("textbox", { name: "Guideline (Markdown)" });
    expect(editor).toHaveValue("");
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(screen.getByText("No versions saved yet.")).toBeInTheDocument();

    await user.type(editor, "# First rules");
    expect(screen.getByText("Generate an answer card before saving or testing.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Save and use" })).toBeDisabled();
    await generateCard(user);
    await user.click(screen.getByRole("button", { name: "Save and use" }));

    const first = await within(history()).findByRole("button", { name: /Version 1/ });
    expect(first).toHaveTextContent("Active");
    expect(screen.getByText("Started from version 1")).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: "Guideline (Markdown)" })).toHaveValue("# First rules");
  });

  it("does not allow saving when nothing changed or the guideline is empty", async () => {
    installFakeBackend({ signedInAs: "admin" });
    const user = userEvent.setup();
    openGuidelines();

    const editor = await screen.findByRole("textbox", { name: "Guideline (Markdown)" });
    const save = screen.getByRole("button", { name: "Save and use" });
    expect(save).toBeDisabled();

    await user.clear(editor);
    expect(save).toBeDisabled();
  });

  it("discards unsaved edits", async () => {
    installFakeBackend({ signedInAs: "admin" });
    const user = userEvent.setup();
    openGuidelines();

    const editor = await screen.findByRole("textbox", { name: "Guideline (Markdown)" });
    await user.type(editor, "temporary words");
    await user.click(screen.getByRole("button", { name: "Discard changes" }));

    expect(editor).toHaveValue(GUIDELINE_V1.markdown);
  });

  it("keeps the edits and explains when someone saved a newer version first", async () => {
    // The page loads version 1 as active, but the server already has a version 2.
    const newer = { ...GUIDELINE_V1, id: "guideline-2", sequence: 2, is_active: false };
    installFakeBackend({ signedInAs: "admin", guidelineVersions: [newer, GUIDELINE_V1] });
    const user = userEvent.setup();
    openGuidelines();

    const editor = await screen.findByRole("textbox", { name: "Guideline (Markdown)" });
    await user.type(editor, "My change.");
    await generateCard(user);
    await user.click(screen.getByRole("button", { name: "Save and use" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Someone saved a newer version");
    expect(editor).toHaveValue(`${GUIDELINE_V1.markdown}My change.`);
  });

  const v2 = { ...GUIDELINE_V1, id: "guideline-2", sequence: 2, markdown: "# Second", is_active: true };
  const v1 = { ...GUIDELINE_V1, is_active: false };

  it("rolls back to an earlier version without changing the later one", async () => {
    installFakeBackend({ signedInAs: "admin", guidelineVersions: [v2, v1] });
    const user = userEvent.setup();
    openGuidelines();

    await user.click(await within(await screen.findByRole("list", { name: "Guideline versions" })).findByRole("button", { name: /Version 1/ }));
    await user.click(await screen.findByRole("button", { name: "Roll back to this version" }));

    await waitFor(() => expect(within(history()).getByRole("button", { name: /Version 1/ })).toHaveTextContent("Active"));
    expect(within(history()).getByRole("button", { name: /Version 2/ })).not.toHaveTextContent("Active");
    expect(screen.getByRole("textbox", { name: "Guideline (Markdown)" })).toHaveValue(GUIDELINE_V1.markdown);
    expect(screen.queryByRole("button", { name: "Roll back to this version" })).not.toBeInTheDocument();

    // The newer version is still there and can be made active again.
    await user.click(within(history()).getByRole("button", { name: /Version 2/ }));
    expect(await screen.findByRole("button", { name: "Make this version active" })).toBeInTheDocument();
    expect(screen.getByText(/# Second/)).toBeInTheDocument();
  });

  it("asks before a rollback throws away unsaved edits", async () => {
    installFakeBackend({ signedInAs: "admin", guidelineVersions: [v2, v1] });
    const user = userEvent.setup();
    openGuidelines();

    const editor = await screen.findByRole("textbox", { name: "Guideline (Markdown)" });
    await user.type(editor, " My edit.");
    await user.click(within(history()).getByRole("button", { name: /Version 1/ }));
    await user.click(screen.getByRole("button", { name: "Roll back to this version" }));

    // Nothing changes until the admin confirms.
    expect(screen.getByRole("alertdialog", { name: "Unsaved edits" })).toHaveTextContent("can't be recovered");
    expect(within(history()).getByRole("button", { name: /Version 2/ })).toHaveTextContent("Active");

    await user.click(screen.getByRole("button", { name: "Keep editing" }));
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: "Guideline (Markdown)" })).toHaveValue("# Second My edit.");

    await user.click(screen.getByRole("button", { name: "Roll back to this version" }));
    await user.click(screen.getByRole("button", { name: "Discard edits and continue" }));
    await waitFor(() => expect(within(history()).getByRole("button", { name: /Version 1/ })).toHaveTextContent("Active"));
    expect(screen.getByRole("textbox", { name: "Guideline (Markdown)" })).toHaveValue(GUIDELINE_V1.markdown);
  });

  it("explains when the active guideline changed before the rollback", async () => {
    const fetchMock = installFakeBackend({ signedInAs: "admin", guidelineVersions: [v2, v1] });
    const real = fetchMock.getMockImplementation();
    fetchMock.mockImplementation((url, init) =>
      String(url).endsWith("/activate")
        ? Promise.resolve(
            new Response(JSON.stringify({ error: { code: "GUIDELINE_CONFLICT", message: "x", request_id: "t", field_errors: [] } }), {
              status: 409,
              headers: { "Content-Type": "application/json" },
            }),
          )
        : real(url, init),
    );
    const user = userEvent.setup();
    openGuidelines();

    await user.click(await within(await screen.findByRole("list", { name: "Guideline versions" })).findByRole("button", { name: /Version 1/ }));
    await user.click(await screen.findByRole("button", { name: "Roll back to this version" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Someone changed the active guideline");
    expect(within(history()).getByRole("button", { name: /Version 2/ })).toHaveTextContent("Active");
  });
});
describe("answer card", () => {
  const noCard = { ...GUIDELINE_V1, answer_card: null };

  it("generates a card with progress, then saves an edited criterion with the guideline", async () => {
    const fetchMock = installFakeBackend({ signedInAs: "admin", guidelineVersions: [], cardGeneration: { runningChecks: 3, error: null } });
    const user = userEvent.setup();
    openGuidelines();

    const editor = await screen.findByRole("textbox", { name: "Guideline (Markdown)" });
    await user.type(editor, "# Rules{enter}Prefer bright, natural light.");
    expect(screen.getByText("No answer card yet. Generate one before saving.")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Generate answer card" }));
    expect(await screen.findByText(/Generating…/)).toHaveTextContent("This usually takes 2 to 4 minutes");
    expect(screen.getByRole("button", { name: "Generate answer card" })).toBeDisabled();

    await screen.findByRole("table", { name: "Criteria" });
    expect(screen.queryByText(/Generating…/)).not.toBeInTheDocument();
    expect(within(criteria()).getByLabelText("Criterion 1 name")).toHaveValue("Bright natural light");

    const name = within(criteria()).getByLabelText("Criterion 2 name");
    await user.clear(name);
    await user.type(name, "Calm, relaxed people");
    await user.selectOptions(within(criteria()).getByLabelText("Criterion 2 weight"), "high");
    await user.click(screen.getByRole("button", { name: "Save and use" }));

    expect(await within(history()).findByRole("button", { name: /Version 1/ })).toHaveTextContent("Active");
    const sent = lastSave(fetchMock);
    expect(sent.markdown).toBe("# Rules\nPrefer bright, natural light.");
    expect(sent.answer_card.guideline_hash).toBe(guidelineHash(sent.markdown));
    expect(sent.answer_card.fields[1]).toMatchObject({ name: "Calm, relaxed people", weight: "high" });
    // The editor reopens on the saved version with its card.
    expect(within(criteria()).getByLabelText("Criterion 2 name")).toHaveValue("Calm, relaxed people");
  });

  it("starts from the active version's card, so a card-only change saves without generating", async () => {
    const fetchMock = installFakeBackend({ signedInAs: "admin" });
    const user = userEvent.setup();
    openGuidelines();

    const must = await within(await screen.findByRole("table", { name: "Criteria" })).findByLabelText("Criterion 1 must pass");
    expect(must).toBeChecked();
    expect(screen.getByLabelText("Mood word 1")).toHaveValue("bright");
    expect(screen.getByRole("list", { name: "Left out" })).toHaveTextContent("Always place the logo");
    expect(screen.getByRole("button", { name: "Save and use" })).toBeDisabled();

    await user.click(must);
    await user.click(screen.getByRole("button", { name: "Save and use" }));

    expect(await within(history()).findByRole("button", { name: /Version 2/ })).toHaveTextContent("Active");
    const sent = lastSave(fetchMock);
    expect(sent.markdown).toBe(GUIDELINE_V1.markdown);
    expect(sent.answer_card.fields[0].must_pass).toBe(false);
    expect(fetchMock.mock.calls.some(([url]) => String(url).includes("/answer-cards"))).toBe(false);
  });

  it("marks the card out of date when the text changes and blocks saving until a new card is generated", async () => {
    installFakeBackend({ signedInAs: "admin" });
    const user = userEvent.setup();
    openGuidelines();

    const editor = await screen.findByRole("textbox", { name: "Guideline (Markdown)" });
    // Line endings and outer whitespace don't count as a change to the text.
    await user.type(editor, "  ");
    expect(screen.queryByText(/changed after this card was generated/)).not.toBeInTheDocument();

    await user.type(editor, "Avoid harsh shadows.");
    expect(screen.getByRole("alert")).toHaveTextContent("The guideline changed after this card was generated");
    expect(screen.getByText(SAVE_DISABLED_STALE)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Save and use" })).toBeDisabled();

    await generateCard(user);
    expect(screen.queryByText(/changed after this card was generated/)).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Save and use" })).toBeEnabled();
  });

  it("explains a failed generation and keeps saving blocked", async () => {
    installFakeBackend({
      signedInAs: "admin",
      guidelineVersions: [noCard],
      cardGeneration: {
        runningChecks: 0,
        error: { code: "invalid_card", message: "The model did not produce a valid answer card. Please try again.", problems: ["fields/0/anchors: '75' is a required property"] },
      },
    });
    const user = userEvent.setup();
    openGuidelines();

    await screen.findByRole("textbox", { name: "Guideline (Markdown)" });
    await user.click(screen.getByRole("button", { name: "Generate answer card" }));

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("The model did not produce a valid answer card");
    expect(alert).toHaveTextContent("fields/0/anchors");
    expect(screen.queryByRole("table", { name: "Criteria" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Generate answer card" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "Save and use" })).toBeDisabled();
  });

  it("says so when the generation expired while it was being checked", async () => {
    const fetchMock = installFakeBackend({ signedInAs: "admin", guidelineVersions: [noCard] });
    const real = fetchMock.getMockImplementation();
    fetchMock.mockImplementation((url, init) =>
      /\/answer-cards\/[^/]+$/.test(String(url))
        ? Promise.resolve(new Response(JSON.stringify({ error: { code: "NOT_FOUND", message: "Not found.", request_id: "t", field_errors: [] } }), { status: 404, headers: { "Content-Type": "application/json" } }))
        : real(url, init),
    );
    const user = userEvent.setup();
    openGuidelines();

    await screen.findByRole("textbox", { name: "Guideline (Markdown)" });
    await user.click(screen.getByRole("button", { name: "Generate answer card" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("This generation is no longer available");
  });

  it("blocks saving until a new criterion is filled in, and can remove it again", async () => {
    installFakeBackend({ signedInAs: "admin" });
    const user = userEvent.setup();
    openGuidelines();

    await screen.findByRole("table", { name: "Criteria" });
    await user.click(screen.getByRole("button", { name: "Add criterion" }));

    const unfinished = screen.getByRole("note", { name: "Unfinished answer card" });
    expect(unfinished).toHaveTextContent('"New criterion 3": describe what is judged.');
    expect(unfinished).toHaveTextContent("describe what a score of 100%, 75%, 50%, 25%, 0% looks like");
    expect(screen.getByRole("button", { name: "Save and use" })).toBeDisabled();

    await user.type(within(criteria()).getByLabelText("Criterion 3 what is judged"), "Colors are warm.");
    for (const score of ["100", "75", "50", "25", "0"]) {
      await user.type(within(criteria()).getByLabelText(`Criterion 3 score ${score}`), `Warm at ${score}.`);
    }
    expect(screen.queryByRole("note", { name: "Unfinished answer card" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Save and use" })).toBeEnabled();

    await user.click(within(criteria()).getByRole("button", { name: "Remove criterion 3" }));
    await user.click(within(criteria()).getByRole("button", { name: "Confirm remove criterion 3" }));
    expect(within(criteria()).queryByLabelText("Criterion 3 name")).not.toBeInTheDocument();
  });

  it("asks before removing a criterion or a mood word", async () => {
    installFakeBackend({ signedInAs: "admin" });
    const user = userEvent.setup();
    openGuidelines();

    await screen.findByRole("table", { name: "Criteria" });
    await user.click(within(criteria()).getByRole("button", { name: "Remove criterion 1" }));
    expect(within(criteria()).getByLabelText("Criterion 1 name")).toHaveValue("Bright natural light");
    await user.click(within(criteria()).getByRole("button", { name: "Keep criterion 1" }));
    expect(within(criteria()).getByLabelText("Criterion 1 name")).toHaveValue("Bright natural light");
    expect(within(criteria()).queryByRole("button", { name: /Confirm remove/ })).not.toBeInTheDocument();

    await user.click(within(criteria()).getByRole("button", { name: "Remove criterion 1" }));
    await user.click(within(criteria()).getByRole("button", { name: "Confirm remove criterion 1" }));
    expect(within(criteria()).getByLabelText("Criterion 1 name")).toHaveValue("Relaxed people");

    await user.click(screen.getByRole("button", { name: "Remove mood word 1" }));
    expect(screen.getByLabelText("Mood word 1")).toHaveValue("bright");
    await user.click(screen.getByRole("button", { name: "Confirm remove mood word 1" }));
    expect(screen.getByText("No mood words.")).toBeInTheDocument();
  });

  it("asks before a new card replaces edits, and regenerates without asking when there are none", async () => {
    const fetchMock = installFakeBackend({ signedInAs: "admin" });
    const user = userEvent.setup();
    openGuidelines();
    const generations = () => fetchMock.mock.calls.filter(([url, init]) => String(url).endsWith("/answer-cards") && init?.method === "POST").length;

    const name = await within(await screen.findByRole("table", { name: "Criteria" })).findByLabelText("Criterion 1 name");
    await user.type(name, " (edited)");
    await user.click(screen.getByRole("button", { name: "Generate a new card" }));
    expect(screen.getByRole("alertdialog", { name: "Replace answer card" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Keep my card" }));
    expect(within(criteria()).getByLabelText("Criterion 1 name")).toHaveValue("Bright natural light (edited)");
    expect(generations()).toBe(0);

    await user.click(screen.getByRole("button", { name: "Generate a new card" }));
    await user.click(screen.getByRole("button", { name: "Replace with a new card" }));
    await waitFor(() => expect(within(criteria()).getByLabelText("Criterion 1 name")).toHaveValue("Bright natural light"));
    expect(generations()).toBe(1);

    // The fresh card has no edits yet, so the next one starts straight away.
    await user.click(screen.getByRole("button", { name: "Generate a new card" }));
    expect(screen.queryByRole("alertdialog", { name: "Replace answer card" })).not.toBeInTheDocument();
    await waitFor(() => expect(generations()).toBe(2));
  });

  it("tests with the card in the editor, including unsaved edits", async () => {
    installFakeBackend({ signedInAs: "admin" });
    const user = userEvent.setup();
    openGuidelines();

    const name = await within(await screen.findByRole("table", { name: "Criteria" })).findByLabelText("Criterion 1 name");
    await user.clear(name);
    await user.type(name, "Soft daylight");
    await user.click(screen.getByRole("button", { name: "Test guideline" }));
    await user.upload(screen.getByLabelText(/Test image/), new File(["fake-image"], "scene.png", { type: "image/png" }));
    await user.click(screen.getByRole("button", { name: "Run test analysis" }));

    const scores = await screen.findByRole("list", { name: "Guideline scores" });
    expect(scores).toHaveTextContent("Soft daylight");
    expect(scores).not.toHaveTextContent("Bright natural light");
  });

  it("disables Test guideline until the card is up to date and finished", async () => {
    installFakeBackend({ signedInAs: "admin", guidelineVersions: [noCard] });
    const user = userEvent.setup();
    openGuidelines();

    const editor = await screen.findByRole("textbox", { name: "Guideline (Markdown)" });
    const test = screen.getByRole("button", { name: "Test guideline" });
    expect(test).toBeDisabled();
    expect(screen.getByText("Generate an answer card before saving or testing.")).toBeInTheDocument();

    await generateCard(user);
    expect(test).toBeEnabled();

    await user.click(screen.getByRole("button", { name: "Add criterion" }));
    expect(test).toBeDisabled();
    expect(screen.getByText("Finish the answer card before saving or testing.")).toBeInTheDocument();
    await user.click(within(criteria()).getByRole("button", { name: "Remove criterion 3" }));
    await user.click(within(criteria()).getByRole("button", { name: "Confirm remove criterion 3" }));
    expect(test).toBeEnabled();

    await user.type(editor, "Avoid harsh shadows.");
    expect(test).toBeDisabled();
    expect(screen.getByText(SAVE_DISABLED_STALE)).toBeInTheDocument();
  });

  it("shows the card as read-only JSON that follows the form", async () => {
    installFakeBackend({ signedInAs: "admin" });
    const user = userEvent.setup();
    openGuidelines();

    const name = await within(await screen.findByRole("table", { name: "Criteria" })).findByLabelText("Criterion 1 name");
    await user.click(screen.getByText("Raw JSON"));
    expect(screen.queryByRole("textbox", { name: "Answer card JSON" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Apply JSON" })).not.toBeInTheDocument();

    await user.type(name, " (edited)");
    expect(screen.getByLabelText("Answer card JSON")).toHaveTextContent('"name": "Bright natural light (edited)"');
  });

  it("shows the server's problems when it refuses the card", async () => {
    const fetchMock = installFakeBackend({ signedInAs: "admin" });
    const real = fetchMock.getMockImplementation();
    fetchMock.mockImplementation((url, init) =>
      String(url).endsWith("/guidelines/versions") && init?.method === "POST"
        ? Promise.resolve(new Response(JSON.stringify({ error: {
          code: "INVALID_ANSWER_CARD", message: "The request was invalid.", request_id: "t",
          field_errors: [{ field: "answer_card", message: "fields/0: duplicate id" }],
        } }), { status: 422, headers: { "Content-Type": "application/json" } }))
        : real(url, init),
    );
    const user = userEvent.setup();
    openGuidelines();

    await user.click(await within(await screen.findByRole("table", { name: "Criteria" })).findByLabelText("Criterion 1 must pass"));
    await user.click(screen.getByRole("button", { name: "Save and use" }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("The server didn't accept the answer card");
    expect(alert).toHaveTextContent("fields/0: duplicate id");
    expect(within(history()).queryByRole("button", { name: /Version 2/ })).not.toBeInTheDocument();
  });

  it("discards card edits together with text edits", async () => {
    installFakeBackend({ signedInAs: "admin" });
    const user = userEvent.setup();
    openGuidelines();

    const name = await within(await screen.findByRole("table", { name: "Criteria" })).findByLabelText("Criterion 1 name");
    await user.type(name, " (edited)");
    await user.click(screen.getByRole("button", { name: "Discard changes" }));

    expect(within(criteria()).getByLabelText("Criterion 1 name")).toHaveValue("Bright natural light");
    expect(screen.getByRole("button", { name: "Save and use" })).toBeDisabled();
  });
});

describe("guideline template", () => {
  it("fills an empty editor straight away and offers writing guidance", async () => {
    installFakeBackend({ signedInAs: "admin", guidelineVersions: [] });
    const user = userEvent.setup();
    openGuidelines();

    const editor = await screen.findByRole("textbox", { name: "Guideline (Markdown)" });
    expect(screen.getByText("How to write a guideline that makes a good answer card")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Insert template" }));
    expect(editor).toHaveValue(GUIDELINE_TEMPLATE);
    expect(screen.getByRole("status")).toHaveTextContent("Inserted the template");
  });

  it("asks before the template replaces existing text", async () => {
    installFakeBackend({ signedInAs: "admin" });
    const user = userEvent.setup();
    openGuidelines();

    const editor = await screen.findByRole("textbox", { name: "Guideline (Markdown)" });
    await user.click(screen.getByRole("button", { name: "Insert template" }));
    expect(screen.getByRole("alertdialog", { name: "Replace guideline text" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Keep my text" }));
    expect(editor).toHaveValue(GUIDELINE_V1.markdown);

    await user.click(screen.getByRole("button", { name: "Insert template" }));
    await user.click(screen.getByRole("button", { name: "Replace with template" }));
    expect(editor).toHaveValue(GUIDELINE_TEMPLATE);
    // New text needs a new card.
    expect(screen.getByText(SAVE_DISABLED_STALE)).toBeInTheDocument();
  });
});

describe("Markdown import and export", () => {
  // Catch downloads: remember each file's name and text instead of saving it.
  function captureDownloads() {
    const downloads = [];
    const blobs = new Map();
    const original = { create: URL.createObjectURL, revoke: URL.revokeObjectURL };
    URL.createObjectURL = (blob) => {
      const url = `blob:test-${blobs.size}`;
      blobs.set(url, blob);
      return url;
    };
    URL.revokeObjectURL = () => {};
    onTestFinished(() => {
      URL.createObjectURL = original.create;
      URL.revokeObjectURL = original.revoke;
    });
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function () {
      downloads.push({ name: this.download, blob: blobs.get(this.href) });
    });
    return downloads;
  }

  const importInput = () => screen.getByLabelText("Import Markdown file");

  it("imports a Markdown file into the editor without saving it", async () => {
    installFakeBackend({ signedInAs: "admin" });
    const user = userEvent.setup();
    openGuidelines();

    const editor = await screen.findByRole("textbox", { name: "Guideline (Markdown)" });
    const file = new File(["# Imported guideline\n\nUse warm tones.\n"], "new-rules.md", { type: "text/markdown" });
    await user.upload(importInput(), file);

    await waitFor(() => expect(editor).toHaveValue("# Imported guideline\n\nUse warm tones.\n"));
    expect(screen.getByRole("status")).toHaveTextContent("Imported new-rules.md");
    expect(within(history()).queryByRole("button", { name: /Version 2/ })).not.toBeInTheDocument();
    // The old card belongs to the old text, so a new card is needed before saving.
    expect(screen.getByText(SAVE_DISABLED_STALE)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Save and use" })).toBeDisabled();
  });

  it("refuses files that are not Markdown and keeps the current text", async () => {
    installFakeBackend({ signedInAs: "admin" });
    const user = userEvent.setup({ applyAccept: false });
    openGuidelines();

    const editor = await screen.findByRole("textbox", { name: "Guideline (Markdown)" });
    await user.upload(importInput(), new File(["not text"], "photo.png", { type: "image/png" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Choose a Markdown file (.md).");
    expect(editor).toHaveValue(GUIDELINE_V1.markdown);
  });

  it("exports exactly what is in the editor", async () => {
    installFakeBackend({ signedInAs: "admin" });
    const downloads = captureDownloads();
    const user = userEvent.setup();
    openGuidelines();

    const editor = await screen.findByRole("textbox", { name: "Guideline (Markdown)" });
    await user.click(screen.getByRole("button", { name: "Export .md" }));
    await user.type(editor, "Draft line.");
    await user.click(screen.getByRole("button", { name: "Export .md" }));

    expect(downloads.map((d) => d.name)).toEqual(["brand-guideline-v1.md", "brand-guideline-draft.md"]);
    expect(await downloads[0].blob.text()).toBe(GUIDELINE_V1.markdown);
    expect(await downloads[1].blob.text()).toBe(`${GUIDELINE_V1.markdown}Draft line.`);
  });

  it("lets a regular user export the active guideline", async () => {
    installFakeBackend({ signedInAs: "user" });
    const downloads = captureDownloads();
    const user = userEvent.setup();
    openGuidelines();

    await user.click(await screen.findByRole("button", { name: "Export .md" }));

    expect(downloads).toHaveLength(1);
    expect(downloads[0].name).toBe("brand-guideline-v1.md");
    expect(await downloads[0].blob.text()).toBe(GUIDELINE_V1.markdown);
  });
});

describe("live preview", () => {
  it("updates next to the editor as the admin types", async () => {
    installFakeBackend({ signedInAs: "admin" });
    const user = userEvent.setup();
    openGuidelines();
    const editor = await screen.findByRole("textbox", { name: /Guideline \(Markdown\)/ });
    await user.clear(editor);
    await user.type(editor, "# Hello{Enter}{Enter}- **bold** <b>x</b>");
    const preview = screen.getByLabelText("Markdown preview");
    expect(within(preview).getByRole("heading", { name: "Hello" })).toBeInTheDocument();
    expect(preview.querySelector("li b").textContent).toBe("bold");
    expect(preview.querySelectorAll("b")).toHaveLength(1); // typed <b> is escaped, not rendered
  });
});
