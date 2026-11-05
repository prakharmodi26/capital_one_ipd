# Product workflows

This document defines end-to-end behavior and state transitions. The product
specification remains authoritative for scope and permissions.

## Guideline lifecycle

```mermaid
stateDiagram-v2
    [*] --> Editing: Admin opens active version
    Editing --> Generating: Generate answer card
    Generating --> Reviewing: Valid card returned
    Generating --> Editing: Generation failed
    Reviewing --> Editing: Edit guideline text
    Reviewing --> Reviewing: Admin edits criteria
    Editing --> Discarded: Close or refresh
    Reviewing --> Discarded: Close or refresh
    Reviewing --> Active: Save and use
    Active --> Superseded: Another version activated
    Superseded --> Active: Admin rollback/reactivation
```

1. The editor loads the active immutable version, with its answer card, into a
   temporary candidate.
2. The admin edits or imports Markdown. The editor offers writing guidance and
   a template in the structured rule layout the generator copies most
   faithfully (an ID heading, then `Rule:`, `Weight:`, `Must-pass:` and the
   five score lines). Inserting the template over existing text asks first.
3. **Generate answer card** compiles the candidate text into a card: one model
   call with guided JSON, validated in code, retried once with the problems as
   feedback (`AI_INTEGRATION.md`). The admin sees progress for the minutes it
   takes. A failure leaves the admin in the editor with a clear error; there is no
   card and nothing can be saved.
4. The admin reviews the card: criteria, weights, must-pass flags, score
   descriptions, mood words and the passages left out. Everything except the
   guideline hash and the fixed photo summary is editable through the form; the
   raw JSON is shown read-only. Removing a criterion or mood word, and
   generating a new card over an edited one, ask for confirmation. Any edit of
   the guideline text makes the card stale: it must be generated again.
5. Test requests use the candidate and its card as shown in the editor, including
   unsaved card edits, an uploaded image and a temporary chat without writing
   ordinary analysis, submission, or chat records. Testing is unavailable until
   the card matches the text and is complete, the same condition as saving.
6. `Save and use` validates the candidate and its card. It fails without a card,
   with a card that breaks the meta-schema, or with a card generated from
   different text (hash mismatch). It compares the optimistic version.
7. One transaction creates the immutable guideline version with its card,
   deactivates the prior version, activates the new version, and writes an audit
   event.
8. A stale candidate receives a conflict and does not overwrite newer work.
9. Rollback reactivates an existing immutable version, and with it that version's
   card, and writes an audit event.

Opening a version saved before the card format changed converts the card in
code: the fixed photo summary is added and old field names are mapped to the
current ones, without rewriting the stored version.

### Temporary test area

An admin selects **Test guideline** in the Markdown editor, uploads a JPEG or
PNG of at most 20 MB, and selects **Run test analysis**. The test uses the draft
as it existed when the request began. It displays a provisional result and
opens a temporary explanatory chat. Once the answer card is built into the app,
the test should answer the reviewed card and show the photo summary and
criterion scores exactly as a real analysis does. Editing the draft later leaves that chat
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
    Select[Select JPEG or PNG, optionally add context] --> Validate[Validate size and decoded image]
    Validate -->|Invalid| Reject[Show upload error]
    Validate -->|Valid| Store[Store or reference original]
    Store --> Create[Create submission and pinned run]
    Create --> Reuse{Reusable result?}
    Reuse -->|Yes| Copy[Create independent reused result]
    Reuse -->|No| Queue[Queue high-priority job]
    Queue --> Prep[Prepare image, read metadata, compute measurements]
    Prep --> Card[Qwen card call: every criterion and the mood words]
    Prep --> Sum[Qwen summary call: photo summary and response]
    Card --> Check{Valid output?}
    Sum --> Check
    Check -->|No, attempts remain| Prep
    Check -->|No| Failed[Mark run failed]
    Check -->|Yes| Clean[Sanitize strings]
    Clean --> Complete[Commit successful run]
    Copy --> Complete
    Complete --> View[Open result and shared chat]
```

The run pins the active guideline, and with it the answer card, at creation. A
later guideline activation does not affect queued or running work. The context
text, when given, is stored with the run and passed to both model calls.
Criteria appear as they are answered; the summary and its response to the user
appear first. A failure of one call does not hide the other's result, but the
run only succeeds when both are valid.

In live mode the result opens a chat with the AI agent about the picture. Its
first message presents the analysis and the answer to whatever the user asked in
their context and instructions (see Shared chat).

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

## Verdict calculation (deferred)

No overall verdict is computed yet (`decisions/0010-scored-criteria-without-overall-verdict.md`).
A successful run stores per-criterion scores, weights and must-pass flags, and
the result page shows them. When a decision policy exists:

1. The worker validates every returned answer against the pinned card and output
   schema and sanitizes returned strings.
2. The worker loads the decision policy pinned to the guideline version.
3. The backend applies that policy to the criterion answers.
4. The backend stores the computed verdict and policy version.
5. The UI renders the result; it never recalculates a verdict.

The model must not be treated as the authority for the overall verdict.

## Human review

This workflow applies once a verdict exists. Until then no run enters the review
queue.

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

1. In live mode the conversation opens with a first assistant message that
   presents the analysis and answers the user's instructions and context.
1. All authenticated users can read the conversation for an accessible run.
2. A user submits a message; the API stores it with the user's immutable
   username and timestamp.
3. The worker or API builds context from the image, structured analysis, the
   user's context and instructions, guideline version, prior messages, and any
   internal context summary.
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
- Context and instructions given for the batch apply to every item in it and are
  stored with each item's run.
- CSV flattens criterion scores into columns. JSON preserves the complete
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

