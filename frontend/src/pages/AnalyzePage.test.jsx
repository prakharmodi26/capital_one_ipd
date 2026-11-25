import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../App";
import { AuthProvider } from "../auth/AuthProvider";
import { installFakeBackend } from "../test/fakeBackend";

vi.mock("../analysisStatus", async (importOriginal) => ({ ...(await importOriginal()), RUN_POLL_MS: 10 }));

function renderApp(path) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <AuthProvider>
        <AppRoutes />
      </AuthProvider>
    </MemoryRouter>,
  );
}

const photo = (name = "dock.png", type = "image/png") => new File(["pixels"], name, { type });

async function uploadPhoto(user, { file = photo(), context } = {}) {
  await user.upload(await screen.findByLabelText(/^Photo/), file);
  if (context) await user.type(screen.getByLabelText(/^Context/), context);
  await user.click(screen.getByRole("button", { name: "Analyze" }));
}

/** Answers the first request matching `pattern` with a server error once the run has finished. */
function failOnceAfterFinish(fetchMock, runId, pattern) {
  const real = fetchMock.getMockImplementation();
  let failed = false;
  fetchMock.mockImplementation((url, init) => {
    if (failed || !pattern.test(url) || fetchMock.analysis.state.runs.get(runId).status !== "succeeded") return real(url, init);
    failed = true;
    return Promise.resolve(
      new Response(JSON.stringify({ error: { code: "SERVER_ERROR", message: "x", request_id: "t", field_errors: [] } }), {
        status: 500,
        headers: { "Content-Type": "application/json" },
      }),
    );
  });
}

afterEach(() => vi.unstubAllGlobals());

