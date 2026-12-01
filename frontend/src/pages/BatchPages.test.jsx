import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../App";
import { AuthProvider } from "../auth/AuthProvider";
import { installFakeBackend } from "../test/fakeBackend";

vi.mock("../analysisStatus", async (importOriginal) => ({ ...(await importOriginal()), BATCH_POLL_MS: 20, RUN_POLL_MS: 10 }));

function renderApp(path) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <AuthProvider>
        <AppRoutes />
      </AuthProvider>
    </MemoryRouter>,
  );
}

const png = (name) => new File(["pixels"], name, { type: "image/png" });
const photoRows = () => within(screen.getByLabelText("Photos in this batch")).getAllByRole("row").slice(1);
const photoInput = () => screen.getByLabelText(/^Photos \(/);
const uploadRow = (name) => within(screen.getByLabelText("Upload progress")).getByText(name).closest("li");

afterEach(() => vi.unstubAllGlobals());

describe("Bulk analysis list", () => {
  it("lists batches with their progress and filters them by status", async () => {
    const fetchMock = installFakeBackend({ signedInAs: "user" });
    fetchMock.analysis.seedBatch({ name: "Spring shoot", photos: ["succeeded", "failed", "queued"] });
    fetchMock.analysis.seedBatch({ name: "Old batch", status: "completed", photos: ["succeeded"] });
    const user = userEvent.setup();
    renderApp("/batches");

    const spring = await screen.findByRole("row", { name: "Spring shoot" });
    expect(within(spring).getByText("1 of 3 analyzed, 1 failed")).toBeInTheDocument();
    expect(within(spring).getByText("Processing")).toBeInTheDocument();
    expect(within(spring).getByRole("link", { name: "Spring shoot" })).toHaveAttribute("href", expect.stringMatching(/^\/batches\/batch-/));

    await user.selectOptions(screen.getByRole("combobox"), "Completed");

    await waitFor(() => expect(screen.queryByRole("row", { name: "Spring shoot" })).not.toBeInTheDocument());
    expect(screen.getByRole("row", { name: "Old batch" })).toBeInTheDocument();
  });

  it("creates a draft batch and opens it", async () => {
    installFakeBackend({ signedInAs: "user" });
    const user = userEvent.setup();
    renderApp("/batches");

    await user.type(await screen.findByLabelText(/^Batch name/), "Autumn campaign");
    await user.click(screen.getByRole("button", { name: "Create batch" }));

    expect(await screen.findByRole("heading", { name: "Autumn campaign" })).toBeInTheDocument();
    expect(screen.getByText("Draft")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Start analysis" })).toBeDisabled();
  });
});

describe("a draft batch", () => {
  async function openDraft(user, options) {
    const fetchMock = installFakeBackend({ signedInAs: "user", ...options });
    renderApp("/batches");
    await user.click(await screen.findByRole("button", { name: "Create batch" }));
    await screen.findByRole("heading", { name: "Add photos" });
    return fetchMock;
  }

  it("takes photos one request each, records a bad file as rejected, then starts with context", async () => {
    // The picker's accept list would keep the text file out; a real person can still force one in.
    const user = userEvent.setup({ applyAccept: false });
    const fetchMock = await openDraft(user);

    await user.upload(screen.getByLabelText(/^Photos/), [png("a.png"), png("b.png"), new File(["text"], "notes.txt", { type: "text/plain" })]);

    const uploads = await screen.findByLabelText("Upload progress");
    await waitFor(() => expect(within(uploads).getAllByText(/Accepted|Rejected/)).toHaveLength(3));
    expect(within(uploads).getByText("The file could not be read as an image.")).toBeInTheDocument();
    expect(fetchMock.mock.calls.filter(([url, init]) => url.endsWith("/uploads") && init.method === "POST")).toHaveLength(3);
    await waitFor(() => expect(photoRows()).toHaveLength(3));
    expect(screen.getByText("2 accepted · 1 rejected")).toBeInTheDocument();
    expect(within(photoRows()[2]).getByText("Rejected")).toBeInTheDocument();

    await user.type(screen.getByLabelText(/^Context for every photo/), "Spring look");
    await user.click(screen.getByRole("button", { name: "Start analysis" }));

    expect(await screen.findByLabelText("Progress")).toHaveTextContent("0 of 2 analyzed, 1 rejected");
    const start = fetchMock.mock.calls.find(([url]) => url.endsWith("/start"));
    expect(JSON.parse(start[1].body)).toEqual({ context: "Spring look" });
    expect(screen.getByText("Spring look")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Start analysis" })).not.toBeInTheDocument();
    expect(screen.getByText("The batch has started.")).toBeInTheDocument();

    // Once every photo is done, "has started" is out of date and goes away.
    for (const run of fetchMock.analysis.state.runs.values()) if (run.status === "queued") run.status = "succeeded";
    await waitFor(() => expect(screen.getByText("Completed")).toBeInTheDocument(), { timeout: 4000 });
    expect(screen.queryByText("The batch has started.")).not.toBeInTheDocument();
  });

  it("waits out an upload rate limit by itself and carries on", async () => {
    const user = userEvent.setup();
    const fetchMock = await openDraft(user);
    fetchMock.analysis.state.uploadError = { status: 429, code: "RATE_LIMITED", retryAfter: 0, once: true };

    await user.upload(screen.getByLabelText(/^Photos/), png("slow.png"));

    expect(await screen.findByText(/You are sending photos too quickly/)).toBeInTheDocument();
    const uploads = screen.getByLabelText("Upload progress");
    expect(await within(uploads).findByText("Accepted")).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByText(/You are sending photos too quickly/)).not.toBeInTheDocument());
  });

  it("keeps Start off until every chosen photo has been sent, so none are left out", async () => {
    const user = userEvent.setup();
    const fetchMock = await openDraft(user);
    await user.upload(photoInput(), png("first.png"));
    await screen.findByText("1 accepted · 0 rejected");
    expect(screen.getByRole("button", { name: "Start analysis" })).toBeEnabled();

    const release = fetchMock.analysis.holdUploads();
    await user.upload(photoInput(), [png("second.png"), png("third.png")]);

    await waitFor(() => expect(screen.getByRole("button", { name: "Start analysis" })).toBeDisabled());
    expect(screen.getByText("Wait for the uploads to finish.")).toBeInTheDocument();
    release();

    await screen.findByText("3 accepted · 0 rejected");
    await user.click(screen.getByRole("button", { name: "Start analysis" }));
    expect(await screen.findByLabelText("Progress")).toHaveTextContent("0 of 3 analyzed");
  });

  it("sends at most 4 photos at a time, counting every selection together", async () => {
    const user = userEvent.setup();
    const fetchMock = await openDraft(user);
    const sent = () => fetchMock.mock.calls.filter(([url, init]) => url.endsWith("/uploads") && init.method === "POST");
    const release = fetchMock.analysis.holdUploads();

    await user.upload(photoInput(), [png("a.png"), png("b.png"), png("c.png")]);
    await user.upload(photoInput(), [png("d.png"), png("e.png"), png("f.png")]);

    const uploads = screen.getByLabelText("Upload progress");
    await waitFor(() => expect(within(uploads).getAllByText("Uploading")).toHaveLength(4));
    expect(within(uploads).getAllByText("Waiting")).toHaveLength(2);
    expect(sent()).toHaveLength(4);
    release();

    await waitFor(() => expect(within(uploads).getAllByText("Accepted")).toHaveLength(6));
    expect(sent()).toHaveLength(6);
  });

  it("keeps the rate-limit notice up while a photo from an earlier selection still waits", async () => {
    const user = userEvent.setup();
    const fetchMock = await openDraft(user);
    const release = fetchMock.analysis.holdUploads();
    await user.upload(photoInput(), png("first.png"));
    await user.upload(photoInput(), png("second.png"));
    // The first held upload is refused with a one-second wait; the second goes through.
    fetchMock.analysis.state.uploadError = { status: 429, code: "RATE_LIMITED", retryAfter: 1, once: true };
    release();

    await waitFor(() => expect(uploadRow("second.png")).toHaveTextContent("Accepted"));
    expect(uploadRow("first.png")).toHaveTextContent("Paused for 1 s");
    expect(screen.getByText(/You are sending photos too quickly/)).toBeInTheDocument();

    await waitFor(() => expect(uploadRow("first.png")).toHaveTextContent("Accepted"), { timeout: 3000 });
    await waitFor(() => expect(screen.queryByText(/You are sending photos too quickly/)).not.toBeInTheDocument());
  });

  it("explains a refusal other than the rate limit", async () => {
    const user = userEvent.setup();
    const fetchMock = await openDraft(user);
    fetchMock.analysis.state.uploadError = { status: 409, code: "BATCH_FULL" };

    await user.upload(screen.getByLabelText(/^Photos/), png("late.png"));

    const uploads = screen.getByLabelText("Upload progress");
    expect(await within(uploads).findByText("Failed")).toBeInTheDocument();
    expect(within(uploads).getByText(/This batch is full/)).toBeInTheDocument();
  });
});

describe("a started batch", () => {
  it("shows progress that follows the photos until the batch completes", async () => {
    const fetchMock = installFakeBackend({ signedInAs: "user" });
    const batch = fetchMock.analysis.seedBatch({ photos: ["queued", "queued"] });
    renderApp(`/batches/${batch.id}`);

    const progress = await screen.findByLabelText("Progress");
    expect(progress).toHaveTextContent("0 of 2 analyzed");
    expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "0");
    // Reading each photo's status (as opening its page does) lets the fake finish it.
    for (const run of fetchMock.analysis.state.runs.values()) if (run.status === "queued") run.status = "succeeded";

    await waitFor(() => expect(screen.getByLabelText("Progress")).toHaveTextContent("2 of 2 analyzed"));
    expect(screen.getByText("Completed")).toBeInTheDocument();
    expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "100");
    expect(within(photoRows()[0]).getByRole("link", { name: "photo-1.png" })).toHaveAttribute("href", expect.stringMatching(/^\/analyze\/run-/));
  });

  it("tells people the model is down while photos wait", async () => {
    const fetchMock = installFakeBackend({ signedInAs: "user" });
    const batch = fetchMock.analysis.seedBatch({ photos: ["queued"], waitingForModel: true });
    renderApp(`/batches/${batch.id}`);

    expect(await screen.findByText(/The analysis model is not answering right now/)).toBeInTheDocument();
    expect(screen.getByText(/without using up their tries/)).toBeInTheDocument();
  });

  it("cancels after a second click and shows the photos as cancelled", async () => {
    const fetchMock = installFakeBackend({ signedInAs: "admin" });
    const batch = fetchMock.analysis.seedBatch({ photos: ["queued", "queued"] });
    const user = userEvent.setup();
    renderApp(`/batches/${batch.id}`);

    await user.click(await screen.findByRole("button", { name: "Cancel batch" }));
    expect(fetchMock.mock.calls.some(([url]) => url.endsWith("/cancel"))).toBe(false);
    await user.click(screen.getByRole("button", { name: "Confirm cancel" }));

    expect(await screen.findByText(/Waiting photos are cancelled/)).toBeInTheDocument();
    await waitFor(() => expect(screen.getByLabelText("Progress")).toHaveTextContent("2 cancelled"));
    expect(screen.queryByRole("button", { name: "Cancel batch" })).not.toBeInTheDocument();
  });

  it("retries every failed photo, or one photo by itself", async () => {
    const fetchMock = installFakeBackend({ signedInAs: "admin" });
    const batch = fetchMock.analysis.seedBatch({ status: "completed", photos: ["failed", "failed", "succeeded"] });
    const user = userEvent.setup();
    renderApp(`/batches/${batch.id}`);

    expect(await screen.findByLabelText("Progress")).toHaveTextContent("1 of 3 analyzed, 2 failed");
    const retryButtons = screen.getAllByRole("button", { name: "Retry" });
    expect(retryButtons).toHaveLength(2);

    await user.click(retryButtons[0]);
    expect(await screen.findByText("photo-1.png is queued to try again.")).toBeInTheDocument();
    expect(fetchMock.mock.calls.some(([url]) => /analysis-runs\/run-\d+\/retry$/.test(url))).toBe(true);

    await user.click(screen.getByRole("button", { name: "Retry failed photos" }));
    expect(await screen.findByText("Failed photos are queued to try again.")).toBeInTheDocument();
    expect(fetchMock.mock.calls.some(([url]) => url.endsWith("/retry-failures"))).toBe(true);
  });

  it("offers no actions to someone who did not create the batch", async () => {
    const fetchMock = installFakeBackend({ signedInAs: "user" });
    const batch = fetchMock.analysis.seedBatch({ photos: ["queued", "failed"] });
    renderApp(`/batches/${batch.id}`);

    expect(await screen.findByText(/Only the person who created this batch \(demo_admin\) or an admin/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Cancel batch" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Retry failed photos" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  });

  it("lets someone who did not create the batch open its photos in History", async () => {
    const fetchMock = installFakeBackend({ signedInAs: "user" });
    const batch = fetchMock.analysis.seedBatch({ photos: ["succeeded"] });
    const user = userEvent.setup();
    renderApp(`/batches/${batch.id}`);

    await user.click(await screen.findByRole("link", { name: "View in history" }));

    expect(await within(await screen.findByLabelText("History")).findByRole("row", { name: "photo-1.png" })).toBeInTheDocument();
    expect(screen.getByText(/One batch only/)).toBeInTheDocument();
  });

  it("gives an admin the actions on someone else's batch", async () => {
    const fetchMock = installFakeBackend({ signedInAs: "admin" });
    const batch = fetchMock.analysis.seedBatch({ by: { id: "someone", username: "sam" }, photos: ["queued", "failed"] });
    renderApp(`/batches/${batch.id}`);

    expect(await screen.findByRole("button", { name: "Cancel batch" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Retry failed photos" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Retry" })).toBeInTheDocument();
  });

  it("says when a batch does not exist", async () => {
    installFakeBackend({ signedInAs: "user" });
    renderApp("/batches/missing");

    expect(await screen.findByRole("alert")).toHaveTextContent("We couldn't find this batch.");
  });
});
