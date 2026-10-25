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

## Entity overview

```mermaid
erDiagram
    User ||--o{ Session : has
    User ||--o{ Submission : uploads
    User ||--o{ ReviewEvent : creates
    User ||--o{ ChatMessage : writes
    User ||--o{ AuditEvent : acts
    GuidelineVersion ||--o{ AnalysisRun : governs
    GuidelineVersion ||--o{ GuidelineActivation : activated
    ImageBlob ||--o{ Submission : referenced_by
    Batch ||--o{ Submission : groups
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
| `markdown` | Exact portable source. |
| `parsed_definition` | Versioned normalized representation when available. |
| `answer_card` | The reviewed answer card (versioned JSONB, `AI_INTEGRATION.md`). Required: a version cannot exist without a valid card whose `guideline_hash` equals this version's text hash. |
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
| `batch_id` | Optional owning batch. |
| `image_blob_id` | Physical image reference. |
| `original_filename` | Preserved display/export filename. |
| `uploaded_by` | User who created it. |
| `primary_analysis_run_id` | Latest successful run. |
| `version` | Optimistic concurrency value. |
| `created_at` | Creation time. |

A duplicate live and batch upload creates two submissions even if both point
to one `ImageBlob`.

### AnalysisRun

One independent analysis of a submission:

- Processing status and timestamps.
- Pinned guideline version (which pins the answer card).
- The user's context and instructions, exactly as submitted (empty when none).
- Prompt-template version and rendered-prompt hash.
- Output-schema version.
- Decision-policy version and snapshot/reference.
- Requested and returned model identifier/version.
- Model request parameters safe for storage.
- Measurement-pack version, measurement values and the whitelisted metadata used
  (stored, not sent to the model).
- Validated versioned result document: the photo summary (and response to the
  user), one answer per card criterion (score token, numeric score or none,
  evidence, probabilities if stored), and the mood words.
- Backend-computed verdict, once a decision policy exists (none yet).
- Current effective verdict or enough information to derive it efficiently.
- `reused_from_analysis_id`, when applicable.
- Aggregate version for review concurrency.

The validated result and computed verdict are immutable after success. The
effective verdict changes only by appending a review event transactionally.

### AnalysisAttempt

Append-only execution record containing attempt number, start/end timestamps,
outcome, safe error category, response-validation errors, model request ID,
latency, and restricted raw response. Raw responses are admin-only and must not
enter ordinary logs.

### ReviewEvent

Append-only human decision event:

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
| `name` | Admin-editable display name. |
| `notes` | Optional admin-editable notes. |
| `status` | Draft, queued, processing, cancelling, or completed. |
| `created_by` | Creator. |
| `version` | Optimistic concurrency value. |
| `started_at` | Membership-lock time. |
| `created_at` | Creation time. |

Membership is represented by submissions with `batch_id`. It becomes immutable
when processing starts. Progress derives from submission/run states.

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
- Processing status.
- Computed and current verdict.
- Version references.
- Review transitions.
- Batch membership.
- Deletion lifecycle.
- Timestamps and audit attribution.

### Versioned JSONB fields

- Parsed guideline definition.
- The answer card.
- Criterion answers (scores, evidence, probabilities if stored), photo summary
  and mood words.
- Textual evidence.
- Uncertainty details.
- Model usage/provenance extensions.
- Decision-policy snapshot when its structure is still evolving.

Every JSONB contract includes an explicit schema version. Application readers
must support stored historical versions or migrate them explicitly without
rewriting provenance.

## Processing status and verdict are separate

An analysis may be `queued`, `processing`, `succeeded`, `failed`, or
`cancelled`. Only a successful analysis can have a verdict, and no verdict exists until a decision policy does. Never overload verdict
values to represent processing state.

## Immutability matrix

| Record | Mutable fields |
| --- | --- |
| User | Email, password hash, role, status; username is immutable. |
| Guideline version | None. |
| Guideline activation | None. |
| Submission | Primary run pointer and admin-managed display metadata. |
| Successful analysis result | None. |
| Analysis attempt | None after completion. |
| Review event | None. |
| Chat message | None. |
| Batch | Name/notes before deletion; membership only while draft. |
| Audit event | None. |
| Deletion request | State transitions for restore or purge. |

## Required constraints

- Unique normalized user email and unique username.
- One active guideline pointer.
- One conversation per analysis run.
- Review transitions validated in the same transaction as aggregate version.
- Primary run must belong to the same submission and be successful.
- Batch membership cannot change after `started_at` is set.
- A purge cannot remove a blob referenced by a retained submission.
- Restricted raw response access enforced in the API.

Advanced PostgreSQL constraints that the Django migration API cannot express
directly belong in reviewed `RunSQL` migrations, not application-only
assumptions.
