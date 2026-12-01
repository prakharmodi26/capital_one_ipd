// The analysis half of the fake backend: live uploads, runs, history and batches, as described in
// docs/API_CONTRACT.md. It keeps state, so a test can upload a photo, watch its status change and
// press Retry. `installFakeBackend` creates one and hands it to tests as `fetchMock.analysis`.

export const ADMIN_ID = "00000000-0000-4000-8000-0000000000a2";
const ADMIN = { id: ADMIN_ID, username: "demo_admin" };

/** The validated result of a succeeded run: the photo summary and one answer per rule of the card. */
export function makeResult(context) {
  return {
    result_version: "result-2",
    photo_summary: {
      content_description: "A harbor at dawn with two small boats.",
      vibe_and_mood: "Calm and quiet.",
      sentiment: { label: "positive", analysis: "The scene is peaceful." },
      mood_words: ["calm", "quiet"],
      response_to_user: context ? "The light looks bright and even." : null,
    },
    answers: [
      { id: "bright_natural_light", name: "Bright natural light", applies_to: null, level: "mixed", justification: "Sunlight falls on the water, but the boats are in hard shadow.", decided_by: "model" },
      { id: "relaxed_people", name: "Relaxed people", applies_to: "photos of people", level: "not_applicable", justification: null, decided_by: "picture_kind_check" },
      { id: "no_illustration", name: "No illustration on the photo", applies_to: null, level: "meets", justification: "No drawn graphics sit on the photo.", decided_by: "model" },
    ],
    file_facts: { format: "PNG", width: 896, height: 683, size_bytes: 800000, color_space: null, has_camera_data: false },
  };
}

const PROVENANCE = {
  guideline_version_id: "guideline-1", guideline_sequence: 1, guideline_content_hash: "0".repeat(64), answer_card_version: "card-meta-4",
  prompt_template_version: "rule-levels-1", output_schema_version: "result-2", image_prep_version: "prep-1", measurement_pack_version: null,
  model_requested: "fake-qwen", model_returned: "fake-qwen", request_params: {},
};

/**
 * Options for new uploads: `outcome` is what a new run ends as ("succeeded", "failed" or "processing" for one that never ends), `uploadError` makes
 * every upload answer with `{status, code, retryAfter}` instead. A retried run always succeeds.
 */
