# Product workflows

This document defines end-to-end behavior and state transitions. The product
specification remains authoritative for scope and permissions.

## Guideline lifecycle

```mermaid
stateDiagram-v2
    [*] --> Editing: Admin opens active version
    Editing --> Testing: Test candidate
    Testing --> Editing: Continue editing
    Editing --> Discarded: Close or refresh
    Testing --> Discarded: Close or refresh
    Editing --> Active: Save and use
    Testing --> Active: Save and use
    Active --> Superseded: Another version activated
    Superseded --> Active: Admin rollback/reactivation
```

1. The editor loads the active immutable version into a temporary candidate.
2. The admin edits or imports Markdown.
3. Test requests use the candidate, uploaded image, and temporary chat without
   writing ordinary analysis, submission, or chat records.
4. `Save and use` validates the candidate and compares its optimistic version.
5. One transaction creates the immutable guideline version, deactivates the
   prior version, activates the new version, and writes an audit event.
6. A stale candidate receives a conflict and does not overwrite newer work.
7. Rollback reactivates an existing immutable version and writes an audit event.

### Temporary test area

An admin selects **Test guideline** in the Markdown editor, uploads a JPEG or
PNG of at most 20 MB, and selects **Run test analysis**. The test uses the draft
as it existed when the request began. It displays a provisional result and
opens a temporary explanatory chat. Editing the draft later leaves that chat
pinned to the tested candidate; another test starts a fresh conversation.
The UI shows pending and retryable error states for model calls.

**Close test**, leaving the editor, refreshing, discarding edits or successfully
saving a new guideline clears the temporary area. Closing while a request is
pending cancels the browser request and ignores a late response. Reopening
starts with no image, result or messages. The server retains no test resource
and never creates submissions, analysis runs, shared-chat records or history
entries for these calls.

## Live analysis

```mermaid
flowchart TD
    Select[Select JPEG or PNG] --> Validate[Validate size and decoded image]
    Validate -->|Invalid| Reject[Show upload error]
    Validate -->|Valid| Store[Store or reference original]
    Store --> Create[Create submission and pinned run]
    Create --> Reuse{Reusable result?}
    Reuse -->|Yes| Copy[Create independent reused result]
    Reuse -->|No| Queue[Queue high-priority job]
    Queue --> Prep[Extract metadata, measurement pass A]
    Prep --> Ground[Qwen subject grounding, then measurement pass B]
    Ground --> Infer[Qwen analysis with measurements]
    Infer --> Check{Valid output?}
    Check -->|No, attempts remain| Infer
    Check -->|No| Failed[Mark run failed]
    Check -->|Yes| Cross[Sanitize and cross-check against measurements]
    Cross --> Decide[Compute verdict]
    Decide --> Complete[Commit successful run]
    Copy --> Complete
    Complete --> View[Open analysis and shared chat]
```

The run pins the active guideline at creation. A later guideline activation
does not affect queued or running work.

## Analysis run states

```mermaid
stateDiagram-v2
    [*] --> pending_upload
    pending_upload --> queued: Upload confirmed
    pending_upload --> failed: Upload invalid or expired
    queued --> processing: Worker claims job
    queued --> cancelled: Pending work cancelled
    processing --> succeeded: Valid result committed
    processing --> failed: Attempts exhausted
    failed --> queued: Manual retry
    succeeded --> [*]
    cancelled --> [*]
```

Retries create attempt records and never erase the failure that caused them.
Exact enum names may change during implementation, but these transitions must
remain explicit.

## Backend verdict calculation

1. The worker validates every returned characteristic against the pinned
   output schema and sanitizes returned strings.
2. The worker cross-checks the characteristics against the measurements and the
   grounding result (`VISUAL_ANALYSIS.md`). A failed check makes that
   characteristic uncertain.
3. The worker loads the decision policy pinned to the guideline version.
4. The backend applies that policy to the characteristic results.
5. The backend stores the computed verdict and policy version.
6. The UI renders the result; it never recalculates a verdict.

The final characteristic statuses and policy grammar are evolving. The model
must not be treated as the authority for the overall verdict.

