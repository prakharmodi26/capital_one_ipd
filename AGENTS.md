# Repository instructions for coding agents

## Start here

Before changing code, read the documents relevant to the task:

1. `docs/PRODUCT_SPEC.md` for required behavior and scope.
2. `docs/ARCHITECTURE.md` for component boundaries and technology choices.
3. `docs/WORKFLOWS.md` for state transitions and end-to-end behavior.
4. `docs/DATA_MODEL.md` for ownership, immutability, and retention rules.
5. `docs/AI_INTEGRATION.md` for model and chat boundaries.
6. `docs/SECURITY_AND_PERMISSIONS.md` for authorization requirements.
7. `docs/API_CONTRACT.md` for HTTP conventions.
8. `docs/IMPLEMENTATION_PLAN.md` for sequencing, not product truth.

If documents conflict, use this precedence order:

1. `docs/PRODUCT_SPEC.md` and accepted decision records.
2. Domain-specific documents under `docs/`.
3. `docs/IMPLEMENTATION_PLAN.md`.
4. Code comments and task descriptions.

Stop and surface a conflict instead of silently choosing new product behavior.

## Code discovery

This repository uses `codebase-memory-mcp` to maintain a knowledge graph.

1. Run `index_repository` when the project is not indexed or the index is stale.
2. Use `search_graph` to find functions, classes, routes, and variables.
3. Use `trace_path` for callers, dependencies, and data flow.
4. Use `get_code_snippet` after resolving an exact qualified name.
5. Use `query_graph` for complex structural questions.
6. Use `get_architecture` for a high-level codebase view.

Use ordinary text search for string literals, error messages, configuration,
non-code files, or when graph results are insufficient.

## Architecture rules

- Build a React frontend and a Python/Django modular-monolith backend. Run the
  Django API and Celery workers as separate processes that share Python domain
  modules, Django models, validation, and configuration.
- The API and worker own all database and object-storage access. The web app
  must not access PostgreSQL or object storage with privileged credentials.
- Use Django migrations for every schema change. Never use runtime schema sync
  or manual production changes.
- Store image bytes in S3-compatible object storage, never in PostgreSQL.
- Treat Redis as transient coordination infrastructure, not durable truth.
- Access the provided Qwen API through the OpenAI Python SDK behind a
  provider-neutral Python adapter. Do not use OpenAI-hosted models.
- Keep live and bulk analysis on one pipeline. Live work has queue priority.
- Do not introduce microservices, external API keys, model hosting, or an
  evaluation subsystem without an accepted architecture decision.

## Domain invariants

- Historical guideline versions, analysis runs, model responses, review
  events, audit events, and chat messages are immutable.
- Every analysis pins its guideline, prompt, schema, and model provenance.
- A guideline change never reprocesses historical analyses automatically.
- The backend computes the verdict from validated characteristic results and
  the versioned decision policy. The model does not authoritatively set it.
- Chat never changes an analysis or verdict.
- Review changes are append-only and require comments and authenticated actors.
- A regular user may resolve only `needs_review`; an admin may change any
  verdict. Concurrent stale writes must fail cleanly.
- Reanalysis creates a new run and chat. The latest successful run is primary;
  a failed newer run does not replace it.
- Duplicate submissions have independent histories and deletion lifecycles,
  even when image bytes are shared. A result is never reused between runs.
- Admin deletion is recoverable for ten days. Permanent deletion retains only
  the minimal audit tombstone defined in the specification.
- Store timestamps in UTC and render them in the user's local timezone.

## Security and data handling

- Authenticate browser users with server-managed secure cookies. Do not store
  authentication tokens in browser storage.
- Enforce authorization in the API, not only in the UI.
- Never expose model, database, Redis, or object-storage credentials to the
  browser.
- Validate decoded image content, MIME type, extension, dimensions, and size.
- Normalize orientation, strip EXIF metadata from derivatives, and preserve the
  original unless it enters the deletion lifecycle.
- Treat guideline text, filenames, image content, model output, and chat text as
  untrusted input.
- Do not log image bytes, passwords, cookies, secrets, or full model payloads.

## Implementation and verification

- Keep React components, Django views, serializers, and Celery tasks thin. Put
  domain rules in testable Python services and versioned contracts.
- Prefer explicit state machines and transactions over implicit side effects.
- Add tests for permission boundaries, state transitions, concurrency,
  deletion, retries, deduplication, and schema validation.
- Run the smallest relevant checks while developing and all repository checks
  before completing a substantial change. Document commands after scaffolding.
- Do not invent final characteristic rules or a final output schema. Version
  evolving contracts and update `docs/AI_INTEGRATION.md` when they change.
- Update the relevant specification in the same change as behavior. Add or
  supersede a decision record for a material architecture change.
- Preserve unrelated work and never rewrite committed migrations or decision
  records.

## Scope reminders

The MVP is a single-company, single-brand, English-only web application. It has
no publishing workflow, external client API, evaluation database, model
training, coordinate annotations, private chats, or email notifications.
