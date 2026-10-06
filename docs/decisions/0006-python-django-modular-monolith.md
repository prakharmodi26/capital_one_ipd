# ADR 0006: Python and Django modular monolith

- **Status:** Accepted.
- **Date:** 2026-09-20.
- **Replaces:** the earlier TypeScript and Prisma decisions (ADRs 0001 and 0002,
  removed; see git history).
- **Partially supersedes:** ADR 0003 for queue implementation.

## Context

The team decided to use React for the frontend and Python for backend
application code and model integration. The product needs an interactive
browser interface, an HTTP API, asynchronous live and bulk analysis, scheduled
maintenance, relational data, object storage, and an adapter for the provided
Qwen3-VL API.

## Decision

Use a Python and Django modular monolith with these boundaries:

- React with Vite for the browser interface.
- Django and Django REST Framework for HTTP, authentication, authorization,
  administration, REST endpoints, and domain orchestration.
- Celery workers with Redis as the broker for live, bulk, chat, export, and
  maintenance jobs.
- Django ORM and Django migrations for PostgreSQL access and schema changes.
- Pydantic for versioned model request and response contracts.
- Pillow for image decoding, normalization, metadata removal, and derivatives.
- S3-compatible object storage, with MinIO for local development.
- The OpenAI Python SDK behind a provider-neutral Python adapter for the
  supplied Qwen3-VL endpoint's OpenAI-compatible API.
- A provided, externally managed vLLM deployment for serving Qwen3-VL.

Run the Django API and Celery workers as independently scalable processes that
import the same domain modules. The React frontend sends uploads through
authenticated Django endpoints; it does not access object storage directly.

## Consequences

- Python is the backend runtime language.
- Django supplies authentication, CSRF protection, ORM transactions,
  migrations, and administration in one framework.
- Celery provides one prioritized live and bulk analysis pipeline.
- Django ORM and migrations own database access and schema changes. Reviewed
  `RunSQL` operations may express PostgreSQL constraints that Django cannot
  declare directly.
- Pydantic validates model-facing runtime contracts.
- Pillow handles image processing.
- React provides the separate browser interface while Django owns application
  state and authorization.
- The OpenAI Python SDK communicates with the provided Qwen endpoint; it does
  not imply use of OpenAI-hosted models.
- PostgreSQL as the system of record, S3-compatible object storage, Redis as
  transient coordination, immutable history, queue recovery, and the model
  adapter are unchanged and described in `ARCHITECTURE.md`.