describe("Analyze image", () => {
  it("uploads a photo with context, watches it run and shows the validated result", async () => {
    const fetchMock = installFakeBackend({ signedInAs: "user" });
    const user = userEvent.setup();
    renderApp("/analyze");

    await uploadPhoto(user, { context: "Is it bright enough?" });

    expect(await screen.findByRole("heading", { name: "dock.png" })).toBeInTheDocument();
    const upload = fetchMock.mock.calls.find(([url, init]) => url === "/api/v1/submissions" && init.method === "POST");
    expect(upload[1].body.get("context")).toBe("Is it bright enough?");
    expect(upload[1].headers["X-CSRFToken"]).toBe("test-csrf-token");

    const summary = await screen.findByLabelText("Photo summary", {}, { timeout: 3000 });
    expect(within(summary).getByText("A harbor at dawn with two small boats.")).toBeInTheDocument();
    expect(within(summary).getByLabelText("Answer to your question")).toHaveTextContent("The light looks bright and even.");
    const criteria = within(screen.getByLabelText("Answers by criterion"));
    expect(criteria.getByText("Bright natural light")).toBeInTheDocument();
    expect(criteria.getByText("75 / 100")).toBeInTheDocument();
    expect(criteria.getByText("90%")).toBeInTheDocument();
    expect(criteria.getByText("Can't assess")).toBeInTheDocument();
    expect(screen.getByText(/Guideline version 1/)).toBeInTheDocument();
    expect(screen.getByLabelText("Attempts by try")).toBeInTheDocument();
  });

  it("shows where a run is while it works", async () => {
    installFakeBackend({ signedInAs: "user", analysis: { outcome: "processing" } });
    const user = userEvent.setup();
    renderApp("/analyze");

    await uploadPhoto(user);

    expect(await screen.findByText("Analyzing (try 1 of 3)")).toBeInTheDocument();
    expect(screen.queryByLabelText("Photo summary")).not.toBeInTheDocument();
  });

  it("explains a failure with its code and offers Retry, which runs the photo again", async () => {
    installFakeBackend({ signedInAs: "user", analysis: { outcome: "failed" } });
    const user = userEvent.setup();
    renderApp("/analyze");

    await uploadPhoto(user);

    const alert = await screen.findByRole("alert", {}, { timeout: 3000 });
    expect(alert).toHaveTextContent("The analysis service reported an error. (model_error)");
    await user.click(screen.getByRole("button", { name: "Retry" }));

    expect(await screen.findByLabelText("Photo summary", {}, { timeout: 3000 })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  });

  it("hides Retry from someone who is neither the uploader nor an admin", async () => {
    const fetchMock = installFakeBackend({ signedInAs: "user" });
    const failed = fetchMock.analysis.addSubmission({ name: "dark.png", status: "failed", error_code: "model_error" });
    renderApp(`/analyze/${failed.run_id}`);

    expect(await screen.findByRole("alert")).toHaveTextContent("model_error");
    expect(screen.getByText(/Only the person who uploaded this photo \(demo_admin\) or an admin can retry it/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  });

  it("lets an admin retry a photo someone else uploaded, and shows raw model replies to admins only", async () => {
    const fetchMock = installFakeBackend({ signedInAs: "admin" });
    const failed = fetchMock.analysis.addSubmission({ name: "dark.png", by: { id: "someone", username: "sam" }, status: "failed", error_code: "model_error" });
    renderApp(`/analyze/${failed.run_id}`);

    expect(await screen.findByRole("button", { name: "Retry" })).toBeInTheDocument();
    expect(await screen.findByText("Raw model replies for try 1")).toBeInTheDocument();
  });

  it("does not show raw model replies to a regular user", async () => {
    const fetchMock = installFakeBackend({ signedInAs: "user" });
    renderApp(`/analyze/${fetchMock.analysis.state.submissions[0].run_id}`);

    expect(await screen.findByLabelText("Attempts by try")).toBeInTheDocument();
    expect(screen.queryByText(/Raw model replies/)).not.toBeInTheDocument();
  });

  it("says how long to wait when the upload limit is reached", async () => {
    installFakeBackend({ signedInAs: "user", analysis: { uploadError: { status: 429, code: "RATE_LIMITED", retryAfter: 42 } } });
    const user = userEvent.setup();
    renderApp("/analyze");

    await uploadPhoto(user);

    expect(await screen.findByRole("alert")).toHaveTextContent("You are sending photos too quickly. Try again in 42 seconds.");
    expect(screen.getByRole("button", { name: "Analyze" })).toBeEnabled();
  });

  it.each([
    ["NO_ACTIVE_GUIDELINE", 409, /No guideline has been saved yet/],
    ["NO_ANSWER_CARD", 409, /has no answer card/],
    ["UNSUPPORTED_MEDIA_TYPE", 415, /valid JPEG or PNG/],
  ])("explains %s", async (code, status, message) => {
    installFakeBackend({ signedInAs: "user", analysis: { uploadError: { status, code } } });
    const user = userEvent.setup();
    renderApp("/analyze");

    await uploadPhoto(user);

    expect(await screen.findByRole("alert")).toHaveTextContent(message);
  });

  it("shows a notice when the active card cannot be scored yet", async () => {
    installFakeBackend({ signedInAs: "user", analysis: { uploadError: { status: 409, code: "MANUAL_CARD_SCORING_PENDING" } } });
    renderApp("/analyze");

    await uploadPhoto(userEvent.setup());

    expect(await screen.findByRole("status")).toHaveTextContent("Scoring with hand-made cards is coming next");
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("blocks a photo over 20 MB before sending it", async () => {
    const fetchMock = installFakeBackend({ signedInAs: "user" });
    const user = userEvent.setup();
    renderApp("/analyze");

    const huge = photo("huge.png");
    Object.defineProperty(huge, "size", { value: 21 * 1024 * 1024 });
    await user.upload(await screen.findByLabelText(/^Photo/), huge);

    expect(screen.getByText("Choose an image of at most 20 MB.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Analyze" })).toBeDisabled();
    await waitFor(() => expect(fetchMock.mock.calls.some(([url]) => url === "/api/v1/submissions")).toBe(false));
  });

  it("says so and offers Try again when the finished result cannot be read", async () => {
    const fetchMock = installFakeBackend({ signedInAs: "user" });
    const { run_id: runId } = fetchMock.analysis.addSubmission({ name: "dock.png", status: "queued" });
    failOnceAfterFinish(fetchMock, runId, new RegExp(`/analysis-runs/${runId}$`));
    const user = userEvent.setup();
    renderApp(`/analyze/${runId}`);

    expect(await screen.findByRole("alert", {}, { timeout: 3000 })).toHaveTextContent("We couldn't load all of this analysis.");
    expect(screen.queryByLabelText("Photo summary")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Try again" }));

    expect(await screen.findByLabelText("Photo summary")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("still shows the result, and offers Try again, when the attempts cannot be read", async () => {
    const fetchMock = installFakeBackend({ signedInAs: "user" });
    const { run_id: runId } = fetchMock.analysis.addSubmission({ name: "dock.png", status: "queued" });
    failOnceAfterFinish(fetchMock, runId, new RegExp(`/analysis-runs/${runId}/attempts`));
    const user = userEvent.setup();
    renderApp(`/analyze/${runId}`);

    expect(await screen.findByRole("alert", {}, { timeout: 3000 })).toHaveTextContent("We couldn't load all of this analysis.");
    expect(screen.getByLabelText("Photo summary")).toBeInTheDocument();
    expect(screen.queryByLabelText("Attempts by try")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Try again" }));

    expect(await screen.findByLabelText("Attempts by try")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("says when an analysis does not exist", async () => {
    installFakeBackend({ signedInAs: "user" });
    renderApp("/analyze/not-a-run");

    expect(await screen.findByRole("alert")).toHaveTextContent("We couldn't find this analysis.");
  });
});
