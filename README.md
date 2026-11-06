# Brand Image Alignment Platform

An internal web application that analyzes photographs against a company's brand
guidelines. The system stores every submitted image, scores it on every
criterion of the guideline's answer card, writes a short photo summary, and
supports follow-up chat about each result. Verdicts and routing uncertain cases
to human review are deferred until a decision policy exists.

The browser app is called **Alignly**. To run it locally, see
[backend/README.md](backend/README.md) and [frontend/README.md](frontend/README.md).

## MVP capabilities

- Email and password authentication with `user` and `admin` roles.
- Live and bulk JPEG/PNG analysis through a provided OpenAI-compatible vision
  model (today an on-premises Qwen3-VL).
- Versioned Markdown brand guidelines with temporary testing and rollback.
- Shared history, batches, and shared chat.
- Deferred: backend-calculated verdicts (`aligned`, `not_aligned`, or
  `needs_review`), the human-review queue, and the append-only review trail.
- PostgreSQL metadata, S3-compatible image storage, and Redis-backed jobs.
- Dockerized development and deployment artifacts.

## Chosen stack

- React with Vite for the browser application.
- Python with Django and Django REST Framework for the backend API.
- Celery with Redis for asynchronous workers and scheduled maintenance.
- Django ORM and Django migrations with PostgreSQL.
- S3-compatible object storage, with MinIO for local development.
- Pydantic for versioned model contracts and Pillow for image processing.
- OpenAI Python SDK behind a provider-neutral adapter for the provided
  vision-model endpoint.
- vLLM as the externally managed serving layer for the provided endpoint
  (today Qwen3-VL); any capable vision model behind an OpenAI-compatible API
  can replace it.
- pytest and pytest-django for backend automated testing.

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
email notifications, server-side ZIP uploads (the browser opens a zip itself),
and multi-brand tenancy are outside the MVP.
