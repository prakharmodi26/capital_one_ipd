# Data model

## Modeling principles

- Use PostgreSQL as the durable system of record.
- Use UUID identifiers unless implementation constraints justify another type.
- Store all timestamps in UTC.
- Keep core ownership and state relational.
- Store evolving model payloads in versioned `JSONB` documents.
- Append events instead of overwriting history.
- Use optimistic version fields on mutable aggregates.
- Store object keys and metadata in PostgreSQL; store bytes in object storage.

The Django models and migrations become the executable database authority after
scaffolding. This document defines required semantics and ownership.

Sprint 3 decisions (ADRs 0011 to 0016) change several entities below. Fields
marked **planned** are described here for the contract and arrive with the
migrations of the pull request that stores them (the run, attempt, image and
batch fields are all built). Nothing in this document adds a migration by itself.

## Entity overview

```mermaid
erDiagram
    User ||--o{ Session : has
    User ||--o{ Submission : uploads
    User ||--o{ ReviewEvent : creates_when_review_returns
    User ||--o{ ChatMessage : writes
    User ||--o{ AuditEvent : acts
    GuidelineVersion ||--o{ AnalysisRun : governs
    GuidelineVersion ||--o{ GuidelineActivation : activated
    ImageBlob ||--o{ Submission : referenced_by
    Batch ||--o{ Submission : groups
    Batch ||--o{ RejectedBatchItem : records
    Submission ||--o{ AnalysisRun : contains
    AnalysisRun ||--o{ AnalysisAttempt : attempts
    AnalysisRun ||--o{ ReviewEvent : reviewed_by
    AnalysisRun ||--|| Conversation : has
    Conversation ||--o{ ChatMessage : contains
    Submission ||--o{ DeletionRequest : deletion
    Batch ||--o{ DeletionRequest : deletion
```

## Core entities

### User

| Field | Purpose |
| --- | --- |
| `id` | Immutable identifier. |
| `email` | Unique normalized sign-in address. |
| `username` | Unique immutable display/signature name. |
| `password_hash` | Argon2id password hash. |
| `role` | `user` or `admin`. |
| `status` | Active or deactivated. |
| `created_at` | Creation time. |
| `deactivated_at` | Optional deactivation time. |

Username changes are not supported. Events still store a username snapshot to
preserve readable attribution if future policy changes.

### Session

Sessions use Django's built-in database-backed session framework
(`django.contrib.sessions`): server-managed, rotated on sign-in, and expiring.
Deactivating a user deletes that user's session rows. There is no separate
Session entity.

### GuidelineVersion

| Field | Purpose |
| --- | --- |
| `id` | Immutable version identifier. |
| `sequence` | Human-readable monotonic version number. |
| `markdown` | Exact portable source. May be empty. |
| `parsed_definition` | Versioned normalized representation when available. |
| `answer_card` | The rules (versioned JSONB, `AI_INTEGRATION.md`). New versions require a valid `card-meta-4` card. Versions saved before rule levels keep their `card-meta-2` or `card-meta-3` card unchanged; they stay readable but new analyses with them are refused. |
| `answer_card_version` | Meta-schema version of the card. |
| `content_hash` | Integrity and duplicate-save detection. |
| `contract_version` | Guideline grammar version. |
| `created_by` | Admin creator. |
| `created_at` | Creation time. |

No `updated_at` is needed because the content is immutable.

### GuidelineActivation

Append-only event recording the activated guideline, prior active guideline,
admin actor, reason or action type, and timestamp. Enforce one active version
through a dedicated singleton setting or a constrained active pointer updated
in the same transaction.

### ImageBlob

Represents reusable physical content:

- SHA-256 of original bytes.
- Original object key.
- Derived object keys.
- MIME type, size, width, height, and normalized orientation metadata.
- The key of the prepared model copy, written once per image and reused on
  retries, and the key of the display thumbnail (about 320 px, made at upload),
  both in `derived_keys` and tagged with the image-prep version and its
  parameters. A sidecar object next to the model copy holds the facts the prep
  step recorded.
- Creation and final purge state.

