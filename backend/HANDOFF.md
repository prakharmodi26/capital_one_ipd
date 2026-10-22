# Backend handoff: Sprint 1 (Prakhar)

Branch: `sprint-1-prakhar`. This note is for the frontend and for anyone
building on the backend. For how to run it, see `backend/README.md`.

## What is done

| Task | State |
| --- | --- |
| 2.1 Scaffold Django API and domain modules | Done. `backend/` with `config/`, `modules/`, `shared/`, `GET /api/v1/health`. |
| 2.4 Validated env config and secret examples | Done. Startup exits naming the missing variable, never its value. `backend/.env.example`. |
| 2.5 Baseline models and migrations | Done. 10 models; migrations run on an empty DB and are safe to re-run. |
| Shared API plumbing | Done. Request IDs, response and error envelopes, pagination, OpenAPI. |
| Local Postgres, Redis, MinIO | Compose file at `infra/docker/compose.yaml`. |
| Stub endpoints for the frontend | Done. 18 paths, listed below. |
| 2.8 Logging and readiness | Done. Every log line is JSON with a request ID. Every request gets one summary line. Passwords and tokens are hidden. New `GET /api/v1/ready` checks the database. The final endpoint review happens once the endpoints have real logic. | 
| Access requests | Done. People can ask for an account from the login page. An admin approves or rejects it in the app. Approving makes a normal user with the password they picked. The admin never sees it. No email. |

Not done yet: real authentication (tier B: backlog 3.2 and 3.5) and all real
endpoint logic. See "What is not built".

## Important: the endpoints return fake data

Endpoints still listed as stubbed in "Sprint 1 stubs" in
`docs/API_CONTRACT.md` return **fixed fake data** and do not read or write the
database. An upload returns new IDs but stores nothing. The shapes come from the
real serializers, so the contract should not change much when the logic is
filled in. The fake data lives in `shared/stubs.py`.

The one real part is the sign-in plumbing: real session cookies and real CSRF
checks, so the frontend's protected-route handling will keep working when real
auth replaces the stub.

## Quick start for the frontend

1. Start the backend (see `backend/README.md`). API base: `http://localhost:8000/api/v1`.
2. Interactive docs and the full contract: `http://localhost:8000/api/docs`
   (raw schema at `/api/schema`). Generate types from the schema if you like.
3. Demo accounts (password `password` for both):
   - `user@example.com` (role `user`)
   - `admin@example.com` (role `admin`)
4. Call `GET /auth/session` first. It returns 401 when signed out, but it also
   sets the `csrftoken` cookie.
5. Send credentials with every request (`credentials: "include"`) and send the
   cookie value back as the `X-CSRFToken` header on every POST, PATCH and
   other state-changing request, once signed in.

CORS and a Vite dev proxy are **not configured yet**. The simplest fix is to
proxy `/api` to `localhost:8000` in `vite.config`. Tell me if you would rather
have CORS added on the backend.

## Response shapes

- Success, single item: `{"data": {...}}`
- Success, list: `{"data": [...], "pagination": {"page", "page_size", "total_items", "total_pages"}}`.
  Use `?page=` and `?page_size=` (default 25, max 100).
- Error: `{"error": {"code", "message", "request_id", "field_errors": [{"field", "message"}]}}`
- Exceptions: `GET /health` and `GET /ready` return plain objects without the `data` wrapper.
- Every response has an `X-Request-ID` header.
- Timestamps are ISO 8601 UTC. IDs are UUID strings.

Error codes you will see: `UNAUTHENTICATED` (401), `INVALID_CREDENTIALS` (401),
`FORBIDDEN` (403, including a missing CSRF token), `NOT_FOUND` (404),
`GUIDELINE_CONFLICT` (409), `PAYLOAD_TOO_LARGE` (413),
`UNSUPPORTED_MEDIA_TYPE` (415), `VALIDATION_ERROR` (400).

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

These now use the database. See `docs/API_CONTRACT.md` for fresh-database and
demo admin provisioning behavior.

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
| `POST /submissions` | signed in | Multipart form with a `file` field. JPEG or PNG only (415 otherwise), max 20 MB (413). Returns 202 `{submission_id, run_id, status: "queued"}`. Upload and submission are one call for now. |
| `GET /submissions` | signed in | Paginated list. |
| `GET /submissions/{id}` | signed in | One submission with its status and verdict. |
| `GET /submissions/{id}/runs` | signed in | Paginated runs for that submission. |
| `GET /submissions/{id}/download` | signed in | The original image (a 1x1 PNG in the stub). |
| `GET /analysis-runs/{id}` | signed in | Full run: provenance versions, result with four characteristics, verdict. |
| `GET /analysis-runs/{id}/status` | signed in | Light status for polling. |
| `GET /review-queue` | signed in | Submissions whose verdict is `needs_review`. |
| `GET /history` | signed in | All submissions. Optional filter `?status=queued\|processing\|succeeded\|failed\|cancelled`. A bad value returns 400. |

### Fake data you can rely on

| Submission ID | Filename | State |
| --- | --- | --- |
| `00000000-0000-4000-8000-0000000000b1` | harbor.png | succeeded, verdict `aligned` |
| `00000000-0000-4000-8000-0000000000b2` | storefront.png | succeeded, verdict `needs_review` |
| `00000000-0000-4000-8000-0000000000b3` | broken.png | failed, no result or verdict |
| `00000000-0000-4000-8000-0000000000b4` | new_upload.png | processing |

Their runs are `...0000000000c1` to `...0000000000c4` in the same order. The
four characteristics in a result are `lighting`, `color_balance`,
`focal_point` and `framing`, each assessed as `pass`, `fail`,
`not_applicable` or `uncertain`. The characteristic shape is provisional.

## What is not built

- Real authentication against the `User` table (tier B, next).
- Review decision endpoints (`POST /analysis-runs/{id}/review-events`), retry,
  reanalyze, chat, batches, deletion and audit. They are outside Sprint 1 scope
  and are not in the schema.
- Celery workers and queues (Alejandro, 2.6), CI (Samir, 2.7), readiness
  checks and structured logging (Sreeram, 2.8).
- CORS or a Vite proxy.
- - Celery workers and queues (Alejandro, 2.6) and CI (Samir, 2.7). Once 2.6
  lands, `/ready` will also check Redis and file storage, and Celery tasks will
  carry the request ID too.

## Decisions worth knowing

- Django 5.2 LTS, Python 3.12, Postgres 16. Sessions use Django's built-in
  session framework, not a custom table (`docs/DATA_MODEL.md`).
- The `User` model is custom (email login, immutable username, `role`,
  `status`) and was created before the first migration, which Django requires.
- Append-only and immutable rules are enforced on the models for guideline
  versions, activations, review events and audit events. Bulk queryset
  `update()` and `delete()` bypass that guard.
- Envelope choice: always wrap in `data`. Recorded in `docs/API_CONTRACT.md`.
