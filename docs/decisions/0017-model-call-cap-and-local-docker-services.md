# ADR 0017: The model-call cap: how it works; local Docker services

- **Status:** Accepted.
- **Date:** 2026-11-06.
- **Amends:** ADR 0012 (it names the cap and leaves open the rule for an
  unreachable Redis, what a waiting call does and what the guideline test
  answers) and ADR 0016 (the setting names).

## Context

ADR 0012 decided that a shared Redis counter limits every model call to 16 at
once, with 4 slots kept for live photos, that a slot expires on its own if its
holder dies, and that a call waits for a free slot. It deliberately left open
what happens when Redis cannot be reached, and it did not say how a call that
runs inside a web request (the admin guideline test) can wait. A worker has the
opposite constraint: it holds a claim on its run that expires after the call
timeout plus a margin, so a wait with no end would look like a crash.

## Decision

**Where.** The cap lives in the model adapter (`shared/vision.py`,
`shared/model_cap.py`), so every caller is covered with no change in the
callers' logic: the analysis worker, answer-card generation and the guideline
test, including its chat messages. The caller says who it is when it builds the
adapter (`QwenAdapter(origin)`). The origins are `live`, `batch`,
`card_generation` and `guideline_test`. The analysis worker uses `batch` for a
run that takes its turn in the bulk rotation and `live` for every other run,
including a batch photo retried by hand.

**How.** The slots are a Redis sorted set. A member is one running call and its
score is the time the slot expires, taken from the Redis clock. A caller removes
the expired members, adds itself, and counts; if the count is above its limit it
removes itself and tries again after a short random pause. So two callers racing
for the last slot never both get it, and they never exceed the cap. The limit is
`MODEL_CALL_CAP`, except for `batch` calls, which stop at `MODEL_CALL_CAP -
MODEL_CALL_LIVE_RESERVE`: they may take a slot only while more than the reserve
is free. The other three origins may use any free slot. `MODEL_CALL_LIVE_RESERVE`
must be below `MODEL_CALL_CAP`, or batch photos could never run.

**One slot is one HTTP call.** A slot is taken just before the request and
released as soon as the reply arrives, not while the reply is checked. The two
calls of one photo take a slot each, which is why 8 photos in flight (2 live and
6 batch) are at most 16 calls. A slot expires the call's own timeout plus 30
seconds after it was taken, so a holder that dies frees it without any
cleanup, and a 600-second answer-card call keeps its slot for as long as it may
run.

**A full cap.**

- A worker call, and answer-card generation, wait up to
  `MODEL_CALL_WAIT_SECONDS` (60 s). That must stay below
  `ANALYSIS_CLAIM_MARGIN_SECONDS`, which startup checks, so a waiting worker is
  never mistaken for a crashed one. If no slot frees up the call fails as
  `model_busy`, which is retried by the queue like any busy model (ADR 0011). It
  is not an outage, so it does not pause the batches (ADR 0012). Answer-card
  generation records the failure code `model_busy`.
- The guideline test runs inside a web request, so it waits only
  `MODEL_CALL_TEST_WAIT_SECONDS` (10 s). If none frees up it answers `503
  MODEL_BUSY` with `Retry-After: 5`, and the model has not been called.

**Redis unreachable.** The call goes ahead without a slot and a warning is
logged ("Model call cap unavailable; calling without a slot"). Worker concurrency
still bounds the load, and a cap that stops all model work whenever the transient
coordination store is down would turn a cache outage into a product outage. The
Redis client uses short timeouts, so the check costs a failing call a moment, not
a hang.

**Seeing the slots.** Each slot taken writes one log line, "Model slot taken",
with the origin, `slots_in_use`, `slot_cap` and the milliseconds waited.
`redis-cli ZCARD brandphoto:model-call-slots` counts the slots from outside.

**Local Docker services.** `infra/docker/compose.yaml` starts the whole product
with one `docker compose up`: Postgres, Redis, MinIO, a one-shot migrate, the API
on uvicorn, the live worker (`-Q live`, `LIVE_WORKER_CONCURRENCY`, default 2),
the batch worker (`-Q bulk,live`, `BATCH_WORKER_CONCURRENCY`, default 6), the
scheduling process and the web app. The images are built from `backend/Dockerfile`
(uv, non-root, slim) and `frontend/Dockerfile` (the production build on nginx
with `/api` passed to the API). There is no Celery beat service. Workers log JSON
like the API, so the fields of the log lines survive.

## Consequences

- The cap is only as exact as Redis is reachable: with Redis down, up to
  `LIVE_WORKER_CONCURRENCY` plus `BATCH_WORKER_CONCURRENCY` photos with two calls
  each are in flight, 16 at the defaults, and the model's own limit still holds.
- A call that finds the cap full holds its worker for up to a minute. Live and
  batch workers are sized so that does not happen at the defaults (16 slots for 16
  calls); it appears when an operator lowers the cap below the concurrency.
- Waiters do not queue in order. A live call may use the reserve, so it is never
  stuck behind batch calls, but two batch calls waiting for the same slot are
  served at random.
- The cap is Alignly's own limit. If the model is swapped, change the settings,
  not the code (ADR 0016).

## Alternatives considered

- **Refuse model calls when Redis is down.** Rejected: it makes a coordination
  outage stop live uploads that the model could serve.
- **A Lua script for the counter.** Rejected for now: the add, count and back off
  steps give the same guarantee with plain commands, and are testable with an
  in-process Redis stand-in.
- **A semaphore per process.** Rejected: the cap must hold across the live worker,
  the batch worker, the API and answer-card generation.
- **Wait with no end in a worker.** Rejected: the claim would expire while the
  worker waits and the scheduler would recover a run that is not lost.
- **Hold the slot for the whole try.** Rejected: image preparation and reply checks
  would count against the model's capacity.
