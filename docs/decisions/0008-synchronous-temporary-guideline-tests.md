# ADR 0008: Synchronous model calls for temporary guideline tests

- **Status:** Accepted.
- **Date:** 2026-10-22.

## Context

ADR 0003 runs analysis in background workers after durable records exist.
Temporary guideline tests (Sprint 2 items 4.8 and 4.9) let an admin try an
unsaved guideline and chat about the result. They must not create submissions,
analysis runs, chats or history entries, and closing the test area discards
everything. A worker would need a transient result handoff, for example through
Redis, which would make the test stateful on the server.

## Decision

- The Django API calls the Qwen adapter synchronously for temporary guideline
  test analysis and chat only.
- Each request makes one model attempt, with no retry or repair, and a timeout
  of at most 120 seconds.
- Context-length and truncated replies return a non-retryable `400`. Provider
  failures and invalid output return `502`.
- Only admins can run tests, and nothing is persisted.
- Every analysis and chat that creates product records still runs in Celery
  workers through the single pipeline from ADR 0003.

## Consequences

- A test request can hold an API worker for up to 120 seconds.
- Tests need no queue, polling or server-side test state.
- Model availability affects these admin requests directly. Ordinary users are
  not affected.
- Any new synchronous model call needs another decision record.
