# API contract outline

## Purpose and status

The Django REST Framework API supports the React browser application. There is
no external client API or API-key authentication in the MVP. The frontend and
API use one origin when deployed.

This document defines endpoint groups and conventions. Django REST Framework
serializers, Pydantic model-integration schemas, and generated OpenAPI become
the detailed executable contract after scaffolding.

## Base conventions

- Base path: `/api/v1`.
- Transport: HTTPS outside local development.
- Authentication: secure server-managed session cookie.
- Request and response bodies: JSON unless uploading/downloading content.
- Identifiers: UUID strings.
- Timestamps: ISO 8601 UTC.
- List navigation: page-based server-side pagination for the MVP.
- State-changing requests: CSRF protected.
- Concurrency: expected version supplied for protected mutable aggregates.

## Health and readiness

Two endpoints tell you if the server is OK. Neither needs you to be logged in.

| Endpoint | Question it answers | Answer |
| --- | --- | --- |
| `GET /api/v1/health` | Is the server running? | Always `200 {"status": "ok"}` while it's up. |
| `GET /api/v1/ready` | Can it actually do work right now? | `200` if the database answers, `503` if it doesn't. |

`/ready` when everything works (200):

```json
{"status": "ok", "checks": {"database": "ok"}}
```

`/ready` when the database is down (503):

```json
{"status": "unavailable", "checks": {"database": "error"}}
```

The response only says which check failed. The reason goes to the server logs.
Checks for Redis and file storage get added once the app uses them.

## Response envelope

Successful responses are always wrapped: a single resource returns
`{"data": {...}}` and a list returns `{"data": [...], "pagination": {...}}`.
`GET /api/v1/health` and `GET /api/v1/ready` don't use this wrapper (see  "Health and readiness").
Every response carries an `X-Request-ID` header (a client-supplied value is
kept only if it is a valid UUID).

List responses include:

```json
{
  "data": [],
  "pagination": {
    "page": 1,
    "page_size": 25,
    "total_items": 0,
    "total_pages": 0
  }
}
```

## Error envelope

```json
{
  "error": {
    "code": "REVIEW_CONFLICT",
    "message": "The verdict changed after this page was loaded.",
    "request_id": "uuid",
    "field_errors": []
  }
}
```

Messages must be safe for users. Logs and restricted diagnostics may contain
additional details keyed by `request_id`.

Expected status codes include:

| Status | Use |
| --- | --- |
| `200`/`201` | Successful read or creation. |
| `202` | Durable asynchronous work accepted. |
| `400` | Invalid request shape or state-independent validation. |
| `401` | No valid session. |
| `403` | Authenticated actor lacks permission. |
| `404` | Resource unavailable to the actor. |
| `409` | Optimistic concurrency or invalid current-state conflict. |
| `413` | Image exceeds the upload limit. |
| `415` | Unsupported or invalid media type. |
| `422` | Semantic validation failed. |
| `429` | Rate limit exceeded. |
| `500` | Unexpected internal failure. |
| `502`/`503` | Model or required dependency unavailable. |

## Sprint 1 stubs

Until each endpoint has real logic, it serves fixed fake data through its real
serializers, so the OpenAPI schema at `/api/schema` is already the contract.
Sign-in is real: `/auth/login`, `/auth/logout` and `/auth/session` use the
`User` table, real session cookies and CSRF. Create the first admin with
`python manage.py bootstrap_admin`; there are no demo accounts.
Fetch `GET /auth/session` first to receive the CSRF cookie, and send it back as
the `X-CSRFToken` header on state-changing requests.

Stubbed now: users, guideline read/save/activate, submissions (upload,
list, detail, runs, download), analysis runs, `review-queue` and `history`.
Upload and submission creation are combined in `POST /submissions` (multipart
`file`); there is no separate `/uploads` yet. Not stubbed: batches, chat,
deletion, audit, reanalyze, retry and review events.

## Endpoint groups

Names are provisional; behavior is authoritative.

### Authentication

- `POST /auth/login`
- `POST /auth/logout`
- `GET /auth/session`

Sign-in safeguards:

- `POST /auth/login` requires a valid CSRF token like every other
  state-changing request. Call `GET /auth/session` first to receive the cookie
  and send it back as `X-CSRFToken`. A missing or wrong token returns 403
  `FORBIDDEN`.
- A successful sign-in issues a new session id; the previous one stops working.
- Failed sign-ins are counted in Redis per email + client IP (default 5) and per
  client IP (default 20) in a 15 minute window. Over a limit, sign-in returns
  429 `RATE_LIMITED` with a `Retry-After` header, even for a correct password.
  The response is identical for existing and unknown emails. A successful
  sign-in resets the email + IP counter. Limits are set by
  `LOGIN_MAX_FAILURES_PER_ACCOUNT`, `LOGIN_MAX_FAILURES_PER_IP` and
  `LOGIN_FAILURE_WINDOW_SECONDS`. If Redis is unreachable the limiter allows
  the attempt and logs a warning.

### Users: admin only where mutating

- `GET /users`
- `POST /users`
- `PATCH /users/{id}` for role/status changes.
- `POST /users/{id}/password-reset`

### Guideline administration

- `GET /guidelines/active`
- `GET /guidelines/versions`
- `GET /guidelines/versions/{id}`
- `POST /guidelines/tests` for temporary test sessions.
- `POST /guidelines/versions` for `Save and use`.
- `POST /guidelines/versions/{id}/activate` for rollback/reactivation.
- Import/export may use these resources with Markdown content negotiation.

Temporary test resources must not enter ordinary submission or history lists
and may be held only for the editor session.

### Upload and live submission

- `POST /uploads` accepts an authenticated multipart JPEG or PNG upload,
  validates the decoded image, stores it through the backend storage adapter,
  and creates an upload record.
- `POST /submissions` creates a live submission and analysis run.
- `GET /submissions`
- `GET /submissions/{id}`
- `GET /submissions/{id}/runs`
- `POST /submissions/{id}/reanalyze`
- `GET /submissions/{id}/download` streams an authorized original download.

Scaffolding may combine upload and submission creation while preserving durable
state, authenticated backend storage access, and the 20 MB validation boundary.

### Analysis runs

- `GET /analysis-runs/{id}`
- `GET /analysis-runs/{id}/status`
- `POST /analysis-runs/{id}/retry`
- `GET /analysis-runs/{id}/review-events`
- `POST /analysis-runs/{id}/review-events`

Review creation includes `expected_version`, target verdict, and required
comment. The API returns `409` for stale state.

### Shared chat

- `GET /analysis-runs/{id}/messages`
- `POST /analysis-runs/{id}/messages`
- A streaming endpoint or transport may deliver assistant tokens.

Messages cannot be patched or deleted individually.

### Batches

- `POST /batches`
- `GET /batches`
- `GET /batches/{id}`
- `PATCH /batches/{id}` for permitted metadata.
- `POST /batches/{id}/uploads`
- `POST /batches/{id}/start`
- `POST /batches/{id}/cancel`
- `POST /batches/{id}/retry-failures`
- `GET /batches/{id}/export?format=csv|json`

Membership changes fail after processing starts.

### Review queue and history

- `GET /review-queue`
- `GET /history`

Both use server-side filtering and pagination. The backend owns the filter
grammar and publishes it through OpenAPI rather than duplicating it in the
React frontend.

### Deletion: admin only

- `POST /deletions` schedules deletion with a reason.
- `GET /deletions` lists Recently Deleted.
- `POST /deletions/{id}/restore`

There is no browser endpoint that bypasses the ten-day lifecycle.

### Audit: admin only

- `GET /audit-events`

Raw model response access, if exposed, must be a separately authorized admin
operation and itself create an audit event.

## Asynchronous behavior

Creation endpoints return durable resource and run IDs before work begins.
Browser polling must use the stored processing status, not Celery or Redis
internals.
Repeated status reads are safe. A browser disconnect does not cancel work.

## Deferred external API

Future machine clients may reuse selected `/api/v1` domain capabilities with
scoped service credentials. That work requires stable integration
documentation, rate limits, and idempotency keys. It must not create a second
analysis implementation. No service credentials are implemented for the MVP.