export function createFakeAnalysis({ json, error }, { outcome = "succeeded", uploadError = null } = {}) {
  const state = { outcome, uploadError, uploadGate: null, submissions: [], runs: new Map(), batches: [], counter: 0 };
  const nextId = (prefix) => `${prefix}-${++state.counter}`;

  function addRun(submission, { status, context = "", error_code = null } = {}) {
    const run = {
      id: nextId("run"), submission_id: submission.id, context, status, polls: 0, try_count: status === "queued" ? 0 : 1, max_tries: 3, retry_at: null,
      error_code, created_at: submission.created_at, started_at: null, finished_at: status === "queued" ? null : submission.created_at,
      // What the run becomes after its first status read, and again after a Retry.
      next: state.outcome,
    };
    state.runs.set(run.id, run);
    submission.run_id = run.id;
    return run;
  }

  function addSubmission({ name, by = ADMIN, status, batch = null, context = "", error_code, created_at = "2026-01-05T10:00:00Z" }) {
    const submission = {
      id: nextId("sub"), source: batch ? "batch" : "live", batch_id: batch?.id ?? null, original_filename: name, uploaded_by: by,
      primary_run_id: null, latest_run_id: null, version: 1, created_at,
    };
    state.submissions.unshift(submission);
    if (status) addRun(submission, { status, context, error_code });
    return submission;
  }

  // Two finished photos, so the dashboard and History have something to show.
  addSubmission({ name: "harbor.png", status: "succeeded", created_at: "2026-01-05T10:00:00Z" });
  addSubmission({ name: "storefront.png", status: "succeeded", created_at: "2026-01-05T11:00:00Z" });

  const failureFields = (run) =>
    run.status === "failed"
      ? { error_code: run.error_code, error_message: "The analysis service reported an error.", can_retry: run.error_code !== "image_missing" }
      : { error_code: null, error_message: null, can_retry: null };

  const statusView = (run) => ({
    id: run.id, status: run.status, try_count: run.try_count, max_tries: run.max_tries, retry_at: run.retry_at, ...failureFields(run),
    created_at: run.created_at, started_at: run.started_at, finished_at: run.finished_at,
  });

  const runView = (run) => ({
    ...statusView(run), submission_id: run.submission_id, context: run.context || null, provenance: PROVENANCE, measurements: null, version: 1,
    result: run.status === "succeeded" ? makeResult(run.context) : null,
    older_result: null,
  });

  // A queued or processing run settles on its second status read, so a test sees it work first.
  function settle(run) {
    if (run.status !== "queued" && run.status !== "processing") return;
    run.polls += 1;
    if (run.polls === 1) {
      run.status = "processing";
      run.try_count = 1;
      return;
    }
    if (run.next === "processing") return; // a run that never finishes, for tests of the live view
    run.status = run.next;
    run.error_code = run.next === "failed" ? "model_error" : null;
    run.finished_at = "2026-01-05T10:01:00Z";
  }

  const submissionView = (s) => {
    const run = state.runs.get(s.run_id);
    return { ...s, latest_run_id: run?.id ?? null, primary_run_id: run?.status === "succeeded" ? run.id : null, status: run?.status ?? null, ...(run ? failureFields(run) : {}) };
  };

  const page = (items, query, size = 25) => {
    const number = Number(query.get("page") ?? 1);
    const size_ = Number(query.get("page_size") ?? size);
    return { data: items.slice((number - 1) * size_, number * size_), pagination: { page: number, page_size: size_, total_items: items.length, total_pages: Math.max(1, Math.ceil(items.length / size_)) } };
  };

  const progressOf = (batch) => {
    const photos = state.submissions.filter((s) => s.batch_id === batch.id);
    const runs = photos.map((s) => state.runs.get(s.run_id)).filter(Boolean);
    const count = (...names) => runs.filter((r) => names.includes(r.status)).length;
    return {
      total: photos.length + batch.rejected.length, accepted: photos.length, rejected: batch.rejected.length, queued: count("queued"),
      processing: count("processing"), succeeded: count("succeeded"), failed: count("failed"), cancelled: count("cancelled"),
    };
  };

  const batchView = (batch) => {
    const progress = progressOf(batch);
    const unfinished = progress.queued + progress.processing > 0;
    let status = batch.status;
    if (status === "processing" && !unfinished) status = "completed";
    if (status === "cancelling" && progress.processing === 0) status = "completed";
    return {
      id: batch.id, name: batch.name, status, context: batch.context, created_by: batch.created_by, created_at: batch.created_at,
      started_at: batch.started_at, finished_at: status === "completed" ? "2026-01-05T12:00:00Z" : null, guideline_version_id: batch.started_at ? "guideline-1" : null,
      guideline_sequence: batch.started_at ? 1 : null, waiting_for_model: batch.waitingForModel, progress,
    };
  };

  const photoView = (batch, s) => {
    const run = state.runs.get(s.run_id);
    return {
      id: s.id, filename: s.original_filename, size_bytes: 1000, created_at: s.created_at, uploaded_by: s.uploaded_by, state: "accepted",
      rejection_code: null, rejection_message: null, submission_id: s.id, run_id: run?.id ?? null, status: run?.status ?? null,
      retry_at: run?.retry_at ?? null, ...(run ? failureFields(run) : { error_code: null, error_message: null, can_retry: null }),
    };
  };

  const rejectedView = (r) => ({
    id: r.id, filename: r.filename, size_bytes: 1000, created_at: r.created_at, uploaded_by: r.uploaded_by, state: "rejected",
    rejection_code: "unreadable", rejection_message: "The file could not be read as an image.", submission_id: null, run_id: null, status: null,
    retry_at: null, error_code: null, error_message: null, can_retry: null,
  });

  /** A test helper: batch uploads wait unanswered until the returned function is called. */
  function holdUploads() {
    let release;
    state.uploadGate = new Promise((resolve) => {
      release = resolve;
    });
    return () => {
      state.uploadGate = null;
      release();
    };
  }

  /** A test helper: add a started batch with photos in these states, created by `by`. */
  function seedBatch({ name = "Spring shoot", by = ADMIN, status = "processing", photos = [], waitingForModel = false, context = null }) {
    const batch = {
      id: nextId("batch"), name, status, context, created_by: by, created_at: "2026-01-05T09:00:00Z", started_at: status === "draft" ? null : "2026-01-05T09:05:00Z",
      rejected: [], waitingForModel,
    };
    state.batches.unshift(batch);
    for (const [index, photoStatus] of photos.entries()) {
      const run = addSubmission({ name: `photo-${index + 1}.png`, by, batch, status: photoStatus, error_code: photoStatus === "failed" ? "model_error" : null, created_at: `2026-01-05T09:0${index}:00Z` });
      state.runs.get(run.run_id).next = "succeeded";
    }
    return batch;
  }

  function handle(path, method, init, current) {
    const url = new URL(path, "http://fake");
    const route = url.pathname;
    const query = url.searchParams;
    const need = (response) => (current ? response : error(401, "UNAUTHENTICATED", "Sign in required."));
    const mine = (owner) => current.role === "admin" || owner.id === current.id;
    const body = () => JSON.parse(init.body ?? "{}");

    if (route === "/submissions" && method === "POST") {
      if (!current) return need();
      if (state.uploadError) {
        const { status, code, retryAfter } = state.uploadError;
        const response = error(status, code, "Upload refused.");
        if (retryAfter != null) response.headers.set("Retry-After", String(retryAfter));
        return response;
      }
      const file = init.body.get("file");
      const submission = addSubmission({ name: file.name, by: { id: current.id, username: current.username }, status: "queued", context: init.body.get("context") ?? "", created_at: "2026-01-06T10:00:00Z" });
      return json(202, { data: { submission_id: submission.id, run_id: submission.run_id, status: "queued" } });
    }
    let match = route.match(/^\/submissions\/([^/]+)$/);
    if (match && method === "GET") {
      const submission = state.submissions.find((s) => s.id === match[1]);
      return need(submission ? json(200, { data: submissionView(submission) }) : error(404, "NOT_FOUND", "Not found."));
    }
    if (route === "/history" && method === "GET") {
      let rows = state.submissions.filter((s) => s.run_id).map(submissionView);
      const only = (key, test) => query.get(key) && (rows = rows.filter((row) => test(row, query.get(key))));
      only("filename", (row, v) => row.original_filename.toLowerCase().includes(v.toLowerCase()));
      only("status", (row, v) => row.status === v);
      only("uploaded_by", (row, v) => row.uploaded_by.id === v);
      only("source", (row, v) => row.source === v);
      only("batch_id", (row, v) => row.batch_id === v);
      const result = page(rows, query);
      return need(json(200, result));
    }
    match = route.match(/^\/analysis-runs\/([^/]+)(\/status|\/attempts|\/retry)?$/);
    if (match) {
      const run = state.runs.get(match[1]);
      if (!current) return need();
      if (!run) return error(404, "NOT_FOUND", "Not found.");
      const submission = state.submissions.find((s) => s.id === run.submission_id);
      if (!match[2] && method === "GET") return json(200, { data: runView(run) });
      if (match[2] === "/status" && method === "GET") {
        settle(run);
        return json(200, { data: statusView(run) });
      }
      if (match[2] === "/attempts" && method === "GET") {
        const attempts = Array.from({ length: Math.max(run.try_count, 1) }, (_, i) => ({
          attempt_number: i + 1, started_at: "2026-01-05T10:00:00Z", finished_at: "2026-01-05T10:00:30Z", latency_ms: 30000,
          outcome: run.status === "failed" ? "failed" : "succeeded", error_code: run.error_code,
          ...(current.role === "admin" ? { model_request_id: "req-1", raw_responses: { card: '{"answers": []}', summary: null } } : {}),
        }));
        return json(200, page(attempts, query));
      }
      if (match[2] === "/retry" && method === "POST") {
        if (!mine(submission.uploaded_by)) return error(403, "FORBIDDEN", "Not allowed.");
        if (run.status !== "failed") return error(409, "RUN_NOT_FAILED", "The run is not failed.");
        Object.assign(run, { status: "queued", polls: 0, try_count: 0, error_code: null, finished_at: null, next: "succeeded" });
        return json(202, { data: statusView(run) });
      }
    }
    if (route === "/batches" && method === "POST") {
      if (!current) return need();
      const { name } = body();
      const batch = { id: nextId("batch"), name: name ?? "Batch of 6 Jan", status: "draft", context: null, created_by: { id: current.id, username: current.username }, created_at: "2026-01-06T09:00:00Z", started_at: null, rejected: [], waitingForModel: false };
      state.batches.unshift(batch);
      return json(201, { data: batchView(batch) });
    }
    if (route === "/batches" && method === "GET") {
      const rows = state.batches.map(batchView).filter((b) => !query.get("status") || b.status === query.get("status"));
      return need(json(200, page(rows, query)));
    }
    match = route.match(/^\/batches\/([^/]+)(\/photos|\/uploads|\/start|\/cancel|\/retry-failures)?$/);
    if (match) {
      const batch = state.batches.find((b) => b.id === match[1]);
      if (!current) return need();
      if (!batch) return error(404, "NOT_FOUND", "Not found.");
      const action = match[2];
      if (!action && method === "GET") return json(200, { data: batchView(batch) });
      if (action === "/photos" && method === "GET") {
        const photos = [...state.submissions.filter((s) => s.batch_id === batch.id)].reverse().map((s) => photoView(batch, s));
        return json(200, page([...photos, ...batch.rejected.map(rejectedView)], query, 100));
      }
      if (method !== "POST") return error(404, "NOT_FOUND", "Not found.");
      if (!mine(batch.created_by)) return error(403, "FORBIDDEN", "Not allowed.");
      if (action === "/uploads") {
        if (state.uploadGate) return state.uploadGate.then(() => handle(path, method, init, current));
        if (state.uploadError) {
          const { status, code, retryAfter } = state.uploadError;
          state.uploadError = state.uploadError.once ? null : state.uploadError;
          const response = error(status, code, "Upload refused.");
          if (retryAfter != null) response.headers.set("Retry-After", String(retryAfter));
          return response;
        }
        const file = init.body.get("file");
        if (!/\.(png|jpe?g)$/i.test(file.name)) {
          const rejected = { id: nextId("rej"), filename: file.name, created_at: "2026-01-06T09:01:00Z", uploaded_by: { id: current.id, username: current.username } };
          batch.rejected.push(rejected);
          return json(201, { data: rejectedView(rejected) });
        }
        const submission = addSubmission({ name: file.name, by: { id: current.id, username: current.username }, batch, created_at: "2026-01-06T09:01:00Z" });
        return json(201, { data: photoView(batch, submission) });
      }
      if (action === "/start") {
        if (progressOf(batch).accepted === 0) return error(409, "BATCH_EMPTY", "The batch has no accepted photos.");
        const { context } = body();
        Object.assign(batch, { status: "processing", context: context ?? null, started_at: "2026-01-06T09:05:00Z" });
        for (const s of state.submissions.filter((p) => p.batch_id === batch.id)) addRun(s, { status: "queued", context: context ?? "" });
        return json(202, { data: batchView(batch) });
      }
      if (action === "/cancel") {
        batch.status = "cancelling";
        for (const s of state.submissions.filter((p) => p.batch_id === batch.id)) {
          const run = state.runs.get(s.run_id);
          if (run.status === "queued") Object.assign(run, { status: "cancelled" });
        }
        return json(200, { data: batchView(batch) });
      }
      if (action === "/retry-failures") {
        const failed = state.submissions.filter((s) => s.batch_id === batch.id && state.runs.get(s.run_id).status === "failed");
        if (failed.length === 0) return error(409, "NOTHING_TO_RETRY", "No failed photos.");
        for (const s of failed) Object.assign(state.runs.get(s.run_id), { status: "queued", polls: 0, try_count: 0, error_code: null, next: "succeeded" });
        batch.status = "processing";
        return json(202, { data: batchView(batch) });
      }
    }
    return null;
  }

  return { handle, state, addSubmission, seedBatch, holdUploads, ADMIN };
}
