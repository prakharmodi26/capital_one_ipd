# Backend handoff: Sprint 1 (Prakhar), with the Sprint 3 contract

Branch: `sprint-1-prakhar`. This note is for the frontend and for anyone
building on the backend. For how to run it, see `backend/README.md`.

## Sprint 3 contract update

The API contract for the analysis worker, batches and real history is published
before the logic exists, so the frontend can build against the final shapes now
(`docs/API_CONTRACT.md`, decision records `docs/decisions/0011` to `0016`).

- **New endpoints** (final shapes): `GET /analysis-runs/{id}/attempts`, `POST
  /analysis-runs/{id}/retry` and `GET /submissions/{id}/thumbnail` (now real,
  see below), and every batch endpoint (`/batches`, `/batches/{id}`, `/photos`,
  `/uploads`, `/start`, `/cancel`, `/retry-failures`; still fixed fake data).
- **Changed shapes:** the run now has an answer per criterion of the card (24
  criteria from `prototype/samples/sample-card-v3.json`), `context`, `try_count`,
  `max_tries`, `retry_at`, `error_code`, `error_message`, `can_retry`,
  `provenance` and null `measurements`. The status has the same state fields and
  no queue position. A submission has `uploaded_by` (`{id, username}`) and the
  failure fields of its latest run; the context and the pinned guideline are on
  the run. `can_retry` is a hint for the UI (offer Retry or not); the server
  accepts a retry of any failed run.
  `GET /history` has the filters `filename`, `status`, `uploaded_by`,
  `created_from`, `created_to`, `batch_id`, `guideline_version_id` and `source`.
- **Removed:** `GET /review-queue`, the verdict fields (`computed_verdict`,
  `effective_verdict`) and the four fixed characteristics. There is no verdict
  or pass/fail until a decision policy exists. The admin guideline test
  (`POST /guidelines/tests`) lost its provisional `test-v0` result with a
  preview verdict and pass/fail characteristics: it answers the answer card for
  the text, and returns `409 NO_ANSWER_CARD` when that text has no card yet.
- **Now real (the analysis pipeline):** `POST /submissions` (stored in MinIO,
  with the optional `context` stored on the run), `GET /submissions/{id}/download`,
  `GET /submissions/{id}/thumbnail` and `GET /analysis-runs/{id}`, `/status`,
  `/attempts` and `POST /analysis-runs/{id}/retry`. A worker really analyzes each
  upload; poll the status endpoint. A stored run is read from the database; the
  fixed stub runs below, and the stub runs the batch photos link to, stay readable
  under their ids.
- **Now real (data and Docker):** `GET /submissions`, `/submissions/{id}`,
  `/submissions/{id}/runs` and `GET /history` read the database, with `uploaded_by`
  and the history filters. Stub photos are gone from all of them, and the download and
  thumbnail have no stub fallback. `docker compose up` starts the whole product, and a
  Redis cap limits concurrent model calls (`backend/README.md`, ADR 0017). The admin
  guideline test answers `503 MODEL_BUSY` when the cap stays full.
- **Enforced now:** `409 NO_ANSWER_CARD` on live uploads. A guideline version is
  always saved with its answer card (`GUIDELINE_REQUIRE_ANSWER_CARD` is gone).
  `429 RATE_LIMITED` and `409 BATCH_CANCELLING` arrive with the rate-limit and
  batch changes.
- **Stub rules:** records of `demo_user` count as the caller's own, so a regular
  user can retry them and run the batch actions; records of `teammate` are not
  theirs, so only an admin can act on them and a regular user gets `403`. A new
  batch or photo gets a new id that later calls cannot find: use the fixed ids
  below. A real photo and its run are retried by the user who uploaded them or an
  admin.

## What is done

