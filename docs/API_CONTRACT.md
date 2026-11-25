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
| `GET /api/v1/ready` | Can it actually do work right now? | `200` if the database and the image storage answer, `503` if either doesn't. |

`/ready` when everything works (200):

```json
{"status": "ok", "checks": {"database": "ok", "storage": "ok"}}
```

`/ready` when the database is down (503):

```json
{"status": "unavailable", "checks": {"database": "error", "storage": "ok"}}
```

The response only says which check failed. The reason goes to the server logs.
There is no Redis check yet. The Docker Compose healthcheck of the API uses `/ready`.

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
    "code": "GUIDELINE_CONFLICT",
    "message": "The guideline changed after this page was loaded.",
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
| `429` | Rate limit exceeded. The body carries `RATE_LIMITED` and a `Retry-After` header. |
| `500` | Unexpected internal failure. |
| `502`/`503` | Model or required dependency unavailable. `503 MODEL_BUSY` means every model-call slot stayed taken (the guideline test only). |

## The contract and what is built

Every endpoint in this contract reads and writes the database. The fixed fake data
that served the frontend while the logic was being built is gone, and the OpenAPI
schema at `/api/schema` is the executable contract (ADRs 0011 to 0017).

Sign-in is real: `/auth/login`, `/auth/logout` and `/auth/session` use the
`User` table, real session cookies and CSRF. Create the first admin with
`python manage.py bootstrap_admin`; there are no demo accounts.
Fetch `GET /auth/session` first to receive the CSRF cookie, and send it back as
the `X-CSRFToken` header on state-changing requests.

Built: `POST /submissions` (the photo is stored, the optional `context` is stored
with the run, and a run is queued), `GET /submissions`, `GET /submissions/{id}`,
`GET /submissions/{id}/runs`, `GET /history`, `GET /submissions/{id}/download`,
`GET /submissions/{id}/thumbnail`, the four analysis-run endpoints (run, status,
attempts and retry), and every batch endpoint (create, list, get, photos,
uploads, start, cancel and retry failures). A submission, a history row and a
batch photo carry `uploaded_by`. Live uploads, Retry presses and batch uploads
are rate limited per user (`429 RATE_LIMITED`, see "Upload rate limits"). Not
built and not in the schema: chat, deletion, audit, reanalyze, batch rename and
batch export. The review queue and review events are gone (ADR 0015).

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
- Each accepted sign-in attempt is appended to the administrative audit log:
  success, generic invalid-credentials failure, or rate-limited rejection.
  Sign-out and account creation, role/status changes, and password resets are
  also audited. Failure events do not include the submitted email, password,
  or client IP. Request correlation IDs are recorded when available.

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

`POST /guidelines/versions` accepts `answer_card`, `markdown` and `expected_sequence` (the
active version loaded by the editor). It creates and activates a new version
in one transaction and returns `201`. A stale sequence returns `409` with
`GUIDELINE_CONFLICT`, creating neither a version nor an activation. Generated
cards require nonblank Markdown. Hand-made cards can omit Markdown, which
defaults to an empty string. The API preserves the supplied whitespace and
hashes the UTF-8 bytes with SHA-256. Contract version remains `1`.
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
card; `model_busy` means every model-call slot stayed taken for the whole wait
(ADR 0017), so trying again a moment later is fine. A generation is bound to the
admin who started it and is discarded with the editor session.

For generated cards, the API runs the same validation as generation (meta-schema,
unique ids, the fixed photo summary block) and compares `answer_card.guideline_hash`
with the hash of `markdown`. A missing card, an invalid card or a hash mismatch
returns `422` and creates neither a version nor an activation. Version reads
return `answer_card`; a version stored before the current card format returns it
converted to the current generated format. Hand-made `card-meta-3` cards are
validated against their own schema and returned as saved. A live submission,
batch start, or temporary test that would score a hand-made card returns
`409 MANUAL_CARD_SCORING_PENDING`.

#### Temporary tests

The test answers an answer card, as a real analysis does. It returns no verdict
and no pass or fail (ADR 0015). It uses the shared image-prep step (ADR 0011).

Both endpoints require an admin session and CSRF token, return `200` with the
standard data envelope and `Cache-Control: no-store`, and retain no resource.

