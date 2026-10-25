# System architecture

## Executive summary

The MVP uses a React frontend and a Python/Django modular-monolith backend.
Django REST Framework exposes the application API, and Celery runs background
work in separate processes. The Django API and Celery workers share Python
domain services, Django models, validation, and configuration in one
repository. This keeps the first implementation understandable and deployable
without creating premature distributed-service complexity.

The application treats Qwen3-VL, served through a provided on-premises vLLM
deployment, as an external HTTP API. Model hosting, GPU scheduling, and model
deployment are outside this system.

Workers also prepare each image and run a code-only measurement stage (Pillow,
NumPy, OpenCV, scikit-image) whose results are stored with the analysis.
`VISUAL_ANALYSIS.md` defines this stage. It adds no service. Each guideline
version carries an answer card that an admin generates and reviews; the card
tells the analysis which criteria to score (`AI_INTEGRATION.md`).

## System context

```mermaid
flowchart LR
    User[Authenticated user or admin] --> Web[React frontend]
    Web --> API[Python Django REST API]
    API --> DB[(PostgreSQL)]
    API --> Redis[(Redis and Celery broker)]
    API --> Objects[(S3-compatible storage)]
    Worker[Celery background worker] --> DB
    Worker --> Redis
    Worker --> Objects
    Worker -->|Qwen adapter and OpenAI Python SDK| Model[Provided vLLM and Qwen3-VL API]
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
```

The Django API and Celery workers import the same domain modules. They run as
separate processes but are not separate services or separate codebases. The
team may refine package names while scaffolding, but it must preserve these
ownership boundaries.

## Component responsibilities

### React frontend

- Renders authentication, live upload, batch, history, review, chat, and admin
  experiences.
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
- Creates submissions, batches, analysis runs, reviews, and deletion requests.
- Reads and writes PostgreSQL through the Django ORM.
- Reads and writes image objects through an isolated storage adapter.
- Enqueues Celery work after durable records exist.
- Calls the Qwen adapter synchronously only for admin temporary guideline
  tests, which persist nothing (ADR 0008).
- Exposes a versioned `/api/v1` browser contract and generated OpenAPI schema.

### Celery workers

- Claim live, bulk, chat, export, and maintenance jobs through Redis.
- Fetch and preprocess image inputs, extract whitelisted metadata, and compute
  the measurement pack (`VISUAL_ANALYSIS.md`).
- Call the Qwen adapter for the card call and the summary call.
- Validate versioned model output with Pydantic and perform up to two repair
  attempts.
- Sanitize output.
- Compute verdicts using the pinned decision policy once one exists (none yet).
- Write immutable results and failure attempts transactionally through the
  Django ORM.
- Generate exports, thumbnails, summaries, and deletion maintenance work.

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

Redis acts as the Celery broker and holds job coordination, leases, short-lived
cache entries, and rate-limit state. PostgreSQL remains authoritative.
Rebuilding Redis must not destroy product records or make completed work
disappear.

Analysis uses two queues, `live` and `bulk`, chosen from the submission source.
Live priority comes from queue separation, not Redis message priorities: a
dedicated live worker serves only `live`, and bulk workers serve `bulk` and
`live`. Workers acknowledge late and prefetch one task so a live job never waits
behind a prefetched bulk backlog. A queue message carries only the run ID; the
worker re-reads the run from PostgreSQL and skips it unless it is still `queued`.
Runs are enqueued after the creating transaction commits. A periodic task
(`analysis.reconcile_queued_runs`, run by Celery beat) re-sends runs that stay
`queued` longer than `ANALYSIS_RECONCILE_AFTER_SECONDS`. Recovering runs stuck in
`processing` is not built yet.

### Qwen adapter

One Python adapter owns model endpoint configuration, authentication, timeouts,
request mapping, response mapping, and streaming support. It serves three request
types: card compilation, card analysis and photo summary, and chat. The adapter uses the
OpenAI Python SDK with the provided Qwen3-VL endpoint's OpenAI-compatible base
URL and credentials. It does not call OpenAI-hosted models. Domain services do
not depend on SDK-specific response objects.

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
    participant M as Qwen API
    participant D as PostgreSQL

    B->>A: Upload image and create submission
    A->>S: Store or reference original image
    A->>D: Pin active versions and create pending run
    A->>Q: Enqueue analysis
    A-->>B: Return submission and run IDs
    W->>Q: Claim job
    W->>S: Read image
    W->>W: Prepare image, read metadata, compute measurements
    W->>M: Answer the card and write the summary (two calls)
    M-->>W: Return structured responses
    W->>W: Validate and sanitize
    W->>D: Commit result and audit state
    B->>A: Poll current run status
    A-->>B: Return completed analysis
