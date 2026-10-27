// Thin wrapper around fetch for the Django /api/v1 contract (docs/API_CONTRACT.md).
// Auth lives in HttpOnly session cookies managed by Django; nothing is stored in
// browser storage. State-changing requests echo the csrftoken cookie back.

export const API_BASE = "/api/v1";
export const UNAUTHORIZED_EVENT = "alignly:unauthorized";

const SAFE_METHODS = new Set(["GET", "HEAD", "OPTIONS"]);

export class ApiError extends Error {
  constructor(status, { code, message, request_id, field_errors } = {}) {
    super(message || `Request failed with status ${status}`);
    this.name = "ApiError";
    this.status = status;
    this.code = code ?? "UNKNOWN_ERROR";
    this.requestId = request_id ?? null;
    this.fieldErrors = field_errors ?? [];
  }
}

export function readCookie(name) {
  const match = document.cookie
    .split("; ")
    .find((part) => part.startsWith(`${name}=`));
  return match ? decodeURIComponent(match.slice(name.length + 1)) : null;
}

/**
 * Call the API and return the parsed body (the `{data, pagination?}` envelope),
 * or null for 204. Throws ApiError for non-2xx responses.
 *
 * Pass `silentUnauthorized: true` for calls where a 401 is an expected answer
 * (session probe, login) so it does not broadcast a "signed out" event.
 */
export async function apiFetch(path, { method = "GET", body, silentUnauthorized = false, headers = {}, signal } = {}) {
  const upper = method.toUpperCase();
  const finalHeaders = { Accept: "application/json", ...headers };

  let payload = body;
  if (body !== undefined && !(body instanceof FormData)) {
    finalHeaders["Content-Type"] = "application/json";
    payload = JSON.stringify(body);
  }
  if (!SAFE_METHODS.has(upper)) {
    const csrf = readCookie("csrftoken");
    if (csrf) finalHeaders["X-CSRFToken"] = csrf;
  }

  const response = await fetch(`${API_BASE}${path}`, {
    method: upper,
    headers: finalHeaders,
    body: payload,
    credentials: "include",
    signal,
  });

  if (response.status === 204) return null;

  const json = await response.json().catch(() => null);

  if (!response.ok) {
    if (response.status === 401 && !silentUnauthorized) {
      window.dispatchEvent(new Event(UNAUTHORIZED_EVENT));
    }
    throw new ApiError(response.status, json?.error);
  }
  return json;
}
