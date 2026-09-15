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
- Add a Prisma migration for every database schema change.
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
- Contract tests for the Qwen adapter and versioned model output.
- API tests for authentication, authorization, validation, and concurrency.
- End-to-end tests for critical live, review, batch, and deletion workflows.

Do not call the real Qwen service in ordinary automated tests. Use a faithful
adapter stub with success, malformed-response, timeout, and failure fixtures.

## Pull request checklist

- [ ] The change matches the product specification.
- [ ] Permission checks exist in the API.
- [ ] State transitions are transactional and auditable.
- [ ] Tests cover the main path and meaningful failure paths.
- [ ] Database changes include a migration and rollback consideration.
- [ ] Logs exclude secrets and sensitive payloads.
- [ ] Relevant documentation is updated.
- [ ] No evolving contract is presented as finalized without team agreement.