```

The backend owns upload and download transport. Image bytes never pass through
Redis, PostgreSQL, or queue payloads.

## Analysis pipeline

Live and bulk submissions use one pipeline:

1. Validate metadata and decoded image content.
2. Store or reference the original by exact content hash.
3. Create an independent submission and pinned analysis run.
4. Reuse an eligible immutable result or enqueue inference.
5. Extract whitelisted metadata from the original.
6. Normalize the image and strip derivative EXIF data.
7. Compute the measurement pack on the prepared image (stored, not sent to the
   model).
8. Render the pinned answer card, the prompt templates and the user's context.
9. Call Qwen to answer the card and, in parallel, to write the photo summary;
   validate the versioned responses.
10. Retry invalid output up to two times.
11. Sanitize the output.
12. Apply the pinned backend decision policy, when one exists.
13. Commit the successful run or immutable failure attempt.

Live jobs receive higher queue priority than bulk jobs. Running work is never
preempted.

## Consistency and concurrency

- Use Django transaction blocks and PostgreSQL constraints for state
  transitions and audit events.
- Use optimistic version columns for guidelines, reviews, and mutable batch
  metadata.
- Create outbox-style queue intents in the same transaction as durable state,
  or use an equivalent recovery mechanism, so a process crash cannot lose work.
- Give every Celery operation an idempotent run and attempt key.
- Never rely on a browser request remaining connected for analysis completion.
- Lock or compare versions before setting a new primary run.

## Technology stack

| Area | Choice | Reason |
| --- | --- | --- |
| Web interface | React with Vite | Provides the interactive browser interface and a focused development/build workflow. |
| Backend language | Python | Provides one backend language for HTTP, domain logic, workers, image processing, and model integration. |
| API | Django and Django REST Framework | Provide authentication, CSRF protection, ORM integration, validation, administration, and versioned REST endpoints. |
| Worker | Celery | Supports asynchronous tasks, priorities, retries, progress, cancellation, and scheduled maintenance. |
| ORM and migrations | Django ORM and Django migrations | Keep database models and reviewed schema changes in the Python application. |
| Database | PostgreSQL | Provides transactions, constraints, JSONB, and strong audit support. |
| Queue broker | Redis | Coordinates Celery jobs and transient state while PostgreSQL remains authoritative. |
| Files | S3-compatible storage | Keeps durable image and export lifecycles independent of the database. |
| Local files | MinIO | Provides a production-compatible local object-storage API. |
| Model contracts | Pydantic | Validates versioned Qwen requests and structured responses at runtime. |
| AI client | OpenAI Python SDK | Calls the provided Qwen3-VL endpoint through its OpenAI-compatible API format. |
| AI boundary | Provider-neutral Python adapter | Isolates SDK objects, endpoint configuration, error mapping, and model-specific request details from domain services. |
| Model serving | Provided vLLM deployment with Qwen3-VL | Supplies the external OpenAI-compatible vision-model endpoint without making model hosting part of the application. |
| Image processing | Pillow | Decodes images, normalizes orientation, reads whitelisted metadata, removes derivative metadata, and creates thumbnails. |
| Numeric analysis | NumPy | Computes luminance, tone, balance, and colorfulness statistics. |
| Computer vision | OpenCV (`opencv-contrib-python-headless`) | Computes sharpness, noise, edge density, dominant colors, saliency, and line angles. |
| Color science | scikit-image | Converts to Lab and computes ΔE2000, chroma, and color cast. |
| API documentation | drf-spectacular | Generates OpenAPI documentation from Django REST Framework endpoints. |
| Python tests | pytest and pytest-django | Cover domain logic, Django integration, permissions, and state transitions. |
| Containers | Docker Compose | Provides a reproducible local multi-process environment. |

Pin concrete supported versions during scaffolding. Do not adopt a release
candidate without an explicit decision.

## Deployment model

The deployment contains independently scalable containers for:

- React static assets and web entry point.
- Django REST API served through an ASGI-capable production server.
- High-priority live Celery workers.
- Bulk Celery workers.
- Celery maintenance workers and scheduler.

PostgreSQL, Redis, object storage, and the provided vLLM/Qwen3-VL API are
configured dependencies. Docker Compose supports local development. Production
topology, orchestration, and GPU infrastructure are outside the current
specification.

## Observability

- Correlate HTTP requests, submissions, runs, Celery jobs, and model calls with
  generated identifiers.
- Emit structured logs without image bytes, cookies, passwords, secrets, chat
  bodies, or full model payloads.
- Track queue depth, wait time, processing time, model latency, retry count,
  failure category, and deletion backlog.
- Keep an append-only business audit trail separate from operational logs.

## Scaling path

The MVP can scale horizontally by adding stateless Django API containers and
separate Celery worker pools. Queue priority protects live latency while bulk
workers consume remaining capacity. PostgreSQL and object storage remain shared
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
- No final verdict mutation without a review event.
- No deletion through ad hoc object-storage operations.
- No use of Redis as the only record of a job or decision.
