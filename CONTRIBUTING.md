# Contributing

This repository uses documentation-first development. A change is complete
only when the implementation, tests, migrations, and relevant documentation
agree.

## Before starting

1. Read `AGENTS.md`.
2. Read the product and domain documents related to the task.
3. Check `docs/decisions/` for constraints that affect the design.
4. Identify whether the task changes agreed behavior or implements it.
5. Resolve specification conflicts before writing code.

## Change rules

- Keep changes scoped to one coherent outcome.
- Do not mix product changes with unrelated refactors.
- Add dependencies only when they have a clear owner and documented purpose.
- Add a Django migration for every database schema change.
- Never edit a migration that may have run in another environment.
- Preserve backward readability for stored analysis results through explicit
  schema versions and adapters.
- Use UTC for persisted timestamps.
- Avoid storing secrets or real production images in the repository.

## Required documentation updates

| Change | Required document |
| --- | --- |
| Product behavior or scope | `docs/PRODUCT_SPEC.md` |
| User or system workflow | `docs/WORKFLOWS.md` |
| Component boundary or technology | `docs/ARCHITECTURE.md` and an ADR |
| Entity, lifecycle, or retention | `docs/DATA_MODEL.md` |
| Prompt, schema, model, or chat behavior | `docs/AI_INTEGRATION.md` |
| Authentication or authorization | `docs/SECURITY_AND_PERMISSIONS.md` |
| HTTP convention or endpoint behavior | `docs/API_CONTRACT.md` |
| Delivery order or milestone | `docs/IMPLEMENTATION_PLAN.md` |

## Testing expectations

Test behavior at the lowest useful level:

- Unit tests for domain policies and state machines.
- Integration tests for PostgreSQL, Redis queues, and object storage.
- Contract tests for the vision-model adapter and versioned model output.
- API tests for authentication, authorization, validation, and concurrency.
- End-to-end tests for critical live, review, batch, and deletion workflows.

Do not call the real vision-model service in ordinary automated tests. Use a
faithful adapter stub with success, malformed-response, timeout, and failure
fixtures.

## Logging

Every log line is one line of JSON, printed to the terminal. Each line has the
time, the level, where it came from, and a `request_id`. All lines from the
same request share the same `request_id`, so you can search for one ID and see
everything that happened during that request. The Celery workers are the
exception: Celery prints its own plain-text lines there, with only the message.

On top of that, every request gets one summary line from the `access` logger:
what was called, what status came back, how long it took, and who called it.

How to log in your code:

```python
import logging

logger = logging.getLogger(__name__)

logger.info("Analysis queued", extra={"submission_id": submission.id})
```

- Put the details in `extra`, not inside the message text. Then each detail
  becomes its own field you can search on.
- Pick the level like this:
  - `info`: a normal thing happened
  - `warning`: something odd happened, but we handled it
  - `error`: something broke and someone should look
- Inside an `except` block, use `logger.exception(...)`. It adds the error and
  where it happened.

Don't log passwords, cookies, tokens, image bytes, where files are stored, or
the full text of guidelines, prompts, model replies or chat messages. IDs,
statuses, sizes and timings are fine.

As a backup, any field with `password`, `secret`, `token`, `cookie`,
`authorization`, `csrf` or `session` in its name shows up as `[REDACTED]`. This
only checks field names, not the message text, so don't rely on it.

To see more or fewer logs, set `LOG_LEVEL` in `backend/.env` to `DEBUG`,
`INFO`, `WARNING` or `ERROR`.

## Pull request checklist

- [ ] The change matches the product specification.
- [ ] Permission checks exist in the API.
- [ ] State transitions are transactional and auditable.
- [ ] Tests cover the main path and meaningful failure paths.
- [ ] Database changes include a migration and rollback consideration.
- [ ] Logs exclude secrets and sensitive payloads.
- [ ] Relevant documentation is updated.
- [ ] No evolving contract is presented as finalized without team agreement.
