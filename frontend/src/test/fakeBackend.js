import { vi } from "vitest";

// Mirrors the Sprint 1 stub accounts and envelopes from backend/HANDOFF.md.
export const USERS = {
  user: {
    id: "00000000-0000-4000-8000-0000000000a1",
    email: "user@example.com",
    username: "demo_user",
    role: "user",
    status: "active",
    created_at: "2026-01-01T00:00:00Z",
    deactivated_at: null,
  },
  admin: {
    id: "00000000-0000-4000-8000-0000000000a2",
    email: "admin@example.com",
    username: "demo_admin",
    role: "admin",
    status: "active",
    created_at: "2026-01-01T00:00:00Z",
    deactivated_at: null,
  },
};
// Signing in as this address behaves like an account blocked after too many wrong passwords.
export const BLOCKED_EMAIL = "blocked@example.com";

const json = (status, body) =>
  new Response(body === null ? null : JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });

const error = (status, code, message) => json(status, { error: { code, message, request_id: "test", field_errors: [] } });

/** Installs a fetch mock. `signedInAs` is "user", "admin" or null. */
export function installFakeBackend({ signedInAs = null } = {}) {
  let current = signedInAs ? USERS[signedInAs] : null;

  const fetchMock = vi.fn(async (url, init = {}) => {
    const method = init.method ?? "GET";
    const path = String(url).replace(/^\/api\/v1/, "");

    if (path === "/auth/session" && method === "GET") {
      document.cookie = "csrftoken=test-csrf-token; path=/";
      return current ? json(200, { data: { user: current } }) : error(401, "UNAUTHENTICATED", "Sign in required.");
    }
    if (path === "/auth/login" && method === "POST") {
      const { email, password } = JSON.parse(init.body);
      if (email === BLOCKED_EMAIL) return error(429, "RATE_LIMITED", "Too many attempts.");
      const match = Object.values(USERS).find((u) => u.email === email);
      if (!match || password !== "password") return error(401, "INVALID_CREDENTIALS", "Invalid email or password.");
      current = match;
      return json(200, { data: { user: current } });
    }
    if (path === "/auth/logout" && method === "POST") {
      if (!current) return error(401, "UNAUTHENTICATED", "Sign in required.");
      if (init.headers?.["X-CSRFToken"] !== "test-csrf-token") return error(403, "FORBIDDEN", "CSRF failed.");
      current = null;
      return new Response(null, { status: 204 });
    }
    return error(404, "NOT_FOUND", "Not found.");
  });

  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}
