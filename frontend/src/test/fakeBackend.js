import { createHash } from "node:crypto";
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

const error = (status, code, message, field_errors = []) => json(status, { error: { code, message, request_id: "test", field_errors } });
const fieldError = (field, message) => error(400, "VALIDATION_ERROR", "Check the highlighted fields.", [{ field, message }]);


// Same hash as backend/modules/guidelines/cards.py guideline_hash().
export const guidelineHash = (markdown) =>
  createHash("sha256").update(`${markdown.replace(/\r\n?/g, "\n").trim()}\n`).digest("hex");

const anchors = (subject) => ({
  100: `Clearly ${subject}.`,
  75: `Mostly ${subject}.`,
  50: `Partly ${subject}, partly not.`,
  25: `Mostly not ${subject}.`,
  0: `Not ${subject} at all.`,
});

/** An answer card as the generator returns it, for `markdown`. */
export function makeCard(markdown) {
  return {
    card_version: "card-meta-2",
    guideline_hash: guidelineHash(markdown),
    photo_summary: { id: "photo_summary", version: 1, locked: true, parts: ["content_description", "vibe_and_mood", "sentiment", "mood_words"] },
    fields: [
      {
        id: "natural_light",
        name: "Bright natural light",
        definition: "The photo is lit by bright, natural light.",
        guideline_quote: "Prefer bright, natural light.",
        weight: "high",
        must_pass: true,
        answer_type: "score5",
        anchors: anchors("lit by natural light"),
      },
      {
        id: "relaxed_people",
        name: "Relaxed people",
        definition: "People in the photo look relaxed and natural.",
        guideline_quote: "People look relaxed.",
        weight: "medium",
        must_pass: false,
        answer_type: "score5",
        anchors: anchors("relaxed"),
      },
    ],
    mood_axes: [{ id: "bright_vs_dark", positive_word: "bright", opposite_word: "dark", guideline_quote: "Prefer bright, natural light." }],
    not_compiled: [{ guideline_quote: "Always place the logo in the top-left corner.", reason: "About layout, not the photo." }],
  };
}

const V1_MARKDOWN = "# Brand photography\n\n## Lighting\nPrefer bright, natural light.\n";
export const GUIDELINE_V1 = {
  id: "guideline-1",
  sequence: 1,
  markdown: V1_MARKDOWN,
  contract_version: "1",
  content_hash: "0".repeat(64),
  created_by: "demo_admin",
  created_at: "2026-01-02T00:00:00Z",
  is_active: true,
  answer_card: makeCard(V1_MARKDOWN),
};

/**
 * Installs a fetch mock. `signedInAs` is "user", "admin" or null.
 * `guidelineVersions` replaces the stored guideline history (newest first).
 * `cardGeneration` controls answer-card generation: how many status checks stay
 * "running" before it finishes, and an optional `error` to fail with instead.
 */
