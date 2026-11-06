import { apiFetch } from "./client";

/** The newest analyses (first page of History). */
export async function fetchRecentAnalyses(limit = 5) {
  const body = await apiFetch(`/history?page_size=${limit}`);
  return body.data;
}

/** How many items are waiting in the review queue. */
export async function fetchReviewCount() {
  const body = await apiFetch("/review-queue?page_size=1");
  return body.pagination?.total_items ?? body.data.length;
}
