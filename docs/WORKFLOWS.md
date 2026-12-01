# Product workflows

This document defines end-to-end behavior and state transitions. The product
specification remains authoritative for scope and permissions.

## Guideline lifecycle

```mermaid
stateDiagram-v2
    [*] --> Editing: Admin opens active version
    Editing --> Editing: Edit Markdown or rules, build rules from guideline
    Editing --> Drafting: Draft rules with AI (secondary)
    Drafting --> Editing: Draft replaces the rules after confirming, or fails
    Editing --> Discarded: Close or refresh
    Editing --> Active: Save and use (rules valid)
    Active --> Superseded: Another version activated
    Superseded --> Active: Admin rollback/reactivation
```

1. The editor loads the active immutable version, with its rules, into a
   temporary candidate. A version whose card is in an older format loads with no
   rules and a note saying they need saving again.
2. The admin edits or imports Markdown. **Start from template** inserts the
   recommended format in the code editor. Replacing existing text, by the
   template or an imported file, asks first.
3. The admin writes the rules in the form or as JSON (without ids), or selects
   **Build rules from guideline**, which turns Markdown in the recommended format
   into rules by plain code, keeps the hidden ids of rules it matches by name,
   and lists the text it could not place. Replacing existing rules asks first.
4. As a secondary path, **draft rules from the guideline with AI** runs one model
   call in a background job (minutes, with progress), validated in code and
   retried once with the problems as feedback (`AI_INTEGRATION.md`). On success
   the draft replaces the rules after the admin confirms; on failure the admin
   sees a clear error and the rules are unchanged.
5. Test requests use the Markdown and the rules as shown in the editor,
   including unsaved edits, an uploaded image and a temporary chat without
   writing ordinary analysis, submission, or chat records. Testing is
   unavailable while a rule has a problem.
6. `Save and use` first shows the editor's problems (a rule without a name, a
   Meets point or a Misses point, or one that shares its name with another
   rule); the server validates again and compares the
   optimistic version. Markdown may be empty.
7. One transaction creates the immutable guideline version with its rules,
   deactivates the prior version, activates the new version, and writes an audit
   event.
8. A stale candidate receives a conflict and does not overwrite newer work.
9. Rollback reactivates an existing immutable version, and with it that version's
   rules, and writes an audit event.

Stored versions are never rewritten. A version with an older card can be viewed
and reactivated, but photos cannot be analyzed with it until its rules are saved
again.

### Temporary test area

An admin selects **Test guideline** in the Markdown editor, uploads a JPEG or
PNG of at most 20 MB, and selects **Run test analysis**. The test uses the draft
as it existed when the request began. It judges the rules in the editor with
the same calls as a real analysis, shows each rule's level and justification
grouped by level, names the saved version when the rules and text equal it, and
opens a temporary explanatory chat. There is no verdict, score or pass or fail.
Editing the draft later leaves that chat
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
    Select[Select JPEG or PNG, optionally add context] --> Limit{Under the upload rate limit?}
    Limit -->|No| Slow[429 RATE_LIMITED with Retry-After]
    Limit -->|Yes| Validate[Validate size and decoded image]
    Validate -->|Invalid| Reject[Show upload error]
    Validate -->|Valid| Card0{Active guideline has current rules?}
    Card0 -->|No card| NoCard[409 NO_ANSWER_CARD]
    Card0 -->|Older format| Outdated[409 ANSWER_CARD_OUTDATED]
    Card0 -->|Yes| Store[Store original, make thumbnail]
    Store --> Create[Create submission and pinned run]
    Create --> Queue[Send to the live queue]
    Queue --> Claim[Worker claims the run with a claim token]
    Claim --> Prep[Prepare image, reuse the stored model copy]
    Prep --> Rules[One call per rule, all at once]
    Prep --> Kinds[Picture-kind check, when a rule names a kind]
    Prep --> Summary[Photo summary call, display only]
    Rules --> Check{Every reply passes every check?}
    Kinds --> Check
    Summary --> Check
    Check -->|Transport failure, tries remain| Wait[Record attempt, queue again with retry time]
    Wait --> Queue
    Check -->|Any other failure, or tries used up| Failed[Mark run failed with error code]
    Check -->|Yes| Clean[Sanitize strings]
    Clean --> Complete[Commit successful run]
    Complete --> View[Open result and shared chat]