## Human review

```mermaid
stateDiagram-v2
    [*] --> needs_review: Backend calculation or admin change
    needs_review --> aligned: User/admin + required comment
    needs_review --> not_aligned: User/admin + required comment
    aligned --> not_aligned: Admin + required comment
    aligned --> needs_review: Admin + required comment
    not_aligned --> aligned: Admin + required comment
    not_aligned --> needs_review: Admin + required comment
```

1. The shared review tab lists the primary runs currently needing review.
2. A user opens the image, AI analysis, provenance, and existing events.
3. The user submits `aligned` or `not_aligned` with a comment and the version
   they viewed.
4. The API verifies the current verdict and actor permissions in a transaction.
5. The API appends a review event and advances the aggregate version.
6. A concurrent stale submission receives `409 Conflict`.
7. The resolved item disappears from the active queue.

Review events contain the actor ID, immutable username snapshot, role snapshot,
old verdict, new verdict, comment, and UTC timestamp.

## Reanalysis

1. A user opens a submission and selects reanalysis.
2. The UI distinguishes retrying a failed run with original versions from
   analyzing with current versions.
3. The API creates a new independent run and, when successful, a new shared
   conversation.
4. Review events and messages from older runs remain attached to those runs.
5. The latest successful run becomes primary.
6. A newer failed run appears in history but does not replace the prior primary
   run.

## Shared chat

1. All authenticated users can read the conversation for an accessible run.
2. A user submits a message; the API stores it with the user's immutable
   username and timestamp.
3. The worker or API builds context from the image, structured analysis,
   guideline version, prior messages, and any internal context summary.
4. The model response streams when supported and becomes immutable when
   complete.
5. Failed responses remain retryable without editing the original message.
6. Chat output never triggers analysis or verdict mutations.

When context grows too large, the system may maintain an internal summary for
future model calls. It must preserve all original messages for users and audit.

## Bulk workflow

```mermaid
stateDiagram-v2
    [*] --> draft
    draft --> uploading: Files selected
    uploading --> draft: Uploads validated
    draft --> queued: Start processing
    queued --> processing: First item starts
    queued --> cancelling: User cancels
    processing --> cancelling: User cancels
    cancelling --> completed: Running items finish
    processing --> completed: All items terminal
    completed --> [*]
```

- The batch contains independent submissions and a snapshot of membership once
  processing starts.
- Invalid files become failed batch items without stopping valid items.
- Cancellation prevents pending items from starting; running items finish.
- Retrying failed items creates new run attempts within the same submission.
- Batch progress derives from durable item states, not transient queue counts.
- CSV flattens characteristics into columns. JSON preserves the complete
  versioned analysis payload.

## Duplicate reuse

1. Compute SHA-256 from the original bytes.
2. Find an eligible successful run with matching image, guideline, prompt,
   schema, and model versions.
3. Create a new submission and independent analysis record.
4. Copy or snapshot the immutable result and set `reused_from_analysis_id`.
5. Create a new shared chat with no copied messages or human decisions.
6. Show reuse in technical metadata.

Storage may share the physical blob. Product records never share their mutable
lifecycle.

## Deletion and restoration

```mermaid
stateDiagram-v2
    active --> scheduled: Admin supplies reason
    scheduled --> active: Admin restores within 10 days
    scheduled --> purging: Grace period expires
    purging --> purged: Content removed; tombstone retained
```

1. The API records the admin, reason, target, timestamp, and purge deadline.
2. The target immediately disappears from normal views and chat is disabled.
3. An admin can restore the complete logical group before the deadline.
4. A maintenance job purges content after ten days.
5. The purge removes physical image objects only when no retained reference
   needs them.
6. The system retains only the minimal audit tombstone.

Batch deletion and restoration operate on all submissions belonging to that
batch. A separate live duplicate remains independent.

## Account deactivation

1. An admin deactivates a user.
2. Existing sessions become invalid.
3. The user cannot sign in or create new activity.
4. Historical submissions, reviews, chats, and username snapshots remain.
5. An admin may reactivate the account or reset its password.

