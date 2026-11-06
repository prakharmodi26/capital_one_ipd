import { apiFetch } from "./client";

/** Create an empty draft batch. `name` is optional; the server makes a dated one. */
export async function createBatch(name = "") {
  const body = await apiFetch("/batches", { method: "POST", body: name.trim() ? { name: name.trim() } : {} });
  return body.data;
}

/** Batches newest first, one page, optionally only those with `status`. */
export async function fetchBatches({ status = "", page = 1 } = {}) {
  const query = new URLSearchParams({ page, page_size: 25 });
  if (status) query.set("status", status);
  const body = await apiFetch(`/batches?${query}`);
  return { items: body.data, pagination: body.pagination };
}

/** One batch with its `progress` counts and `waiting_for_model` flag. */
export async function fetchBatch(id) {
  return (await apiFetch(`/batches/${id}`)).data;
}

/** The batch's photos in upload order, one page, each with its latest run's status. */
export async function fetchBatchPhotos(id, page = 1) {
  const body = await apiFetch(`/batches/${id}/photos?page=${page}&page_size=100`);
  return { items: body.data, pagination: body.pagination };
}

/**
 * Send one photo into a draft batch. A bad file is not an error: it resolves with
 * `state: "rejected"` and the reason. A 429 carries `retryAfter` seconds.
 */
export async function uploadBatchPhoto(id, file) {
  const body = new FormData();
  body.append("file", file);
  return (await apiFetch(`/batches/${id}/uploads`, { method: "POST", body })).data;
}

/** Pin the active guideline, lock the batch and queue every accepted photo. */
export async function startBatch(id, context = "") {
  const body = context.trim() ? { context: context.trim() } : {};
  return (await apiFetch(`/batches/${id}/start`, { method: "POST", body })).data;
}

/** Cancel queued photos now; running ones finish. */
export async function cancelBatch(id) {
  return (await apiFetch(`/batches/${id}/cancel`, { method: "POST" })).data;
}

/** Send every failed photo of the batch back through the fair rotation. */
export async function retryBatchFailures(id) {
  return (await apiFetch(`/batches/${id}/retry-failures`, { method: "POST" })).data;
}
