import { apiFetch } from "./client";

/** The newest analyses (first page of History). */
export async function fetchRecentAnalyses(limit = 5) {
  const body = await apiFetch(`/history?page_size=${limit}`);
  return body.data;
}