Do not expose object keys as public URLs. Serve image content through authorized
Django endpoints. Physical deletion occurs only when no retained submission
references the blob.

### Submission

An independent product record for one uploaded image.

| Field | Purpose |
| --- | --- |
| `id` | Submission identifier. |
| `source` | `live` or `batch`. |
| `batch_id` | Optional owning batch (a foreign key to `Batch`; it was a plain UUID before the batch entity existed). A photo in a draft batch has a submission but no run. |
| `image_blob_id` | Physical image reference. |
| `original_filename` | Preserved display/export filename. |
| `uploaded_by` | User who created it. |
| `primary_analysis_run_id` | Latest successful run. |
| `version` | Optimistic concurrency value. |
| `created_at` | Creation time. |

A duplicate live and batch upload creates two submissions even if both point
to one `ImageBlob`, and each is analyzed on its own: results are never reused
(ADR 0013). The API shows `uploaded_by` as the user's id and immutable username.

### AnalysisRun

One independent analysis of a submission:

- Processing status and timestamps. A run waiting to retry is `queued` with
  `retry_at` set.
- Pinned guideline version (which pins the answer card).
- `context`: the user's context and instructions, exactly as submitted, at most
  2,000 characters (empty when none). For a batch it is the context given at
  start, stored on every run.
- Try accounting: `try_number`, the number of tries started in the current round
  (the API shows it as `try_count`; the maximum is a setting, default 3). A
  manual retry resets the round; attempts keep counting.
- Queue state, all written from PostgreSQL time: `retry_at` (when the next try
  is due), `sent_to_queue_at` (when the run was last put on a queue; cleared when
  it must be sent again), `claim_token` and `claim_expires_at` (set when a worker
  claims the run; only the holder may save) and `live_retry` (the Retry button
  sends a batch photo to the live queue). Cancel needs no flag: a queued run
  becomes `cancelled` at once, a sent but unclaimed run fails its claim, and a
  running run finishes.
- `partial_results`: the valid replies of a try's calls, keyed by call, kept
  while the failed calls are tried again by the automatic retries. Cleared on
  success and on a manual retry, which asks the model for every answer again.
- Failure: `error_code` (one of the eleven codes in `modules/analysis/contract.py`,
  ADR 0011). The safe message and `can_retry` derive from the code; they are not
  stored per run.
- Prompt-template version and rendered-prompt hash.
- Output-schema version and the result version.
- Requested and returned model identifier/version.
- Model request parameters safe for storage.
- Image-prep version used (in `request_params`, with the other safe parameters).
- Measurement-pack version, measurement values and the whitelisted metadata used
  (stored and shown in `file_facts`, not sent to the model; revisited together
  with the measurements). The measurement values and pack version stay empty
  until the measurement work lands (ADR 0015).
- Validated versioned result document (`result-2`): one answer per rule of the
  pinned card (level, justification, and whether the model or the picture-kind
  check decided it), the display-only photo summary (absent on runs saved
  before it came back) and the file facts. Runs saved before rule levels keep their
  `result-1` document (scores, weights, confidence, mood words, photo summary)
  unchanged; the API reads it into its plain stored answers (`older_result`).
- `computed_verdict`, `effective_verdict` and the decision-policy version:
  columns that exist from the first sprint and stay empty. The API does not
  expose them (ADR 0015).
- `reused_from_analysis_id`: exists, unused. Results are never reused
  (ADR 0013).
- Aggregate version for concurrent writes.

The validated result is immutable after success. A run is terminal once it is
`succeeded` or `cancelled`; `failed` is not terminal, because a retry moves it
back to `queued`. The queue-state, try and failure fields change only while the
run is not terminal, each change in a transaction, and only through these
writers:

- a worker: the atomic claim (moves the run from `queued` to `processing`, sets
  the claim token and expiry, and starts a new try), then, as the claim holder
  only, the outcome of that try;