```

The run pins the active guideline, and with it the answer card, at creation. A
later guideline activation does not affect queued or running work. The context
text, when given, is stored with the run and passed to every rule call and to
the photo summary call.
Every upload calls the model; a result is never copied from an earlier run of
the same image (ADR 0013).

All of a photo's calls are sent at once (`ANALYSIS_RULES_PER_CALL` can group
rules into fewer calls); the shared model-call cap bounds how many reach the
model together. A rule whose kind of photo the picture-kind check rules out is
not applicable. The photo summary call is sent with the rule calls; its reply is
shown above the rules and never changes a rule's level. The run succeeds only when every reply is valid, so a partial
answer is never saved as a success. Calls that succeeded are kept when others
fail for a transport reason, and only the failed calls are redone on the next
try.

Every reply is checked for a normal stop reason, the full schema, and every
rule of the call answered exactly once. A reply that fails the
check fails the run at once as `model_output_invalid`, or
`model_output_too_long` when it was cut off. There is no automatic repair or
re-ask (ADR 0011). Only connection errors, timeouts, 429/5xx and a full
model-call cap (ADR 0017) are retried automatically, up to 3 tries in total.

In live mode the result opens a chat with the AI agent about the picture. Its
first message presents the analysis and the answer to whatever the user asked in
their context and instructions (see Shared chat).

## Analysis run states

```mermaid
stateDiagram-v2
    [*] --> pending_upload
    pending_upload --> queued: Upload confirmed
    pending_upload --> failed: Upload invalid or expired
    queued --> processing: Worker claims the run
    queued --> cancelled: Cancelled while queued or waiting to retry
    processing --> succeeded: Both replies valid, result committed
    processing --> queued: Transport failure, tries remain (retry_at set)
    processing --> queued: Claim expired after a crash, tries remain
    processing --> failed: Invalid reply, tries used up, or non-retryable error
    failed --> queued: Manual retry of this run
    succeeded --> [*]
    cancelled --> [*]
```

A run waiting to retry is `queued` with `retry_at` set; there is no separate
waiting status. Each try, including a failed or abandoned one, is a new attempt
record, and attempts are never edited, so a retry never erases the failure that
caused it. `try_count` is the number of tries started in the current round. A
manual retry starts a new round with a fresh budget of tries, while attempt
numbers keep counting up.

Exact enum names may change during implementation, but these transitions must
remain explicit. The database also keeps the `pending_upload` status; it is
unused while upload and submission are one request.

## Retry of one failed photo

1. The uploader or an admin presses **Retry** on a failed photo (live or
   batch). The UI offers the button only when the run shows `can_retry`; that
   is a hint, not a server rule.
2. `POST /analysis-runs/{id}/retry` checks the caller, that the run is failed,
   that the photo's batch (if any) is not `cancelling` (`409 BATCH_CANCELLING`,
   as for retry failures), and the live upload rate limit. It accepts any failed
   run, whatever its error code.
3. The run keeps its pinned guideline, card, prompt and schema versions and
   goes to `queued` on the live queue with a fresh budget of tries.
4. A second press finds the run no longer failed and gets `409`.
5. A retried photo of a `completed` batch is `queued` again, so the batch reads
   `processing` and its `finished_at` is cleared until no photo is queued or
   processing again. The batch status and `finished_at` always derive from the
   photos' durable states.
6. A failed run never replaces the primary run: the latest successful run stays
   primary until a newer one succeeds.

Retrying a failed photo uses the original versions. **Reanalysis** (not built
yet) creates a new run with the current guideline and a new chat.

## Queue scheduling

Postgres holds every run and decides; the scheduling process feeds the Redis
queues (ADR 0012).

```mermaid
flowchart LR
    API[API commits run] -->|live upload| LiveQ[(Live queue)]
    DB[(Postgres runs)] --> Sched[Scheduling process, every 2 s]
    Sched -->|due live retries, resends| LiveQ
    Sched -->|fair top-up, due batch retries| BatchQ[(Batch queue)]
    LiveQ --> LiveW[Live worker, 2 at once]
    LiveQ --> BatchW[Batch worker, 6 at once]
    BatchQ --> BatchW
    LiveW --> DB
    BatchW --> DB