| Task | State |
| --- | --- |
| 2.1 Scaffold Django API and domain modules | Done. `backend/` with `config/`, `modules/`, `shared/`, `GET /api/v1/health`. |
| 2.4 Validated env config and secret examples | Done. Startup exits naming the missing variable, never its value. `backend/.env.example`. |
| 2.5 Baseline models and migrations | Done. 10 models; migrations run on an empty DB and are safe to re-run. |
| Shared API plumbing | Done. Request IDs, response and error envelopes, pagination, OpenAPI. |
| Local Postgres, Redis, MinIO | Compose file at `infra/docker/compose.yaml`. |
| Stub endpoints for the frontend | Done. Listed below. |
| 2.8 Logging and readiness | Done. Every log line is JSON with a request ID. Every request gets one summary line. Passwords and tokens are hidden. New `GET /api/v1/ready` checks the database. The final endpoint review happens once the endpoints have real logic. | 
| Access requests | Done. People can ask for an account from the login page. An admin approves or rejects it in the app. Approving makes a normal user with the password they picked. The admin never sees it. No email. |

Sign-in, bootstrap, CSRF checks, session rotation, sign-in rate limits, user
management and access requests now use real accounts. This integration does
not complete the separate backlog 3.2 and 3.5 work.

## Remaining stub endpoints

The batch endpoints below return **fixed fake data** and do not read or write
the database. The shapes come from the real serializers, so the contract should
not change when the logic is filled in. The fake data lives in `shared/stubs.py`
(its stub submissions, runs and attempts only serve the batch stubs and the fixed
stub run ids below). The submission reads, history, download, thumbnail and
analysis-run endpoints are real for stored photos.

Authentication, user management and access requests use the real `User` table.
Login enforces CSRF before authenticating, rotates the session on success, and
rate-limits failed attempts. See `docs/API_CONTRACT.md` for the limits.

## Quick start for the frontend

1. Start the backend (see `backend/README.md`). API base: `http://localhost:8000/api/v1`.
2. Interactive docs and the full contract: `http://localhost:8000/api/docs`
   (raw schema at `/api/schema`). Generate types from the schema if you like.
3. Create the first admin with `uv run python manage.py bootstrap_admin`.
   There are no built-in demo accounts. Admins can create or approve users.
4. Call `GET /auth/session` first. It returns 401 when signed out, but it also
   sets the `csrftoken` cookie.
5. Send credentials with every request (`credentials: "include"`) and send the
   cookie value back as the `X-CSRFToken` header on every POST, PATCH and
   other state-changing request, including login.

The Vite dev proxy sends `/api` to `localhost:8000`. See `frontend/README.md`.

## Response shapes

- Success, single item: `{"data": {...}}`
- Success, list: `{"data": [...], "pagination": {"page", "page_size", "total_items", "total_pages"}}`.
  Use `?page=` and `?page_size=` (default 25, max 100).
- Error: `{"error": {"code", "message", "request_id", "field_errors": [{"field", "message"}]}}`
- Exceptions: `GET /health` and `GET /ready` return plain objects without the `data` wrapper.
- Every response has an `X-Request-ID` header.
- Timestamps are ISO 8601 UTC. IDs are UUID strings.

Error codes you will see: `UNAUTHENTICATED` (401), `INVALID_CREDENTIALS` (401), `RATE_LIMITED` (429, with `Retry-After`),
`FORBIDDEN` (403, including a missing CSRF token), `NOT_FOUND` (404),
`GUIDELINE_CONFLICT` (409), `PAYLOAD_TOO_LARGE` (413),
`UNSUPPORTED_MEDIA_TYPE` (415), `VALIDATION_ERROR` (400). New 409 codes:
`NO_ANSWER_CARD`, `RUN_NOT_FAILED`, `BATCH_NOT_DRAFT`,
`BATCH_FULL`, `BATCH_EMPTY`, `BATCH_NOT_STARTED`, `BATCH_NOT_CANCELLABLE`,
`BATCH_CANCELLING`, `NOTHING_TO_RETRY`.

## Endpoints

All paths are under `/api/v1`. "Signed in" means any valid session; "admin"
means the `admin` role (a regular user gets 403).

### Auth