export function installFakeBackend({
  signedInAs = null,
  guidelineVersions = [GUIDELINE_V1],
  cardGeneration = { runningChecks: 1, error: null },
} = {}) {
  let current = signedInAs ? USERS[signedInAs] : null;
  let guidelines = guidelineVersions;
  let profileName = "";
  const generations = new Map();
  let accounts = Object.values(USERS).map((u) => ({ ...u }));
  const userPath = /^\/users\/([^/?]+)(\/password-reset)?$/;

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
    if (path === "/guidelines/active" && method === "GET") {
      if (!current) return error(401, "UNAUTHENTICATED", "Sign in required.");
      const active = guidelines.find((g) => g.is_active);
      return active ? json(200, { data: active }) : error(404, "NOT_FOUND", "Not found.");
    }
    if (path.startsWith("/guidelines/versions") && method === "GET") {
      if (!current) return error(401, "UNAUTHENTICATED", "Sign in required.");
      return json(200, {
        data: guidelines,
        pagination: { page: 1, page_size: 100, total_items: guidelines.length, total_pages: 1 },
      });
    }
    if (path === "/guidelines/versions" && method === "POST") {
      if (!current) return error(401, "UNAUTHENTICATED", "Sign in required.");
      if (current.role !== "admin") return error(403, "FORBIDDEN", "Administrator access is required.");
      const { markdown, expected_sequence, answer_card } = JSON.parse(init.body);
      const latest = Math.max(0, ...guidelines.map((g) => g.sequence));
      if (expected_sequence !== latest) return error(409, "GUIDELINE_CONFLICT", "The guideline changed after you opened it.");
      if (answer_card && answer_card.guideline_hash !== guidelineHash(markdown)) {
        return error(422, "INVALID_ANSWER_CARD", "The request was invalid.", [
          { field: "answer_card", message: "card was generated from different guideline text than the one being saved (guideline_hash mismatch); regenerate the card" },
        ]);
      }
      const saved = {
        ...GUIDELINE_V1,
        id: `guideline-${latest + 1}`,
        sequence: latest + 1,
        markdown,
        answer_card: answer_card ?? null,
        created_by: current.username,
        created_at: "2026-01-03T00:00:00Z",
        is_active: true,
      };
      guidelines = [saved, ...guidelines.map((g) => ({ ...g, is_active: false }))];
      return json(201, { data: saved });
    }
    const activate = path.match(/^\/guidelines\/versions\/([^/]+)\/activate$/);
    if (activate && method === "POST") {
      if (!current) return error(401, "UNAUTHENTICATED", "Sign in required.");
      if (current.role !== "admin") return error(403, "FORBIDDEN", "Administrator access is required.");
      const target = guidelines.find((g) => g.id === activate[1]);
      if (!target) return error(404, "NOT_FOUND", "Not found.");
      const { expected_sequence } = JSON.parse(init.body ?? "{}");
      const active = guidelines.find((g) => g.is_active);
      if (expected_sequence !== undefined && expected_sequence !== active?.sequence) {
        return error(409, "GUIDELINE_CONFLICT", "The guideline changed after you opened it.");
      }
      guidelines = guidelines.map((g) => ({ ...g, is_active: g.id === target.id }));
      return json(200, { data: { ...target, is_active: true } });
    }
    if (path === "/guidelines/tests" && method === "POST") {
      if (!current) return error(401, "UNAUTHENTICATED", "Sign in required.");
      if (current.role !== "admin") return error(403, "FORBIDDEN", "Administrator access is required.");
      const card = JSON.parse(init.body.get("answer_card"));
      if (card.guideline_hash !== guidelineHash(init.body.get("markdown"))) {
        return error(422, "INVALID_ANSWER_CARD", "The request was invalid.", [{ field: "answer_card", message: "guideline_hash mismatch" }]);
      }
      // Scores every criterion of the card it was sent, so tests can see which card was used.
      return json(200, { data: {
        context: "signed-test-context",
        analysis: {
          result: {
            mode: "answer_card",
            photo_summary: { content_description: "A test photo.", vibe_and_mood: "Calm." },
            answers: card.fields.map((f) => ({ id: f.id, name: f.name, weight: f.weight, must_pass: f.must_pass, answer: "75", score: 75, confidence: null, evidence: "Seen in the photo." })),
            mood: [],
          },
          computed_verdict: null,
          provenance: { guideline: "Unsaved candidate", schema_version: card.card_version, returned_model: "fake-qwen" },
        },
      } });
    }
    if (path === "/me" && (method === "GET" || method === "PATCH")) {
      if (!current) return error(401, "UNAUTHENTICATED", "Sign in required.");
      if (method === "PATCH") profileName = JSON.parse(init.body).name ?? profileName;
      return json(200, { data: { ...current, name: profileName, team: "", preferences: {} } });
    }
    if (path === "/me/password" && method === "POST") {
      if (!current) return error(401, "UNAUTHENTICATED", "Sign in required.");
      const { current_password, new_password } = JSON.parse(init.body);
      if (current_password !== "password") return error(400, "VALIDATION_ERROR", "Check the highlighted fields.", [{ field: "current_password", message: "Your current password is not correct." }]);
      if (new_password.length < 10) return error(400, "VALIDATION_ERROR", "Check the highlighted fields.", [{ field: "new_password", message: "Ensure this field has at least 10 characters." }]);
      return new Response(null, { status: 204 });
    }
    if (path.startsWith("/history") || path.startsWith("/review-queue")) {
      if (!current) return error(401, "UNAUTHENTICATED", "Sign in required.");
      const items = [
        { id: "s1", original_filename: "harbor.png", status: "succeeded", effective_verdict: "aligned" },
        { id: "s2", original_filename: "storefront.png", status: "succeeded", effective_verdict: "needs_review" },
      ];
      const data = path.startsWith("/review-queue") ? items.filter((i) => i.effective_verdict === "needs_review") : items;
      return json(200, { data, pagination: { page: 1, page_size: 25, total_items: data.length, total_pages: 1 } });
    }
    if (path.startsWith("/guidelines/answer-cards")) {
      if (!current) return error(401, "UNAUTHENTICATED", "Sign in required.");
      if (current.role !== "admin") return error(403, "FORBIDDEN", "Administrator access is required.");
      const base = { created_at: "2026-01-03T00:00:00Z", finished_at: null, card: null, quote_warnings: null, attempts: null, error: null };
      if (path === "/guidelines/answer-cards" && method === "POST") {
        const { markdown } = JSON.parse(init.body);
        if (!markdown?.trim()) return fieldError("markdown", "This field may not be blank.");
        const id = `00000000-0000-4000-9000-${String(generations.size + 1).padStart(12, "0")}`;
        generations.set(id, { markdown, checks: 0 });
        return json(202, { data: { ...base, id, status: "running" } });
      }
      const id = path.split("/").pop();
      const generation = generations.get(id);
      if (!generation || method !== "GET") return error(404, "NOT_FOUND", "Not found.");
      generation.checks += 1;
      if (generation.checks <= cardGeneration.runningChecks) return json(200, { data: { ...base, id, status: "running" } });
      const finished = { ...base, id, finished_at: "2026-01-03T00:03:00Z" };
      if (cardGeneration.error) return json(200, { data: { ...finished, status: "failed", error: cardGeneration.error } });
      return json(200, { data: { ...finished, status: "succeeded", card: makeCard(generation.markdown), quote_warnings: [], attempts: 1 } });
    }
    if (path.startsWith("/users") && !current) return error(401, "UNAUTHENTICATED", "Sign in required.");
    if (/^\/users(\?|$)/.test(path) && method === "GET") {
      return json(200, { data: accounts, pagination: { page: 1, page_size: 100, total_items: accounts.length, total_pages: 1 } });
    }
    if (path.startsWith("/users") && current.role !== "admin") return error(403, "FORBIDDEN", "Administrator access is required.");
    if (path === "/users" && method === "POST") {
      const { email, username, password, role = "user" } = JSON.parse(init.body);
      if (accounts.some((u) => u.email.toLowerCase() === email.toLowerCase())) return fieldError("email", "A user with this email already exists.");
      if (accounts.some((u) => u.username === username)) return fieldError("username", "This username is taken.");
      if (!password || password.length < 10) return fieldError("password", "Ensure this field has at least 10 characters.");
      const created = {
        id: `00000000-0000-4000-8000-${String(accounts.length + 1).padStart(12, "0")}`,
        email: email.toLowerCase(),
        username,
        role,
        status: "active",
        created_at: "2026-01-04T00:00:00Z",
        deactivated_at: null,
      };
      accounts = [...accounts, created];
      return json(201, { data: created });
    }
    const match = path.match(userPath);
    if (match) {
      const target = accounts.find((u) => u.id === match[1]);
      if (!target) return error(404, "NOT_FOUND", "Not found.");
      if (match[2] && method === "POST") {
        const { password } = JSON.parse(init.body);
        if (!password || password.length < 10) return fieldError("password", "Ensure this field has at least 10 characters.");
        return new Response(null, { status: 204 });
      }
      if (!match[2] && method === "PATCH") {
        const changes = JSON.parse(init.body);
        const updated = {
          ...target,
          ...changes,
          deactivated_at: (changes.status ?? target.status) === "deactivated" ? "2026-01-05T00:00:00Z" : null,
        };
        const after = accounts.map((u) => (u.id === target.id ? updated : u));
        if (!after.some((u) => u.role === "admin" && u.status === "active")) {
          return error(409, "LAST_ADMIN", "The last active admin cannot be demoted or deactivated.");
        }
        accounts = after;
        return json(200, { data: updated });
      }
    }
    return error(404, "NOT_FOUND", "Not found.");
  });

  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}
