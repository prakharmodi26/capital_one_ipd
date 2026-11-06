# ADR 0012: Postgres decides, Celery delivers; one scheduling process; model-call cap

- **Status:** Accepted.
- **Date:** 2026-11-05.
- **Amends:** ADR 0003 and ADR 0006 (how runs reach workers). Their choice of
  Celery and Redis stands.
- **Supersedes:** the Celery beat sweep `analysis.reconcile_queued_runs`
  described in `ARCHITECTURE.md`.

## Context

Live work needs priority, batches need to share the workers fairly between
users, retries must not hold workers, and the model endpoint accepts a bounded
number of concurrent requests (the benchmarked server runs at most 16, and its
latency grows with load). Redis is transient and Celery cannot be fair between
users on its own. The previous design relied on a periodic beat sweep that only
re-sent runs that stayed `queued`, and did not recover runs stuck in
`processing`.

## Decision

**Postgres holds every run and decides.** One scheduling process, its own
service next to the API and the workers, ticks about every 2 seconds and owns
what goes onto the Redis/Celery queues and when. It is safe to run twice
because it claims rows under lock. It replaces the Celery beat sweep. Time
always comes from Postgres.

- New live uploads still go straight to the live queue after commit.
- Due retries go out on time: live runs to the live queue, batch runs back
  into the fair rotation.
- The batch queue (the `bulk` Celery queue) is topped up fairly, round-robin
  between users with the oldest batch first within a user, up to the configured
  batch capacity. A "sent to queue" mark on each run records what was sent.
- A run that was sent but never claimed in time is resent.
- A run whose claim expired after a worker crash gets an `abandoned` attempt,
  and is requeued, or failed as `abandoned` after the last try.

**Claims and cancel.** Workers claim a run atomically with a claim token (the
run moves from `queued` to `processing`); only the claim holder can save a
result, so a hung worker's late save is rejected and a duplicate queue message
fails its claim and is dropped. Cancel takes effect at once for queued and
retry-waiting runs; a sent but unclaimed run is skipped at claim; a running run
finishes.

**Model-down pause.** After 5 outage-type failures in a row (connection,
timeout, 5xx), the scheduler stops sending batch photos, probes the model's
`/models` endpoint every 10 s, and resumes when it answers. Batch photos wait
without burning tries and the batch shows `waiting_for_model`. Live photos
still try and fail with a clear error. The thresholds are settings.

**Workers.** One live worker (2 photos at once) serves only the live queue. The
batch worker (6 at once) serves the batch and live queues. Queues are global for
the organisation. Priority comes from separate queues, never from message
priority. Running work is never interrupted. Workers get a stop grace period
longer than one model call. Extra workers sit idle without a settings change.

**Model-call cap.** A shared Redis counter limits every Alignly model call
(the analysis worker, answer-card generation and the guideline test) to 16 at
once, with 4 slots kept for live photos. Each slot expires on its own if its
holder dies, and a call waits for a free slot when the cap is full. The cap
protects latency and fairness; it is not a property of any one model. The
worker call timeout (180 s) is separate from the guideline test's 120 s.
Answer-card generation already runs on the live queue, so live photos are
never stuck behind it.

**Docker.** Alignly runs locally with Docker: a backend Dockerfile and Compose
services for the API, the live worker, the batch worker and the scheduling
process, next to Postgres, Redis and MinIO. One `docker compose up` starts the
product. Hosting on a cluster is not planned.

**Failure behavior.** If the scheduler is down, live work continues and batches
and retries pause until it is restarted. If Redis is rebuilt, nothing is lost:
the scheduler resends what Postgres still shows as queued.

## Consequences

- Fairness, retries and recovery are testable Postgres queries, not Celery
  internals.
- The Redis cap becomes a dependency of every model call. If Redis is down, the
  cap cannot be taken; the rule for that case is set when the cap is built.
- There is one more process to run, and its service must be restarted if it
  dies.
- A run needs fields for the claim, the sent mark and the retry time
  (`DATA_MODEL.md`).
- The broker redelivery timeout must exceed the claim limit, which is derived
  from the call timeout, prep time and a margin.

## Alternatives considered

- **Celery only.** Rejected: it cannot be fair between users, its delayed
  retries live in worker memory and are lost with the worker, and a lost
  message has no durable record to recover from.
- **Postgres as the only queue, no Celery for analysis.** Rejected: it breaks
  the accepted Celery architecture (`AGENTS.md`, ADR 0006), leaves two job
  systems because chat, export and maintenance stay on Celery, and means
  hand-writing worker management.