| Method and path | Access | Notes |
| --- | --- | --- |
| `POST /auth/login` | public | Body `{email, password}`. Returns `{data: {user}}` and sets the session cookie. Wrong credentials: 401 `INVALID_CREDENTIALS`. |
| `POST /auth/logout` | signed in | 204. Ends the session. |
| `GET /auth/session` | public | 200 `{data: {user}}` when signed in, 401 otherwise. Always sets the CSRF cookie. |

### Users

| Method and path | Access | Notes |
| --- | --- | --- |
| `GET /users` | signed in | Paginated list. |
| `POST /users` | admin | Body `{email, username, password (min 10), role}`. 201. |
| `PATCH /users/{id}` | admin | Body `{role?, status?}`. Use `status: "deactivated"` to deactivate. |
| `POST /users/{id}/password-reset` | admin | 204. |

### Access requests

| Method and path | Who | What it does |
| --- | --- | --- |
| `POST /access-requests` | anyone | Ask for an account. Send `{email, username, password, reason}`. |
| `GET /access-requests` | admin | See waiting requests. `?status=approved` or `?status=rejected` for old ones. |
| `POST /access-requests/{id}/approve` | admin | Say yes. Makes the account. |
| `POST /access-requests/{id}/reject` | admin | Say no. No account is made. |
### Guidelines

These now use the database. See `docs/API_CONTRACT.md` for fresh-database
behavior.

| Method and path | Access | Notes |
| --- | --- | --- |
| `GET /guidelines/active` | signed in | The active version, including its Markdown. |
| `GET /guidelines/versions` | signed in | Paginated list. |
| `GET /guidelines/versions/{id}` | signed in | One version. |
| `POST /guidelines/versions` | admin | Save and use. Body `{markdown, expected_sequence}`. A stale `expected_sequence` returns 409 `GUIDELINE_CONFLICT`. |
| `POST /guidelines/versions/{id}/activate` | admin | Rollback or reactivate. |

### Submissions and analysis

| Method and path | Access | Notes |
| --- | --- | --- |
| `POST /submissions` | signed in | Multipart form with a `file` field and an optional `context`. JPEG or PNG only (415 otherwise), max 20 MB (413). Returns 202 `{submission_id, run_id, status: "queued"}`. Real: stores the photo. |
| `GET /submissions` | signed in | Paginated, newest first. Photos in a draft batch are left out. Real. |
| `GET /submissions/{id}` | signed in | One submission with `uploaded_by` and its latest run's state. Real. |
| `GET /submissions/{id}/runs` | signed in | Paginated runs for that submission, newest first, each in the run shape. Real. |
| `GET /submissions/{id}/download` | signed in | The original image. |
| `GET /submissions/{id}/thumbnail` | signed in | A small JPEG, about 320 px, no metadata. |
| `GET /analysis-runs/{id}` | signed in | Full run: state, provenance, result with one answer per criterion. Real for stored runs. |
| `GET /analysis-runs/{id}/status` | signed in | Light state for polling. No queue position. |
| `GET /analysis-runs/{id}/attempts` | signed in | Each try. Admins also get the model request id and raw replies. |
| `POST /analysis-runs/{id}/retry` | uploader or admin | 202 with the status, for any failed run. 409 `RUN_NOT_FAILED`, or `BATCH_CANCELLING` when the photo's batch is cancelling. |
| `GET /history` | signed in | Started photos, newest first, with the filters in `docs/API_CONTRACT.md`. A bad value returns 400. Real. |

### Batches

All stubs. Everyone can read; the creator or an admin can change.

| Method and path | Notes |
| --- | --- |
| `POST /batches` | Create a draft. Optional `name`. 201. |
| `GET /batches` | Newest first. Filters `created_by`, `status`. |
| `GET /batches/{id}` | The batch with `progress` counts and `waiting_for_model`. |
| `GET /batches/{id}/photos` | The photos, accepted or rejected, with their status. |
| `POST /batches/{id}/uploads` | One multipart `file`. 201; a bad file comes back as a rejected photo. |
| `POST /batches/{id}/start` | Optional `context`. 202. |
| `POST /batches/{id}/cancel` | 200. |
| `POST /batches/{id}/retry-failures` | 202. Re-queues every failed photo, whatever its `can_retry`. |