- `POST /guidelines/tests`: multipart `markdown` (1 to 100,000 characters),
  `file` (JPEG/PNG, at most 20 MB) and an optional `answer_card` (JSON text, the
  card to test with). Without `answer_card`, the newest saved version whose card
  was generated from exactly this text is used. When there is neither, it
  returns `409 NO_ANSWER_CARD`, asking the admin to generate the answer card
  first. Returns `{analysis, context}`. `analysis` has `result` (`mode:
  "answer_card"`, the photo summary, one answer per criterion with its
  confidence, and the mood words) and `provenance` (where the card came from,
  its guideline hash, the prompt and card versions and the model). `context` is
  signed browser-held data for chat, not a durable analysis identifier.
- `POST /guidelines/tests/messages`: multipart `context`, the same `file`, and
  `messages` (JSON array of alternating `{role, content}` objects, beginning
  and ending with a user message). Accepts up to ten previous turns and one
  new question, with at most 4,000 characters per message. Returns `{answer}`.
  The tested candidate and result come from signed context; chat cannot change
  them. To test an edited candidate, run another analysis.

Uploads are decoded, MIME/extension checked, bounded to 40 million pixels,
orientation-normalized, resized to at most 2,048 pixels per side and stripped
of metadata in memory. No temporary upload is written to disk. Invalid inputs
return `400`, a sent card that is invalid or belongs to other text
`422 INVALID_ANSWER_CARD`, invalid media `415`, oversize images `413`, a
guideline, image and chat that exceed the model's context or output budget
`400 MODEL_INPUT_TOO_LONG`, and unavailable or invalid model replies
`502 MODEL_UNAVAILABLE`. A test makes two model calls (the card and the photo
summary) and a chat message one, each without retries. When only the summary
call fails, the answers are returned with a null `photo_summary`. Every model
call takes a slot from the shared model-call cap (ADR 0017). A test runs inside a
web request, so it waits only `MODEL_CALL_TEST_WAIT_SECONDS` (10 s) for a free
slot; when none frees up in time it returns `503 MODEL_BUSY` with
`Retry-After: 5` and has not called the model. Both endpoints can return it.
Closing needs no delete request: the editor drops the image, signed context and
messages. There is no list/read endpoint for temporary tests.

### Upload and live submission

- `POST /submissions` accepts a multipart JPEG or PNG `file` and an optional
  `context` (instructions and context for this photo, at most 2,000
  characters). It validates the decoded image, stores it through the backend
  storage adapter, creates the submission, and creates a queued run pinned to
  the active guideline. Returns `202 {submission_id, run_id, status: "queued"}`.
  Errors:
  - `400 VALIDATION_ERROR`: no file, or `context` over the limit.
  - `409 NO_ACTIVE_GUIDELINE`: no guideline has been saved.
  - `409 NO_ANSWER_CARD`: the active guideline version has no answer card.
  - `413 PAYLOAD_TOO_LARGE`, `415 UNSUPPORTED_MEDIA_TYPE`: file checks.
  - `429 RATE_LIMITED`: over 30 live uploads and retries per minute for this
    user. Carries `Retry-After`.
  - `503 STORAGE_UNAVAILABLE`.
- `GET /submissions` lists photos that have a run, newest first, paginated.
  Any signed-in user sees every photo.
- `GET /submissions/{id}`
- `GET /submissions/{id}/runs`
- `GET /submissions/{id}/download` streams an authorized original download.
- `GET /submissions/{id}/thumbnail` streams the display thumbnail
  (`image/jpeg`, about 320 px on the longest side, no metadata), shown inline.
  It requires a session like every read. It is made at upload; a photo stored
  before thumbnails existed gets one the first time it is asked for. `404` when
  the submission does not exist or its photo is gone from storage.
- `POST /submissions/{id}/reanalyze` is not built yet.

#### Upload rate limits

Each user has two budgets, counted in the shared cache (Redis) in a fixed window
that starts at the user's first request:

| Budget | Counts | Default |
| --- | --- | --- |
| Live | `POST /submissions` and `POST /analysis-runs/{id}/retry` | 30 per minute |
| Batch | `POST /batches/{id}/uploads` | 600 per minute |