- the scheduling process: sending, resending and abandoned tries;
- the API, for these writes only:
  - a live upload creates its queued run and sends it to the live queue;
  - a manual retry of one photo (`POST /analysis-runs/{id}/retry`) moves a
    failed run back to `queued` with a fresh round of tries and sends it to the
    live queue;
  - batch start creates a queued run for every accepted photo;
  - batch cancel moves the batch's queued and retry-waiting runs to `cancelled`;
  - batch retry failures moves every failed run of the batch back to `queued`
    with a fresh round of tries, for the fair rotation.

The effective verdict, once verdicts exist, changes only by appending a review
event transactionally.

### AnalysisAttempt

Append-only execution record, one per try, containing the attempt number (counts
up for the life of the run), start/end timestamps, outcome (`running`,
`succeeded`, `failed`, `retry_scheduled` or `abandoned`), the failure code,
response-validation errors, model request ID, latency, and the restricted raw
replies of every call (`raw_replies`, keyed by call, with log-probabilities when
they were requested; attempts saved before rule levels kept two fields, the card
and summary reply). The
model request ids and each call's status and latency are kept per call in
`calls`; the API joins the ids into one `model_request_id`. Raw replies are
admin-only and must not enter ordinary logs; an admin reading them is audited
(`analysis.raw_replies_read`). An attempt is written when a worker claims the run
and finished when the worker saves, or by the scheduling process when the claim
expires (`abandoned`). A finished attempt is never edited after the try ends.

### ModelHealth

One row (id 1) that says whether the vision model is answering: a count of
consecutive outage-type failures (cannot connect, timeout, 5xx), a down flag with
the time it started, and the last probe time. Workers add to the count after each
try and clear it on any answer. At the threshold (default 5) the scheduling
process stops sending batch photos and probes the model until it answers.

### ReviewEvent

**Deferred (ADR 0015).** The table exists from the first sprint and stays empty;
no endpoint reads or writes it. When review returns it is the append-only human
decision event:

- Analysis run ID.
- Actor user ID.
- Immutable username and role snapshots.
- Previous and new verdict.
- Required comment.
- Expected aggregate version used for concurrency.
- UTC timestamp.

Regular users can append only `needs_review` to `aligned` or `not_aligned`.
Admins may append every valid transition.

### Conversation

There is one shared conversation per successful analysis run. It records the
run, creation time, optional internal context-summary state, and deletion state.
It is not shared across reanalysis runs.

### ChatMessage

Immutable message with conversation ID, role, optional user ID, immutable
username snapshot, content, creation time, model provenance for assistant
messages, completion status, and safe failure metadata. Users cannot edit or
delete individual messages.

### Batch

| Field | Purpose |
| --- | --- |
| `id` | Batch identifier. |
| `name` | Display name. Set at creation; rename comes later. |
| `notes` (**planned**) | Optional notes; arrive with notes editing. |
| `context` | Context given at start, at most 2,000 characters. Copied onto every run. Blank when none was given. |
| `guideline_version` | Pinned at start together with `started_at`: both are null while a draft and both set after. |
| `created_by` | Creator. |
| `version` | Optimistic concurrency value, raised by every state change under the row lock. |
| `started_at` | Membership-lock time. |
| `cancel_requested_at` | When a cancel was asked for. Cleared when failed photos are retried afterwards, so an old cancel never applies to the retried work. It only matters while a photo still runs. |
| `created_at` | Creation time. |

`status` (draft, queued, processing, cancelling or completed), `progress` and
`finished_at` are not stored. `finished_at` is the last `finished_at` of the
batch's runs while the batch is completed.

Membership is represented by submissions with `batch_id`, plus rejected items.
It becomes immutable when processing starts. A batch holds at most 1,000 photo
records by default (`BATCH_MAX_PHOTOS`), accepted and rejected together.
Progress (queued, processing, succeeded, failed, cancelled counts) derives from
the runs' durable states, never from queue contents. The batch status and
`finished_at` derive from the photos' durable states too, from each photo's
latest run: a started batch is `completed`, with `finished_at` set, when no
photo is queued or processing (every photo is succeeded, failed, cancelled or
rejected). Retrying failed photos, all of them (retry failures) or
one (a single-photo retry), puts them back to `queued`, so the batch reads
`processing` again and `finished_at` is cleared until no photo is queued or
processing again. A single-photo retry is refused while the batch is
`cancelling`, as retry failures is. `waiting_for_model` derives from the
scheduler's model-down pause.