```

- The batch queue is topped up round-robin between users, oldest batch first
  within a user, only up to the configured batch capacity, so a cancel needs
  nothing removed from Redis.
- A run sent but not claimed in time is resent. A duplicate message fails its
  claim and is dropped.
- A run whose claim expired gets an `abandoned` attempt and is requeued, or
  failed as `abandoned` after the last try. A late save from a hung worker is
  rejected by the claim token.
- Every model call first takes a slot from the shared cap (16 at once, 4 kept
  for live photos) and waits when none is free.
- **Model down.** After 5 outage-type failures in a row, the scheduler stops
  sending batch photos, probes the model every 10 s and resumes when it
  answers. Batch photos wait without burning tries and the batch shows
  `waiting_for_model`. Live photos still try and fail with a clear error.
- If the scheduler is down, live work continues; batches and retries pause until
  it restarts.

## Verdict calculation (deferred)

No overall verdict is computed yet (`decisions/0010-scored-criteria-without-overall-verdict.md`),
and this phase ends at one validated level and justification per rule
(`decisions/0019-rule-levels-one-rule-per-call.md`,
`decisions/0015-verdict-human-review-and-measurements-deferred.md`).
The result page shows the rules grouped by level. When a decision policy exists:

1. The worker validates every returned answer against the pinned card and output
   schema and sanitizes returned strings.
2. The worker loads the decision policy pinned to the guideline version.
3. The backend applies that policy to the rule answers.
4. The backend stores the computed verdict and policy version.
5. The UI renders the result; it never recalculates a verdict.

The model must not be treated as the authority for the overall verdict.

## Human review (deferred)

This workflow applies once a verdict exists. Until then no run enters a review
queue, and there are no review endpoints, review screens or verdict fields in
the API (`decisions/0015-verdict-human-review-and-measurements-deferred.md`).
The database keeps the review-event table and the verdict columns, unused.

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
2. The UI distinguishes retrying a failed run with original versions (see Retry
   of one failed photo) from analyzing with current versions.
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
    [*] --> draft: Create batch
    draft --> draft: Upload a photo (accepted or rejected)
    draft --> queued: Start (pin guideline, lock photos)
    queued --> processing: First photo is claimed
    queued --> completed: Cancel (no photo runs yet)
    processing --> cancelling: Cancel while photos run
    cancelling --> completed: Running photos finish
    processing --> completed: No photo queued or processing
    completed --> processing: Retry failures
    completed --> processing: Retry of one failed photo
    completed --> [*]
```

1. **Create** a draft batch (`POST /batches`).
2. **Upload** one photo per request (`POST /batches/{id}/uploads`); the browser
   sends up to 4 at a time. Zip files are opened in the browser and never sent
   to the server. Each file is checked: a real JPEG or PNG, at most 20 MB and
   40 MP, that decodes. An accepted photo is stored and gets a submission. A bad
   file is recorded as a rejected photo with its reason and nothing is stored, so
   it still shows after a refresh. Rejected files never block accepted ones. The
   batch holds at most 1,000 photo records.
3. **Start** (`POST /batches/{id}/start`, with optional context) pins the active
   guideline, locks membership and queues every accepted photo. It is refused
   when there are no accepted photos or the active guideline has no card.
4. **Run.** Batch runs wait as `queued` in Postgres and the scheduler feeds the
   batch queue fairly between users (see Queue scheduling). Context given at
   start applies to every photo and is stored with each run.
5. **Progress** derives from the photos' durable states: queued, processing,
   succeeded, failed and cancelled counts. It never comes from queue counts, so
   it survives API and browser restarts.
6. **Cancel** cancels queued and retry-waiting photos at once. Running photos
   finish.
7. **Retry failures** sends every failed photo, whatever its `can_retry`, back
   through the fair rotation (not the live queue). The batch goes back to
   `processing`. It is refused while the batch is `cancelling`.
8. A batch is `completed` when no photo is queued or processing (every photo is
   succeeded, failed, cancelled or rejected).

Only the batch creator or an admin can upload into, start, cancel or retry a
batch; everyone can see every batch. Upload is limited to 600 photos per minute
per user. Batch export (CSV flattening rule levels, lossless JSON) and rename come
later.

## Duplicates

Each upload creates an independent submission, run, chat and deletion
lifecycle, even when the same bytes are uploaded again. Every upload, retry and
reanalysis calls the model: a result is never copied from an earlier run of the
same image (`decisions/0013-no-duplicate-result-reuse.md`). Storage may keep one
physical blob while records reference it.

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
batch. A separate live upload of the same file remains independent.

## Account deactivation

1. An admin deactivates a user.
2. Existing sessions become invalid.
3. The user cannot sign in or create new activity.
4. Historical submissions, reviews, chats, and username snapshots remain.
5. An admin may reactivate the account or reset its password.

