# ADR 0003: One asynchronous analysis pipeline

- **Status:** Accepted.
- **Date:** 2026-09-15.

## Context

Model inference may take longer than an HTTP request, and bulk work needs
durable progress, retries, cancellation, and partial-failure handling.

## Decision

Use BullMQ and Redis for one asynchronous pipeline shared by live and bulk
submissions. Persist work state in PostgreSQL before enqueueing. Give live jobs
higher priority than queued bulk jobs without interrupting running inference.

## Consequences

- Browser connections do not own job lifetime.
- Workers can scale separately by priority.
- Queue operations require idempotency and lost-job reconciliation.
- Bulk cancellation stops pending work while running work completes.
- The application does not depend on a provider-specific offline batch API.

