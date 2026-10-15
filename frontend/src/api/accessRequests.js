import { apiFetch } from "./client";

/** Anyone, not signed in: ask an admin for an account. */
export async function submitAccessRequest({ email, username, password, reason }) {
  const body = await apiFetch("/access-requests", {
    method: "POST",
    body: { email, username, password, reason },
    silentUnauthorized: true,
  });
  return body.data;
}

/** Admin: requests still waiting for a decision, oldest first. */
export async function fetchPendingAccessRequests() {
  const body = await apiFetch("/access-requests?page_size=100");
  return body.data;
}

export async function approveAccessRequest(id) {
  const body = await apiFetch(`/access-requests/${id}/approve`, { method: "POST" });
  return body.data;
}

export async function rejectAccessRequest(id) {
  const body = await apiFetch(`/access-requests/${id}/reject`, { method: "POST" });
  return body.data;
}