import { describe, expect, it } from "vitest";
import { actionErrorMessage, batchProgressText, isFinished, progressText, rateLimitMessage } from "./analysisStatus";
import { ApiError } from "./api/client";

describe("progressText", () => {
  it("names the try of a run that is working", () => {
    expect(progressText({ status: "processing", try_count: 2, max_tries: 3 })).toBe("Analyzing (try 2 of 3)");
  });

  it("says when a waiting run goes again and which try that is", () => {
    const text = progressText({ status: "queued", try_count: 1, max_tries: 3, retry_at: "2026-01-05T10:00:30Z" });
    expect(text).toMatch(/^Waiting to try again at .* \(next is try 2 of 3\)$/);
  });

  it("says a run with no retry time is queued", () => {
    expect(progressText({ status: "queued", try_count: 0, max_tries: 3, retry_at: null })).toBe("Queued, waiting for a free worker");
  });
});

describe("batchProgressText", () => {
  it("counts only what is not zero", () => {
    expect(batchProgressText({ succeeded: 3, accepted: 4, failed: 1, cancelled: 0, rejected: 2 })).toBe("3 of 4 analyzed, 1 failed, 2 rejected");
    expect(batchProgressText({ succeeded: 0, accepted: 2, failed: 0, cancelled: 2, rejected: 0 })).toBe("0 of 2 analyzed, 2 cancelled");
  });
});

describe("rateLimitMessage", () => {
  it("gives the wait in seconds", () => {
    expect(rateLimitMessage({ retryAfter: 1 })).toBe("You are sending photos too quickly. Try again in 1 second.");
    expect(rateLimitMessage({ retryAfter: 30 })).toBe("You are sending photos too quickly. Try again in 30 seconds.");
  });

  it("still helps when the API gave no wait", () => {
    expect(rateLimitMessage({ retryAfter: null })).toBe("You are sending photos too quickly. Try again in a moment.");
  });
});

describe("actionErrorMessage", () => {
  it("explains each documented refusal", () => {
    for (const code of ["NO_ACTIVE_GUIDELINE", "NO_ANSWER_CARD", "FORBIDDEN", "RUN_NOT_FAILED", "BATCH_CANCELLING", "BATCH_NOT_DRAFT", "BATCH_FULL", "BATCH_EMPTY", "NOTHING_TO_RETRY"]) {
      const message = actionErrorMessage(new ApiError(409, { code, message: "raw API text" }));
      expect(message).not.toBe("raw API text");
      expect(message.length).toBeGreaterThan(20);
    }
  });

  it("falls back to the file checks and then to the API's own words", () => {
    expect(actionErrorMessage(new ApiError(413))).toBe("Choose an image of at most 20 MB.");
    expect(actionErrorMessage(new ApiError(415))).toBe("Choose a valid JPEG or PNG image.");
    expect(actionErrorMessage(new ApiError(503, { code: "SOMETHING_NEW", message: "It broke." }))).toBe("It broke.");
  });
});

describe("isFinished", () => {
  it("is true only for states that wait for a person", () => {
    expect(["succeeded", "failed", "cancelled"].every(isFinished)).toBe(true);
    expect(["queued", "processing"].some(isFinished)).toBe(false);
  });
});
