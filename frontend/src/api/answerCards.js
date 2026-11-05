import { apiFetch } from "./client";

/**
 * Admin: start turning guideline Markdown into an answer card. Generation runs in a
 * background worker and takes minutes, so this returns at once with `{id, status: "running"}`.
 */
export async function startAnswerCard(markdown) {
  const body = await apiFetch("/guidelines/answer-cards", { method: "POST", body: { markdown } });
  return body.data;
}

/**
 * Admin: check one generation. `status` is "running", "succeeded" (with `card` and
 * `quote_warnings`) or "failed" (with a safe `error`). Only the admin who started it can
 * read it, and it expires after a couple of hours (404).
 */
export async function fetchAnswerCardGeneration(id) {
  const body = await apiFetch(`/guidelines/answer-cards/${id}`);
  return body.data;
}
