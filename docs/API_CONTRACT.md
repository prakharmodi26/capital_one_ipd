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

Stubbed now: submissions (upload, list, detail, runs, download), analysis
runs, `review-queue` and `history`.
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
- Every successful sign-in issues a new session id and the previous one stops
  working, including when the user was already signed in on that session.
- The session id travels only in the `sessionid` cookie: `HttpOnly`,
  `SameSite=Lax`, and `Secure` whenever `DEBUG` is false (local development over
  plain `http://localhost` sets `DEBUG=true`). The cookie and the server-side
  session last `SESSION_LIFETIME_SECONDS` (default 8 hours) from sign-in; activity
  does not extend them. `POST /auth/logout` deletes the server-side session and
  the cookie, answers 204, and the old id stops working.
- Failed sign-ins are counted in Redis per email + client IP (default 5) and per
  client IP (default 20) in a 15 minute window. Over the email + IP limit,
  sign-in returns 429 `RATE_LIMITED` with a `Retry-After` header, even for a
  correct password. Over the per-IP limit, a wrong password returns 429 instead
  of 401, but a correct password still signs in, because behind a reverse proxy
  every browser shares one address and blocking it would lock everyone out.
  The response is identical for existing and unknown emails. A successful
  sign-in resets the email + IP counter. Limits are set by
  `LOGIN_MAX_FAILURES_PER_ACCOUNT`, `LOGIN_MAX_FAILURES_PER_IP` and
  `LOGIN_FAILURE_WINDOW_SECONDS`. If Redis is unreachable the limiter allows
  the attempt and logs a warning.

Permissions are enforced in the API on every route. A missing or expired session
returns 401 `UNAUTHENTICATED`; a signed-in user calling an admin-only route gets
403 `FORBIDDEN`. Roles and account status are read on every request, so a
deactivated user or a demoted admin loses access immediately. Only health,
readiness, sign-in and `POST /access-requests` are public; every other route
needs a session. `backend/tests/test_permissions.py` lists the rule for each route
and fails when a route has none.

### Users: admin only where mutating

- `GET /users`
- `POST /users`
- `PATCH /users/{id}` for role/status changes.
- `POST /users/{id}/password-reset`

### Your own profile: any signed-in user

- `GET /me`
- `PATCH /me` changes `name`, `team` and/or `preferences` (a JSON object that
  replaces the old one). Role, status, email and username cannot be changed here.
- `POST /me/password` changes your own password. Send
  `{current_password, new_password}`. Returns 204.
  - A wrong current password gives a 400 error on `current_password`.
  - The new password follows the same rules as making a user, and it must be
    different from the current one.
  - You stay signed in on a new session id. Your other sessions are signed out.

### Guideline administration

- `GET /guidelines/active`
- `GET /guidelines/versions`
- `GET /guidelines/versions/{id}`
- `POST /guidelines/answer-cards` to start generating an answer card from
  Markdown (admin).
- `GET /guidelines/answer-cards/{id}` to read that generation's status and, when
  done, the validated card.
- `POST /guidelines/tests` for temporary test sessions.
- `POST /guidelines/versions` for `Save and use`.
- `POST /guidelines/versions/{id}/activate` for rollback/reactivation.
- Import/export may use these resources with Markdown content negotiation.

Temporary test resources must not enter ordinary submission or history lists
and may be held only for the editor session.

Guideline reads, saves, and activations use the database. All reads require a
session; writes require an active admin. Responses retain the version fields
`id`, `sequence`, `markdown`, `contract_version`, `content_hash`, `created_by`
(username), `created_at`, and `is_active`. Lists are paginated, newest sequence
first. `is_active` derives from the singleton pointer, not a mutable flag on
historical versions.

`POST /guidelines/versions` accepts `markdown` and `expected_sequence` (the
active version loaded by the editor). It creates and activates a new version
in one transaction and returns `201`. A stale sequence returns `409` with
`GUIDELINE_CONFLICT`, creating neither a version nor an activation. Markdown
must be nonblank; its exact whitespace is preserved and its UTF-8 bytes are
SHA-256 hashed. Contract version remains `1`; grammar validation is deferred.
New sequences increase beyond all saved versions, including after reactivation.

On a fresh database, the active read returns `404` and the version list is
empty. The guidelines page treats that `404` as "no guideline yet", and an
admin creates the first version from the editor with `expected_sequence: 0`.
The first save creates the singleton pointer atomically. Later saves and
activations lock that row, so only one version is active after each committed
write.

`POST /guidelines/versions/{id}/activate` returns `200` with the activated
version. The body is optional; `expected_sequence` (the active version the
caller last saw) makes a stale activation return `409` `GUIDELINE_CONFLICT`
without changing anything. Activating a version older than the current one is
recorded as a `rollback` activation; otherwise it is recorded as `activate`. It changes only the active pointer and appends a
`GuidelineActivation` recording the previous version and actor. Saved content,
hashes, and creation metadata remain unchanged. Unknown IDs return `404`.
General administrative audit events are a separate backlog item.

#### Answer card generation

`POST /guidelines/answer-cards` takes `markdown` (at most 60,000 characters in the
first version, because the compile call must fit the model context) and returns
`202` with a generation id; it keeps no guideline version. Generation takes
minutes, which is longer than the 120-second cap on synchronous model calls
(ADR 0008), so it runs as a background job under ADR 0003 and the editor polls
`GET /guidelines/answer-cards/{id}`. The read returns a status (`running`,
`succeeded`, `failed`), and on success the validated card (`AI_INTEGRATION.md`)
with its `guideline_hash` and any non-blocking warnings (for example quotes not
found verbatim in the guideline). A failure returns a safe error category and no
card. A generation is bound to the admin who started it and is discarded with
the editor session.