Every request counts when it arrives, whatever its outcome (a rejected file, a
`409` or a `400` included), so the limit cannot be probed for free. The two
budgets are independent; a batch retry (`retry failures`) counts against neither.
Over a limit the answer is `429 RATE_LIMITED` with `Retry-After` set to the
seconds left in the window. If Redis is unreachable the request is allowed and a
warning is logged. `UPLOAD_LIVE_LIMIT`, `UPLOAD_BATCH_LIMIT` and
`UPLOAD_LIMIT_WINDOW_SECONDS` set the numbers (ADR 0016).

There is no separate `/uploads` endpoint: upload and submission creation are one
call. Scaffolding preserves durable state, authenticated backend storage access
and the 20 MB validation boundary.

A **submission** has `id`, `source` (`live` or `batch`), `batch_id`,
`original_filename`, `uploaded_by` (`{id, username}`), `primary_run_id`
(latest successful run), `latest_run_id`, `status` (the latest run's status),
`error_code`, `error_message`, `can_retry`, `version` and `created_at`.
`latest_run_id` and `status` are null for a photo in a draft batch, which has no
run yet. The context and the pinned guideline are on the run, not the
submission. A submission carries no verdict.

### Analysis runs

- `GET /analysis-runs/{id}` returns the run (see Run result).
- `GET /analysis-runs/{id}/status` returns the light status for polling.
- `GET /analysis-runs/{id}/attempts` lists every try of the run.
- `POST /analysis-runs/{id}/retry` retries one failed run.

#### Run result

`GET /analysis-runs/{id}` returns a versioned envelope. The run fields describe
where the run is; `result` is the validated model-derived document and is null
until the run succeeded.

```json
{
  "data": {
    "id": "uuid",
    "submission_id": "uuid",
    "context": "Is the lighting bright enough for a spring campaign?",
    "status": "succeeded",
    "try_count": 1,
    "max_tries": 3,
    "retry_at": null,
    "error_code": null,
    "error_message": null,
    "can_retry": null,
    "created_at": "2026-10-03T12:00:00Z",
    "started_at": "2026-10-03T12:00:05Z",
    "finished_at": "2026-10-03T12:00:45Z",
    "provenance": {
      "guideline_version_id": "uuid",
      "guideline_sequence": 3,
      "guideline_content_hash": "sha256 hex",
      "answer_card_version": "card-meta-2",
      "prompt_template_version": "card-answer-1",
      "output_schema_version": "result-1",
      "image_prep_version": "prep-1",
      "measurement_pack_version": null,
      "model_requested": "qwen3-vl-32b",
      "model_returned": "qwen3-vl-32b",
      "request_params": {"temperature": 0, "logprobs": true}
    },
    "result": {
      "result_version": "result-1",
      "photo_summary": {
        "content_description": "A sunlit street corner with a small shop.",
        "vibe_and_mood": "Warm and calm.",
        "sentiment": {"label": "positive", "analysis": "The scene is welcoming."},
        "mood_words": ["warm", "calm", "everyday"],
        "response_to_user": "The light looks bright and even. ..."
      },
      "answers": [
        {
          "id": "real_and_true_feel",
          "name": "Real and true feel",
          "weight": "high",
          "must_pass": true,
          "answer": "75",
          "score": 75,
          "confidence": 0.9,
          "score_probabilities": {"100": 0.05, "75": 0.9, "50": 0.03, "25": 0.01,
                                  "0": 0.005, "cannot_assess": 0.003, "not_applicable": 0.002},
          "evidence": "One sentence naming what is visible."
        }
      ],
      "mood": [
        {"id": "authentic_vs_artificial", "positive_word": "authentic",
         "opposite_word": "artificial", "answer": "present"}
      ],
      "file_facts": {
        "format": "JPEG", "width": 4032, "height": 3024, "megapixels": 12.2,
        "size_bytes": 3482113, "orientation": 1, "color_space": "sRGB",
        "has_camera_data": true, "focal_length_35mm": 26.0, "f_number": 1.8,
        "exposure_time_seconds": 0.008, "iso": 64, "flash": null
      }
    },
    "brand_score": {
      "score_version": "score-2", "score": 40, "uncapped_score": 82,
      "capped": true, "cap": 40, "scored_count": 22, "not_scored_count": 2,
      "must_pass_misses": [{"id": "bright_readable_lighting", "name": "Bright, readable lighting", "score": 25}]
    },
    "measurements": null,
    "version": 1
  }
}
```

- **Versioning.** `result.result_version` names the shape of `result`
  (`result-1`). A reader must support every stored version, so old and new runs
  can be read together. `provenance` pins everything that produced the run.
- **One answer per criterion** of the run's pinned answer card, in card order.
  `id` is the card's criterion id and `name`, `weight` and `must_pass` come from
  the card, never from the model. `answer` is one of `100`, `75`, `50`, `25`,
  `0`, `cannot_assess` or `not_applicable`. `score` is the number for the five
  scores and null for the other two; they are never mapped to a number.
  `evidence` is one sentence for people, never parsed.
- **Probabilities.** `score_probabilities` has the probability of every possible
  answer, keyed by answer; `confidence` is the chosen answer's probability.
  Both are null when the model gave no log-probabilities. They are
  uncalibrated and decide nothing.
- **Photo summary.** `response_to_user` is present only when context was given
  (otherwise null). It answers from what is visible and never judges pass or
  fail.
- **File facts** are the whitelisted metadata of `VISUAL_ANALYSIS.md`. A fact
  that is absent is null, never guessed.
- **Measurements.** `measurements` and `provenance.measurement_pack_version` are
  null until the measurement work lands (ADR 0015). They are never sent to the
  model.
- **Brand match score.** `brand_score` is the weighted average of the numeric
  scores, where a high-weight criterion counts 3, medium 2 and low 1.
  `cannot_assess` and `not_applicable` are left out, not counted as 0, and
  counted in `not_scored_count`. A must-pass criterion is meant to be met
  fully, so `must_pass_misses` lists every must-pass criterion below 100 and the
  worst one caps `score`: 80 for 75, 60 for 50, 40 for 25 or 0 (`cap`, null when
  none missed). A photo that breaks a strict rule never shows a high match.
  `uncapped_score` is the average before the cap and `capped` says whether the
  cap lowered it. It is worked out
  when the run is read, never stored, and is null while the run has no answers.
  `score_version` names the formula (ADR 0018). The admin guideline test
  returns the same object as `result.brand_score`.
- **No verdict.** There is no verdict, no pass or fail, and no
  `decision_policy_version` (ADR 0015). The brand match score is a number to
  compare photos by, not a pass or fail (ADR 0018).
- **Run state.** `status` is `pending_upload`, `queued`, `processing`,
  `succeeded`, `failed` or `cancelled`. `try_count` is the number of tries
  started in the current round, shown as "try N of `max_tries`"; a manual retry
  starts a new round. While a run waits to retry it is `queued` and `retry_at`
  is set. `error_code`, `error_message` and `can_retry` are set only when the
  run failed; otherwise they are null.

#### Failure codes

| `error_code` | Meaning | `can_retry` |
| --- | --- | --- |
| `model_unreachable` | Could not connect | true |
| `model_timeout` | The call timed out | true |
| `model_busy` | 429 or 503, or every model-call slot stayed taken (ADR 0017) | true |
| `model_error` | Other 5xx | true |
| `model_output_invalid` | The reply broke the schema | true |
| `model_output_too_long` | The reply was cut off | false |
| `image_missing` | The photo is not in storage | false |
| `answer_card_missing` | The guideline has no card | false |
| `abandoned` | A worker crashed and tries ran out | true |
| `internal_error` | Anything else | true |

`error_message` is a fixed, safe sentence for the code. It is never built from a
model reply or an exception. `can_retry` is a hint for the UI: it decides
whether the Retry button is offered. The server does not enforce it; `POST
/analysis-runs/{id}/retry` accepts any failed run.

#### Status

`GET /analysis-runs/{id}/status` returns `id`, `status`, `try_count`,
`max_tries`, `retry_at`, `error_code`, `error_message`, `can_retry`,
`created_at`, `started_at` and `finished_at`. It has no queue position. Poll it;
repeated reads are safe.

#### Attempts

`GET /analysis-runs/{id}/attempts` returns a paginated list, oldest first. Each
attempt has:

| Field | Who sees it | Meaning |
| --- | --- | --- |
| `attempt_number` | everyone | Counts up for the life of the run, including manual retries. |
| `started_at`, `finished_at` | everyone | `finished_at` is null while running. |
| `latency_ms` | everyone | Null while running. |
| `outcome` | everyone | `running`, `succeeded`, `failed`, `retry_scheduled` (a transient failure put the run back on the queue) or `abandoned` (the worker crashed). |
| `error_code` | everyone | Null unless the try failed. |
| `model_request_id` | admins only | The model's request ids of the try's calls, card first, comma separated (a call that was not made again has none). Null when no call was answered. Omitted for everyone else. |
| `raw_responses` | admins only | `{card, summary}` raw model replies, each a string or null. Omitted for everyone else. Never written to logs. |

#### Retry

`POST /analysis-runs/{id}/retry` takes no body and returns `202` with the run's
status (now `queued`, `try_count` 0, no error). It accepts any failed run,
whatever its `can_retry`. It keeps the run's pinned versions, puts the same run
on the live queue, and counts against the caller's live upload limit. Attempts
are never edited; a new try is appended. A retried photo of a `completed` batch
is `queued` again, so its batch reads `processing` with a null `finished_at`
until no photo is queued or processing again.

| Status | Code | When |
| --- | --- | --- |
| `403` | `FORBIDDEN` | The caller is neither the photo's uploader nor an admin. |
| `404` | `NOT_FOUND` | No such run. |
| `409` | `RUN_NOT_FAILED` | The run is not failed. A second press lands here, because the first moved the run to `queued`. |
| `409` | `BATCH_CANCELLING` | The photo is in a batch that is `cancelling`, as for retry failures. |
| `429` | `RATE_LIMITED` | Over 30 live uploads and retries per minute. Carries `Retry-After`. |

Reanalysis with current settings (a new run) is separate and not built yet.

### Shared chat

- `GET /analysis-runs/{id}/messages`
- `POST /analysis-runs/{id}/messages`
- A streaming endpoint or transport may deliver assistant tokens.

Messages cannot be patched or deleted individually. Chat is not built yet and is
not in the schema.

### Batches

A batch is created as a draft, filled one photo per request, started once, and
then runs on the shared analysis pipeline (ADR 0014). Everyone can read every
batch. Only the creator or an admin can upload into, start, cancel or retry a
batch; anyone else gets `403 FORBIDDEN`. An unknown id is `404 NOT_FOUND`.

- `POST /batches` creates a draft. Body: optional `name` (at most 120
  characters; the server makes a dated name when it is left out). Returns `201`
  with the batch.
- `GET /batches` lists batches newest first, paginated. Filters: `created_by`
  (a user id) and `status`.
- `GET /batches/{id}` returns the batch with its progress.
- `GET /batches/{id}/photos` lists the batch's photos in upload order,
  paginated, each with its status.
- `POST /batches/{id}/uploads` sends one photo (multipart `file`). Returns `201`
  with the photo record.
- `POST /batches/{id}/start` takes an optional `context` (at most 2,000
  characters, applied to every photo and stored with each run) and returns `202`
  with the batch, now `queued`.
- `POST /batches/{id}/cancel` returns `200` with the batch.
- `POST /batches/{id}/retry-failures` returns `202` with the batch.

Batch rename and batch export (`PATCH /batches/{id}`, `GET
/batches/{id}/export`) come later and are not in the schema.

A **batch** has `id`, `name`, `status`, `context` (null while a draft),
`created_by` (`{id, username}`), `created_at`, `started_at`, `finished_at`,
`guideline_version_id` and `guideline_sequence` (pinned at start, null while a
draft), `waiting_for_model` and `progress`.

- `status`: `draft`, `queued` (started, and no photo has been tried yet), `processing`,
  `cancelling` (cancel was pressed while photos still run) or `completed`.
  The status and `finished_at` derive from the photos' durable states. A
  started batch is completed, with `finished_at` set, when no photo is queued
  or processing (every photo is succeeded, failed, cancelled or rejected).
  Retrying failed photos, all of them (retry failures) or one
  (`POST /analysis-runs/{id}/retry`), puts them back to `queued`, so the batch
  reads `processing` again and `finished_at` is null until no photo is queued or
  processing again.
- `progress` counts the photo records: `total`, `accepted`, `rejected`,
  `queued` (including photos waiting to retry), `processing`, `succeeded` (the
  "done" count), `failed` and `cancelled`. Counts derive from durable states,
  not from queue contents.
- `waiting_for_model` is true while batch photos are held back because the model
  is down (ADR 0012). Photos wait without burning tries.

A **batch photo** is either accepted or a recorded rejection. An accepted photo
is its submission, so its `id` equals its `submission_id`. Photos are listed in
the order they were uploaded, accepted and rejected together:

| Field | Meaning |
| --- | --- |
| `id`, `filename`, `size_bytes`, `created_at`, `uploaded_by` | The record. |
| `state` | `accepted` or `rejected`. |
| `rejection_code`, `rejection_message` | Set when rejected: `unsupported_type`, `too_large` (over 20 MB), `too_many_pixels` (over 40 MP) or `unreadable` (does not decode), and a safe sentence. No image is stored. |
| `submission_id` | The photo's submission. Null when rejected. |
| `run_id`, `status`, `retry_at`, `error_code`, `error_message`, `can_retry` | The latest run, as in the run status. Null for a rejected photo and while the batch is a draft. |

**Upload.** A bad file is not an error: the photo is recorded as rejected and the
response is `201` with `state: "rejected"`, so it still shows after a refresh.
Errors: `400` (no file), `403`, `404`, `409 BATCH_NOT_DRAFT` (the batch has
started), `409 BATCH_FULL` (1,000 photo records by default, accepted and
rejected; `BATCH_MAX_PHOTOS`), `429 RATE_LIMITED` (over 600 batch uploads per
minute for this user; `Retry-After`), `503 STORAGE_UNAVAILABLE`. Zip files are
opened in the browser and never sent to the server. The browser sends up to 4
photos at a time.

**Start.** Pins the active guideline, locks membership and queues every
accepted photo. Errors: `400` (context over the limit), `403`, `404`,
`409 BATCH_NOT_DRAFT`, `409 BATCH_EMPTY` (no accepted photos),
`409 NO_ACTIVE_GUIDELINE`, `409 NO_ANSWER_CARD`.

**Cancel.** Queued and retry-waiting photos are cancelled at once; running ones
finish, so the batch is `cancelling` until they do and then `completed`. Errors:
`403`, `404`, `409 BATCH_NOT_STARTED` (a draft), `409 BATCH_NOT_CANCELLABLE`
(completed or already cancelling).

**Retry failures.** Retries every failed photo, whatever its `can_retry`. They
go back through the fair batch rotation, not the live queue, and do not count
against the live upload limit. Errors: `403`, `404`, `409 BATCH_NOT_STARTED`,
`409 BATCH_CANCELLING` (wait for the cancel to finish), `409 NOTHING_TO_RETRY`
(the batch has no failed photos).

### History

- `GET /history` lists every photo that has a run, newest first, with server-side
  pagination. Each row is a submission (see above). It reads the database, so it
  includes batch photos once their batch has started.

Filters, all optional and combined with AND. A bad value returns
`400 VALIDATION_ERROR`:

| Parameter | Meaning |
| --- | --- |
| `filename` | Case-insensitive contains. |
| `status` | The latest run's status. |
| `uploaded_by` | A user id. |
| `created_from` | ISO 8601 date-time, inclusive. |
| `created_to` | ISO 8601 date-time, exclusive. |
| `batch_id` | Photos of one batch. |
| `guideline_version_id` | Photos whose latest run is pinned to one guideline version. |
| `source` | `live` or `batch`. |

There are no verdict or failed-criterion filters (ADR 0015). The backend owns the
filter grammar and publishes it through OpenAPI rather than duplicating it in the
React frontend.

### Deletion: admin only

- `POST /deletions` schedules deletion with a reason.
- `GET /deletions` lists Recently Deleted.
- `POST /deletions/{id}/restore`

There is no browser endpoint that bypasses the ten-day lifecycle.

### Audit: admin only

- `GET /audit-events`

Raw model replies are returned only to admins, inside the attempts list of a run
(`GET /analysis-runs/{id}/attempts`, ADR 0011). Once the audit log exists,
reading them creates an audit event.

## Asynchronous behavior

Creation endpoints return durable resource and run IDs before work begins.
Browser polling must use the stored processing status
(`GET /analysis-runs/{id}/status`), not Celery or Redis internals. Repeated
status reads are safe. A browser disconnect does not cancel work. A run that
waits to retry stays `queued` and carries `retry_at`; it is not a new run.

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
