import { ApiError, apiFetch } from "./client";

/** Returns the signed-in user, or null when there is no session. */
export async function fetchSession() {
  try {
    const body = await apiFetch("/auth/session", { silentUnauthorized: true });
    return body.data.user;
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) return null;
    throw error;
  }
}

export async function login(email, password) {
  const body = await apiFetch("/auth/login", {
    method: "POST",
    body: { email, password },
    silentUnauthorized: true,
  });
  return body.data.user;
}

export async function logout() {
  await apiFetch("/auth/logout", { method: "POST", silentUnauthorized: true });
}