### RejectedBatchItem

A file sent to a draft batch that failed the upload checks (ADR 0014). It has no
image and no submission, so it needs its own record:

| Field | Purpose |
| --- | --- |
| `id` | Identifier. |
| `batch_id` | Owning batch. |
| `filename` | Original filename, escaped metadata only. |
| `size_bytes` | Size as received. |
| `rejection_code` | `unsupported_type`, `too_large`, `too_many_pixels` or `unreadable`. |
| `rejection_message` | A fixed safe sentence for the code. |
| `uploaded_by` | User who sent it. |
| `created_at` | Creation time. |

Rejected items are immutable. They are deleted with their batch.

### AuditEvent

Append-only administrative and security event with actor, action, target type,
target ID, safe before/after metadata, timestamp, and correlation ID. Audit
events are not a replacement for domain-specific review or activation events.

### DeletionRequest

Tracks target type and ID, admin actor, required reason, scheduled time, purge
deadline, restoration time/actor, purge time, and state. A batch request owns
the cascading logical deletion of its submissions.

After purge, retain only the tombstone fields permitted by the product
specification.

## Stable versus evolving data

Temporary guideline tests are not entities in this model. Their candidate,
image, result, provenance and chat exist only in request/editor memory. Signed
chat context is returned to the editor, never stored in PostgreSQL, Redis,
object storage or the server session. Closing or refreshing discards it.

### Stable relational fields

- Identity and ownership.
- Role and permission boundaries.
- Processing status, try count, retry time, claim and error code.
- Computed and current verdict (columns kept, unused until verdicts exist).
- Version references.
- Review transitions.
- Batch membership.
- Deletion lifecycle.
- Timestamps and audit attribution.

### Versioned JSONB fields

- Parsed guideline definition.
- The answer card.
- Rule answers (level, justification) and the photo summary; older results
  with scores, probabilities, photo summary and mood words.
- Textual evidence.
- Uncertainty details.
- Model usage/provenance extensions.
- Decision-policy snapshot when its structure is still evolving.

Every JSONB contract includes an explicit schema version. Application readers
must support stored historical versions or migrate them explicitly without
rewriting provenance.

## Processing status and verdict are separate

An analysis may be `queued`, `processing`, `succeeded`, `failed`, or `cancelled`.
Waiting to retry is `queued` with a retry time, not a separate status. Only a
successful analysis can have a verdict, and no verdict exists until a decision
policy does. Never overload verdict values to represent processing state.

## Immutability matrix

| Record | Mutable fields |
| --- | --- |
| User | Email, password hash, role, status; username is immutable. |
| Guideline version | None. |
| Guideline activation | None. |
| Submission | Primary run pointer and admin-managed display metadata. |
| Successful analysis result | None. |
| Analysis run (not `succeeded` or `cancelled`; `failed` is not terminal) | Status, try count, retry time, queue and claim fields, error code. |
| Analysis attempt | None after completion. |
| Review event | None (table unused until review returns). |
| Chat message | None. |
| Batch | The start fields (`started_at`, context, pinned guideline) once; `cancel_requested_at` and `version`; notes later; membership only while draft. |
| Rejected batch item | None. |
| Audit event | None. |
| Deletion request | State transitions for restore or purge. |

## Required constraints

- Unique normalized user email and unique username.
- One active guideline pointer.
- One conversation per analysis run.
- Review transitions validated in the same transaction as aggregate version.
- Primary run must belong to the same submission and be successful.
- Batch membership cannot change after `started_at` is set.
- A batch holds at most `BATCH_MAX_PHOTOS` photo records (1,000 by default).
- An attempt number is unique within its run, and only the holder of a run's
  claim token can save its result.
- A purge cannot remove a blob referenced by a retained submission.
- Restricted raw response access enforced in the API.

Advanced PostgreSQL constraints that the Django migration API cannot express
directly belong in reviewed `RunSQL` migrations, not application-only
assumptions.
