# Brand Image Alignment Platform

An internal web application that analyzes photographs against a company's brand
guidelines. The system stores every submitted image, produces a structured
analysis, routes uncertain cases to human review, and supports follow-up chat
about each result.

This repository currently contains the agreed product and architecture
specification. Application scaffolding is the next implementation step.

## MVP capabilities

- Email and password authentication with `user` and `admin` roles.
- Live and bulk JPEG/PNG analysis through a provided on-premises Qwen3-VL API.
- Versioned Markdown brand guidelines with temporary testing and rollback.
- Backend-calculated verdicts: `aligned`, `not_aligned`, or `needs_review`.
- Shared history, human-review queue, append-only review trail, and shared chat.
- PostgreSQL metadata, S3-compatible image storage, and Redis-backed jobs.
- Dockerized development and deployment artifacts.

## Chosen stack

- TypeScript monorepo managed with pnpm workspaces.
- Next.js for the web application.
- NestJS for the API and background worker.
- Prisma ORM with PostgreSQL.
- BullMQ with Redis for asynchronous work.
- S3-compatible object storage, with MinIO for local development.
- Zod for shared runtime contracts and Sharp for image preprocessing.
- VLLM with Qwen3 VL

## Documentation

Read these documents before implementation:

1. [Product specification](docs/PRODUCT_SPEC.md)
2. [Architecture](docs/ARCHITECTURE.md)
3. [Workflows](docs/WORKFLOWS.md)
4. [Data model](docs/DATA_MODEL.md)
5. [AI integration](docs/AI_INTEGRATION.md)
6. [Security and permissions](docs/SECURITY_AND_PERMISSIONS.md)
7. [API contract](docs/API_CONTRACT.md)
8. [Implementation plan](docs/IMPLEMENTATION_PLAN.md)

Coding agents must also follow [AGENTS.md](AGENTS.md). Human contributors
should read [CONTRIBUTING.md](CONTRIBUTING.md).

## Current boundaries

The exact guideline grammar, characteristic definitions, judgment rules, and
model-output schema are evolving implementation contracts. Their versioning and
safety boundaries are decided, but their final content will be refined while
the team builds and tests the MVP.

Evaluation datasets, fine-tuning, corporate SSO, external clients, webhooks,
email notifications, ZIP uploads, and multi-brand tenancy are outside the MVP.

