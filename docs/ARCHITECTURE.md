# System architecture

## Executive summary

The MVP is a TypeScript modular monolith. It separates the web application,
HTTP API, and background worker at process boundaries while sharing domain
contracts, database access, and configuration in one repository. This keeps
the first implementation understandable and deployable without creating
premature distributed-service complexity.

The application treats Qwen3-VL as a provided on-premises HTTP API. Model
hosting, GPU scheduling, and model deployment are outside this system.

## System context

```mermaid
flowchart LR
    User[Authenticated user or admin] --> Web[Next.js web application]
    Web --> API[NestJS API]
    API --> DB[(PostgreSQL)]
    API --> Redis[(Redis)]
    API --> Objects[(S3-compatible storage)]
    Worker[NestJS background worker] --> DB
    Worker --> Redis
    Worker --> Objects
    Worker --> Model[Provided Qwen3-VL API]
```

## Repository shape

```text
apps/
  web/       Next.js pages, UI, and browser state
  api/       NestJS HTTP API and domain orchestration
  worker/    BullMQ processors and scheduled maintenance
packages/
  contracts/ Shared Zod schemas and TypeScript types
  database/  Prisma schema, migrations, and database client
  config/    Validated environment configuration
  shared/    Small framework-independent utilities
infra/
  docker/    Container and local infrastructure configuration
```

The team may refine package names while scaffolding, but it must preserve these
ownership boundaries.

## Component responsibilities

### Web application

- Renders authentication, live upload, batch, history, review, chat, and admin
  experiences.
- Calls the API through the same origin when deployed.
- Holds no privileged storage or database credentials.
- Treats API responses as the source of truth.
- Polls durable job status; it does not own processing state.

### API

- Authenticates sessions and enforces role permissions.
- Validates requests and owns all product state transitions.
- Creates upload intents, submissions, batches, analysis runs, reviews, and
  deletion requests.
- Reads and writes PostgreSQL through the shared Prisma package.
- Issues constrained object-storage operations.
- Enqueues work after durable records exist.
- Exposes a versioned `/api/v1` browser contract and generated OpenAPI schema.

### Worker

- Claims durable BullMQ jobs.
- Fetches and preprocesses image inputs.
- Calls the Qwen adapter.
- Validates versioned model output and performs up to two repair attempts.
- Computes verdicts using the pinned decision policy.
- Writes immutable results and failure attempts transactionally.
- Generates exports, thumbnails, summaries, and deletion maintenance work.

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

### Redis and BullMQ

Redis holds BullMQ coordination, job leases, short-lived cache entries, and
rate-limit state. PostgreSQL remains authoritative. Rebuilding Redis must not
destroy product records or make completed work disappear.

### Qwen adapter

One adapter owns model endpoint configuration, authentication, timeouts,
request mapping, response mapping, and streaming support. Domain services do
not depend on provider-specific response shapes.

## Core data flow

```mermaid
sequenceDiagram
    participant B as Browser
    participant A as API
    participant S as Object storage
    participant Q as Redis/BullMQ
    participant W as Worker
    participant M as Qwen API
    participant D as PostgreSQL

    B->>A: Create upload/submission
    A->>D: Pin active versions and create pending run
    A-->>B: Upload instructions and run ID
    B->>S: Upload image
    B->>A: Confirm upload
    A->>Q: Enqueue analysis
    W->>Q: Claim job
    W->>S: Read image
    W->>M: Analyze image with pinned instructions
    M-->>W: Structured response
    W->>W: Validate and compute verdict
    W->>D: Commit result and audit state
    B->>A: Poll run status
    A-->>B: Completed analysis
```

Upload transport may be implemented through short-lived presigned URLs or API
streaming. The domain contract must not depend on that transport. Presigned
uploads are preferred for large bulk jobs.

## Analysis pipeline

Live and bulk submissions use one pipeline:

1. Validate metadata and decoded image content.
2. Store or reference the original by exact content hash.
3. Create an independent submission and pinned analysis run.
4. Reuse an eligible immutable result or enqueue inference.
5. Normalize the image and strip derivative EXIF data.
6. Render the pinned guideline and prompt template.
7. Call Qwen and validate the versioned response.
8. Retry invalid output up to two times.
9. Apply the pinned backend decision policy.
10. Commit the successful run or immutable failure attempt.

Live jobs receive higher queue priority than bulk jobs. Running work is never
preempted.

## Consistency and concurrency

- Use PostgreSQL transactions for state transitions and audit events.
- Use optimistic version columns for guidelines, reviews, and mutable batch
  metadata.
- Create outbox-style queue intents in the same transaction as durable state,
  or use an equivalent recovery mechanism, so a process crash cannot lose work.
- Give every worker operation an idempotent run/attempt key.
- Never rely on a browser request remaining connected for analysis completion.
- Lock or compare versions before setting a new primary run.

## Technology stack

| Area | Choice | Reason |
| --- | --- | --- |
| Language | TypeScript | One language across web, API, worker, and contracts. |
| Web | Next.js | Mature React application framework. |
| API/worker | NestJS | Explicit modules, dependency injection, validation, and testing. |
| ORM | Prisma | Typed PostgreSQL access and versioned migrations. |
| Database | PostgreSQL | Transactions, constraints, JSONB, and strong audit support. |
| Queue | BullMQ and Redis | Priorities, retries, progress, cancellation, and Node support. |
| Files | S3-compatible storage | Durable object lifecycle independent of the database. |
| Local files | MinIO | Production-compatible local object-storage API. |
| Contracts | Zod | Shared runtime validation and static types. |
| Image processing | Sharp | Decoding, orientation, metadata removal, and derivatives. |
| Browser tests | Playwright | Cross-browser end-to-end coverage. |
| Containers | Docker Compose | Reproducible local multi-process environment. |

Pin concrete supported versions during scaffolding. Do not adopt a release
candidate without an explicit decision.

## Deployment model

The deployment contains independently scalable containers for:

- Web.
- API.
- High-priority live worker.
- Bulk worker.
- Maintenance worker or scheduled worker process.

PostgreSQL, Redis, object storage, and the provided model API are configured
dependencies. Docker Compose supports local development. Production topology,
orchestration, and GPU infrastructure are outside the current specification.

## Observability

- Correlate HTTP requests, submissions, runs, queue jobs, and model calls with
  generated identifiers.
- Emit structured logs without image bytes, cookies, passwords, secrets, chat
  bodies, or full model payloads.
- Track queue depth, wait time, processing time, model latency, retry count,
  failure category, and deletion backlog.
- Keep an append-only business audit trail separate from operational logs.

## Scaling path

The MVP can scale horizontally by adding stateless API containers and separate
worker pools. Queue priority protects live latency while bulk workers consume
remaining capacity. PostgreSQL and object storage remain shared authoritative
services.

Split a component into a separate service only after measured load or ownership
boundaries justify the operational cost. Keep the model adapter isolated so a
provider or protocol change does not require a domain rewrite.

## Architecture boundaries

- No multi-tenant abstractions are required for the MVP.
- No database access from client components.
- No model provider objects outside the adapter.
- No final verdict mutation without a review event.
- No deletion through ad hoc object-storage operations.
- No use of Redis as the only record of a job or decision.

