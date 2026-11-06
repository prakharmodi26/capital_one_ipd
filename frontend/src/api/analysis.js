import { API_BASE, apiFetch } from "./client";

/**
 * Live upload: store one JPEG or PNG and queue its analysis against the active guideline.
 * `context` is optional text for this photo (at most 2,000 characters). Resolves to
 * `{submission_id, run_id, status: "queued"}`. A 429 carries `retryAfter` seconds.
 */
export async function uploadPhoto(file, context = "") {
  const body = new FormData();
  body.append("file", file);
  if (context.trim()) body.append("context", context.trim());
  return (await apiFetch("/submissions", { method: "POST", body })).data;
}

/** One photo: filename, who uploaded it, live or batch. The run is read separately. */
export async function fetchSubmission(id) {
  return (await apiFetch(`/submissions/${id}`)).data;
}

/** The full run: where it is, what pinned it, and the validated `result` once it succeeded. */
export async function fetchRun(id) {
  return (await apiFetch(`/analysis-runs/${id}`)).data;
}

/** The light status, for polling. */
export async function fetchRunStatus(id) {
  return (await apiFetch(`/analysis-runs/${id}/status`)).data;
}

/** Every try of the run, oldest first. Admins also get the raw model replies. */
export async function fetchRunAttempts(id) {
  return (await apiFetch(`/analysis-runs/${id}/attempts?page_size=100`)).data;
}

/**
 * Retry one failed run (the Retry button). Resolves to the new status. The photo's uploader or
 * an admin only; a run that is no longer failed answers 409 RUN_NOT_FAILED.
 */
export async function retryRun(id) {
  return (await apiFetch(`/analysis-runs/${id}/retry`, { method: "POST" })).data;
}

/**
 * History, newest first, one page. `filters` holds any of filename, status, uploaded_by,
 * created_from, created_to, batch_id, guideline_version_id and source; blanks are left out.
 * Resolves to `{items, pagination}`.
 */
export async function fetchHistory(filters = {}, page = 1) {
  const query = new URLSearchParams({ page, page_size: 25 });
  for (const [key, value] of Object.entries(filters)) if (value) query.set(key, value);
  const body = await apiFetch(`/history?${query}`);
  return { items: body.data, pagination: body.pagination };
}

/** Where the browser loads a photo's thumbnail (the session cookie authorizes it). */
export const thumbnailUrl = (submissionId) => `${API_BASE}/submissions/${submissionId}/thumbnail`;

/** Where the browser loads the original photo. */
export const downloadUrl = (submissionId) => `${API_BASE}/submissions/${submissionId}/download`;
