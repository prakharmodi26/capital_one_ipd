import { EditorView } from "@codemirror/view";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, beforeAll, beforeEach, describe, expect, it, onTestFinished, vi } from "vitest";
import { AppRoutes } from "../App";
import { AuthProvider } from "../auth/AuthProvider";
import { GUIDELINE_TEMPLATE } from "../guidelineTemplate";
import { CARD_VERSION, cardTiming } from "../rulesCard";
import { GUIDELINE_V1, installFakeBackend, makeCard } from "../test/fakeBackend";

function openGuidelines() {
  return render(
    <MemoryRouter initialEntries={["/guidelines"]}>
      <AuthProvider>
        <AppRoutes />
      </AuthProvider>
    </MemoryRouter>,
  );
}

// jsdom does not lay out contenteditable selection. Drive the actual CodeMirror document.
function codeView(editor) {
  return EditorView.findFromDOM(editor.closest(".cm-editor"));
}

function codeText(editor) {
  return codeView(editor).state.doc.toString();
}

function editCode(editor, text, { append = false } = {}) {
  const view = codeView(editor);
  act(() => view.dispatch({ changes: {
    from: append ? view.state.doc.length : 0, to: view.state.doc.length, insert: text,
  } }));
}

const history = () => screen.getByRole("list", { name: "Guideline versions" });
const rule = (number) => within(screen.getByRole("region", { name: `Rule ${number}` }));
const save = () => screen.getByRole("button", { name: "Save and use" });
const problems = () => screen.getByRole("alert", { name: "Rule problems" });
const fill = (number, label, value) => fireEvent.change(rule(number).getByLabelText(label), { target: { value } });
const jsonEditor = () => screen.getByRole("textbox", { name: "Rules JSON" });

/** The JSON body of the last guideline save the page sent. */
function lastSave(fetchMock) {
  const call = fetchMock.mock.calls.filter(([url, init]) => String(url).endsWith("/guidelines/versions") && init?.method === "POST").at(-1);
  return JSON.parse(call[1].body);
}

