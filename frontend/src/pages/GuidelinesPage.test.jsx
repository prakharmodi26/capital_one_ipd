import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, onTestFinished, vi } from "vitest";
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
<<<<<<< HEAD
    expect(screen.queryByRole("button", { name: /Roll back|Make this version active/ })).not.toBeInTheDocument();
=======
    expect(screen.queryByRole("button", { name: "Test guideline" })).not.toBeInTheDocument();
>>>>>>> origin/main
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
    expect(screen.getByRole("button", { name: "Save and use" })).toBeEnabled();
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
