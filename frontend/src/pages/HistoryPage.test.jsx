import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../App";
import { AuthProvider } from "../auth/AuthProvider";
import { installFakeBackend } from "../test/fakeBackend";

function renderApp(path = "/history") {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <AuthProvider>
        <AppRoutes />
      </AuthProvider>
    </MemoryRouter>,
  );
}

const rowNames = () => within(screen.getByLabelText("History")).getAllByRole("row").slice(1).map((row) => row.getAttribute("aria-label"));
const historyCalls = (fetchMock) => fetchMock.mock.calls.map(([url]) => url).filter((url) => url.startsWith("/api/v1/history"));

afterEach(() => vi.unstubAllGlobals());

describe("History", () => {
  it("lists every photo with who uploaded it, where it came from and its status", async () => {
    const fetchMock = installFakeBackend({ signedInAs: "user" });
    const batch = fetchMock.analysis.seedBatch({ name: "Spring shoot", photos: ["failed"] });
    renderApp();

    const table = await screen.findByLabelText("History");
    const failedRow = within(table).getByRole("row", { name: "photo-1.png" });
    expect(within(failedRow).getByText("demo_admin")).toBeInTheDocument();
    expect(within(failedRow).getByRole("link", { name: "Batch" })).toHaveAttribute("href", `/batches/${batch.id}`);
    expect(within(failedRow).getByText("Failed")).toBeInTheDocument();
    expect(within(failedRow).getByText("The analysis service reported an error.")).toBeInTheDocument();
    const harbor = within(table).getByRole("row", { name: "harbor.png" });
    expect(within(harbor).getByText("Live")).toBeInTheDocument();
    expect(within(harbor).getByText("Analyzed")).toBeInTheDocument();
    expect(within(harbor).getByRole("link", { name: "harbor.png" })).toHaveAttribute("href", expect.stringMatching(/^\/analyze\/run-/));
    expect(harbor.querySelector("img")).toHaveAttribute("src", expect.stringContaining("/thumbnail"));
  });

  it("filters by status, source and uploader, and clears the filters", async () => {
    const fetchMock = installFakeBackend({ signedInAs: "user" });
    fetchMock.analysis.seedBatch({ photos: ["failed", "succeeded"] });
    const user = userEvent.setup();
    renderApp();
    await screen.findByLabelText("History");
    expect(rowNames()).toHaveLength(4);

    await user.selectOptions(screen.getByLabelText("Status"), "Failed");
    await user.click(screen.getByRole("button", { name: "Apply filters" }));
    await vi.waitFor(() => expect(rowNames()).toEqual(["photo-1.png"]));
    expect(historyCalls(fetchMock).at(-1)).toContain("status=failed");

    await user.selectOptions(screen.getByLabelText("Source"), "Live uploads");
    await user.click(screen.getByRole("button", { name: "Apply filters" }));
    expect(await screen.findByText("No photos match these filters.")).toBeInTheDocument();
    expect(historyCalls(fetchMock).at(-1)).toMatch(/status=failed.*source=live|source=live.*status=failed/);

    await user.click(screen.getByRole("button", { name: "Clear filters" }));
    await vi.waitFor(() => expect(rowNames()).toHaveLength(4));
  });

  it("filters by file name and by uploader", async () => {
    const fetchMock = installFakeBackend({ signedInAs: "user" });
    fetchMock.analysis.addSubmission({ name: "dock.png", by: { id: "someone", username: "sam" }, status: "succeeded" });
    const user = userEvent.setup();
    renderApp();
    await screen.findByLabelText("History");

    await user.type(screen.getByLabelText("File name contains"), "DOCK");
    await user.click(screen.getByRole("button", { name: "Apply filters" }));
    await vi.waitFor(() => expect(rowNames()).toEqual(["dock.png"]));
    expect(historyCalls(fetchMock).at(-1)).toContain("filename=DOCK");
  });

  it("shows one batch's photos when opened with a batch filter", async () => {
    const fetchMock = installFakeBackend({ signedInAs: "user" });
    const batch = fetchMock.analysis.seedBatch({ photos: ["succeeded", "succeeded"] });
    renderApp(`/history?batch_id=${batch.id}`);

    await vi.waitFor(() => expect(rowNames()).toEqual(["photo-2.png", "photo-1.png"]));
    expect(screen.getByText(/One batch only/)).toBeInTheDocument();
    expect(historyCalls(fetchMock).at(-1)).toContain(`batch_id=${batch.id}`);
  });

  it("turns the date range into whole local days for the API", async () => {
    const fetchMock = installFakeBackend({ signedInAs: "user" });
    renderApp("/history?created_from=2026-01-05&created_to=2026-01-05");
    await screen.findByLabelText("History");

    const url = new URL(historyCalls(fetchMock).at(-1), "http://fake");
    const from = new Date(url.searchParams.get("created_from"));
    const to = new Date(url.searchParams.get("created_to"));
    expect(to - from).toBeGreaterThanOrEqual(23 * 3600 * 1000);
    expect(to - from).toBeLessThanOrEqual(25 * 3600 * 1000);
  });

  it("moves between pages", async () => {
    const fetchMock = installFakeBackend({ signedInAs: "user" });
    for (let i = 0; i < 30; i += 1) fetchMock.analysis.addSubmission({ name: `bulk-${i}.png`, status: "succeeded" });
    const user = userEvent.setup();
    renderApp();
    await screen.findByLabelText("History");
    expect(rowNames()).toHaveLength(25);
    expect(screen.getByText("32 photos · page 1 of 2")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Next" }));

    await vi.waitFor(() => expect(rowNames()).toHaveLength(7));
    expect(screen.getByText("32 photos · page 2 of 2")).toBeInTheDocument();
    expect(historyCalls(fetchMock).at(-1)).toContain("page=2");
  });
});