// Load the editor bundle before timing interactions with the page.
beforeAll(async () => {
  await import("./GuidelinesPage");
});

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
    expect(screen.getAllByText(/Shadows across faces are dark/).length).toBeGreaterThan(0);
    expect(within(history()).getByRole("button", { name: /Version 1/ })).toBeInTheDocument();
    expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Save and use" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Test guideline" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /draft rules/i })).not.toBeInTheDocument();
    expect(within(screen.getByRole("list", { name: "Rules" })).getByText("Bright natural light")).toBeInTheDocument();
    expect(screen.getByText("photos of people", { exact: false })).toBeInTheDocument();
    expect(screen.queryByText(/weight|must pass|mood/i)).not.toBeInTheDocument();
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
    expect(codeText(editor)).toBe(GUIDELINE_V1.markdown);
    expect(editor).toHaveAttribute("contenteditable", "true");
    expect(editor.closest(".cm-editor").querySelector(".cm-lineNumbers")).toHaveTextContent("1");
    expect(editor.querySelector(".cm-line span")).not.toBeNull();

    expect(save()).toBeDisabled();
    editCode(editor, "Avoid harsh shadows.", { append: true });
    await user.click(save());

    const newest = await within(history()).findByRole("button", { name: /Version 2/ });
    expect(newest).toHaveTextContent("Active");
    expect(within(history()).getByRole("button", { name: /Version 1/ })).not.toHaveTextContent("Active");
    expect(codeText(screen.getByRole("textbox", { name: "Guideline (Markdown)" }))).toBe(
      `${GUIDELINE_V1.markdown}Avoid harsh shadows.`,
    );

    await user.click(within(history()).getByRole("button", { name: /Version 1/ }));
    const oldView = await screen.findByRole("heading", { name: "Version 1" });
    expect(oldView.closest(".panel")).toHaveTextContent("The scene is bright and evenly lit.");
    expect(oldView.closest(".panel")).not.toHaveTextContent("Avoid harsh shadows.");
  });

  it("creates the first version when no guideline has been saved yet", async () => {
    installFakeBackend({ signedInAs: "admin", guidelineVersions: [] });
    const user = userEvent.setup();
    openGuidelines();

    const editor = await screen.findByRole("textbox", { name: "Guideline (Markdown)" });
    expect(codeText(editor)).toBe("");
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(screen.getByText("No versions saved yet.")).toBeInTheDocument();

    editCode(editor, "# First rules\n\n## Light\n- Meets: Daylight.\n- Misses: Flash.");
    await user.click(save());
    expect(problems()).toHaveTextContent("Add at least one rule.");
    await user.click(screen.getByRole("button", { name: "Build rules from guideline" }));
    await user.click(save());

    const first = await within(history()).findByRole("button", { name: /Version 1/ });
    expect(first).toHaveTextContent("Active");
    expect(screen.getByText("Started from version 1")).toBeInTheDocument();
    expect(codeText(screen.getByRole("textbox", { name: "Guideline (Markdown)" }))).toMatch(/^# First rules/);
  });

  it("does not allow saving when nothing changed", async () => {
    installFakeBackend({ signedInAs: "admin" });
    openGuidelines();

    await screen.findByRole("textbox", { name: "Guideline (Markdown)" });
    expect(save()).toBeDisabled();
    expect(screen.getByText("No changes yet.")).toBeInTheDocument();
  });

  it("discards unsaved edits", async () => {
    installFakeBackend({ signedInAs: "admin" });
    const user = userEvent.setup();
    openGuidelines();

    const editor = await screen.findByRole("textbox", { name: "Guideline (Markdown)" });
    editCode(editor, "temporary words", { append: true });
    await user.click(screen.getByRole("button", { name: "Discard changes" }));

    expect(codeText(screen.getByRole("textbox", { name: "Guideline (Markdown)" }))).toBe(GUIDELINE_V1.markdown);
  });

  it("keeps the edits and explains when someone saved a newer version first", async () => {
    // The page loads version 1 as active, but the server already has a version 2.
    const newer = { ...GUIDELINE_V1, id: "guideline-2", sequence: 2, is_active: false };
    installFakeBackend({ signedInAs: "admin", guidelineVersions: [newer, GUIDELINE_V1] });
    const user = userEvent.setup();
    openGuidelines();

    const editor = await screen.findByRole("textbox", { name: "Guideline (Markdown)" });
    editCode(editor, "My change.", { append: true });
    await user.click(save());

    expect(await screen.findByRole("alert")).toHaveTextContent("Someone saved a newer version");
    expect(codeText(editor)).toBe(`${GUIDELINE_V1.markdown}My change.`);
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
    expect(codeText(screen.getByRole("textbox", { name: "Guideline (Markdown)" }))).toBe(GUIDELINE_V1.markdown);
    expect(screen.queryByRole("button", { name: "Roll back to this version" })).not.toBeInTheDocument();

    // The newer version is still there and can be made active again.
    await user.click(within(history()).getByRole("button", { name: /Version 2/ }));
    expect(await screen.findByRole("button", { name: "Make this version active" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Second" })).toBeInTheDocument();
  });

  it("asks before a rollback throws away unsaved edits", async () => {
    installFakeBackend({ signedInAs: "admin", guidelineVersions: [v2, v1] });
    const user = userEvent.setup();
    openGuidelines();

    const editor = await screen.findByRole("textbox", { name: "Guideline (Markdown)" });
    editCode(editor, " My edit.", { append: true });
    await user.click(within(history()).getByRole("button", { name: /Version 1/ }));
    await user.click(screen.getByRole("button", { name: "Roll back to this version" }));

    // Nothing changes until the admin confirms.
    expect(screen.getByRole("alertdialog", { name: "Unsaved edits" })).toHaveTextContent("can't be recovered");
    expect(within(history()).getByRole("button", { name: /Version 2/ })).toHaveTextContent("Active");

    await user.click(screen.getByRole("button", { name: "Keep editing" }));
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
    expect(codeText(screen.getByRole("textbox", { name: "Guideline (Markdown)" }))).toBe("# Second My edit.");

    await user.click(screen.getByRole("button", { name: "Roll back to this version" }));
    await user.click(screen.getByRole("button", { name: "Discard edits and continue" }));
    await waitFor(() => expect(within(history()).getByRole("button", { name: /Version 1/ })).toHaveTextContent("Active"));
    expect(codeText(screen.getByRole("textbox", { name: "Guideline (Markdown)" }))).toBe(GUIDELINE_V1.markdown);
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
describe("rules", () => {
  it("creates, reorders and saves rules without Markdown, then keeps hidden ids across renames", async () => {
    const fetchMock = installFakeBackend({ signedInAs: "admin", guidelineVersions: [] });
    const user = userEvent.setup();
    const page = openGuidelines();

    await user.click(await screen.findByRole("button", { name: "Add rule" }));
    expect(rule(1).queryByRole("textbox", { name: "ID" })).not.toBeInTheDocument();
    fill(1, "Rule name", "Natural light");
    fireEvent.blur(rule(1).getByLabelText("Rule name"));
    fill(1, "Meets point 1", "Daylight across the scene.");
    fill(1, "Misses point 1", "Harsh flash.\nDark, murky corners.");
    fill(1, "Not a fault point 1", "Soft shadows.");
    expect(rule(1).getByLabelText("Applies to")).toHaveAccessibleDescription(/Leave empty for every photo/);

    await user.click(screen.getByRole("button", { name: "Add rule" }));
    fill(2, "Rule name", "Natural light");
    fireEvent.blur(rule(2).getByLabelText("Rule name"));
    fill(2, "Rule name", "Direction of gaze");
    fill(2, "Applies to", "portraits");
    fill(2, "Meets point 1", "A direct or off-camera gaze.");
    fill(2, "Misses point 1", "A blank stare.");
    fill(2, "Mixed point 1", "One person looks away awkwardly.");
    await user.click(rule(2).getByRole("button", { name: "Move rule 2 up" }));
    await user.click(screen.getByRole("button", { name: "Add rule" }));
    await user.click(rule(3).getByRole("button", { name: "Remove rule 3" }));

    await user.click(screen.getByRole("button", { name: "JSON" }));
    const gaze = { name: "Direction of gaze", applies_to: "portraits", meets: ["A direct or off-camera gaze."], misses: ["A blank stare."], mixed: ["One person looks away awkwardly."], not_a_fault: [] };
    const light = { name: "Natural light", applies_to: null, meets: ["Daylight across the scene."], misses: ["Harsh flash.", "Dark, murky corners."], mixed: [], not_a_fault: ["Soft shadows."] };
    expect(JSON.parse(codeText(jsonEditor()))).toEqual({ rules: [gaze, light] });
    await user.click(save());
    expect(await within(history()).findByRole("button", { name: /Version 1/ })).toHaveTextContent("Active");
    expect(lastSave(fetchMock)).toEqual({
      markdown: "", expected_sequence: 0, answer_card: {
        card_version: CARD_VERSION, rules: [{ id: "natural_light_2", ...gaze }, { id: "natural_light", ...light }],
      },
    });
    expect(fetchMock.mock.calls.some(([url]) => String(url).includes("/answer-cards"))).toBe(false);
    page.unmount();
    openGuidelines();
    await screen.findByRole("region", { name: "Rule 1" });
    expect(rule(1).getByLabelText("Rule name")).toHaveValue("Direction of gaze");
    expect(rule(2).getByLabelText("Misses point 1")).toHaveValue("Harsh flash.");
    expect(rule(2).getByLabelText("Misses point 2")).toHaveValue("Dark, murky corners.");

    await user.click(screen.getByRole("button", { name: "JSON" }));
    const renamed = { ...gaze, name: "Portrait gaze" };
    editCode(jsonEditor(), JSON.stringify({ rules: [light, renamed] }));
    await user.click(save());
    expect(await within(history()).findByRole("button", { name: /Version 2/ })).toHaveTextContent("Active");
    expect(lastSave(fetchMock).answer_card.rules).toEqual([
      { id: "natural_light", ...light }, { id: "natural_light_2", ...renamed },
    ]);
  });

  it("says which rule lacks a Meets or Misses line, in the form and in JSON", async () => {
    const fetchMock = installFakeBackend({ signedInAs: "admin", guidelineVersions: [] });
    const user = userEvent.setup();
    openGuidelines();

    await user.click(await screen.findByRole("button", { name: "Add rule" }));
    fill(1, "Rule name", "Daylight");
    fill(1, "Meets point 1", "Soft light.");
    await user.click(save());
    expect(problems()).toHaveTextContent('"Daylight" needs at least one Misses point.');
    expect(rule(1).getByText("Needs attention")).toBeInTheDocument();
    expect(rule(1).getByRole("list", { name: "Rule 1 problems" })).toHaveTextContent('"Daylight" needs at least one Misses point.');

    await user.click(screen.getByRole("button", { name: "JSON" }));
    editCode(jsonEditor(), "{");
    expect(problems()).toHaveTextContent("Enter valid JSON.");
    expect(screen.getByRole("button", { name: "Form" })).toBeDisabled();

    const light = { name: "Daylight", applies_to: null, meets: ["Soft light."], misses: ["Flash."], mixed: [], not_a_fault: [] };
    const revise = (rules) => editCode(jsonEditor(), JSON.stringify({ rules }));
    revise([{ ...light, weight: "high" }]);
    expect(problems()).toHaveTextContent("Rule 1 needs name as text");
    revise([light, { ...light, name: "Color", meets: [] }]);
    expect(problems()).toHaveTextContent('"Color" needs at least one Meets point.');
    revise([light, { ...light, name: " daylight" }]);
    expect(problems()).toHaveTextContent('Give each rule its own name. Used more than once: "Daylight", "daylight".');
    await user.click(save());
    expect(fetchMock.mock.calls.some(([, init]) => init?.method === "POST")).toBe(false);

    revise([light]);
    expect(screen.queryByRole("alert", { name: "Rule problems" })).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Form" }));
    expect(rule(1).getByLabelText("Rule name")).toHaveValue("Daylight");
    expect(rule(1).getByLabelText("Misses point 1")).toHaveValue("Flash.");
  });

  it("builds rules from the guideline by plain code and reports text it cannot place", async () => {
    const fetchMock = installFakeBackend({ signedInAs: "admin", guidelineVersions: [] });
    const user = userEvent.setup();
    openGuidelines();

    const editor = await screen.findByRole("textbox", { name: "Guideline (Markdown)" });
    editCode(editor, [
      "# Brand photography rules",
      "An opening note.",
      "## Even light",
      "- Meets: Bright light across the scene.",
      "- Misses: Harsh contrast.",
      "- Not a fault: Soft shadows.",
      "- An unlabelled bullet.",
      "## Product shots",
      "Applies to: photos that show a card",
      "Applies to: a second line",
      "- Misses: The card lies among clutter.",
      "## About our photography",
      "We love light.",
    ].join("\n"));

    await user.click(screen.getByRole("button", { name: "Build rules from guideline" }));
    expect(rule(1).getByLabelText("Rule name")).toHaveValue("Even light");
    expect(rule(1).getByLabelText("Applies to")).toHaveValue("");
    expect(rule(1).getByLabelText("Misses point 1")).toHaveValue("Harsh contrast.");
    expect(rule(1).getByLabelText("Not a fault point 1")).toHaveValue("Soft shadows.");
    expect(rule(2).getByLabelText("Applies to")).toHaveValue("photos that show a card");
    expect(screen.queryByRole("region", { name: "Rule 3" })).not.toBeInTheDocument();
    const report = screen.getByText("Guideline text that could not be placed").closest('[role="status"]');
    expect(report).toHaveTextContent("An opening note.");
    expect(report).toHaveTextContent("An unlabelled bullet.");
    expect(report).toHaveTextContent("Applies to: a second line");
    expect(report).toHaveTextContent("## About our photography");
    expect(fetchMock.mock.calls.some(([, init]) => init?.method === "POST")).toBe(false);

    // The second rule has no Meets line: saving says so.
    await user.click(save());
    expect(problems()).toHaveTextContent('"Product shots" needs at least one Meets point.');
  });

  it("asks before building replaces rules, and collapses long rule lists", async () => {
    installFakeBackend({ signedInAs: "admin" });
    const user = userEvent.setup();
    openGuidelines();

    await screen.findByRole("region", { name: "Rule 1" });
    expect(rule(1).getByLabelText("Rule name")).toBeVisible(); // two rules start open
    editCode(screen.getByRole("textbox", { name: "Guideline (Markdown)" }), GUIDELINE_TEMPLATE);
    await user.click(screen.getByRole("button", { name: "Build rules from guideline" }));
    expect(screen.getByRole("alertdialog", { name: "Replace rules" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Replace rules" }));

    expect(screen.getAllByRole("region", { name: /^Rule \d$/ })).toHaveLength(3);
    expect(rule(1).getByRole("button", { name: /Bright, natural light/ })).toHaveAttribute("aria-expanded", "true");
  });

  it("drafts rules with AI as a secondary path and fills the same editor", async () => {
    installFakeBackend({ signedInAs: "admin", guidelineVersions: [] });
    const user = userEvent.setup();
    openGuidelines();

    editCode(await screen.findByRole("textbox", { name: "Guideline (Markdown)" }), "Prefer bright, natural light. Keep people relaxed.");
    await user.click(screen.getByRole("button", { name: "draft rules from the guideline with AI" }));
    await screen.findByRole("region", { name: "Rule 2" });
    expect(rule(2).getByLabelText("Applies to")).toHaveValue("photos of people");
    expect(rule(1).getByLabelText("Misses point 1")).toHaveValue("Shadows across faces are dark and hard-edged.");
    expect(screen.queryByText(/weight|must pass|mood|score/i)).not.toBeInTheDocument();
  });

  it("explains a failed AI draft", async () => {
    installFakeBackend({
      signedInAs: "admin", guidelineVersions: [],
      cardGeneration: { runningChecks: 0, error: { code: "invalid_card", message: "The model did not produce a valid answer card. Please try again.", problems: ["rules/1/misses: [] should be non-empty"] } },
    });
    const user = userEvent.setup();
    openGuidelines();

    editCode(await screen.findByRole("textbox", { name: "Guideline (Markdown)" }), "Some guideline.");
    await user.click(screen.getByRole("button", { name: "draft rules from the guideline with AI" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("rules/1/misses");
    expect(screen.queryByRole("region", { name: "Rule 1" })).not.toBeInTheDocument();
  });

  it("tests with the rules in the editor, including unsaved edits", async () => {
    const fetchMock = installFakeBackend({ signedInAs: "admin" });
    const user = userEvent.setup();
    openGuidelines();

    await screen.findByRole("region", { name: "Rule 1" });
    fill(1, "Rule name", "Bright daylight");
    await user.click(screen.getByRole("button", { name: "Test guideline" }));
    await user.upload(screen.getByLabelText(/Test image/), new File(["x"], "t.png", { type: "image/png" }));
    await user.click(screen.getByRole("button", { name: "Run test analysis" }));
    await screen.findByRole("heading", { name: "Temporary analysis result" });
    const call = fetchMock.mock.calls.find(([url]) => String(url).endsWith("/guidelines/tests"));
    const sent = JSON.parse(call[1].body.get("answer_card"));
    expect(sent.rules.map((r) => r.name)).toEqual(["Bright daylight", "Relaxed people"]);
    expect(sent.rules[0].id).toBe("bright_natural_light"); // the hidden id is kept on rename
    expect(screen.getByRole("region", { name: "Mixed (2)" })).toBeInTheDocument();
  });

  it("disables Test guideline until the rules are valid", async () => {
    installFakeBackend({ signedInAs: "admin" });
    openGuidelines();

    await screen.findByRole("region", { name: "Rule 1" });
    expect(screen.getByRole("button", { name: "Test guideline" })).toBeEnabled();
    fill(1, "Meets point 1", "");
    expect(screen.getByRole("button", { name: "Test guideline" })).toBeDisabled();
  });

  it("explains rules in an older format and shows them as read-only history", async () => {
    const older = { ...GUIDELINE_V1, answer_card: { card_version: "card-meta-2", fields: [] } };
    installFakeBackend({ signedInAs: "admin", guidelineVersions: [older] });
    openGuidelines();

    expect(await screen.findByText(/This version's rules are in an older format and can't be used/)).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Rule 1" })).not.toBeInTheDocument();
  });

  it("discards rule edits together with text edits", async () => {
    installFakeBackend({ signedInAs: "admin" });
    const user = userEvent.setup();
    openGuidelines();

    await screen.findByRole("region", { name: "Rule 1" });
    fill(1, "Rule name", "Changed");
    expect(save()).toBeEnabled();
    await user.click(screen.getByRole("button", { name: "Discard changes" }));
    expect(rule(1).getByLabelText("Rule name")).toHaveValue(makeCard().rules[0].name);
    expect(save()).toBeDisabled();
  });
});

describe("guideline template", () => {
  it("inserts the final Markdown template and offers no separate format guide", async () => {
    installFakeBackend({ signedInAs: "admin", guidelineVersions: [] });
    const user = userEvent.setup();
    openGuidelines();

    const editor = await screen.findByRole("textbox", { name: "Guideline (Markdown)" });
    expect(screen.queryByRole("button", { name: "Format guide" })).not.toBeInTheDocument();
    expect(codeText(editor)).toBe("");
    await user.click(screen.getByRole("button", { name: "Start from template" }));
    expect(codeText(screen.getByRole("textbox", { name: "Guideline (Markdown)" }))).toBe(GUIDELINE_TEMPLATE);
    const markdown = codeText(screen.getByRole("textbox", { name: "Guideline (Markdown)" }));
    expect(markdown).toContain("# [Brand] photography rules\n\n## Bright, natural light\nApplies to: every photo\n- Meets: ");
    expect(markdown).toContain("## [Rule name]\nApplies to: [every photo, or the kind of photo this rule judges]\n- Meets: ");
    expect(markdown).toMatch(/- Misses: .*\n- Mixed: .*\n- Not a fault: /);
    expect(markdown).not.toMatch(/About our photography|Not scored|Weight|Must-pass|rule_id/);
    expect(screen.getByRole("status")).toHaveTextContent("Inserted the template");
  });

  it("asks before the template replaces existing text", async () => {
    installFakeBackend({ signedInAs: "admin" });
    const user = userEvent.setup();
    openGuidelines();

    const editor = await screen.findByRole("textbox", { name: "Guideline (Markdown)" });
    await user.click(screen.getByRole("button", { name: "Start from template" }));
    expect(screen.getByRole("alertdialog", { name: "Replace guideline text" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Keep my text" }));
    expect(codeText(editor)).toBe(GUIDELINE_V1.markdown);

    await user.click(screen.getByRole("button", { name: "Start from template" }));
    await user.click(screen.getByRole("button", { name: "Replace with template" }));
    expect(codeText(screen.getByRole("textbox", { name: "Guideline (Markdown)" }))).toBe(GUIDELINE_TEMPLATE);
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

    await screen.findByRole("textbox", { name: "Guideline (Markdown)" });
    const file = new File(["# Imported guideline\n\nUse warm tones.\n"], "new-rules.md", { type: "text/markdown" });
    await user.upload(importInput(), file);
    await user.click(await screen.findByRole("button", { name: "Replace with the file" }));

    await waitFor(() => expect(codeText(screen.getByRole("textbox", { name: "Guideline (Markdown)" }))).toBe("# Imported guideline\n\nUse warm tones.\n"));
    expect(screen.getByRole("status")).toHaveTextContent("Imported new-rules.md");
    expect(within(history()).queryByRole("button", { name: /Version 2/ })).not.toBeInTheDocument();
  });

  it("asks before an imported file replaces the text in the editor", async () => {
    installFakeBackend({ signedInAs: "admin" });
    const user = userEvent.setup();
    openGuidelines();

    const editor = await screen.findByRole("textbox", { name: "Guideline (Markdown)" });
    editCode(editor, "My unsaved words.");
    await user.upload(importInput(), new File(["# Imported\n"], "other.md", { type: "text/markdown" }));
    expect(await screen.findByRole("alertdialog", { name: "Replace guideline text" })).toHaveTextContent("other.md replaces the text");
    await user.click(screen.getByRole("button", { name: "Keep my text" }));
    expect(codeText(editor)).toBe("My unsaved words.");

    await user.upload(importInput(), new File(["# Imported\n"], "other.md", { type: "text/markdown" }));
    await user.click(await screen.findByRole("button", { name: "Replace with the file" }));
    expect(codeText(screen.getByRole("textbox", { name: "Guideline (Markdown)" }))).toBe("# Imported\n");
  });

  it("refuses files that are not Markdown and keeps the current text", async () => {
    installFakeBackend({ signedInAs: "admin" });
    const user = userEvent.setup({ applyAccept: false });
    openGuidelines();

    const editor = await screen.findByRole("textbox", { name: "Guideline (Markdown)" });
    await user.upload(importInput(), new File(["not text"], "photo.png", { type: "image/png" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Choose a Markdown file (.md).");
    expect(codeText(editor)).toBe(GUIDELINE_V1.markdown);
  });

  it("exports exactly what is in the editor", async () => {
    installFakeBackend({ signedInAs: "admin" });
    const downloads = captureDownloads();
    const user = userEvent.setup();
    openGuidelines();

    const editor = await screen.findByRole("textbox", { name: "Guideline (Markdown)" });
    await user.click(screen.getByRole("button", { name: "Export .md" }));
    editCode(editor, "Draft line.", { append: true });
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
    openGuidelines();
    const editor = await screen.findByRole("textbox", { name: /Guideline \(Markdown\)/ });
    editCode(editor, "# Hello\n\n- **bold** <b>x</b>");
    const preview = screen.getByLabelText("Markdown preview");
    expect(within(preview).getByRole("heading", { name: "Hello" })).toBeInTheDocument();
    expect(preview.querySelector("li b").textContent).toBe("bold");
    expect(preview.querySelectorAll("b")).toHaveLength(1); // typed <b> is escaped, not rendered
  });
});
