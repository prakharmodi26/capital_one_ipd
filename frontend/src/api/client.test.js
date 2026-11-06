import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, apiFetch } from "./client";

afterEach(() => vi.unstubAllGlobals());

function stubResponse(status, body, headers = {}) {
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json", ...headers } })));
}

describe("apiFetch", () => {
  it("carries the Retry-After seconds of a 429 on the error", async () => {
    stubResponse(429, { error: { code: "RATE_LIMITED", message: "Slow down." } }, { "Retry-After": "17" });

    const error = await apiFetch("/submissions", { method: "POST" }).catch((err) => err);

    expect(error).toBeInstanceOf(ApiError);
    expect(error.code).toBe("RATE_LIMITED");
    expect(error.retryAfter).toBe(17);
  });

  it("has no wait when the response had no Retry-After", async () => {
    stubResponse(409, { error: { code: "RUN_NOT_FAILED", message: "No." } });

    const error = await apiFetch("/analysis-runs/1/retry", { method: "POST" }).catch((err) => err);

    expect(error.retryAfter).toBeNull();
  });
});