### Fake data you can rely on

Stub runs (`c1` to `c7`, readable under `/analysis-runs/{id}`) and the stub
submissions they belong to (`...0000000000b1` to `b7`, which no `/submissions` or
`/history` endpoint serves any more):

| Submission ID | Filename | Uploaded by | State |
| --- | --- | --- | --- |
| `00000000-0000-4000-8000-0000000000b1` | harbor.png | demo_user | succeeded, probabilities present |
| `00000000-0000-4000-8000-0000000000b2` | storefront.png | demo_user | succeeded, with context and `response_to_user`, probabilities null |
| `00000000-0000-4000-8000-0000000000b3` | broken.png | demo_user | failed `model_busy` after 3 tries, can retry |
| `00000000-0000-4000-8000-0000000000b4` | new_upload.png | demo_user | processing, try 1 |
| `00000000-0000-4000-8000-0000000000b5` | retrying.png | demo_user | queued with `retry_at` (waiting to retry) |
| `00000000-0000-4000-8000-0000000000b6` | teammate_photo.png | teammate | failed `model_output_invalid`, retry is 403 for a regular user |
| `00000000-0000-4000-8000-0000000000b7` | cut_off.png | demo_user | failed `model_output_too_long`, `can_retry` false (no Retry button; a retry is still accepted) |

Batches (`...000000d00001` to `d00005`; list is newest first):

| Batch | Name | State |
| --- | --- | --- |
| `00000000-0000-4000-8000-000000d00001` | Draft with photos | draft: 2 accepted, 1 rejected (`unsupported_type`) |
| `00000000-0000-4000-8000-000000d00002` | Empty draft | draft, no photos (start gives `BATCH_EMPTY`) |
| `00000000-0000-4000-8000-000000d00003` | Spring campaign | processing, `waiting_for_model`; 3 succeeded, 1 processing, 1 queued, 1 failed |
| `00000000-0000-4000-8000-000000d00005` | Winter set | completed, all succeeded (retry gives `NOTHING_TO_RETRY`) |
| `00000000-0000-4000-8000-000000d00004` | Autumn shoot | completed, by teammate; 2 succeeded, 2 failed (one with `can_retry` false), 1 cancelled |

The 24 criteria in a result are the ones of `prototype/samples/sample-card-v3.json`
(for example `real_and_true_feel`, `bright_readable_lighting`). A result also has
8 mood axes. Answers cycle through `100`, `75`, `50`, `not_applicable` and
`cannot_assess`.

## What is not built

- The remaining, separate backlog 3.2 and 3.5 work.
- Review endpoints and the review queue. They are deferred until a decision
  policy exists (ADR 0015) and are not in the schema.
- Reanalyze, chat, deletion, audit, batch rename and batch export. They are not
  in the schema.
- The real logic behind the remaining Sprint 3 stubs and limits: batches (with
  the fair batch top-up), upload rate limits, and pixel measurements. See
  `docs/decisions/0011` to `0017`.
- A Redis readiness check. `/ready` checks the database and the file storage.
  Celery queues, CI, structured logging and the Vite proxy exist.

## Decisions worth knowing

- Django 5.2 LTS, Python 3.12, Postgres 16. Sessions use Django's built-in
  session framework, not a custom table (`docs/DATA_MODEL.md`).
- The `User` model is custom (email login, immutable username, `role`,
  `status`) and was created before the first migration, which Django requires.
- Append-only and immutable rules are enforced on the models for guideline
  versions, activations, review events and audit events. Bulk queryset
  `update()` and `delete()` bypass that guard.
- Envelope choice: always wrap in `data`. Recorded in `docs/API_CONTRACT.md`.