`POST /guidelines/versions` additionally requires `answer_card`: the card the
admin reviewed. The API runs the same validation as generation (meta-schema,
unique ids, the fixed photo summary block) and compares `answer_card.guideline_hash`
with the hash of `markdown`. A missing card, an invalid card or a hash mismatch
returns `422` and creates neither a version nor an activation. Version reads
return `answer_card`; a version stored before the current card format returns it
converted to the current format.

#### Temporary tests

Both endpoints require an admin session and CSRF token, return `200` with the
standard data envelope and `Cache-Control: no-store`, and retain no resource.

- `POST /guidelines/tests`: multipart `markdown` (1 to 100,000 characters) and
  `file` (JPEG/PNG, at most 20 MB). Returns `{analysis, context}`. Analysis has
  a validated `test-v0` result, backend preview verdict `needs_review` and
  provisional prompt/schema/policy and model provenance. `context` is signed
  browser-held data for chat, not a durable analysis identifier.
- `POST /guidelines/tests/messages`: multipart `context`, the same `file`, and
  `messages` (JSON array of alternating `{role, content}` objects, beginning
  and ending with a user message). Accepts up to ten previous turns and one
  new question, with at most 4,000 characters per message. Returns `{answer}`.
  The tested candidate and result come from signed context; chat cannot change
  them. To test an edited candidate, run another analysis.

Uploads are decoded, MIME/extension checked, bounded to 40 million pixels,
orientation-normalized, resized to at most 2,048 pixels per side and stripped
of metadata in memory. No temporary upload is written to disk. Invalid inputs
return `400`, invalid media `415`, oversize images `413`, a guideline, image
and chat that exceed the model's context or output budget
`400 MODEL_INPUT_TOO_LONG`, and unavailable or invalid model replies
`502 MODEL_UNAVAILABLE`. Each request makes one model call without retries.
Closing needs no delete request: the editor drops the image, signed context and
messages. There is no list/read endpoint for temporary tests.

### Upload and live submission

- `POST /uploads` accepts an authenticated multipart JPEG or PNG upload,
  validates the decoded image, stores it through the backend storage adapter,
  and creates an upload record.
- `POST /submissions` creates a live submission and analysis run. It accepts an
  optional `context` (instructions and context for this image, at most 2,000
  characters). The text is stored with the run and returned with it.
- `GET /submissions`
- `GET /submissions/{id}`
- `GET /submissions/{id}/runs`
- `POST /submissions/{id}/reanalyze`
- `GET /submissions/{id}/download` streams an authorized original download.

Scaffolding may combine upload and submission creation while preserving durable
state, authenticated backend storage access, and the 20 MB validation boundary.

### Analysis runs

- `GET /analysis-runs/{id}` returns the pinned card version, the user's `context`,
  the photo summary (with `response_to_user` when context was given), one answer
  per criterion (`answer`, `score` or null, `evidence`, `weight`, `must_pass`) and
  the mood words. It carries no overall verdict until a decision policy exists.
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
- `POST /batches/{id}/start` (optionally with a `context` that applies to every
  image in the batch, stored with each run).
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

### Users

These work on the real users table, as do sign-in and session authentication.

- `GET /users`: any signed-in person can see the list of users. Passwords are
  never included.
- `POST /users`: admin only. Makes a new account.
  Send `{email, username, password, role}`. Role is optional and defaults to
  `user`.
  - The email can't already be used (capital letters don't matter).
  - The username can't already be used.
  - The password needs 10 or more characters and can't be too simple (like
    all numbers or a common password).
  - If something is wrong, you get a 400 error saying which field.
- `PATCH /users/{id}`: admin only. Change someone's role or turn their account
  off and on. Send `{role}` and/or `{status}`.
  - Turning an account off (`"deactivated"`) also signs them out everywhere.
  - You can't remove the last admin. You get a 409 `LAST_ADMIN` error.
- `POST /users/{id}/password-reset`: admin only. Sets a new password for
  someone. Send `{password}`. There is no email, so the admin tells the person
  their new password. This also signs them out everywhere.

### Access requests

People without an account can ask for one. The account is only made if an
admin says yes. There is no email. Admins see the requests in the app.

- `POST /access-requests`: anyone, no sign-in needed. Send
  `{email, username, password, reason}`.
  - Same email, username and password rules as making a user.
  - One waiting request per email.
  - If the email or username already has an account, you get a 400 error.
- `GET /access-requests`: admin only. Shows the requests that are waiting,
  oldest first. Add `?status=approved` or `?status=rejected` to see old ones.
- `POST /access-requests/{id}/approve`: admin only. Makes a normal user
  account with the password the person picked. If someone already made that
  account in the meantime, you get a 409 `ACCOUNT_EXISTS` error.
- `POST /access-requests/{id}/reject`: admin only. Says no. No account is
  made, and the person can ask again later.
- Each request can only be decided once. Trying again gives a 409
  `REQUEST_DECIDED` error.
- The password is scrambled (hashed) as soon as it arrives. Admins never see
  it. After the request is decided, we delete the scrambled copy too.
