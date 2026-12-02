# System architecture

## Executive summary

The MVP uses a React frontend and a Python/Django modular-monolith backend.
Django REST Framework exposes the application API, and Celery runs background
work in separate processes. The Django API and Celery workers share Python
domain services, Django models, validation, and configuration in one
repository. This keeps the first implementation understandable and deployable
without creating premature distributed-service complexity.

The application treats the vision model (today Qwen3-VL, served through a
provided on-premises vLLM deployment) as an external HTTP API. Model hosting, GPU scheduling, and model
deployment are outside this system.

Workers also prepare each image with one shared image-prep step
(`VISUAL_ANALYSIS.md`). A code-only measurement stage (NumPy, OpenCV,
scikit-image) is designed but built last, after a separate go-ahead (ADR 0015).
Neither adds a service. Each guideline version carries an answer card, the
brand's photo rules, written by an admin; the analysis judges every rule in its
own model call (`AI_INTEGRATION.md`, ADR 0019). The scorer is plain Python in
the alignlyPhotos package (`alignlyphotos.scorer`, ADR 0020). The model is any capable
vision model behind an OpenAI-compatible API (ADR 0016).

## System context

```mermaid
flowchart LR
    User[Authenticated user or admin] --> Web[React frontend]
    Web --> API[Python Django REST API]
    API --> DB[(PostgreSQL)]
    API --> Redis[(Redis and Celery broker)]
    API --> Objects[(S3-compatible storage)]
    Sched[Scheduling process] --> DB
    Sched --> Redis
    Worker[Celery workers: live and batch] --> DB
    Worker --> Redis
    Worker --> Objects
    Worker -->|Model adapter and OpenAI Python SDK| Model[Provided OpenAI-compatible vision model]
    API -.->|Temporary guideline tests only| Model
```

## Repository shape

```text
frontend/
  src/          React pages, components, and browser state
  public/       Static assets
  vite.config   Vite development and build configuration
backend/
  config/       Django settings, URL routing, ASGI, Celery, and startup
  modules/      Domain-focused Django applications
  shared/       Cross-domain Python utilities and versioned contracts
  manage.py     Django management entry point
infra/
  docker/       Container and local infrastructure configuration
packages/
  alignlyphotos/   The alignlyphotos Python package; its rule scorer and image
                preparation are the ones the backend runs (ADR 0020)
```

The Django API, the Celery workers and the scheduling process import the same
domain modules. They run as separate processes but are not separate services or
separate codebases. The
team may refine package names while scaffolding, but it must preserve these
ownership boundaries.

## Component responsibilities

### React frontend

- Renders authentication, live upload, batch, history, chat, and admin
  experiences. Review screens wait for a verdict (ADR 0015).
- Calls the Django REST API through the same origin when deployed.
- Holds no database, Redis, model, or object-storage credentials.
- Sends image bytes through authenticated Django endpoints. The backend owns
  object-storage access.
- Treats API responses as the source of truth.
- Polls durable job status; it does not own processing state.

### Django API

- Uses Django and Django REST Framework for HTTP endpoints.
- Authenticates sessions, applies CSRF protection, and enforces role
  permissions.
- Validates requests and owns all product state transitions.
- Creates submissions, batches, analysis runs, and deletion requests. Review
  records wait for a verdict (ADR 0015).
- Reads and writes PostgreSQL through the Django ORM.
- Reads and writes image objects through an isolated storage adapter.
- Sends a live run to the live queue after the record is committed. Everything
  else is sent by the scheduling process.
- Limits uploads and retry presses per user (ADR 0014).
- Calls the model adapter synchronously only for admin temporary guideline
  tests, which persist nothing (ADR 0008).
- Exposes a versioned `/api/v1` browser contract and generated OpenAPI schema.

### Celery workers

- Claim live, batch, chat, export, and maintenance jobs through Redis. An
  analysis worker claims a run atomically in PostgreSQL with a claim token and
  re-reads it; only the claim holder may save (ADR 0012).
- Fetch the original, make or reuse the prepared model copy, and extract
  whitelisted metadata (`VISUAL_ANALYSIS.md`). The measurement pack is added
  last (ADR 0015).
- Call the model adapter once per rule (grouped by `ANALYSIS_RULES_PER_CALL`),
  plus the picture-kind check when a rule names a kind and the display-only
  photo summary call, all in parallel; each
  call takes its own slot from the shared model-call cap (ADR 0019).
