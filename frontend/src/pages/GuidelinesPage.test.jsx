import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../App";
import { AuthProvider } from "../auth/AuthProvider";
import { GUIDELINE_V1, installFakeBackend } from "../test/fakeBackend";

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
    await user.click(screen.getByRole("button", { name: "Save and use" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Someone saved a newer version");
    expect(editor).toHaveValue(`${GUIDELINE_V1.markdown}My change.`);
  });
});