- Check every reply (normal stop reason, full JSON Schema, every rule answered
  exactly once). A failed check fails the run at once. There is no repair or
  re-ask (ADR 0011).
- On a connection error, timeout, 429/5xx or a full model-call cap, record the
  attempt and put the run back on `queued` with a retry time instead of waiting
  inside the worker.
- Sanitize output.
- Write immutable results and failure attempts transactionally through the
  Django ORM.
- Compute verdicts using a pinned decision policy once one exists (none yet).
- Generate exports, thumbnails, summaries, and deletion maintenance work.

### Scheduling process

One long-running process, in its own container, ticks about every 2 seconds and
decides what goes onto the Redis queues (ADR 0012). It replaces the Celery beat
sweep. It is safe to run twice because it claims rows under lock, and it takes
time from PostgreSQL. It:

- sends due retries (live runs to the live queue, batch runs back into the fair
  rotation);
- tops up the batch queue fairly, round-robin between users with the oldest
  batch first within a user, up to the configured batch capacity
  (`ANALYSIS_BATCH_QUEUE_CAPACITY`, the batch worker's slots). The capacity
  counts batch runs that are running or sent and not yet claimed; a photo
  retried by hand uses the live queue and no slot. In each round the user whose
  most recent batch send is oldest goes first, and a user with no send in the
  last hour goes before all. A user is the batch's creator. One scheduler tops
  up at a time (a database advisory lock), so the free-slot count and the sends
  are decided together;
- resends a run that was sent but never claimed in time;
- cancels a run that a finishing try or a crash recovery queued again while
  its batch's cancel was being saved;
- recovers a run whose claim expired after a crash: it records an `abandoned`
  attempt, then requeues the run or fails it after the last try;
- pauses batch sending after 5 outage-type model failures in a row, probes the
  model's `/models` endpoint every 10 s and resumes when it answers.

Periodic maintenance that is not about analysis, such as the deletion purge, is
outside this decision.

### PostgreSQL

PostgreSQL is the durable system of record for identities, sessions, metadata,
state, provenance, analyses, reviews, chats, batches, and audit events. Evolving
analysis payloads use versioned `JSONB`; core ownership and state remain typed
relational columns.

### Object storage

S3-compatible object storage holds original images, normalized inference
derivatives, thumbnails, and generated export files. MinIO provides the local
development implementation. PostgreSQL stores generated keys and metadata, not
image bytes.

The React frontend does not access object storage directly. Django streams or
proxies authorized uploads and downloads through the storage adapter. A future
direct-storage optimization requires an explicit architecture update.

### Redis and Celery

Redis acts as the Celery broker and holds job coordination, the model-call cap,
short-lived cache entries, and rate-limit state. PostgreSQL remains
authoritative. Rebuilding Redis must not destroy product records or make
completed work disappear.

Analysis uses two queues, `live` and `bulk` (the batch queue), chosen from the
submission source. Queues are global for the organisation. Live priority comes
from queue separation, not Redis message priorities: one live worker serves only
`live` (2 photos at once), and the batch worker serves `bulk` and `live` (6 at
once). Workers acknowledge late and prefetch one task so a live job never waits
behind a prefetched batch backlog. A queue message carries only the run ID; the
worker claims the run in PostgreSQL and skips it unless it is still `queued`.
Live runs are sent after the creating transaction commits. Batch runs wait as
`queued` in PostgreSQL and the scheduling process feeds the batch queue fairly.

A shared Redis cap limits all model calls (analysis worker, answer-card
generation, guideline test) to 16 at once, with 4 slots kept for live photos.
It sits in the model adapter, so every caller is covered; a slot is held only
while the HTTP call runs, and expires on its own if its holder dies. A call
waits for a free slot for a bounded time; the guideline test's calls wait as long
as a worker's, in shorter tries, before it answers `503 MODEL_BUSY`. If Redis cannot be
reached the call goes ahead and a warning is logged (ADR 0017). The cap, worker
concurrency, retry tries and waits, upload rate limits, call timeout and image
size are all settings (ADR 0016).

Why not Celery alone: it cannot be fair between users and its delayed retries
live in worker memory. Why not PostgreSQL as the only queue: it breaks the
accepted Celery architecture, leaves two job systems and means hand-writing
worker management (ADR 0012).

### Model adapter

One Python adapter owns model endpoint configuration, authentication, timeouts,
request mapping, response mapping, and streaming support. It serves three request
types: card compilation, rule, picture-kind and photo summary calls, and chat. The adapter uses the
OpenAI Python SDK with the configured endpoint's OpenAI-compatible base URL and
credentials (`VISION_MODEL_*`, ADR 0016). It does not call OpenAI-hosted models.
Domain services do not depend on SDK-specific response objects.

Celery workers make every analysis and chat model call for product records.
The one exception is the admin temporary guideline test: the API calls the
adapter in the request, with one attempt and a timeout of at most 120 seconds,
and stores nothing (ADR 0008).

## Core data flow

```mermaid
sequenceDiagram
    participant B as React frontend
    participant A as Django REST API
    participant S as Object storage
    participant Q as Redis/Celery
    participant W as Celery worker
    participant M as Vision model API
    participant D as PostgreSQL

    B->>A: Upload image and create submission
    A->>S: Store or reference original image
    A->>D: Pin active versions and create queued run
    A->>Q: Send live run to the live queue
    A-->>B: Return submission and run IDs
    W->>Q: Receive run ID
    W->>D: Claim run with a claim token
    W->>S: Read image, or the stored model copy
    W->>W: Prepare image, read metadata
    W->>M: One call per rule, the picture-kind check and the summary (in parallel)
    M-->>W: Return structured responses
    W->>W: Check every reply and sanitize
    W->>D: Commit result (claim holder only) or record the attempt
    B->>A: Poll current run status
    A-->>B: Return completed analysis
```

The backend owns upload and download transport. Image bytes never pass through
Redis, PostgreSQL, or queue payloads.

## Analysis pipeline

Live and bulk submissions use one pipeline:

1. Validate metadata and decoded image content.
2. Store the original (physical content may be shared by exact hash) and make
   the display thumbnail.
3. Create an independent submission and pinned analysis run. Refuse with
   `NO_ANSWER_CARD` when the active guideline version has no card.
4. Queue the run. There is no result reuse: every run calls the model
   (ADR 0013).
5. A worker claims the run and extracts whitelisted metadata from the original.
6. Normalize the image and strip derivative EXIF data. The prepared model copy
   is stored once per image and reused on retries.
7. Compute the measurement pack on the prepared image (stored, not sent to the
   model). Deferred until the measurement work lands (ADR 0015).
8. Render the pinned card's rules, the prompt templates and the user's context.
9. Call the model once per rule (grouped by `ANALYSIS_RULES_PER_CALL`) and, when
   a rule names a kind of photo, once for the picture-kind check, and once for
   the display-only photo summary, all in parallel (ADR 0019).
10. Check every reply: normal stop reason, full schema, every rule answered
    exactly once. A reply that fails fails the run at once. There is no repair
    or re-ask (ADR 0011).
11. Sanitize the output.
12. Apply the pinned backend decision policy, when one exists (none yet).
13. Commit the successful run or an immutable failure attempt. A transient
    failure (connection, timeout, 429/5xx, a full model-call cap) puts the run
    back on `queued` with a retry time, up to 3 tries in total.

Live jobs receive higher queue priority than bulk jobs. Running work is never
preempted.

## Consistency and concurrency

- Use Django transaction blocks and PostgreSQL constraints for state
  transitions and audit events.
- Use optimistic version columns for guidelines, reviews (once they exist), and
  mutable batch metadata.
- Keep the run row in PostgreSQL as the durable queue intent; the scheduling
  process resends anything still `queued`, so a process crash cannot lose work.
- Give every Celery operation an idempotent run and attempt key, and let only
  the holder of a run's claim token save its result.
- Never rely on a browser request remaining connected for analysis completion.
- Lock or compare versions before setting a new primary run.

## Technology stack

| Area | Choice | Reason |
| --- | --- | --- |
| Web interface | React with Vite | Provides the interactive browser interface and a focused development/build workflow. |
| Backend language | Python | Provides one backend language for HTTP, domain logic, workers, image processing, and model integration. |
| API | Django and Django REST Framework | Provide authentication, CSRF protection, ORM integration, validation, administration, and versioned REST endpoints. |
| Worker | Celery | Supports asynchronous tasks, separate priority queues, progress, cancellation, and scheduled maintenance. Analysis retries and scheduling are decided in PostgreSQL (ADR 0012). |
| ORM and migrations | Django ORM and Django migrations | Keep database models and reviewed schema changes in the Python application. |
| Database | PostgreSQL | Provides transactions, constraints, JSONB, and strong audit support. |
| Queue broker | Redis | Coordinates Celery jobs and transient state while PostgreSQL remains authoritative. |
| Files | S3-compatible storage | Keeps durable image and export lifecycles independent of the database. |
| Local files | MinIO | Provides a production-compatible local object-storage API. |
| Model contracts | Pydantic | Validates versioned model requests and structured responses at runtime. |
| AI client | OpenAI Python SDK | Calls the configured vision-model endpoint through its OpenAI-compatible API format. |
| AI boundary | Provider-neutral Python adapter | Isolates SDK objects, endpoint configuration, error mapping, and model-specific request details from domain services. |
| Model serving | Provided vLLM deployment (today Qwen3-VL-32B) | Supplies the external OpenAI-compatible vision-model endpoint without making model hosting part of the application. Any capable vision model behind that API can replace it (ADR 0016). |
| Image processing | Pillow | Decodes images, normalizes orientation, reads whitelisted metadata, removes derivative metadata, and creates thumbnails. |
| Numeric analysis | NumPy (added with the measurement work, ADR 0015) | Computes luminance, tone, balance, and colorfulness statistics. |
| Computer vision | OpenCV (`opencv-contrib-python-headless`; added with the measurement work) | Computes sharpness, noise, edge density, dominant colors, saliency, and line angles. |
| Color science | scikit-image (added with the measurement work) | Converts to Lab and computes ΔE2000, chroma, and color cast. |
| API documentation | drf-spectacular | Generates OpenAPI documentation from Django REST Framework endpoints. |
| Python tests | pytest and pytest-django | Cover domain logic, Django integration, permissions, and state transitions. |
| Containers | Docker and Docker Compose | Run the whole product locally with one `docker compose up`. |

Pin concrete supported versions during scaffolding. Do not adopt a release
candidate without an explicit decision.

## Deployment model

Alignly runs locally with Docker (ADR 0012). A backend Dockerfile and Compose
services provide independently scalable containers for:

- Django REST API served through an ASGI-capable production server.
- The live Celery worker (serves only the live queue, 2 photos at once).
- The batch Celery worker (serves the batch and live queues, 6 photos at once).
- The scheduling process.
- React static assets and web entry point.

next to PostgreSQL, Redis and MinIO. The provided vision-model API is a
configured dependency. One `docker compose up` starts the product
(`infra/docker/compose.yaml`; the images are built from `backend/Dockerfile`, a uv-based
non-root image shared by the API, both workers, the scheduler and a one-shot
`migrate`, and `frontend/Dockerfile`, which serves the production build on nginx with
`/api` passed to the API). Every service reads `backend/.env`, has a restart policy,
and has a healthcheck where one is meaningful; the workers get a stop grace period
longer than a wait for a model-call slot plus one model call. There is no Celery beat service. Worker counts are
`LIVE_WORKER_CONCURRENCY` and `BATCH_WORKER_CONCURRENCY`. Extra workers without a
settings change sit idle, which is safe. Hosting on a cluster, production topology
and GPU infrastructure are outside the current specification.

## Observability

- Correlate HTTP requests, submissions, runs, Celery jobs, and model calls with
  generated identifiers.
- Emit structured logs without image bytes, cookies, passwords, secrets, chat
  bodies, or full model payloads.
- Track queue depth, wait time, processing time, model latency, retry count,
  failure code, and deletion backlog.
- Keep an append-only business audit trail separate from operational logs.

## Scaling path

The MVP can scale horizontally by adding stateless Django API containers and
separate Celery worker pools. Queue priority protects live latency while bulk
workers consume remaining capacity, and the shared model-call cap keeps the
total below what the model endpoint serves well. PostgreSQL and object storage remain shared
authoritative services.

Split a component into a separate service only after measured load or ownership
boundaries justify the operational cost. Keep the model adapter isolated so a
provider or protocol change does not require a domain rewrite.

## Architecture boundaries

- No multi-tenant abstractions are required for the MVP.
- No database or object-storage access from the React frontend.
- No model provider objects outside the Python adapter.
- No additional model-hosting service in the MVP. A specialist model, such as a
  subject detector, requires an accepted decision record.
- No final verdict mutation without a review event (once verdicts exist).
- No deletion through ad hoc object-storage operations.
- No use of Redis as the only record of a job or decision.
